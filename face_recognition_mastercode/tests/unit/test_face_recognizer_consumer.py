"""Unit tests for face-recognizer/core/consumer.py"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

# Stub modules that would cause import-time side-effects or are unavailable:
#   cv2                  – direct import in image_publisher.py / image_utils.py
#   core.face_processor  – pulls in onnxruntime / HTTP clients; replaced by a mock below
for _mod in ("cv2", "core.face_processor"):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

from core.consumer import FrameProcessor, _loggable, _log_results  # noqa: E402


@pytest.fixture
def processor():
    """FrameProcessor with every collaborator replaced by a MagicMock."""
    mock_parser = MagicMock()
    mock_fp = MagicMock()
    mock_fp.process_faces.return_value = [{"status": "authorised"}]
    mock_publisher = MagicMock()
    mock_publisher.publish_results.return_value = True
    mock_rmq = MagicMock()
    mock_channel = MagicMock()
    mock_rmq.get_channel.return_value = mock_channel

    with (
        patch("core.consumer.MessageParser", return_value=mock_parser),
        patch("core.consumer.FaceProcessor", return_value=mock_fp),
        patch("core.consumer.ImagePublisher", return_value=mock_publisher),
        patch("core.consumer.RabbitMQManager", return_value=mock_rmq),
    ):
        fp = FrameProcessor()

    return fp, mock_parser, mock_fp, mock_publisher, mock_rmq, mock_channel


def test_detect_only_filters_plant_and_one_frame_jump(processor):
    fp, *_, channel = processor
    fp._publish_live = MagicMock()
    fp._record = MagicMock()
    for t, jitter in enumerate([0, 2, 18, 0, 2]):
        plant = [33, 92 + jitter, 107, 295 + jitter]
        person = [420 + t * 10, 82, 470 + t * 10, 192]
        meta = dict(person_evidence=True, camera_key='gate', timestamp=t, person_bboxes=[plant, person])
        fp._detect_only(channel, _make_method(), None, None, None, [], meta)
        assert [b['box'] for b in meta['_live_body_results']] == ([person] if t >= 2 else [])


IMAGE = np.zeros((480, 640, 3), dtype=np.uint8)
VMS_ID = "VMS_T1_F2_P3_1717000000.0"
AMS_ID = "AMS_T1_F2_P3_1717000000.0"
BBOXES = [[10.0, 20.0, 30.0, 40.0]]


def _meta(image_id):
    """Frame metadata as core.utils.image_id_utils.frame_meta returns it."""
    return {
        "project_name": image_id.split("_")[0],
        "camera_key": image_id.rsplit("_", 1)[0],
        "camera_id": None,
        "organization_id": None,
        "direction": "CHECK_IN",
        "camera_floor": "F2",
        "timestamp": 1717000000.0,
    }


def _parse_return(image_id=VMS_ID):
    return (image_id, "VMS_T1_F2_P3", 1717000000.0, BBOXES, IMAGE, _meta(image_id))


def _make_method(tag=1, redelivered=False):
    m = MagicMock()
    m.delivery_tag = tag
    m.redelivered = redelivered
    return m


class TestProcessMessageVMS:
    def test_calls_process_faces_and_publish(self, processor):
        fp, mock_parser, mock_fp, mock_publisher, _, __ = processor
        mock_parser.parse_message.return_value = _parse_return(VMS_ID)
        results = [{"status": "authorised"}]
        mock_fp.process_faces.return_value = results

        fp.process_message(MagicMock(), _make_method(), MagicMock(), b"")

        mock_fp.process_faces.assert_called_once_with(VMS_ID, IMAGE, BBOXES, _meta(VMS_ID))
        mock_publisher.publish_results.assert_called_once_with(
            IMAGE, results, VMS_ID, "VMS_T1_F2_P3", 1717000000.0
        )

    def test_acks_when_publish_succeeds(self, processor):
        fp, mock_parser, *_ = processor
        mock_parser.parse_message.return_value = _parse_return(VMS_ID)
        ch = MagicMock()

        fp.process_message(ch, _make_method(tag=7), MagicMock(), b"")

        ch.basic_ack.assert_called_once_with(delivery_tag=7)
        ch.basic_nack.assert_not_called()

    def test_publish_failure_requeues_first_delivery(self, processor):
        fp, mock_parser, _, mock_publisher, __, ___ = processor
        mock_parser.parse_message.return_value = _parse_return(VMS_ID)
        mock_publisher.publish_results.return_value = False
        ch = MagicMock()

        fp.process_message(ch, _make_method(tag=5), MagicMock(), b"")

        ch.basic_nack.assert_called_once_with(delivery_tag=5, requeue=True)
        ch.basic_ack.assert_not_called()

    def test_publish_failure_on_redelivery_drops(self, processor):
        fp, mock_parser, _, mock_publisher, __, ___ = processor
        mock_parser.parse_message.return_value = _parse_return(VMS_ID)
        mock_publisher.publish_results.return_value = False
        ch = MagicMock()

        fp.process_message(ch, _make_method(tag=5, redelivered=True), MagicMock(), b"")

        ch.basic_nack.assert_called_once_with(delivery_tag=5, requeue=False)


class TestProcessMessageAMS:
    def test_processes_and_acks_without_publishing(self, processor):
        fp, mock_parser, mock_fp, mock_publisher, _, __ = processor
        mock_parser.parse_message.return_value = _parse_return(AMS_ID)
        ch = MagicMock()

        fp.process_message(ch, _make_method(tag=4), MagicMock(), b"")

        mock_fp.process_faces.assert_called_once_with(AMS_ID, IMAGE, BBOXES, _meta(AMS_ID))
        mock_publisher.publish_results.assert_not_called()
        ch.basic_ack.assert_called_once_with(delivery_tag=4)


class TestProcessMessageUnknownProject:
    def test_unknown_project_is_acked_without_processing(self, processor):
        fp, mock_parser, mock_fp, mock_publisher, _, __ = processor
        mock_parser.parse_message.return_value = _parse_return("UNKNOWN_T1_F2_P3_1717000000.0")
        ch = MagicMock()

        fp.process_message(ch, _make_method(tag=6), MagicMock(), b"")

        mock_fp.process_faces.assert_not_called()
        mock_publisher.publish_results.assert_not_called()
        ch.basic_ack.assert_called_once_with(delivery_tag=6)


class TestProcessMessageFailures:
    def test_parse_error_is_dropped_not_requeued(self, processor):
        fp, mock_parser, *_ = processor
        mock_parser.parse_message.side_effect = ValueError("bad message")
        ch = MagicMock()

        fp.process_message(ch, _make_method(tag=3), MagicMock(), b"")

        ch.basic_nack.assert_called_once_with(delivery_tag=3, requeue=False)
        ch.basic_ack.assert_not_called()

    def test_malformed_image_id_is_dropped_not_requeued(self, processor):
        fp, mock_parser, *_ = processor
        mock_parser.parse_message.return_value = ("bad_id", "cam", 0.0, [], IMAGE)
        ch = MagicMock()

        fp.process_message(ch, _make_method(tag=2), MagicMock(), b"")

        ch.basic_nack.assert_called_once_with(delivery_tag=2, requeue=False)

    def test_processing_error_requeues_first_delivery(self, processor):
        fp, mock_parser, mock_fp, *_ = processor
        mock_parser.parse_message.return_value = _parse_return(VMS_ID)
        mock_fp.process_faces.side_effect = RuntimeError("model failure")
        ch = MagicMock()

        fp.process_message(ch, _make_method(tag=9), MagicMock(), b"")

        ch.basic_nack.assert_called_once_with(delivery_tag=9, requeue=True)

    def test_processing_error_on_redelivery_drops(self, processor):
        fp, mock_parser, mock_fp, *_ = processor
        mock_parser.parse_message.return_value = _parse_return(AMS_ID)
        mock_fp.process_faces.side_effect = RuntimeError("model failure")
        ch = MagicMock()

        fp.process_message(ch, _make_method(tag=9, redelivered=True), MagicMock(), b"")

        ch.basic_nack.assert_called_once_with(delivery_tag=9, requeue=False)


class TestFreshness:
    """Stale frames are dropped before decoding; processed frames are timed per camera."""

    NOW = 1_800_000_000.0

    @pytest.fixture
    def fp_clock(self, processor, monkeypatch):
        import core.consumer as cc
        self.clock = [self.NOW]
        monkeypatch.setattr(cc.time, "time", lambda: self.clock[0])
        monkeypatch.setattr(cc, "MAX_FRAME_AGE_SECONDS", 2.0)
        fp = processor[0]
        fp.metrics = MagicMock()
        return processor

    def _props(self, age, camera="cam-1"):
        props = MagicMock()
        props.headers = {"camera_key": camera, "image_id": f"{camera}_x", "ts": str(self.NOW - age)}
        return props

    def test_stale_frame_is_acked_without_being_decoded(self, fp_clock):
        fp, mock_parser, mock_fp, _, __, ___ = fp_clock
        ch = MagicMock()
        fp.process_message(ch, _make_method(tag=5), self._props(age=6.0), b"")

        mock_parser.parse_message.assert_not_called()
        mock_fp.process_faces.assert_not_called()
        ch.basic_ack.assert_called_once_with(delivery_tag=5)
        fp.metrics.dropped.assert_called_once_with("cam-1", "stale")

    def test_fresh_frame_is_processed_and_timed(self, fp_clock):
        fp, mock_parser, mock_fp, _, __, ___ = fp_clock
        mock_parser.parse_message.return_value = _parse_return(AMS_ID)
        mock_fp.process_faces.return_value = [{"status": "no_face"}]
        ch = MagicMock()
        fp.process_message(ch, _make_method(tag=6), self._props(age=0.5), b"")

        mock_fp.process_faces.assert_called_once()
        ch.basic_ack.assert_called_once_with(delivery_tag=6)
        fp.metrics.dropped.assert_not_called()
        args, kwargs = fp.metrics.processed.call_args
        assert args == ("cam-1",)
        assert kwargs["wait_ms"] == pytest.approx(500, abs=1)
        assert kwargs["age_ms"] >= kwargs["wait_ms"]
        assert kwargs["infer_ms"] >= 0

    def test_slow_detection_is_not_counted_against_the_frame(self, fp_clock):
        # Captured 9 s ago, but detected only 0.3 s ago (slow CPU detection): still recognized.
        fp, mock_parser, mock_fp, *_ = fp_clock
        mock_parser.parse_message.return_value = _parse_return(AMS_ID)
        mock_fp.process_faces.return_value = []
        props = self._props(age=9.0)
        props.headers["detected_ts"] = str(self.NOW - 0.3)
        fp.process_message(MagicMock(), _make_method(), props, b"")

        mock_fp.process_faces.assert_called_once()
        fp.metrics.dropped.assert_not_called()
        # The metrics still report the end-to-end age since capture
        assert fp.metrics.processed.call_args.kwargs["wait_ms"] == pytest.approx(9000, abs=1)

    def test_frame_that_waited_too_long_after_detection_is_dropped(self, fp_clock):
        fp, mock_parser, *_ = fp_clock
        props = self._props(age=3.0)
        props.headers["detected_ts"] = str(self.NOW - 2.5)
        ch = MagicMock()
        fp.process_message(ch, _make_method(tag=7), props, b"")

        mock_parser.parse_message.assert_not_called()
        ch.basic_ack.assert_called_once_with(delivery_tag=7)
        fp.metrics.dropped.assert_called_once_with("cam-1", "stale")

    def test_failed_frame_is_not_counted_as_processed(self, fp_clock):
        fp, mock_parser, *_ = fp_clock
        mock_parser.parse_message.side_effect = ValueError("bad")
        fp.process_message(MagicMock(), _make_method(), self._props(age=0.1), b"")
        fp.metrics.processed.assert_not_called()

    def test_frame_without_ts_is_never_dropped_by_age(self, fp_clock):
        fp, mock_parser, mock_fp, *_ = fp_clock
        mock_parser.parse_message.return_value = _parse_return(AMS_ID)
        mock_fp.process_faces.return_value = []
        props = MagicMock()
        props.headers = {"image_id": AMS_ID}
        fp.process_message(MagicMock(), _make_method(), props, b"")
        mock_fp.process_faces.assert_called_once()

    def test_age_check_can_be_turned_off(self, fp_clock, monkeypatch):
        import core.consumer as cc
        fp, mock_parser, mock_fp, *_ = fp_clock
        monkeypatch.setattr(cc, "MAX_FRAME_AGE_SECONDS", 0)
        mock_parser.parse_message.return_value = _parse_return(AMS_ID)
        mock_fp.process_faces.return_value = []
        fp.process_message(MagicMock(), _make_method(), self._props(age=600.0), b"")
        mock_fp.process_faces.assert_called_once()


class TestLoggable:
    def test_strips_face_pixels(self):
        results = [{"status": "recognized", "employee_id": "e1", "face_npy": IMAGE}]
        assert _loggable(results) == [{"status": "recognized", "employee_id": "e1"}]


class TestStart:
    def test_sets_prefetch_and_consumes_input_queue(self, processor):
        fp, *_, mock_channel = processor
        import config as cfg

        fp.start()

        mock_channel.basic_qos.assert_called_once_with(prefetch_count=cfg.PREFETCH_COUNT)
        mock_channel.basic_consume.assert_called_once_with(
            queue=cfg.INPUT_QUEUE,
            on_message_callback=fp.process_message,
            auto_ack=False,
        )
        mock_channel.start_consuming.assert_called_once()

    def test_held_events_flushed_periodically_and_on_exit(self, processor):
        fp, _, mock_fp, _, mock_rmq, mock_channel = processor
        import core.consumer as consumer_module

        fp.start()

        # Whatever is still held goes out when consuming stops ...
        mock_fp.flush_events.assert_called_once_with(force=True)
        # ... and a repeating timer on the connection sends held events while no frames arrive
        delay, tick = mock_rmq.connection.call_later.call_args.args
        assert delay == consumer_module.FLUSH_INTERVAL_SECONDS
        tick()
        mock_fp.flush_events.assert_called_with()
        assert mock_rmq.connection.call_later.call_count == 2  # rescheduled itself

    def test_held_events_flushed_when_consuming_fails(self, processor):
        fp, _, mock_fp, _, _, mock_channel = processor
        mock_channel.start_consuming.side_effect = OSError("connection lost")

        with pytest.raises(OSError):
            fp.start()
        mock_fp.flush_events.assert_called_once_with(force=True)

    def test_held_events_flushed_when_container_is_stopped(self, processor):
        # main.py turns docker's SIGTERM into SystemExit; held attendance events must still go out
        fp, _, mock_fp, _, _, mock_channel = processor
        mock_channel.start_consuming.side_effect = SystemExit(0)

        with pytest.raises(SystemExit):
            fp.start()
        mock_fp.flush_events.assert_called_once_with(force=True)


class TestShardedConsumer:
    def _sharded(self, lease):
        with (
            patch("core.consumer.MessageParser"), patch("core.consumer.FaceProcessor"),
            patch("core.consumer.ImagePublisher"), patch("core.consumer.RabbitMQManager") as rmq,
        ):
            fp = FrameProcessor(input_queue="object_detection_2", lease=lease)
        return fp, rmq

    def test_consumes_and_declares_its_own_shard_queue(self):
        fp, rmq = self._sharded(lease=None)
        assert rmq.call_args.args[2] == "object_detection_2"
        fp.start()
        assert fp.rabbitmq_manager.get_channel().basic_consume.call_args.kwargs["queue"] == "object_detection_2"

    def test_lease_is_renewed_on_the_flush_timer(self):
        lease = MagicMock()
        fp, _ = self._sharded(lease)
        fp.start()
        tick = fp.rabbitmq_manager.connection.call_later.call_args.args[1]
        tick()
        lease.keep.assert_called_once_with()

    def test_losing_the_lease_stops_consuming_but_still_sends_held_events(self):
        from core.shard_lease import LeaseLost
        lease = MagicMock()
        lease.keep.side_effect = LeaseLost("taken")
        fp, _ = self._sharded(lease)
        channel = fp.rabbitmq_manager.get_channel()
        fp.start()
        tick = fp.rabbitmq_manager.connection.call_later.call_args.args[1]
        with pytest.raises(LeaseLost):
            tick()
        fp.face_processor.flush_events.assert_called_with()


class TestPerFrameLog:
    """Frames that found nothing are logged at DEBUG; at INFO they filled the container log."""

    def test_frame_without_faces_is_debug(self, caplog):
        with caplog.at_level("DEBUG", logger="FaceRecognizer"):
            _log_results("cam_1", 1.0, [])
            _log_results("cam_2", 2.0, [{"status": "no_face", "face_npy": None}])
        assert [r.levelname for r in caplog.records] == ["DEBUG", "DEBUG"]

    def test_frame_with_a_result_stays_info(self, caplog):
        with caplog.at_level("DEBUG", logger="FaceRecognizer"):
            _log_results("cam_1", 1.0, [{"status": "no_face"}, {"status": "recognized", "face_npy": [1, 2]}])
        assert [r.levelname for r in caplog.records] == ["INFO"]
        assert "recognized" in caplog.text and "face_npy" not in caplog.text

    def test_nothing_built_when_debug_is_off(self, caplog):
        with caplog.at_level("INFO", logger="FaceRecognizer"):
            _log_results("cam_1", 1.0, [{"status": "no_face"}])
        assert caplog.records == []
