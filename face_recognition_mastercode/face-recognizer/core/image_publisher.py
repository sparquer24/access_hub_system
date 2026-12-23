import os
import time
import cv2  # type: ignore
from config import ANNOTATED_MAX_FILES, ANNOTATED_JPEG_QUALITY, ANNOTATED_MAX_AGE_DAYS  # type: ignore
from core.utils.image_utils import draw_annotations  # type: ignore
from utils.logger import setup_logger  # type: ignore

logger = setup_logger("ImagePublisher")

OUTPUT_DIR = "/app/output_images"
# Check the folder size every N saves rather than on every frame.
PRUNE_EVERY = 100


class ImagePublisher:
    """
    Saves an annotated snapshot of the frame whenever it produced a recorded event
    (visitor alert), as evidence for that event. Frames without a new event are not
    saved: the camera sees the same person for many frames, and saving all of them
    filled the disk. Only the newest ANNOTATED_MAX_FILES snapshots are kept.
    """

    def __init__(self, channel, stream_queue, alert_queue):
        self.channel = channel
        self.stream_queue = stream_queue
        self.alert_queue = alert_queue
        self._saves = 0

    def _normalize_results(self, results):
        norm = []
        for item in (results or []):
            r = item.copy() if isinstance(item, dict) else {"raw": item}
            v = r.get("visitor")
            if v is not None and not isinstance(v, dict):
                r["visitor"] = {
                    "id":          getattr(v, "id", None),
                    "name":        getattr(v, "name", None),
                    "aadhar":      getattr(v, "aadharcard", None),
                    "tower":       getattr(v, "tower", None),
                    "floor":       getattr(v, "floor", None),
                    "access_date": str(getattr(v, "access_date", "")),
                    "timestamp":   str(getattr(v, "timestamp", "")),
                }
            norm.append(r)
        return norm

    def publish_results(self, image, results, image_id, cam_id, timestamp):
        results = self._normalize_results(results)
        try:
            if any(r.get("event_recorded") for r in results):
                annotated_image = draw_annotations(image, results)
                self._save_image_locally(annotated_image, image_id)
            logger.debug(f"[ImagePublisher] Done for image_id: {image_id}")
            return True
        except Exception as e:
            logger.error(f"[ImagePublisher] Failed for image_id {image_id}: {e}")
            return False

    def _save_image_locally(self, image, image_id):
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        save_path = os.path.join(OUTPUT_DIR, f"{image_id}.jpg")
        cv2.imwrite(save_path, image, [cv2.IMWRITE_JPEG_QUALITY, ANNOTATED_JPEG_QUALITY])
        self._saves += 1
        if self._saves % PRUNE_EVERY == 0:
            self._prune()

    def _prune(self):
        """Delete the oldest snapshots beyond ANNOTATED_MAX_FILES."""
        try:
            files = [
                os.path.join(OUTPUT_DIR, f) for f in os.listdir(OUTPUT_DIR) if f.endswith(".jpg")
            ]
            files.sort(key=os.path.getmtime)
            doomed = files[:max(0, len(files) - ANNOTATED_MAX_FILES)]
            if ANNOTATED_MAX_AGE_DAYS > 0:
                cutoff = time.time() - ANNOTATED_MAX_AGE_DAYS * 86400
                doomed += [p for p in files[len(doomed):] if os.path.getmtime(p) < cutoff]
            for path in doomed:
                os.remove(path)
            if doomed:
                logger.info(f"[ImagePublisher] Pruned {len(doomed)} old snapshot(s)")
        except OSError as e:
            logger.warning(f"[ImagePublisher] Snapshot pruning failed: {e}")
