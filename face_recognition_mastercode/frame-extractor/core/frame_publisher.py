import time
import cv2  # type: ignore
import pika  # type: ignore
from collections import deque
from config import CAMERA_ID, FRAME_HEADERS, QUEUE_NAME, JPEG_QUALITY, RABBITMQ_HOST, RABBITMQ_PORT
from utils.rabbitmq_utils import connect_to_rabbitmq
from utils.logger import setup_logger

logger = setup_logger("FramePublisher")

# Module-level state — connection is established lazily on first publish,
# not at import time, so a slow RabbitMQ startup cannot crash this module.
_connection = None
_channel = None

# fixed-size history for timestamps; maxlen handles trimming automatically
timestamps = deque(maxlen=60)
# The effective rate is logged once, then every FPS_LOG_SECONDS (with 15 cameras under one
# manager, a line per frame would be ~75 log lines a second).
FPS_LOG_SECONDS = 60
_last_fps_log = None


def _get_channel():
    """Return a live channel, (re)connecting transparently if needed."""
    global _connection, _channel
    if _channel is None or _connection is None or _connection.is_closed:
        logger.info("(Re)connecting to RabbitMQ for frame publishing...")
        _connection, _channel = connect_to_rabbitmq(RABBITMQ_HOST, RABBITMQ_PORT, [QUEUE_NAME])
    return _channel


def publish_frame(frame):
    """
    Tags each frame with a header consisting the camera_id and publishes it to the rabbitmq channel.
    The Face-detector container pulls these frames from the queue.
    frame is of type <class 'numpy.ndarray'>
    Returns True when the frame was handed to RabbitMQ.
    """
    global _last_fps_log
    # record timestamp
    timestamps.append(time.time())

    # Compute effective FPS if we have at least two timestamps
    if len(timestamps) >= 2:
        duration = timestamps[-1] - timestamps[0]
        if duration > 0 and (_last_fps_log is None or timestamps[-1] - _last_fps_log >= FPS_LOG_SECONDS):
            fps = len(timestamps) / duration
            logger.info(f"Effective FPS: {fps:.2f}")
            _last_fps_log = timestamps[-1]

    try:
        # JPEG instead of a raw .npy array: a 1080p frame drops from ~6 MB to ~0.2 MB
        ok, jpeg = cv2.imencode(
            ".jpg",
            frame,
            [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY],
        )
        if not ok:
            raise ValueError("JPEG encoding failed")
        ts = time.time()
        key = f"{CAMERA_ID}_{ts}"

        channel = _get_channel()
        channel.basic_publish(
            exchange='',
            routing_key=QUEUE_NAME,
            body=jpeg.tobytes(),
            properties=pika.BasicProperties(
                # Transient: live frames are worthless after a broker restart, and
                # persisting them makes RabbitMQ write every frame to disk.
                delivery_mode=1,
                # AMQP headers can't carry floats (pika raises), so ts travels as a string
                headers={**FRAME_HEADERS, "filenames": key, "encoding": "jpeg", "ts": str(ts)}
            )
        )
        return True
    except Exception:
        logger.exception("Failed to publish frame")
        return False
