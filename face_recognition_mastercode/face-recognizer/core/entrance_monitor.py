"""
Entrance crossings: attendance from physical movement across a configured boundary.

The backend writes each camera's entrance configuration to Redis (contract with
access_hub/backend/app/services/entrance_service.py; keep in sync):

  cam:entrance:<camera_id>  JSON  {"organization_id", "entrance_id",
                                   "active": {"version", "config"} | null,
                                   "test":   {"version", "config"} | null}

"active" is the validated configuration that records attendance. "test" is a saved draft
being validated: its crossings are reported as test crossings (never attendance), so an
administrator can walk through the entrance and check that ENTRY and EXIT come out right.

Per frame, every face track's centre (normalized to the frame) is fed through
core.crossing_geometry for each configuration. A crossing is sent only for a track whose
face is confirmed as an employee (the result's own rules: live, face-supported, matched
recently, not clothing only) with at least the configuration's minimum tracking
confidence, within CROSSING_IDENTIFY_SECONDS of the crossing. Times are capture times
(the frame's timestamp), never processing times, and every crossing carries how old its
frame was when it was processed, so the backend can tell real-time from delayed footage.

When Redis is unreachable no camera counts as configured, so the old label-based events
are sent; the backend turns those into sightings for cameras whose configuration is
active (it never records label-based attendance for them).
"""
import json
import time

from core import crossing_geometry as geo  # type: ignore
from core.snapshot import snapshot_crop, encode_snapshot  # type: ignore
from config import (CAMERA_STATE_REDIS_URL, CROSSING_IDENTIFY_SECONDS,  # type: ignore
                    ENTRANCE_CONFIG_CACHE_SECONDS, CROSSING_STATE_TTL_SECONDS)
from utils.logger import setup_logger  # type: ignore

logger = setup_logger("EntranceMonitor")

ENTRANCE_KEY = "cam:entrance:{}"
ERROR_BACKOFF_SECONDS = 10.0
MODES = ("active", "test")


def _decode(raw):
    if raw is None:
        return None
    try:
        return json.loads(raw.decode() if isinstance(raw, bytes) else raw)
    except (ValueError, AttributeError):
        return None


class EntranceMonitor:
    def __init__(self, redis_client=None, sender=None, clock=time.time):
        self.redis = redis_client
        if self.redis is None and CAMERA_STATE_REDIS_URL:
            import redis  # type: ignore
            self.redis = redis.Redis.from_url(CAMERA_STATE_REDIS_URL, socket_timeout=0.5, socket_connect_timeout=0.5)
        if sender is None:
            from services.db_client import record_crossing_event  # type: ignore
            sender = record_crossing_event
        self.sender = sender
        self.clock = clock
        self.identify_window = CROSSING_IDENTIFY_SECONDS
        self.cache_seconds = ENTRANCE_CONFIG_CACHE_SECONDS
        self.state_ttl = CROSSING_STATE_TTL_SECONDS
        self._configs = {}   # camera_id -> ({mode: (version, cfg)}, entrance_id, checked_at)
        self._states = {}    # (camera_id, mode, version, track_id) -> [CrossingState, last_seen]
        self._pending = {}   # (camera_id, track_id) -> [crossing]
        self._quiet_until = 0.0

    # ── configuration ────────────────────────────────────────────────────────

    def configs(self, meta):
        """{mode: (version, cfg)} of the frame's camera; {} when it has no entrance configuration."""
        camera_id = meta.get("camera_id")
        if not camera_id or self.redis is None:
            return {}
        now = time.monotonic()
        cached = self._configs.get(camera_id)
        if cached is not None and now - cached[2] < self.cache_seconds:
            return cached[0]
        if now < self._quiet_until:
            return cached[0] if cached is not None else {}
        try:
            data = _decode(self.redis.get(ENTRANCE_KEY.format(camera_id)))
        except Exception as e:
            logger.warning(f"Entrance configuration unavailable: {e}")
            self._quiet_until = now + ERROR_BACKOFF_SECONDS
            return cached[0] if cached is not None else {}
        modes = {}
        entrance_id = None
        if isinstance(data, dict) and (not meta.get("organization_id")
                                       or data.get("organization_id") == meta.get("organization_id")):
            entrance_id = data.get("entrance_id")
            for mode in MODES:
                item = data.get(mode)
                if not isinstance(item, dict):
                    continue
                try:
                    modes[mode] = (int(item.get("version") or 0), geo.normalize_config(item.get("config")))
                except (geo.ConfigError, TypeError, ValueError) as e:
                    logger.warning(f"Ignoring invalid {mode} entrance configuration of camera {camera_id}: {e}")
        self._configs[camera_id] = (modes, entrance_id, now)
        return modes

    def is_active(self, meta):
        """True when the camera's attendance comes from crossings (an active configuration)."""
        return "active" in self.configs(meta)

    # ── per frame ────────────────────────────────────────────────────────────

    def process(self, meta, image, bboxes, tracks, results):
        """Follow this frame's face tracks across the camera's boundaries and send the crossings."""
        modes = self.configs(meta)
        if not modes:
            return
        camera_id = meta["camera_id"]
        ts = float(meta["timestamp"])
        frame_age = max(0.0, self.clock() - ts)
        frame_h, frame_w = image.shape[:2]
        seen = {}
        for i, track in enumerate(tracks):
            if track is None or not bboxes[i] or track.id in seen:
                continue
            seen[track.id] = i
            xc, yc = float(bboxes[i][0]), float(bboxes[i][1])
            point = (min(max(xc / max(frame_w, 1), 0.0), 1.0), min(max(yc / max(frame_h, 1), 0.0), 1.0))
            for mode, (version, cfg) in modes.items():
                key = (camera_id, mode, version, track.id)
                entry = self._states.get(key)
                if entry is None:
                    entry = self._states[key] = [geo.CrossingState(cfg), ts]
                entry[1] = ts
                for crossing in entry[0].feed(ts, point):
                    if not geo.role_allows(cfg["role"], crossing["direction"]):
                        logger.info("[CROSSING] %s on camera %s (track %s) ignored: camera role is %s",
                                    crossing["direction"], camera_id, track.id, cfg["role"])
                        continue
                    item = {**crossing, "mode": mode, "version": version, "min_conf": cfg["min_track_confidence"],
                            "frame_age": round(frame_age, 2), "track_id": track.id}
                    logger.info("[CROSSING] %s %s on camera %s (track %s, line %s, frame %.1fs old)",
                                mode, crossing["direction"], camera_id, track.id, crossing["boundary_id"], frame_age)
                    self._pending.setdefault((camera_id, track.id), []).append(item)
        for track_id, i in seen.items():
            self._emit(meta, image, bboxes[i], tracks[i], results[i], ts)
        self._prune(camera_id, ts)

    @staticmethod
    def _employee(result):
        """(employee_id, score) when this result may record attendance, else None."""
        if result.get("status") != "recognized" or not result.get("employee_id"):
            return None
        if result.get("no_event") or result.get("body_only"):
            return None
        return result["employee_id"], float(result.get("score") or 0.0)

    def _emit(self, meta, image, bbox, track, result, ts):
        key = (meta["camera_id"], track.id)
        pending = self._pending.get(key)
        if not pending:
            return
        who = self._employee(result)
        keep = []
        for c in pending:
            if c["mode"] == "test":
                # A test walk-through is reported at once, recognized or not
                self._send(meta, image, bbox, track, c, who[0] if who else None, who[1] if who else None)
                continue
            if who is not None and who[1] >= c["min_conf"]:
                self._send(meta, image, bbox, track, c, who[0], who[1])
            elif ts - c["ts"] <= self.identify_window:
                keep.append(c)
            else:
                logger.info("[CROSSING] %s on camera %s (track %s) dropped: not identified within %.0fs%s",
                            c["direction"], meta["camera_id"], track.id, self.identify_window,
                            "" if who is None else " (score %.2f < %.2f)" % (who[1], c["min_conf"]))
        if keep:
            self._pending[key] = keep
        else:
            self._pending.pop(key, None)

    def _send(self, meta, image, bbox, track, crossing, employee_id, score):
        crop = track.snapshot_for(("employee", employee_id)) if employee_id else None
        if crop is None:
            try:
                crop = snapshot_crop(image, bbox)
            except Exception:
                crop = None
        try:
            self.sender(
                camera_id=meta["camera_id"], organization_id=meta.get("organization_id"),
                employee_id=employee_id, direction=crossing["direction"], capture_ts=crossing["ts"],
                frame_age_seconds=crossing["frame_age"], track_id=str(crossing["track_id"]),
                confidence=None if score is None else round(score, 3), config_version=crossing["version"],
                boundary_id=crossing["boundary_id"], test=crossing["mode"] == "test",
                snapshot=encode_snapshot(crop) if crop is not None else None,
            )
        except Exception as e:
            logger.error(f"Could not send crossing: {e}")

    def _prune(self, camera_id, ts):
        """Forget tracks of this camera not seen for state_ttl seconds (and their unsent crossings)."""
        for key in [k for k, v in self._states.items() if k[0] == camera_id and ts - v[1] > self.state_ttl]:
            del self._states[key]
            self._pending.pop((camera_id, key[3]), None)
