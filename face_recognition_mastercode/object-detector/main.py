import time
import pika  # type: ignore
from config import DETECT_STALL_SECONDS
from core.consumer import FrameConsumer
from utils.logger import setup_logger
from utils.stall_watchdog import StallWatchdog

logger = setup_logger("Main")

_RECONNECT_DELAY = 5  # seconds to wait before reconnecting after a mid-run disconnect

if __name__ == "__main__":
    logger.info("Starting object detector consumer...")
    # One watchdog for the process, shared by every reconnect's consumer
    watchdog = StallWatchdog("object_detector", DETECT_STALL_SECONDS, logger).start()
    while True:
        try:
            consumer = FrameConsumer(watchdog=watchdog)
            consumer.start()
        except (pika.exceptions.AMQPConnectionError, OSError) as e:
            logger.warning(f"Lost RabbitMQ connection: {e}. Reconnecting in {_RECONNECT_DELAY}s...")
            time.sleep(_RECONNECT_DELAY)
        except Exception as e:
            logger.exception(f"Unexpected fatal error: {e}. Restarting in {_RECONNECT_DELAY}s...")
            time.sleep(_RECONNECT_DELAY)
