"""
Live state of one camera's stream, written to Redis for the web app:
  cam:state:<id>    last frame time, resolution, frame counters  (every STATE_INTERVAL_SECONDS)
  cam:preview:<id>  small JPEG thumbnail of the latest frame      (every PREVIEW_INTERVAL_SECONDS)

Both carry the camera's organization_id; the backend refuses values stamped for another
organization. Keys expire on their own, so a stopped or deleted camera's preview disappears.
Cost per camera: one Redis write every 2 s and one ~10-20 KB thumbnail every 5 s.
Failures are swallowed: the preview must never interrupt streaming or detection.
"""
import time

import cv2  # type: ignore

from core import events
from utils.logger import setup_logger

logger = setup_logger("CameraState")

STATE_KEY = "cam:state:{}"
PREVIEW_KEY = "cam:preview:{}"
# Live view fallback: while the web app has this camera's live view open (it sets WATCH_KEY),
# the latest frame goes to LIVE_KEY so the viewer shows the stream even when the face
# recognizer isn't running. Nothing is written while nobody watches.
WATCH_KEY = "live:watch:{}"
LIVE_KEY = "cam:live:{}"
LIVE_TTL = 5
WATCH_CACHE_SECONDS = 1.0
STATE_TTL = 300
PREVIEW_TTL = 120
ERROR_BACKOFF_SECONDS = 10.0


def make_thumbnail(frame, width: int, quality: int):
    """JPEG bytes of `frame` scaled down to `width` pixels wide (never scaled up)."""
    height, src_width = frame.shape[:2]
    if src_width > width:
        frame = cv2.resize(frame, (width, max(1, round(height * width / src_width))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes() if ok else None


class CameraStateReporter:
    def __init__(self, camera_id, organization_id, redis_url="", redis_client=None,
                 state_interval=2.0, preview_interval=5.0, preview_width=320, preview_quality=70,
                 detection_enabled=True, live_width=960, live_quality=75):
        self.camera_id = camera_id
        self.organization_id = organization_id or ""
        self.state_interval = state_interval
        self.preview_interval = preview_interval
        self.preview_width = preview_width
        self.preview_quality = preview_quality
        self.detection_enabled = detection_enabled
        self.live_width = live_width
        self.live_quality = live_quality
        self._watched = (False, 0.0)
        self.redis = redis_client
        if self.redis is None and redis_url and camera_id:
            import redis  # type: ignore
            self.redis = redis.Redis.from_url(redis_url, socket_timeout=0.5, socket_connect_timeout=0.5)
        # Legacy env-configured cameras have no id the web app could ask for
        self.enabled = self.redis is not None and bool(camera_id)

        self.frames = 0
        self.published = 0
        self.motion_skipped = 0   # frames the motion gate kept back (set by the stream callbacks)
        self.connected_at = None
        self.width = self.height = None
        self._last_state = 0.0
        self._last_preview = 0.0
        self._quiet_until = 0.0
        self._warned = False

    def on_frame(self, frame, published: bool):
        now = time.time()
        self.frames += 1
        if published:
            self.published += 1
            if self.published == 1:
                events.emit("detection_started", "success", "Frames are being sent to face detection")
        if self.connected_at is None:
            self.connected_at = now
            self.height, self.width = frame.shape[:2]
            events.emit("stream_connected", "success", f"RTSP stream connected ({self.width}x{self.height})",
                        width=self.width, height=self.height, detection=self.detection_enabled)

        if not self.enabled or now < self._quiet_until:
            return
        write_state = now - self._last_state >= self.state_interval
        write_preview = now - self._last_preview >= self.preview_interval
        try:
            write_live = self._is_watched(now)
            if not (write_state or write_preview or write_live):
                return
            pipe = self.redis.pipeline(transaction=False)
            if write_live:
                jpeg = make_thumbnail(frame, self.live_width, self.live_quality)
                if jpeg:
                    pipe.hset(LIVE_KEY.format(self.camera_id), mapping={
                        "jpeg": jpeg,
                        "ts": f"{now:.3f}",
                        "organization_id": self.organization_id,
                    })
                    pipe.expire(LIVE_KEY.format(self.camera_id), LIVE_TTL)
            if write_state:
                key = STATE_KEY.format(self.camera_id)
                pipe.hset(key, mapping={
                    "organization_id": self.organization_id,
                    "last_frame_at": f"{now:.3f}",
                    "width": self.width or 0,
                    "height": self.height or 0,
                    "frames": self.frames,
                    "published": self.published,
                    "motion_skipped": self.motion_skipped,
                    "connected_at": f"{self.connected_at:.3f}",
                })
                pipe.expire(key, STATE_TTL)
                self._last_state = now
            if write_preview:
                jpeg = make_thumbnail(frame, self.preview_width, self.preview_quality)
                if jpeg:
                    key = PREVIEW_KEY.format(self.camera_id)
                    pipe.hset(key, mapping={
                        "jpeg": jpeg,
                        "ts": f"{now:.3f}",
                        "organization_id": self.organization_id,
                        "width": self.width or 0,
                        "height": self.height or 0,
                    })
                    pipe.expire(key, PREVIEW_TTL)
                self._last_preview = now
            pipe.execute()
            self._warned = False
        except Exception as e:
            self._quiet_until = now + ERROR_BACKOFF_SECONDS
            self._watched = (False, 0.0)
            if not self._warned:
                logger.warning(f"Could not write camera state/preview to Redis: {e}")
                self._warned = True

    def _is_watched(self, now):
        """Is the camera's live view open in the web app? One Redis read per second at most."""
        watched, checked = self._watched
        if now - checked >= WATCH_CACHE_SECONDS:
            watched = bool(self.redis.exists(WATCH_KEY.format(self.camera_id)))
            self._watched = (watched, now)
        return watched
