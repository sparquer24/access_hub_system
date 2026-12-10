import base64
import cv2  # type: ignore
from config import SNAPSHOT_MAX_SIDE, SNAPSHOT_JPEG_QUALITY  # type: ignore
from utils.logger import setup_logger  # type: ignore

logger = setup_logger("Snapshot")


def snapshot_crop(image, bbox):
    """
    Head-and-shoulders region around a face, at the frame's full resolution (a view
    into image; copy it to keep it). None if empty. bbox is [x_center, y_center, w, h].
    """
    x_center, y_center, w, h = map(float, bbox)
    frame_h, frame_w = image.shape[:2]
    x1 = int(max(0, x_center - 1.5 * w))
    x2 = int(min(frame_w, x_center + 1.5 * w))
    y1 = int(max(0, y_center - 1.2 * h))
    y2 = int(min(frame_h, y_center + 2.0 * h))
    crop = image[y1:y2, x1:x2]
    return crop if crop.size else None


def encode_snapshot(crop):
    """
    Base64 JPEG of a crop, shrunk only if its longest side exceeds SNAPSHOT_MAX_SIDE
    (never enlarged: upscaling adds no detail). None if it cannot be made.
    """
    try:
        if crop is None or crop.size == 0:
            return None
        scale = SNAPSHOT_MAX_SIDE / max(crop.shape[:2])
        if scale < 1:
            crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(
            ".jpg",
            crop,
            [cv2.IMWRITE_JPEG_QUALITY, SNAPSHOT_JPEG_QUALITY, cv2.IMWRITE_JPEG_OPTIMIZE, 1],
        )
        return base64.b64encode(buf.tobytes()).decode("ascii") if ok else None
    except Exception as e:
        # A missing snapshot must never stop the attendance event itself
        logger.warning(f"Could not encode snapshot: {e}")
        return None


def person_snapshot(image, bbox):
    """
    Head-and-shoulders JPEG around a face, base64 encoded, for the attendance log;
    None if it cannot be made. bbox is [x_center, y_center, w, h] in frame pixels.
    """
    try:
        return encode_snapshot(snapshot_crop(image, bbox))
    except Exception as e:
        logger.warning(f"Could not make snapshot: {e}")
        return None
