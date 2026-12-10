"""Unit tests for frame-extractor/core/frame_publisher.py"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

# Other test modules stub cv2 when it is missing; JPEG encoding needs the real one.
if isinstance(sys.modules.get("cv2"), MagicMock):
    del sys.modules["cv2"]
cv2 = pytest.importorskip("cv2")

_fe_path = str(Path(__file__).parents[2] / "frame-extractor")
if _fe_path not in sys.path:
    sys.path.insert(0, _fe_path)

# gi (GStreamer) is only available inside Docker; stub before any import triggers it
for _mod in ("gi", "gi.repository", "gi.repository.Gst", "gi.repository.GLib"):
    sys.modules.setdefault(_mod, MagicMock())

# frame_publisher calls connect_to_rabbitmq at module level; patch pika.BlockingConnection
# so no real connection is attempted when the module is first imported.
with patch("pika.BlockingConnection"):
    import core.frame_publisher as fp


@pytest.fixture(autouse=True)
def reset():
    """Give each test a fresh channel mock and an empty timestamp history."""
    fp.channel = MagicMock()
    fp.timestamps.clear()
    fp._last_fps_log = None
    # publish_frame connects lazily through _get_channel(); hand it the mock
    with patch.object(fp, "_get_channel", side_effect=lambda: fp.channel):
        yield
    fp.timestamps.clear()


class TestPublishFrame:
    def test_body_is_jpeg_of_original_frame(self):
        frame = np.full((480, 640, 3), 128, dtype=np.uint8)
        fp.publish_frame(frame)

        _, kwargs = fp.channel.basic_publish.call_args
        recovered = cv2.imdecode(np.frombuffer(kwargs["body"], dtype=np.uint8), cv2.IMREAD_COLOR)
        assert recovered.shape == frame.shape
        assert np.abs(recovered.astype(int) - frame.astype(int)).max() <= 2

    def test_body_is_much_smaller_than_raw_frame(self):
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        fp.publish_frame(frame)

        _, kwargs = fp.channel.basic_publish.call_args
        assert len(kwargs["body"]) < frame.nbytes / 20

    def test_encoding_header_is_jpeg(self):
        fp.publish_frame(np.zeros((10, 10, 3), dtype=np.uint8))

        _, kwargs = fp.channel.basic_publish.call_args
        assert kwargs["properties"].headers["encoding"] == "jpeg"

    def test_filenames_header_has_camera_id_prefix(self):
        frame = np.zeros((10, 10, 3), dtype=np.uint8)
        with patch.object(fp, "CAMERA_ID", "VMS_A_06_01"):
            fp.publish_frame(frame)

        _, kwargs = fp.channel.basic_publish.call_args
        assert kwargs["properties"].headers["filenames"].startswith("VMS_A_06_01_")

    def test_delivery_mode_is_transient(self):
        fp.publish_frame(np.zeros((10, 10, 3), dtype=np.uint8))

        _, kwargs = fp.channel.basic_publish.call_args
        assert kwargs["properties"].delivery_mode == 1

    def test_routing_key_matches_queue_name(self):
        with patch.object(fp, "QUEUE_NAME", "frames_queue"):
            fp.publish_frame(np.zeros((10, 10, 3), dtype=np.uint8))

        _, kwargs = fp.channel.basic_publish.call_args
        assert kwargs["routing_key"] == "frames_queue"

    def test_fps_not_logged_on_first_frame(self):
        with patch.object(fp.logger, "info") as mock_log:
            fp.publish_frame(np.zeros((10, 10, 3), dtype=np.uint8))
            assert not any("FPS" in str(c) for c in mock_log.call_args_list)

    def test_fps_logged_after_two_frames(self):
        # Controlled clock: back-to-back real calls can return the same time.time()
        # on Windows (~15 ms resolution), which would make the measured duration 0.
        clock = iter(x * 0.2 for x in range(100))
        with patch.object(fp.logger, "info") as mock_log, \
             patch.object(fp.time, "time", side_effect=lambda: next(clock)):
            fp.publish_frame(np.zeros((10, 10, 3), dtype=np.uint8))
            fp.publish_frame(np.zeros((10, 10, 3), dtype=np.uint8))
        assert any("FPS" in str(c) for c in mock_log.call_args_list)

    def test_headers_can_be_encoded_for_amqp(self):
        # pika rejects some Python types (e.g. float) only when it serialises the frame,
        # so encode the real properties here instead of trusting the mock.
        import pika
        with patch.object(fp, "FRAME_HEADERS", {"schema": 2, "camera_key": "cam", "camera_id": "",
                                                "organization_id": "org-1", "project": "AMS",
                                                "direction": "CHECK_IN", "floor": "01"}):
            fp.publish_frame(np.zeros((10, 10, 3), dtype=np.uint8))

        props = fp.channel.basic_publish.call_args.kwargs["properties"]
        assert isinstance(props, pika.BasicProperties)
        props.encode()  # raises UnsupportedAMQPFieldException on a bad header
        assert float(props.headers["ts"]) > 0

    def test_publish_exception_does_not_propagate(self):
        fp.channel.basic_publish.side_effect = Exception("connection lost")
        fp.publish_frame(np.zeros((10, 10, 3), dtype=np.uint8))  # must not raise
