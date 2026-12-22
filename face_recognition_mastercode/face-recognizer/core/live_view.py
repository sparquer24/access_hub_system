import json
import time
import cv2  # type: ignore
from config import (LIVE_VIEW_ENABLED, LIVE_VIEW_REDIS_URL, LIVE_VIEW_FRAME_TTL,  # type: ignore
                    LIVE_VIEW_MAX_WIDTH, LIVE_VIEW_JPEG_QUALITY)
from core.recent_bodies import estimate_body_box  # type: ignore
from utils.logger import setup_logger  # type: ignore

logger = setup_logger("LiveView")

# Redis keys shared with the backend (app/services/live_view_service.py)
WATCH_KEY = "live:watch:{}"   # set by the backend while someone has the camera's live view open
FRAME_KEY = "live:frame:{}"   # latest JPEG of the camera
META_KEY  = "live:meta:{}"    # JSON: frame time, size and the faces found in it

# How long a "is anyone watching this camera?" answer is reused, so a camera
# at 5 fps costs one Redis read per second instead of one per frame.
WATCH_CACHE_SECONDS = 1.0
# After a Redis error, stay quiet this long before trying again.
ERROR_BACKOFF_SECONDS = 5.0


def _identity(result):
    """(person_type, person_id) for a recognised face, else (None, None)."""
    status = result.get("status")
    if status == "recognized" and result.get("employee_id"):
        return "employee", result["employee_id"]
    if status == "authorised" and result.get("aadhar"):
        return "visitor", result["aadhar"]
    return None, None


def build_faces(bboxes, results, image_shape=None, extra_faces=None):
    """
    One entry per detected face, as corner boxes in frame pixels. results is
    face_processor.process_faces() output, aligned with bboxes; faces it skipped
    (too small, no landmarks, no match) are reported as unknown.
    """
    faces = []
    for bbox, result in zip(bboxes, results):
        if not bbox or result.get("not_a_face"):
            continue
        x_center, y_center, w, h = map(float, bbox)
        person_type, person_id = _identity(result)
        if person_id:
            status = "known"
        elif result.get("status") in ("spoof", "verifying", "unverified"):
            status = result["status"]  # face on a photo/screen | still being identified
        elif result.get("pending"):
            status = "verifying"  # tracked, face not yet clear enough to judge
        else:
            status = "unknown"
        item = {
            "box": [int(x_center - w / 2), int(y_center - h / 2), int(x_center + w / 2), int(y_center + h / 2)],
            "status": status,
            "person_type": person_type,
            "person_id": person_id,
            "score": round(float(result["score"]), 3) if result.get("score") is not None else None,
            "event": bool(result.get("event_recorded")),
        }
        if result.get("track_id") is not None:
            item["track_id"] = result["track_id"]
        if result.get("body_box") is not None:
            item["body_box"] = [int(v) for v in result["body_box"]]
        elif image_shape is not None:
            body_box = estimate_body_box(image_shape, bbox)
            if body_box is not None:
                item["body_box"] = [int(v) for v in body_box]
        faces.append(item)
    if extra_faces:
        faces.extend(extra_faces)
    return faces


def _scaled(face, scale):
    """A face entry with its pixel boxes multiplied by `scale` (the frame was resized)."""
    out = dict(face)
    for key in ("box", "body_box"):
        if out.get(key):
            out[key] = [int(round(v * scale)) for v in out[key]]
    return out


class LiveViewPublisher:
    """
    Puts each camera's latest frame and recognition results in Redis for the live
    view in the web app. Nothing is written unless the backend has marked the camera
    as being watched, so the feature costs nothing when no one is looking.
    Failures are logged and swallowed: the live view must never break recognition.
    """

    def __init__(self, redis_client=None):
        self.redis = redis_client
        if self.redis is None and LIVE_VIEW_ENABLED and LIVE_VIEW_REDIS_URL:
            import redis  # type: ignore
            self.redis = redis.Redis.from_url(LIVE_VIEW_REDIS_URL, socket_timeout=0.5, socket_connect_timeout=0.5)
        self.enabled = self.redis is not None
        self._watched = {}      # camera_id -> (is_watched, checked_at)
        self._quiet_until = 0.0
        logger.info(f"Live view: {'enabled' if self.enabled else 'disabled'}")

    def is_watched(self, camera_id):
        """Returns True if the backend has marked this camera as watched in Redis."""
        if not self.enabled or not camera_id:
            return False
        now = time.monotonic()
        if now < self._quiet_until:
            return False
        try:
            return self._is_watched(camera_id, now)
        except Exception as e:
            logger.warning(f"Live view watch check failed for camera {camera_id}: {e}")
            self._quiet_until = now + ERROR_BACKOFF_SECONDS
            return False

    def _is_watched(self, camera_id, now):
        cached = self._watched.get(camera_id)
        if cached and now - cached[1] < WATCH_CACHE_SECONDS:
            return cached[0]
        watched = bool(self.redis.exists(WATCH_KEY.format(camera_id)))
        self._watched[camera_id] = (watched, now)
        return watched

    def publish(self, meta, body, encoding, image, bboxes, results):
        if not self.enabled:
            return
        camera_id = meta.get("camera_id")
        if not camera_id:
            return  # legacy env-configured cameras have no id the web app can ask for
        now = time.monotonic()
        if now < self._quiet_until:
            return
        try:
            if not self._is_watched(camera_id, now):
                return
            height, width = image.shape[:2]
            faces = build_faces(bboxes, results, image_shape=image.shape, extra_faces=meta.get("_live_body_results"))
            if LIVE_VIEW_MAX_WIDTH and width > LIVE_VIEW_MAX_WIDTH:
                # Shrink for the browser; the boxes move with the picture
                scale = LIVE_VIEW_MAX_WIDTH / width
                width, height = LIVE_VIEW_MAX_WIDTH, max(1, round(height * scale))
                small = cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
                ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, LIVE_VIEW_JPEG_QUALITY])
                if not ok:
                    return
                jpeg = buf.tobytes()
                faces = [_scaled(face, scale) for face in faces]
            elif encoding == "jpeg":
                jpeg = body
            else:
                ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if not ok:
                    return
                jpeg = buf.tobytes()
            capture_ts = float(meta["timestamp"])
            frame_meta = {
                "ts": capture_ts,
                "capture_time": capture_ts,
                "age_seconds": round(max(0.0, time.time() - capture_ts), 2),
                "width": int(width),
                "height": int(height),
                "faces": faces,
            }
            # One transaction, so the backend never pairs a frame with another frame's faces
            pipe = self.redis.pipeline(transaction=True)
            pipe.set(FRAME_KEY.format(camera_id), jpeg, ex=LIVE_VIEW_FRAME_TTL)
            pipe.set(META_KEY.format(camera_id), json.dumps(frame_meta), ex=LIVE_VIEW_FRAME_TTL)
            pipe.execute()
        except Exception as e:
            logger.warning(f"Live view publish failed for camera {camera_id}: {e}")
            self._quiet_until = now + ERROR_BACKOFF_SECONDS
