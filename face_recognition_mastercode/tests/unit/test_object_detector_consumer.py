"""Unit tests for object-detector/core/consumer.py"""
import json
import sys
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import numpy as np
import pika
import pytest

# Stub heavy optional deps before any object-detector module is imported
for _mod in ("ultralytics", "torch", "torchvision", "cv2"):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

_od_path = str(Path(__file__).parents[2] / "object-detector")
if _od_path not in sys.path:
    sys.path.insert(0, _od_path)


@pytest.fixture(autouse=True)
def mock_dependencies(monkeypatch):
    """Patch ObjectDetector and connect_to_rabbitmq so no real infra is needed."""
    mock_detector = MagicMock()
    mock_detector.detect.return_value = [[100.0, 150.0, 80.0, 90.0]]
    # The consumer detects in batches; per-frame results come from detect so tests can set them
    mock_detector.detect_batch.side_effect = lambda frames: [mock_detector.detect(f) for f in frames]

    mock_channel = MagicMock()
    mock_connection = MagicMock()

    monkeypatch.setattr(
        "services.detector.ObjectDetector", MagicMock(return_value=mock_detector)
    )
    monkeypatch.setattr(
        "utils.rabbitmq_utils.connect_to_rabbitmq",
        MagicMock(return_value=(mock_connection, mock_channel)),
    )
    return mock_detector, mock_connection, mock_channel


@pytest.fixture
def consumer(mock_dependencies, monkeypatch):
    with (
        patch("core.consumer.ObjectDetector", return_value=mock_dependencies[0]),
        patch(
            "core.consumer.connect_to_rabbitmq",
            return_value=(mock_dependencies[1], mock_dependencies[2]),
        ),
    ):
        import core.consumer as cc
        from core.consumer import FrameConsumer
        # These fixtures use fake 2024 timestamps and one camera key for every frame, so the
        # freshness rules are off here; TestFreshness turns them on explicitly.
        monkeypatch.setattr(cc, "MAX_FRAME_AGE_SECONDS", 0)
        monkeypatch.setattr(cc, "LATEST_FRAME_WINS", False)
        return FrameConsumer(), mock_dependencies


def _make_frame_body():
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    buf = BytesIO()
    np.save(buf, frame)
    return buf.getvalue()


def _make_props(image_id):
    props = MagicMock(spec=pika.BasicProperties)
    props.headers = {"filenames": image_id}
    return props


def _make_method(tag=1, redelivered=False):
    method = MagicMock()
    method.delivery_tag = tag
    method.redelivered = redelivered
    return method


class TestParseImageId:
    def test_valid_id_returns_correct_fields(self, consumer):
        fc, _ = consumer
        result = fc.parse_imageid("ProjectA_TowerB_Floor1_PosC_1717000000.0")
        assert result["project_name"] == "ProjectA"
        assert result["camera_tower"] == "TowerB"
        assert result["camera_floor"] == "Floor1"
        assert result["camera_position"] == "PosC"
        assert result["timestamp"] == pytest.approx(1717000000.0)

    def test_timestamp_is_float(self, consumer):
        fc, _ = consumer
        result = fc.parse_imageid("VMS_T1_F2_P3_1234567890.5")
        assert isinstance(result["timestamp"], float)

    def test_too_few_parts_raises_value_error(self, consumer):
        fc, _ = consumer
        with pytest.raises(ValueError, match="Unexpected image_id format"):
            fc.parse_imageid("bad_id_format")

    def test_too_many_underscores_raises_on_non_numeric_timestamp(self, consumer):
        # rsplit("_", 4) always yields 5 parts, so the format guard doesn't fire;
        # the leftover prefix lands in ts_str and float() raises instead.
        fc, _ = consumer
        with pytest.raises(ValueError):
            fc.parse_imageid("a_b_c_d_e_f_extra")

    def test_non_numeric_timestamp_raises(self, consumer):
        fc, _ = consumer
        with pytest.raises(ValueError):
            fc.parse_imageid("VMS_T1_F2_P3_not_a_float")


class TestProcessMessage:
    def test_vms_frame_runs_detection_and_publishes(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        body = _make_frame_body()
        props = _make_props("VMS_T1_F2_P3_1717000000.0")
        method = _make_method()

        fc.process_message(None, method, props, body)

        mock_detector.detect.assert_called_once()
        mock_channel.basic_publish.assert_called_once()

    def test_ams_frame_runs_detection_and_publishes(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        body = _make_frame_body()
        props = _make_props("AMS_T1_F2_P3_1717000000.0")
        method = _make_method()

        fc.process_message(None, method, props, body)

        mock_detector.detect.assert_called_once()
        mock_channel.basic_publish.assert_called_once()

    def test_publish_headers_contain_image_id_and_bboxes(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        bboxes = [[10.0, 20.0, 30.0, 40.0]]
        mock_detector.detect.return_value = bboxes
        body = _make_frame_body()
        image_id = "VMS_T1_F2_P3_1717000000.0"
        props = _make_props(image_id)
        method = _make_method()

        fc.process_message(None, method, props, body)

        _, kwargs = mock_channel.basic_publish.call_args
        headers = kwargs["properties"].headers
        assert headers["image_id"] == image_id
        assert json.loads(headers["bboxes"]) == bboxes

    def test_publish_headers_carry_detection_time(self, consumer):
        import time
        fc, (mock_detector, _, mock_channel) = consumer
        mock_detector.detect.return_value = []
        before = time.time()
        fc.process_message(None, _make_method(), _make_props("VMS_T1_F2_P3_1717000000.0"), _make_frame_body())

        headers = mock_channel.basic_publish.call_args.kwargs["properties"].headers
        assert before <= float(headers["detected_ts"]) <= time.time()

    def test_jpeg_frame_decoded_and_encoding_forwarded(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        props = _make_props("VMS_T1_F2_P3_1717000000.0")
        props.headers["encoding"] = "jpeg"
        decoded = np.zeros((4, 4, 3), dtype=np.uint8)

        with patch("core.consumer.decode_frame", return_value=decoded) as dec:
            fc.process_message(None, _make_method(), props, b"jpeg-bytes")

        dec.assert_called_once_with(b"jpeg-bytes", "jpeg")
        mock_detector.detect.assert_called_once_with(decoded)
        _, kwargs = mock_channel.basic_publish.call_args
        assert kwargs["body"] == b"jpeg-bytes"
        assert kwargs["properties"].headers["encoding"] == "jpeg"

    def test_legacy_npy_frame_forwarded_as_npy(self, consumer):
        fc, (_, __, mock_channel) = consumer
        fc.process_message(None, _make_method(), _make_props("VMS_T1_F2_P3_1717000000.0"), _make_frame_body())

        _, kwargs = mock_channel.basic_publish.call_args
        assert kwargs["properties"].headers["encoding"] == "npy"

    def test_output_is_transient(self, consumer):
        fc, (_, __, mock_channel) = consumer
        fc.process_message(None, _make_method(), _make_props("VMS_T1_F2_P3_1717000000.0"), _make_frame_body())

        _, kwargs = mock_channel.basic_publish.call_args
        assert kwargs["properties"].delivery_mode == 1

    def test_publish_body_is_original_body(self, consumer):
        fc, (_, __, mock_channel) = consumer
        body = _make_frame_body()
        props = _make_props("VMS_T1_F2_P3_1717000000.0")
        method = _make_method()

        fc.process_message(None, method, props, body)

        _, kwargs = mock_channel.basic_publish.call_args
        assert kwargs["body"] == body

    def test_ack_sent_after_successful_processing(self, consumer):
        fc, (_, __, mock_channel) = consumer
        body = _make_frame_body()
        method = _make_method(tag=42)
        props = _make_props("VMS_T1_F2_P3_1717000000.0")

        fc.process_message(None, method, props, body)

        mock_channel.basic_ack.assert_called_once_with(delivery_tag=42)

    def test_anpr_project_is_acked_without_publishing(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        body = _make_frame_body()
        props = _make_props("ANPR_T1_F2_P3_1717000000.0")
        method = _make_method(tag=8)

        fc.process_message(None, method, props, body)

        mock_detector.detect.assert_not_called()
        mock_channel.basic_publish.assert_not_called()
        mock_channel.basic_ack.assert_called_once_with(delivery_tag=8)

    def test_unknown_project_is_acked_without_publishing(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        body = _make_frame_body()
        props = _make_props("UNKNOWN_T1_F2_P3_1717000000.0")
        method = _make_method(tag=8)

        fc.process_message(None, method, props, body)

        mock_detector.detect.assert_not_called()
        mock_channel.basic_publish.assert_not_called()
        mock_channel.basic_ack.assert_called_once_with(delivery_tag=8)

    def test_malformed_image_id_is_dropped_not_requeued(self, consumer):
        fc, (_, __, mock_channel) = consumer
        body = _make_frame_body()
        props = _make_props("bad_id")
        method = _make_method(tag=3)

        # Should be swallowed, not propagated
        fc.process_message(None, method, props, body)

        mock_channel.basic_ack.assert_not_called()
        mock_channel.basic_nack.assert_called_once_with(delivery_tag=3, requeue=False)

    def test_detection_error_requeues_first_delivery(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        mock_detector.detect.side_effect = RuntimeError("cuda error")
        method = _make_method(tag=4)

        fc.process_message(None, method, _make_props("VMS_T1_F2_P3_1717000000.0"), _make_frame_body())

        mock_channel.basic_nack.assert_called_once_with(delivery_tag=4, requeue=True)

    def test_detection_error_on_redelivery_drops(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        mock_detector.detect.side_effect = RuntimeError("cuda error")
        method = _make_method(tag=4, redelivered=True)

        fc.process_message(None, method, _make_props("VMS_T1_F2_P3_1717000000.0"), _make_frame_body())

        mock_channel.basic_nack.assert_called_once_with(delivery_tag=4, requeue=False)

    def test_no_detections_publishes_empty_bboxes(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        mock_detector.detect.return_value = []
        body = _make_frame_body()
        props = _make_props("VMS_T1_F2_P3_1717000000.0")
        method = _make_method()

        fc.process_message(None, method, props, body)

        _, kwargs = mock_channel.basic_publish.call_args
        assert json.loads(kwargs["properties"].headers["bboxes"]) == []

    def test_published_to_correct_output_queue(self, consumer):
        import config as cfg
        fc, (_, __, mock_channel) = consumer
        body = _make_frame_body()
        props = _make_props("VMS_T1_F2_P3_1717000000.0")
        method = _make_method()

        fc.process_message(None, method, props, body)

        _, kwargs = mock_channel.basic_publish.call_args
        assert kwargs["routing_key"] == cfg.OUTPUT_QUEUE



SCHEMA2_HEADERS = {
    "schema": 2,
    "camera_key": "3f1c-cam-uuid",
    "camera_id": "3f1c-cam-uuid",
    "organization_id": "org-1",
    "project": "AMS",
    "direction": "CHECK_IN",
    "floor": "Ground Floor",
    "ts": 1717000000.0,
}


def _make_schema2_props(**overrides):
    props = MagicMock(spec=pika.BasicProperties)
    props.headers = {**SCHEMA2_HEADERS, "filenames": "3f1c-cam-uuid_1717000000.0", **overrides}
    return props


class TestSchema2Frames:
    def test_registered_camera_uuid_is_processed_not_dropped(self, consumer):
        # A cameras-table UUID can't be parsed as PROJECT_TOWER_FLOOR_POSITION;
        # schema-2 frames must be routed by their "project" header instead.
        fc, (mock_detector, _, mock_channel) = consumer
        ch = MagicMock()
        fc.channel = ch
        fc.process_message(ch, _make_method(), _make_schema2_props(), _make_frame_body())

        mock_detector.detect.assert_called_once()
        ch.basic_publish.assert_called_once()
        ch.basic_ack.assert_called_once()

    def test_camera_headers_forwarded_to_recognizer(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        mock_detector.detect.return_value = [[10.0, 20.0, 30.0, 40.0]]
        fc.process_message(None, _make_method(), _make_schema2_props(), _make_frame_body())

        headers = mock_channel.basic_publish.call_args.kwargs["properties"].headers
        for key, value in SCHEMA2_HEADERS.items():
            assert headers[key] == value
        assert headers["image_id"] == "3f1c-cam-uuid_1717000000.0"
        assert "filenames" not in headers

    def test_project_header_decides_routing(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        fc.process_message(None, _make_method(), _make_schema2_props(project="ANPR"), _make_frame_body())

        mock_detector.detect.assert_not_called()
        mock_channel.basic_publish.assert_not_called()

class TestBatches:
    def _msg(self, tag, image_id="VMS_T1_F2_P3_1717000000.0"):
        return _make_method(tag=tag), _make_props(image_id), _make_frame_body()

    def test_frames_are_detected_in_one_call(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        fc.process_batch([self._msg(1), self._msg(2), self._msg(3)])

        mock_detector.detect_batch.assert_called_once()
        assert len(mock_detector.detect_batch.call_args.args[0]) == 3
        assert mock_channel.basic_publish.call_count == 3
        assert [c.kwargs["delivery_tag"] for c in mock_channel.basic_ack.call_args_list] == [1, 2, 3]

    def test_each_frame_gets_its_own_bboxes(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        mock_detector.detect_batch.side_effect = lambda frames: [[[1.0, 1.0, 2.0, 2.0]], []]
        fc.process_batch([self._msg(1, "VMS_T1_F2_P3_1.0"), self._msg(2, "VMS_T1_F2_P3_2.0")])

        published = {
            c.kwargs["properties"].headers["image_id"]: json.loads(c.kwargs["properties"].headers["bboxes"])
            for c in mock_channel.basic_publish.call_args_list
        }
        assert published == {"VMS_T1_F2_P3_1.0": [[1.0, 1.0, 2.0, 2.0]], "VMS_T1_F2_P3_2.0": []}

    def test_skipped_and_malformed_frames_stay_out_of_the_batch(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        fc.process_batch([self._msg(1), self._msg(2, "bad_id"), self._msg(3, "ANPR_T1_F2_P3_1.0"), self._msg(4)])

        assert len(mock_detector.detect_batch.call_args.args[0]) == 2
        mock_channel.basic_nack.assert_called_once_with(delivery_tag=2, requeue=False)
        assert sorted(c.kwargs["delivery_tag"] for c in mock_channel.basic_ack.call_args_list) == [1, 3, 4]

    def test_undecodable_frame_fails_alone(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        frame = np.zeros((4, 4, 3), dtype=np.uint8)

        def decode(body, encoding):
            if body == b"broken":
                raise ValueError("not a jpeg")
            return frame

        with patch("core.consumer.decode_frame", side_effect=decode):
            fc.process_batch([self._msg(1), (_make_method(tag=2), _make_props("VMS_T1_F2_P3_2.0"), b"broken")])

        mock_channel.basic_nack.assert_called_once_with(delivery_tag=2, requeue=True)
        mock_channel.basic_ack.assert_called_once_with(delivery_tag=1)

    def test_failed_batch_is_retried_frame_by_frame(self, consumer):
        fc, (mock_detector, _, mock_channel) = consumer
        frames_seen = []

        def detect_batch(frames):
            frames_seen.append(len(frames))
            if len(frames) > 1 or len(frames_seen) == 3:  # whole batch fails, then the 2nd frame alone
                raise RuntimeError("cuda error")
            return [[]]

        mock_detector.detect_batch.side_effect = detect_batch
        fc.process_batch([self._msg(1), self._msg(2), self._msg(3)])

        assert frames_seen == [3, 1, 1, 1]
        assert [c.kwargs["delivery_tag"] for c in mock_channel.basic_ack.call_args_list] == [1, 3]
        mock_channel.basic_nack.assert_called_once_with(delivery_tag=2, requeue=True)

    def test_publish_failure_nacks_only_that_frame(self, consumer):
        fc, (_, __, mock_channel) = consumer
        mock_channel.basic_publish.side_effect = [None, ConnectionError("closed"), None]
        fc.process_batch([self._msg(1), self._msg(2), self._msg(3)])

        assert [c.kwargs["delivery_tag"] for c in mock_channel.basic_ack.call_args_list] == [1, 3]
        mock_channel.basic_nack.assert_called_once_with(delivery_tag=2, requeue=True)


class TestStart:
    def _run(self, fc, mock_channel, events, monkeypatch, batch_size=2):
        import core.consumer as cc
        monkeypatch.setattr(cc, "BATCH_SIZE", batch_size)
        mock_channel.consume.return_value = iter(events)
        batches = []
        fc.process_batch = lambda msgs: batches.append([m[0].delivery_tag for m in msgs])
        fc.start()
        return batches

    def test_prefetch_covers_a_full_batch(self, consumer, monkeypatch):
        import core.consumer as cc
        fc, (_, __, mock_channel) = consumer
        monkeypatch.setattr(cc, "PREFETCH_COUNT", 4)
        self._run(fc, mock_channel, [], monkeypatch, batch_size=50)
        mock_channel.basic_qos.assert_called_once_with(prefetch_count=50)

    def test_consumes_input_queue_with_manual_ack(self, consumer, monkeypatch):
        import config as cfg
        fc, (_, __, mock_channel) = consumer
        self._run(fc, mock_channel, [], monkeypatch)
        args, kwargs = mock_channel.consume.call_args
        assert args[0] == cfg.INPUT_QUEUE and kwargs["auto_ack"] is False
        assert kwargs["inactivity_timeout"] > 0

    def test_full_batch_is_processed_at_once(self, consumer, monkeypatch):
        fc, (_, __, mock_channel) = consumer
        events = [(_make_method(tag=t), None, b"") for t in (1, 2, 3, 4)]
        assert self._run(fc, mock_channel, events, monkeypatch) == [[1, 2], [3, 4]]

    def test_partial_batch_is_processed_when_queue_goes_quiet(self, consumer, monkeypatch):
        fc, (_, __, mock_channel) = consumer
        idle = (None, None, None)
        events = [(_make_method(tag=1), None, b""), idle, idle, (_make_method(tag=2), None, b"")]
        assert self._run(fc, mock_channel, events, monkeypatch, batch_size=8) == [[1]]

    def test_partial_batch_is_processed_after_the_wait(self, consumer, monkeypatch):
        import core.consumer as cc
        fc, (_, __, mock_channel) = consumer
        clock = iter([0.0, 0.0, 10.0])  # 2nd frame arrives long after the 1st
        monkeypatch.setattr(cc.time, "monotonic", lambda: next(clock))
        events = [(_make_method(tag=1), None, b""), (_make_method(tag=2), None, b"")]
        assert self._run(fc, mock_channel, events, monkeypatch, batch_size=8) == [[1, 2]]


class TestFreshness:
    """Stale-frame guard, latest-frame-wins per camera, CPU batching and stage metrics."""

    NOW = 1_800_000_000.0

    @pytest.fixture
    def fc(self, consumer, monkeypatch):
        import core.consumer as cc
        fc, (detector, _, channel) = consumer
        monkeypatch.setattr(cc, "MAX_FRAME_AGE_SECONDS", 2.0)
        monkeypatch.setattr(cc, "LATEST_FRAME_WINS", True)
        self.clock = [self.NOW]
        monkeypatch.setattr(cc.time, "time", lambda: self.clock[0])
        detector.uses_gpu = False
        fc.metrics = MagicMock()
        return fc, detector, channel

    def _frame(self, tag, camera="cam-A", age=0.1, **headers):
        props = MagicMock(spec=pika.BasicProperties)
        props.headers = {**SCHEMA2_HEADERS, "camera_key": camera, "camera_id": camera,
                         "filenames": f"{camera}_x", "ts": str(self.NOW - age), **headers}
        return _make_method(tag=tag), props, _make_frame_body()

    @staticmethod
    def _acked(channel):
        return sorted(c.kwargs["delivery_tag"] for c in channel.basic_ack.call_args_list)

    def test_stale_frame_is_dropped_not_detected(self, fc):
        fc, detector, channel = fc
        fc.process_batch([self._frame(1, age=5.0)])

        detector.detect_batch.assert_not_called()
        channel.basic_publish.assert_not_called()
        assert self._acked(channel) == [1]
        fc.metrics.dropped.assert_called_once_with("cam-A", "stale")

    def test_fresh_frame_is_detected_and_published(self, fc):
        fc, detector, channel = fc
        fc.process_batch([self._frame(1, age=0.5)])

        detector.detect_batch.assert_called_once()
        channel.basic_publish.assert_called_once()
        fc.metrics.dropped.assert_not_called()

    def test_crowd_forwards_twenty_faces_and_all_bodies(self, fc):
        fc, detector, channel = fc
        faces = [[i * 15, 12, 10, 12] for i in range(20)]
        bodies = [[i * 15, 0, i * 15 + 14, 100] for i in range(23)]
        detector.person_model = MagicMock()
        detector.detect_batch.side_effect = None
        detector.detect_batch.return_value = [faces]
        detector.detect_persons_batch.return_value = [bodies]
        fc.process_batch([self._frame(1, crowd_mode=1, person_evidence=1)])
        headers = channel.basic_publish.call_args.kwargs['properties'].headers
        assert json.loads(headers['bboxes']) == faces
        assert json.loads(headers['person_bboxes']) == bodies
        assert headers['crowd_mode'] == headers['person_evidence'] == 1
        assert detector.detect_batch.call_args.kwargs['high_mount']

    def test_person_detector_failure_still_forwards_faces(self, fc):
        fc, detector, channel = fc
        detector.person_model = MagicMock()
        detector.detect_batch.side_effect = None
        detector.detect_batch.return_value = [[[40, 50, 30, 30]]]
        detector.detect_persons_batch.side_effect = RuntimeError('unavailable')
        fc.process_batch([self._frame(1, person_evidence=1)])
        headers = channel.basic_publish.call_args.kwargs['properties'].headers
        assert 'person_bboxes' not in headers
        assert json.loads(headers['bboxes']) == [[40, 50, 30, 30]]

    def test_frame_without_ts_is_never_dropped_by_age(self, fc):
        fc, detector, channel = fc
        method, props, body = self._frame(1)
        del props.headers["ts"]
        fc.process_batch([(method, props, body)])
        detector.detect_batch.assert_called_once()

    def test_age_check_can_be_turned_off(self, fc, monkeypatch):
        import core.consumer as cc
        fc, detector, channel = fc
        monkeypatch.setattr(cc, "MAX_FRAME_AGE_SECONDS", 0)
        fc.process_batch([self._frame(1, age=60.0)])
        detector.detect_batch.assert_called_once()

    def test_only_the_newest_frame_of_a_camera_is_detected(self, fc):
        fc, detector, channel = fc
        fc.process_batch([self._frame(1, age=0.8), self._frame(2, age=0.4), self._frame(3, age=0.0)])

        assert len(detector.detect_batch.call_args.args[0]) == 1
        published = [c.kwargs["properties"].headers["ts"] for c in channel.basic_publish.call_args_list]
        assert published == [str(self.NOW)]
        assert self._acked(channel) == [1, 2, 3]   # all three acked: one processed, two superseded
        assert [c.args for c in fc.metrics.dropped.call_args_list] == [("cam-A", "superseded")] * 2

    def test_newest_is_chosen_by_capture_time_not_arrival(self, fc):
        fc, detector, channel = fc
        fc.process_batch([self._frame(1, age=0.0), self._frame(2, age=0.6)])   # older frame arrives last

        published = [c.kwargs["properties"].headers["ts"] for c in channel.basic_publish.call_args_list]
        assert published == [str(self.NOW)]

    def test_each_camera_keeps_its_own_newest_frame(self, fc):
        fc, detector, channel = fc
        detector.uses_gpu = True        # batch of 8: both cameras fit in one model call
        fc.process_batch([self._frame(1, "cam-A", 0.4), self._frame(2, "cam-B", 0.4),
                          self._frame(3, "cam-A", 0.0), self._frame(4, "cam-B", 0.0)])

        cams = sorted(c.kwargs["properties"].headers["camera_key"] for c in channel.basic_publish.call_args_list)
        assert cams == ["cam-A", "cam-B"]
        assert self._acked(channel) == [1, 2, 3, 4]

    def test_dropped_frames_are_never_decoded(self, fc):
        fc, detector, channel = fc
        with patch("core.consumer.decode_frame", return_value=np.zeros((4, 4, 3), dtype=np.uint8)) as dec:
            fc.process_batch([self._frame(1, age=9.0), self._frame(2, age=0.8), self._frame(3, age=0.0)])
        assert dec.call_count == 1

    def test_latest_frame_wins_can_be_turned_off(self, fc, monkeypatch):
        import core.consumer as cc
        fc, detector, channel = fc
        monkeypatch.setattr(cc, "LATEST_FRAME_WINS", False)
        fc.process_batch([self._frame(1, age=0.4), self._frame(2, age=0.0)])
        assert channel.basic_publish.call_count == 2

    def test_cpu_detects_one_camera_per_cycle_and_drops_the_rest(self, fc):
        fc, detector, channel = fc
        fc.process_batch([self._frame(i, f"cam-{i}") for i in range(1, 4)])
        assert [len(c.args[0]) for c in detector.detect_batch.call_args_list] == [1]
        assert channel.basic_publish.call_count == 1
        assert self._acked(channel) == [1, 2, 3]          # nothing left unacked
        assert sorted(c.args for c in fc.metrics.dropped.call_args_list) == [
            ("cam-2", "unscheduled"), ("cam-3", "unscheduled")]

    def test_cameras_take_turns_least_recently_served_first(self, fc, monkeypatch):
        import core.consumer as cc
        fc, detector, channel = fc
        ticks = iter(range(1000))
        monkeypatch.setattr(cc.time, "monotonic", lambda: float(next(ticks)))
        served = []
        for cycle in range(6):
            channel.basic_publish.reset_mock()
            fc.process_batch([self._frame(10 * cycle + i, f"cam-{i}") for i in range(1, 4)])
            served.append(channel.basic_publish.call_args.kwargs["properties"].headers["camera_key"])
        # round-robin: every camera every third cycle, no camera starved
        assert served == ["cam-1", "cam-2", "cam-3", "cam-1", "cam-2", "cam-3"]

    def test_a_new_camera_is_served_before_cameras_already_served(self, fc, monkeypatch):
        import core.consumer as cc
        fc, detector, channel = fc
        ticks = iter(range(1000))
        monkeypatch.setattr(cc.time, "monotonic", lambda: float(next(ticks)))
        fc.process_batch([self._frame(1, "cam-1")])
        fc.process_batch([self._frame(2, "cam-1"), self._frame(3, "cam-new")])
        assert channel.basic_publish.call_args.kwargs["properties"].headers["camera_key"] == "cam-new"

    def test_a_camera_missing_from_a_cycle_keeps_its_priority(self, fc, monkeypatch):
        import core.consumer as cc
        fc, detector, channel = fc
        ticks = iter(range(1000))
        monkeypatch.setattr(cc.time, "monotonic", lambda: float(next(ticks)))
        fc.process_batch([self._frame(1, "cam-A"), self._frame(2, "cam-B")])   # A served
        fc.process_batch([self._frame(3, "cam-A")])                            # B absent; A again
        fc.process_batch([self._frame(4, "cam-A"), self._frame(5, "cam-B")])   # B has waited longest
        assert channel.basic_publish.call_args.kwargs["properties"].headers["camera_key"] == "cam-B"

    def test_gpu_serves_up_to_a_batch_of_cameras_per_cycle(self, fc):
        import core.consumer as cc
        fc, detector, channel = fc
        detector.uses_gpu = True
        fc.process_batch([self._frame(i, f"cam-{i}") for i in range(1, cc.BATCH_SIZE + 3)])
        assert [len(c.args[0]) for c in detector.detect_batch.call_args_list] == [cc.BATCH_SIZE]
        assert len([c for c in fc.metrics.dropped.call_args_list if c.args[1] == "unscheduled"]) == 2

    def test_served_map_is_pruned_when_it_grows_too_big(self, fc, monkeypatch):
        import core.consumer as cc
        fc, detector, channel = fc
        monkeypatch.setattr(cc, "MAX_TRACKED_CAMERAS", 3)
        clock = [0.0]
        monkeypatch.setattr(cc.time, "monotonic", lambda: clock[0])
        for i in range(4):
            fc.process_batch([self._frame(i, f"old-{i}")])
        clock[0] = 7200.0
        fc.process_batch([self._frame(9, "fresh")])
        assert set(fc._last_served) == {"fresh"}

    def test_collects_everything_waiting_in_latest_frame_wins_mode(self, fc, monkeypatch):
        import core.consumer as cc
        fc, detector, channel = fc
        monkeypatch.setattr(cc, "PREFETCH_COUNT", 64)
        monkeypatch.setattr(cc, "BATCH_SIZE", 8)
        assert fc.collect_limit == 64
        monkeypatch.setattr(cc, "LATEST_FRAME_WINS", False)
        assert fc.collect_limit == 8

    def test_gpu_detects_all_cameras_in_one_call(self, fc):
        fc, detector, channel = fc
        detector.uses_gpu = True
        fc.process_batch([self._frame(i, f"cam-{i}") for i in range(1, 4)])
        assert [len(c.args[0]) for c in detector.detect_batch.call_args_list] == [3]

    def test_without_latest_frame_wins_frames_that_go_stale_while_waiting_are_dropped(self, fc, monkeypatch):
        import core.consumer as cc
        fc, detector, channel = fc
        monkeypatch.setattr(cc, "LATEST_FRAME_WINS", False)

        def slow_detect(frames):
            self.clock[0] += 1.0     # each model call takes 1 s
            return [[] for _ in frames]

        detector.detect_batch.side_effect = slow_detect
        # all three are 1.5 s old when picked up; the 2nd would start at 2.5 s, the 3rd at 3.5 s
        fc.process_batch([self._frame(i, f"cam-{i}", age=1.5) for i in range(1, 4)])

        assert detector.detect_batch.call_count == 1
        assert channel.basic_publish.call_count == 1
        assert self._acked(channel) == [1, 2, 3]
        assert [c.args for c in fc.metrics.dropped.call_args_list] == [("cam-2", "stale"), ("cam-3", "stale")]

    def test_processed_frame_reports_wait_inference_and_age(self, fc):
        fc, detector, channel = fc
        fc.process_batch([self._frame(1, age=0.5)])

        kwargs = fc.metrics.processed.call_args.kwargs
        assert fc.metrics.processed.call_args.args == ("cam-A",)
        assert kwargs["wait_ms"] == pytest.approx(500, abs=1)
        assert kwargs["age_ms"] == pytest.approx(500, abs=1)
        assert kwargs["infer_ms"] >= 0

    def test_legacy_frames_are_grouped_by_camera_in_their_id(self, fc):
        fc, detector, channel = fc
        detector.uses_gpu = True

        def legacy(tag, image_id):
            return _make_method(tag=tag), _make_props(image_id), _make_frame_body()

        fc.process_batch([legacy(1, "AMS_T1_F1_entry_1.0"), legacy(2, "AMS_T1_F1_exit_1.0"),
                          legacy(3, "AMS_T1_F1_entry_2.0")])
        ids = sorted(c.kwargs["properties"].headers["image_id"] for c in channel.basic_publish.call_args_list)
        assert ids == ["AMS_T1_F1_entry_2.0", "AMS_T1_F1_exit_1.0"]


class TestResilience:
    def test_warmup_runs_before_connecting(self, mock_dependencies):
        order = []
        detector = mock_dependencies[0]
        detector.warmup.side_effect = lambda: order.append("warmup")
        with (
            patch("core.consumer.ObjectDetector", return_value=detector),
            patch("core.consumer.connect_to_rabbitmq",
                  side_effect=lambda *a, **k: order.append("connect") or (mock_dependencies[1], mock_dependencies[2])),
        ):
            from core.consumer import FrameConsumer
            FrameConsumer()
        assert order == ["warmup", "connect"]

    def test_slow_detection_warns_once_per_interval(self, consumer, monkeypatch):
        import core.consumer as cc
        fc, _ = consumer
        monkeypatch.setattr(cc, "MAX_FRAME_AGE_SECONDS", 2.0)
        assert fc._warn_if_too_slow(500, now=100.0) is False      # fast enough
        assert fc._warn_if_too_slow(3200, now=100.0) is True      # slower than the age limit
        assert fc._warn_if_too_slow(3200, now=130.0) is False     # rate-limited
        assert fc._warn_if_too_slow(3200, now=100.0 + cc.SLOW_WARNING_INTERVAL_SECONDS) is True

    def test_no_warning_when_age_check_is_off(self, consumer):
        fc, _ = consumer  # fixture sets MAX_FRAME_AGE_SECONDS = 0
        assert fc._warn_if_too_slow(60_000, now=0.0) is False

    def test_each_batch_runs_under_the_watchdog(self, consumer):
        fc, (_, _, channel) = consumer
        watchdog = MagicMock()
        fc.watchdog = watchdog
        fc.process_batch = MagicMock()
        method = MagicMock()
        # A frame, then an inactivity tick (None) that flushes the batch
        channel.consume.return_value = iter([(method, _make_props("x"), b""), (None, None, None)])
        fc.start()
        watchdog.watch.assert_called_once()
        fc.process_batch.assert_called_once()


class TestPersonFaceFiltering:
    def test_drops_small_face_outside_person_boxes_and_keeps_inside_or_closeup(self, monkeypatch):
        import core.consumer as cc
        monkeypatch.setattr(cc, "FILTER_FACES_BY_PERSON", True)
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        person = [100, 80, 220, 420]
        inside_face = [160.0, 120.0, 50.0, 60.0]
        plant_face = [500.0, 300.0, 45.0, 50.0]
        closeup_face = [480.0, 240.0, 200.0, 200.0]

        kept = cc.FrameConsumer._filter_faces_by_persons(frame, [inside_face, plant_face, closeup_face], [person])
        assert kept == [inside_face, closeup_face]

    def test_drops_small_face_when_no_person_detected(self, monkeypatch):
        import core.consumer as cc
        monkeypatch.setattr(cc, "FILTER_FACES_BY_PERSON", True)
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        plant_face = [500.0, 300.0, 45.0, 50.0]
        assert cc.FrameConsumer._filter_faces_by_persons(frame, [plant_face], []) == []


class TestRecognizerSharding:
    def test_a_camera_always_maps_to_the_same_shard(self):
        from utils.sharding import shard_of
        assert {shard_of("cam-1", 4) for _ in range(50)} == {shard_of("cam-1", 4)}

    def test_cameras_spread_over_all_shards(self):
        from utils.sharding import shard_of
        used = {shard_of(f"camera-{i}", 4) for i in range(200)}
        assert used == {0, 1, 2, 3}

    def test_single_shard_keeps_the_original_queue(self):
        from utils.sharding import output_queue, output_queues
        assert output_queue("object_detection", "cam-1", 1) == "object_detection"
        assert output_queues("object_detection", 1) == ["object_detection"]

    def test_sharded_queue_names_and_declaration_list(self):
        from utils.sharding import output_queue, output_queues, shard_of
        assert output_queues("object_detection", 3) == ["object_detection_0", "object_detection_1", "object_detection_2"]
        assert output_queue("object_detection", "cam-1", 3) == f"object_detection_{shard_of('cam-1', 3)}"

    def test_frames_are_published_to_their_cameras_shard(self, consumer, monkeypatch):
        import core.consumer as cc
        from utils.sharding import output_queue
        monkeypatch.setattr(cc, "RECOGNIZER_SHARDS", 4)
        fc, (_, __, mock_channel) = consumer
        for camera in ("cam-a", "cam-b", "cam-c", "cam-d", "cam-e"):
            props = _make_props(f"{camera}_1.0")
            props.headers = {**SCHEMA2_HEADERS, "camera_key": camera, "camera_id": camera,
                             "filenames": f"{camera}_1.0"}
            fc.process_message(None, _make_method(), props, _make_frame_body())
            _, kwargs = mock_channel.basic_publish.call_args
            assert kwargs["routing_key"] == output_queue("object_detection", camera, 4)
