"""
Live runtime state of cameras, shared with the camera pipeline through Redis.

Nothing here is written per frame to Postgres: the pipeline keeps fast-changing values
(last frame time, latest thumbnail, processing counters) in Redis, and the API combines
them with the cameras table to report what a camera is *actually* doing, not just what
it is configured to do.

Redis keys (contract with face_recognition_mastercode; keep in sync):
  cam:flags:<id>      hash, written here   active, detection, recognition, organization_id
  cam:config_version  int,  written here   bumped on every camera change; the camera manager
                                           re-syncs within seconds when it changes
  cam:restart:<id>    str,  written here   restart request for the manager (TTL)
  cam:state:<id>      hash, frame extractor  organization_id, last_frame_at, width, height,
                                             frames, published, connected_at
  cam:preview:<id>    hash, frame extractor  jpeg (thumbnail), ts, organization_id, width, height
  cam:proc:<id>       hash, face recognizer  organization_id, last_processed_at, last_detection_at,
                                             last_recognition_at, frames_processed, faces_detected,
                                             faces_recognized, last_error, last_error_at
"""
import os
import time
from datetime import datetime

import redis
from ..utils.modules import organization_active

FLAGS_KEY = "cam:flags:{}"
CONFIG_VERSION_KEY = "cam:config_version"
RESTART_KEY = "cam:restart:{}"
STATE_KEY = "cam:state:{}"
PREVIEW_KEY = "cam:preview:{}"
PROC_KEY = "cam:proc:{}"

# A frame newer than this means the stream is really delivering
FRAME_FRESH_SECONDS = int(os.getenv("CAMERA_FRAME_FRESH_SECONDS", 20))
# Detector + recognizer handled a frame of this camera this recently -> "processing"
PROCESS_FRESH_SECONDS = int(os.getenv("CAMERA_PROCESS_FRESH_SECONDS", 30))
# No manager report for this long -> nobody is running the camera
HEARTBEAT_STALE_SECONDS = int(os.getenv("CAMERA_HEARTBEAT_STALE_SECONDS", 180))
RESTART_REQUEST_TTL = 120
FLAGS_TTL_DELETED = 86400

_STATE_FIELDS = ("organization_id", "last_frame_at", "width", "height", "frames", "published", "connected_at")
_PROC_FIELDS = ("organization_id", "last_processed_at", "last_detection_at", "last_recognition_at",
                "frames_processed", "faces_detected", "faces_recognized", "last_error", "last_error_at",
                "processed_fps", "frame_delay_seconds")


def _s(value):
    return value.decode() if isinstance(value, bytes) else value


def _f(value):
    try:
        return float(_s(value)) if value not in (None, b"", "") else None
    except (TypeError, ValueError):
        return None


def _i(value):
    v = _f(value)
    return int(v) if v is not None else None


def _iso(ts):
    return datetime.utcfromtimestamp(ts).isoformat() + "Z" if ts else None


def _dt_ts(dt):
    """Naive-UTC datetime from the DB -> unix seconds."""
    if not dt:
        return None
    return (dt - datetime(1970, 1, 1)).total_seconds()


class CameraRuntimeService:
    _redis = None

    @classmethod
    def redis_url(cls):
        return os.getenv("CAMERA_STATE_REDIS_URL") or os.getenv("LIVE_VIEW_REDIS_URL") or ""

    @classmethod
    def is_configured(cls):
        return bool(cls.redis_url())

    @classmethod
    def client(cls):
        if cls._redis is None:
            cls._redis = redis.Redis.from_url(cls.redis_url(), socket_timeout=1, socket_connect_timeout=1)
        return cls._redis

    # ── writes (control plane) ───────────────────────────────────────────────

    @classmethod
    def publish_config(cls, cameras, bump=True):
        """
        Push the processing switches of `cameras` to Redis so the pipeline enforces a
        change within seconds, and tell the camera manager to re-sync. Never raises:
        the database stays the source of truth and the manager's periodic poll catches up.
        """
        if not cls.is_configured():
            return False
        try:
            pipe = cls.client().pipeline(transaction=False)
            for camera in cameras:
                deleted = camera.deleted_at is not None
                active = bool(camera.is_active) and not deleted and organization_active(camera.organization)
                key = FLAGS_KEY.format(camera.id)
                pipe.hset(key, mapping={
                    "active": int(active),
                    "detection": int(active and camera.detection_enabled),
                    "recognition": int(active and camera.detection_enabled and camera.recognition_enabled),
                    "organization_id": camera.organization_id,
                })
                if deleted:
                    pipe.expire(key, FLAGS_TTL_DELETED)
                else:
                    pipe.persist(key)
            if bump:
                pipe.incr(CONFIG_VERSION_KEY)
            pipe.execute()
            return True
        except redis.RedisError:
            return False

    @classmethod
    def request_restart(cls, camera_id):
        if not cls.is_configured():
            return False
        try:
            pipe = cls.client().pipeline(transaction=False)
            pipe.set(RESTART_KEY.format(camera_id), str(time.time()), ex=RESTART_REQUEST_TTL)
            pipe.incr(CONFIG_VERSION_KEY)
            pipe.execute()
            return True
        except redis.RedisError:
            return False

    @classmethod
    def clear(cls, camera_id):
        """Drop a deleted camera's live data (preview, counters)."""
        if not cls.is_configured():
            return
        try:
            cls.client().delete(STATE_KEY.format(camera_id), PREVIEW_KEY.format(camera_id),
                                PROC_KEY.format(camera_id), RESTART_KEY.format(camera_id))
        except redis.RedisError:
            pass

    # ── reads ────────────────────────────────────────────────────────────────

    @classmethod
    def fetch(cls, camera_ids):
        """{camera_id: (state, proc, preview_meta)} for many cameras in one round trip; None if Redis is down."""
        if not camera_ids or not cls.is_configured():
            return {} if camera_ids == [] else None
        try:
            pipe = cls.client().pipeline(transaction=False)
            for cid in camera_ids:
                pipe.hmget(STATE_KEY.format(cid), *_STATE_FIELDS)
                pipe.hmget(PROC_KEY.format(cid), *_PROC_FIELDS)
                pipe.hmget(PREVIEW_KEY.format(cid), "ts", "organization_id", "width", "height")
            raw = pipe.execute()
        except redis.RedisError:
            return None
        out = {}
        for n, cid in enumerate(camera_ids):
            state = dict(zip(_STATE_FIELDS, raw[3 * n]))
            proc = dict(zip(_PROC_FIELDS, raw[3 * n + 1]))
            preview = dict(zip(("ts", "organization_id", "width", "height"), raw[3 * n + 2]))
            out[cid] = (state, proc, preview)
        return out

    @classmethod
    def preview(cls, camera):
        """(jpeg_bytes, ts) of the camera's latest thumbnail, or (None, None)."""
        if not cls.is_configured():
            return None, None
        jpeg, ts, org = cls.client().hmget(PREVIEW_KEY.format(camera.id), "jpeg", "ts", "organization_id")
        # The extractor stamps the organization it streamed for; never serve a frame that
        # was produced for another organization (e.g. the camera was just reassigned).
        if not jpeg or _s(org) != camera.organization_id:
            return None, None
        return jpeg, _f(ts)

    # ── status ───────────────────────────────────────────────────────────────

    @classmethod
    def describe(cls, camera, runtime=None, now=None):
        """
        Effective status of `camera`. runtime is its fetch() entry; None = Redis unavailable,
        in which case only database values are used.
        """
        now = now or time.time()
        available = runtime is not None
        state, proc, preview = runtime if available else ({}, {}, {})

        org = camera.organization_id
        # Values written for another organization are ignored (defence against stale keys)
        if _s(state.get("organization_id")) not in (None, org):
            state = {}
        if _s(proc.get("organization_id")) not in (None, org):
            proc = {}
        if _s(preview.get("organization_id")) not in (None, org):
            preview = {}

        live_frame = _f(state.get("last_frame_at"))
        last_frame = max(filter(None, [live_frame, _dt_ts(camera.last_frame_at)]), default=None)
        frame_fresh = bool(live_frame) and now - live_frame <= FRAME_FRESH_SECONDS
        heartbeat = _dt_ts(camera.last_heartbeat)
        manager_alive = bool(heartbeat) and now - heartbeat <= HEARTBEAT_STALE_SECONDS

        if not camera.is_active:
            connection = "disabled"
        elif not camera.source_url:
            connection = "not_configured"
        elif frame_fresh:
            connection = "online"
        elif not manager_alive:
            connection = "offline"
        elif camera.status in ("connecting", "error"):
            connection = camera.status
        elif not available and camera.status == "online":
            connection = "online"  # Redis down: trust the manager's report
        else:
            connection = "disconnected"

        processed = _f(proc.get("last_processed_at"))
        detecting = camera.is_active and camera.detection_enabled
        recognizing = detecting and camera.recognition_enabled
        if connection != "online":
            processing = "stopped"
        elif not detecting:
            processing = "paused"
        elif processed and now - processed <= PROCESS_FRESH_SECONDS:
            processing = "processing"
        else:
            processing = "waiting"  # frames are read but detection/recognition isn't consuming them

        def stage(enabled):
            if not enabled:
                return "disabled"
            return "active" if processing == "processing" else "idle"

        last_recognition = _f(proc.get("last_recognition_at"))
        last_activity = max(filter(None, [last_recognition, _f(proc.get("last_detection_at")),
                                          _dt_ts(camera.last_activity_at)]), default=None)
        preview_ts = _f(preview.get("ts"))

        return {
            "id": camera.id,
            "runtime_available": available,
            "connection_status": connection,
            "processing_status": processing,
            "detection_status": stage(detecting),
            "recognition_status": stage(recognizing),
            "reported_status": camera.status,
            "error_message": camera.error_message if connection in ("error", "disconnected", "offline") else None,
            "last_frame_at": _iso(last_frame),
            "last_frame_age_seconds": round(now - last_frame, 1) if last_frame else None,
            "last_activity_at": _iso(last_activity),
            "last_heartbeat": _iso(heartbeat),
            "status_changed_at": _iso(_dt_ts(camera.status_changed_at)),
            "stream": {
                "width": _i(state.get("width")),
                "height": _i(state.get("height")),
                "frames_read": _i(state.get("frames")),
                "frames_published": _i(state.get("published")),
                "connected_at": _iso(_f(state.get("connected_at"))),
            },
            "processing": {
                "last_processed_at": _iso(processed),
                "last_detection_at": _iso(_f(proc.get("last_detection_at"))),
                "last_recognition_at": _iso(last_recognition),
                "frames_processed": _i(proc.get("frames_processed")),
                "faces_detected": _i(proc.get("faces_detected")),
                "faces_recognized": _i(proc.get("faces_recognized")),
                "last_error": _s(proc.get("last_error")),
                "last_error_at": _iso(_f(proc.get("last_error_at"))),
                # Only while frames are being processed: an old value says nothing about now
                "processed_fps": _f(proc.get("processed_fps")) if processing == "processing" else None,
                "frame_delay_seconds": _f(proc.get("frame_delay_seconds")) if processing == "processing" else None,
            },
            "preview_ts": preview_ts if preview_ts and now - preview_ts <= 300 else None,
        }

    @classmethod
    def describe_many(cls, cameras):
        runtime = cls.fetch([c.id for c in cameras])
        now = time.time()
        return {c.id: cls.describe(c, runtime.get(c.id) if runtime is not None else None, now) for c in cameras}
