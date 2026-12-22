"""
Per-camera processing switches and counters, shared with the backend through Redis.

  cam:flags:<id>  written by the backend on every camera change: active, detection, recognition.
                  Checked here (cached CACHE_SECONDS) so frames still queued when a camera
                  was disabled are dropped within seconds, not processed into events.
  cam:proc:<id>   written here: last processed / detection / recognition times, counters,
                  processed_fps, frame_delay_seconds (capture -> processing of the latest
                  frame) and the last recognition error, for the camera's status in the web app.

Frames of legacy env-configured cameras (no camera_id) are always processed. When Redis
is unreachable, frames are processed (fail-open): the extractor only publishes frames of
enabled cameras, and the backend rejects events from disabled ones.
"""
import time

from config import CAMERA_STATE_REDIS_URL, ACCESS_HUB_URL  # type: ignore  # noqa: F401
from utils.logger import setup_logger  # type: ignore

logger = setup_logger("CameraRuntime")

FLAGS_KEY = "cam:flags:{}"
PROC_KEY = "cam:proc:{}"
CACHE_SECONDS = 2.0
FLUSH_SECONDS = 2.0
PROC_TTL = 86400
ERROR_BACKOFF_SECONDS = 10.0
# A camera's recognition failures go to its log at most once per this many seconds
ERROR_LOG_SECONDS = 300.0


def _flag(value, default=True):
    if value is None:
        return default
    return (value.decode() if isinstance(value, bytes) else str(value)) not in ("0", "false", "False", "")


class CameraRuntime:
    def __init__(self, redis_client=None, log_sender=None):
        self.redis = redis_client
        if self.redis is None and CAMERA_STATE_REDIS_URL:
            import redis  # type: ignore
            self.redis = redis.Redis.from_url(CAMERA_STATE_REDIS_URL, socket_timeout=0.5, socket_connect_timeout=0.5)
        self.log_sender = log_sender
        self._flags = {}       # camera_id -> ((active, detection, recognition), checked_at)
        self._pending = {}     # camera_id -> accumulated counters/timestamps
        self._last_flush = time.monotonic()
        self._quiet_until = 0.0
        self._last_error_log = {}

    def _quiet(self, now):
        return self.redis is None or now < self._quiet_until

    def _fail(self, now, e):
        logger.warning(f"Camera runtime Redis unavailable: {e}")
        self._quiet_until = now + ERROR_BACKOFF_SECONDS

    def allowed(self, meta):
        """(detect, recognize) for this frame's camera."""
        header_recognition = bool(meta.get("recognition", True))
        camera_id = meta.get("camera_id")
        now = time.monotonic()
        if not camera_id or self._quiet(now):
            return True, header_recognition
        cached = self._flags.get(camera_id)
        if cached is None or now - cached[1] >= CACHE_SECONDS:
            try:
                active, detection, recognition, org = self.redis.hmget(
                    FLAGS_KEY.format(camera_id), "active", "detection", "recognition", "organization_id")
            except Exception as e:
                self._fail(now, e)
                return True, header_recognition
            org = org.decode() if isinstance(org, bytes) else org
            if org and meta.get("organization_id") and org != meta.get("organization_id"):
                # The frame claims another organization than the camera has: never process it
                flags = (False, False, False)
            else:
                flags = (_flag(active), _flag(detection), _flag(recognition))
            cached = (flags, now)
            self._flags[camera_id] = cached
        active, detection, recognition = cached[0]
        detect = active and detection
        return detect, detect and recognition and header_recognition

    def record(self, meta, faces=0, recognized=0, error=None):
        """Count one processed frame of the camera; written to Redis every FLUSH_SECONDS."""
        camera_id = meta.get("camera_id")
        if not camera_id:
            return
        now = time.time()
        p = self._pending.setdefault(camera_id, {"organization_id": meta.get("organization_id") or "",
                                                 "frames": 0, "faces": 0, "recognized": 0})
        p["frames"] += 1
        p["faces"] += faces
        p["recognized"] += recognized
        p["last_processed_at"] = now
        try:
            # How old the frame was when it was processed: capture time vs now (stream delay)
            p["frame_delay_seconds"] = max(0.0, now - float(meta.get("timestamp")))
        except (TypeError, ValueError):
            pass
        if faces:
            p["last_detection_at"] = now
        if recognized:
            p["last_recognition_at"] = now
        if error:
            p["last_error"] = str(error)[:500]
            p["last_error_at"] = now
            self._log_error(camera_id, error)
        if time.monotonic() - self._last_flush >= FLUSH_SECONDS:
            self.flush()

    def _log_error(self, camera_id, error):
        if self.log_sender is None:
            return
        now = time.monotonic()
        if now - self._last_error_log.get(camera_id, -ERROR_LOG_SECONDS) < ERROR_LOG_SECONDS:
            return
        self._last_error_log[camera_id] = now
        self.log_sender([{"camera_id": camera_id, "event_type": "recognition_error", "status": "error",
                          "message": f"Face recognition failed: {error}", "ts": time.time()}])

    def flush(self):
        self._last_flush = time.monotonic()
        if not self._pending or self._quiet(self._last_flush):
            self._pending.clear()
            return
        elapsed = max(self._last_flush - getattr(self, "_prev_flush", self._last_flush - FLUSH_SECONDS), 0.5)
        self._prev_flush = self._last_flush
        pending, self._pending = self._pending, {}
        try:
            pipe = self.redis.pipeline(transaction=False)
            for camera_id, p in pending.items():
                key = PROC_KEY.format(camera_id)
                pipe.hincrby(key, "frames_processed", p["frames"])
                if p["faces"]:
                    pipe.hincrby(key, "faces_detected", p["faces"])
                if p["recognized"]:
                    pipe.hincrby(key, "faces_recognized", p["recognized"])
                fields = {k: (f"{v:.3f}" if isinstance(v, float) else v) for k, v in p.items()
                          if k in ("organization_id", "last_processed_at", "last_detection_at",
                                   "last_recognition_at", "last_error", "last_error_at")}
                fields["processed_fps"] = f"{p['frames'] / elapsed:.2f}"
                if "frame_delay_seconds" in p:
                    fields["frame_delay_seconds"] = f"{p['frame_delay_seconds']:.2f}"
                pipe.hset(key, mapping=fields)
                pipe.expire(key, PROC_TTL)
            pipe.execute()
        except Exception as e:
            self._fail(self._last_flush, e)
