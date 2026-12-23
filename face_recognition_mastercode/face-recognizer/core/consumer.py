from core.message_parser import MessageParser  # type: ignore
from core.face_processor import FaceProcessor  # type: ignore
from core.face_tracker import FaceTracker
from core.image_publisher import ImagePublisher  # type: ignore
from core.rabbitmq_manager import RabbitMQManager  # type: ignore
from core.live_view import LiveViewPublisher  # type: ignore
from core.camera_runtime import CameraRuntime  # type: ignore
import logging
import time
from contextlib import nullcontext

from services.db_client import send_camera_logs  # type: ignore
from config import (RABBITMQ_HOST, RABBITMQ_PORT, INPUT_QUEUE, STREAM_QUEUE, ALERT_QUEUE, PREFETCH_COUNT,  # type: ignore
                    MAX_FRAME_AGE_SECONDS)
from utils.logger import setup_logger  # type: ignore
from utils.stage_metrics import StageMetrics, frame_age_seconds  # type: ignore

logger = setup_logger("FaceRecognizer")

# How often held events (FaceProcessor.flush_events) are checked when no frames arrive
FLUSH_INTERVAL_SECONDS = 0.5


def _loggable(results):
    """Results without the face pixel arrays, for logging."""
    return [{k: v for k, v in r.items() if k != "face_npy"} for r in results]


def _log_results(image_id, timestamp, results):
    """
    One line per processed frame. Frames where nothing was found (no face, or only boxes
    the recognizer knows nothing about) go to DEBUG: at INFO they were two lines per frame,
    about 75 MB of container log a day for 4 cameras, in logs Docker never rotated.
    """
    found = any(r.get("status") not in (None, "no_face") for r in results)
    level = logging.INFO if found else logging.DEBUG
    if logger.isEnabledFor(level):
        logger.log(level, f"Processed image_id: {image_id}, timestamp: {timestamp}, results: {_loggable(results)}")


class FrameProcessor:
    def __init__(self, watchdog=None, input_queue=INPUT_QUEUE, lease=None):
        # utils/stall_watchdog.StallWatchdog: exits the process if one frame never finishes
        self.watchdog = watchdog
        # The queue of this recognizer's shard, and the lease that proves it owns the shard
        self.input_queue = input_queue
        self.lease = lease
        self.message_parser = MessageParser()
        self.face_processor = FaceProcessor()
        self.preview_tracker = FaceTracker()
        self.rabbitmq_manager = RabbitMQManager(
            RABBITMQ_HOST, RABBITMQ_PORT,
            self.input_queue, STREAM_QUEUE, ALERT_QUEUE
        )
        self.image_publisher = ImagePublisher(
            self.rabbitmq_manager.get_channel(),
            STREAM_QUEUE,
            ALERT_QUEUE
        )
        self.live_view = LiveViewPublisher()
        self.runtime = CameraRuntime(log_sender=send_camera_logs)
        self.metrics = StageMetrics("recognizer")

    def _record(self, meta, bboxes, results):
        """Per-camera processing counters (and the last recognition error) for the web app."""
        recognized = sum(1 for r in results if r.get("status") in ("recognized", "authorised"))
        error = getattr(self.face_processor, "last_error", None)
        if meta.get("person_evidence") and "person_bboxes" not in meta:
            error = "Person evidence unavailable. Check person detector settings and model."
        self.runtime.record(meta, faces=len([b for b in bboxes if b]), recognized=recognized,
                            error=error if isinstance(error, str) else None)

    def _detect_only(self, ch, method, properties, body, image, bboxes, meta):
        """Recognition is off for this camera: faces are shown in the live view, never matched."""
        results = [{"status": "no_face"} for _ in bboxes]
        if meta.get("person_evidence"):
            boxes = [
                box
                for box in meta.get("person_bboxes", [])
                if not any(face and box[0] <= face[0] <= box[2] and box[1] <= face[1] <= box[3]
                           for face in bboxes)
            ]
            tracks = self.preview_tracker.update_bodies(meta["camera_key"], meta["timestamp"], boxes)
            meta["_live_body_results"] = [
                {"box": box, "status": "unverified", "event": False}
                for box, track in zip(boxes, tracks) if track and track.body_moved
            ]
        self._publish_live(meta, properties, body, image, bboxes, results)
        self._record(meta, bboxes, results)
        ch.basic_ack(delivery_tag=method.delivery_tag)

    def _publish_live(self, meta, properties, body, image, bboxes, results):
        """Latest frame + faces for the web app's live view (only while someone watches)."""
        encoding = (properties.headers or {}).get("encoding", "npy")
        self.live_view.publish(meta, body, encoding, image, bboxes, results)

    @staticmethod
    def _reject(ch, method, retry):
        """
        Retry a failed message at most once. Requeueing on every failure turns a
        message that always fails into an endless redelivery loop.
        """
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=retry and not method.redelivered)

    def process_message(self, ch, method, properties, body):
        """
        Drops a frame that is already too old (before decoding it: that is the expensive part),
        otherwise recognizes it and records how long the frame waited and how long we took.
        """
        headers = properties.headers if isinstance(properties.headers, dict) else {}
        picked_at = time.time()
        camera = headers.get("camera_key") or headers.get("image_id") or "unknown"
        age = frame_age_seconds(headers, picked_at)
        # Judged by the time since the detector finished with the frame, not since capture: the
        # detector already dropped frames that were too old when it picked them, and the time it
        # spent detecting is work done (on a slow CPU, detection alone can outlast the limit and
        # every detected frame was then thrown away here). Frames without `detected_ts`: since capture.
        waited = frame_age_seconds(headers, picked_at, key="detected_ts")
        if waited is None:
            waited = age
        if MAX_FRAME_AGE_SECONDS > 0 and waited is not None and waited > MAX_FRAME_AGE_SECONDS:
            logger.debug(f"Dropping stale frame {headers.get('image_id')} (waited {waited:.1f}s after detection)")
            ch.basic_ack(delivery_tag=method.delivery_tag)
            self.metrics.dropped(camera, "stale")
            return

        started = time.perf_counter()
        with self.watchdog.watch() if self.watchdog else nullcontext():
            ok = self._process(ch, method, properties, body)
        if ok:
            self.metrics.processed(
                camera,
                wait_ms=None if age is None else age * 1000,
                infer_ms=(time.perf_counter() - started) * 1000,
                age_ms=None if age is None else (time.time() - picked_at + age) * 1000,
            )

    def _process(self, ch, method, properties, body):
        """Recognizes one frame. True when the frame was processed and acked, False when dropped or failed."""
        try:
            image_id, cam_id, timestamp, bboxes, image, meta = self.message_parser.parse_message(properties, body)
            project_name = meta["project_name"]
        except Exception as e:
            # Malformed message: retrying cannot fix it.
            logger.error(f"Dropping malformed message: {e}")
            self._reject(ch, method, retry=False)
            return False

        try:
            if project_name in ("VMS", "AMS"):
                detect, recognize = self.runtime.allowed(meta)
                if not detect:
                    # Camera disabled (or detection switched off) after this frame was queued
                    logger.debug(f"Dropping frame {image_id}: camera {meta.get('camera_id')} is disabled")
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                    return False
                if not recognize:
                    self._detect_only(ch, method, properties, body, image, bboxes, meta)
                    return True

            if project_name == "VMS":
                results = self.face_processor.process_faces(image_id, image, bboxes, meta)
                _log_results(image_id, timestamp, results)
                self._publish_live(meta, properties, body, image, bboxes, results)
                self._record(meta, bboxes, results)
                success = self.image_publisher.publish_results(image, results, image_id, cam_id, timestamp)
                if success:
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                else:
                    self._reject(ch, method, retry=True)
                return bool(success)

            elif project_name == "AMS":
                results = self.face_processor.process_faces(image_id, image, bboxes, meta)
                _log_results(image_id, timestamp, results)
                self._publish_live(meta, properties, body, image, bboxes, results)
                self._record(meta, bboxes, results)
                ch.basic_ack(delivery_tag=method.delivery_tag)
                return True

            else:
                ch.basic_ack(delivery_tag=method.delivery_tag)
                return False

        except Exception as e:
            logger.exception(f"Error processing message {image_id}: {e}")
            self._reject(ch, method, retry=True)
            return False

    def start(self):
        logger.info("Waiting for messages...")
        channel = self.rabbitmq_manager.get_channel()
        channel.basic_qos(prefetch_count=PREFETCH_COUNT)
        channel.basic_consume(
            queue=self.input_queue,
            on_message_callback=self.process_message,
            auto_ack=False
        )
        self._schedule_flush(getattr(self.rabbitmq_manager, "connection", None))
        try:
            channel.start_consuming()
        finally:
            # Events still waiting for a better snapshot are sent before the consumer goes
            self.face_processor.flush_events(force=True)

    def _schedule_flush(self, connection):
        """Send held events on time even while no frames arrive (runs on the consumer thread)."""
        if connection is None:
            return

        def tick():
            try:
                self.face_processor.flush_events()
            except Exception as e:
                logger.warning(f"Sending held events failed: {e}")
            if self.lease is not None:
                # LeaseLost leaves start_consuming(); its `finally` still sends the held events
                self.lease.keep()
            connection.call_later(FLUSH_INTERVAL_SECONDS, tick)

        connection.call_later(FLUSH_INTERVAL_SECONDS, tick)
