import json
from utils.frame_codec import decode_frame  # type: ignore
from core.utils.image_id_utils import frame_meta  # type: ignore
from utils.logger import setup_logger  # type: ignore

logger = setup_logger("MessageParser")

class MessageParser:
    """Handles parsing and validation of incoming messages"""

    def parse_message(self, properties, body):
        """Parse message headers and body"""
        headers = properties.headers or {}

        if "image_id" not in headers or "bboxes" not in headers:
            raise ValueError("Missing required headers in message")

        image_id = headers.get("image_id", "unknown_0")
        meta = frame_meta(headers, image_id)
        for flag in ('person_evidence', 'crowd_mode'):
            if headers.get(flag) == 1:
                meta[flag] = True
        bboxes = json.loads(headers.get("bboxes", "[]"))
        if "person_bboxes" in headers:
            meta["person_bboxes"] = json.loads(headers["person_bboxes"])
        image = decode_frame(body, headers.get("encoding", "npy"))

        return image_id, meta["camera_key"], meta["timestamp"], bboxes, image, meta
