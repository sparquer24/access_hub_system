"""Unit tests for frame-extractor/core/gstreamer_callbacks.py"""
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

_fe_path = str(Path(__file__).parents[2] / "frame-extractor")
if _fe_path not in sys.path:
    sys.path.insert(0, _fe_path)

# Stub gi/GStreamer — only available inside Docker
for _mod in ("gi", "gi.repository", "gi.repository.Gst", "gi.repository.GLib"):
    sys.modules.setdefault(_mod, MagicMock())

# gstreamer_callbacks imports frame_publisher which connects to RabbitMQ at module
# level; patch pika.BlockingConnection so no real connection is attempted.
with patch("pika.BlockingConnection"):
    import core.gstreamer_callbacks as gcb
    from core.gstreamer_callbacks import GStreamerCallbacks


@pytest.fixture(autouse=True)
def no_rabbitmq():
    """No test may reach the real publisher: it retries a RabbitMQ connection forever."""
    with patch.object(gcb, "publish_frame"):
        yield


@pytest.fixture
def callbacks():
    return GStreamerCallbacks("cam_001", target_fps=1)


@pytest.fixture
def mock_sink():
    """A mock GStreamer sink that returns a 480×640 BGR frame."""
    height, width = 480, 640
    raw = np.zeros((height, width, 3), dtype=np.uint8).tobytes()

    mapinfo = MagicMock()
    mapinfo.data = raw

    buf = MagicMock()
    buf.map.return_value = (True, mapinfo)

    structure = MagicMock()
    structure.get_value.side_effect = lambda k: width if k == "width" else height

    caps = MagicMock()
    caps.get_structure.return_value = structure

    sample = MagicMock()
    sample.get_buffer.return_value = buf
    sample.get_caps.return_value = caps

    sink = MagicMock()
    sink.emit.return_value = sample
    return sink


class TestOnNewSample:
    def test_processes_frame_when_last_processed_time_is_zero(self, callbacks, mock_sink):
        callbacks.last_processed_time = 0
        with patch.object(gcb, "publish_frame") as mock_pub:
            callbacks.on_new_sample(mock_sink)
            mock_pub.assert_called_once()

    def test_skips_frame_when_called_too_soon(self, callbacks, mock_sink):
        callbacks.last_processed_time = time.time()  # just processed
        with patch.object(gcb, "publish_frame") as mock_pub:
            callbacks.on_new_sample(mock_sink)
            mock_pub.assert_not_called()

    def test_no_throttle_when_target_fps_is_zero(self, mock_sink):
        cb = GStreamerCallbacks("cam_001", target_fps=0)
        cb.last_processed_time = time.time()  # would normally skip at target_fps=1
        with patch.object(gcb, "publish_frame") as mock_pub:
            cb.on_new_sample(mock_sink)
            mock_pub.assert_called_once()

    def test_motion_gate_closed_means_frame_is_not_published(self, mock_sink):
        gate = MagicMock()
        gate.should_send.return_value = False
        gate.skipped = 7
        state = MagicMock()
        cb = GStreamerCallbacks("cam_001", target_fps=0, motion_gate=gate, state_reporter=state)
        with patch.object(gcb, "publish_frame") as mock_pub:
            cb.on_new_sample(mock_sink)
        mock_pub.assert_not_called()
        state.on_frame.assert_called_once()
        assert state.on_frame.call_args.args[1] is False          # not published
        assert state.motion_skipped == 7                           # visible in the camera state

    def test_motion_gate_open_publishes_the_frame(self, mock_sink):
        gate = MagicMock()
        gate.should_send.return_value = True
        cb = GStreamerCallbacks("cam_001", target_fps=0, motion_gate=gate)
        with patch.object(gcb, "publish_frame") as mock_pub:
            cb.on_new_sample(mock_sink)
        mock_pub.assert_called_once()

    def test_motion_gate_is_not_consulted_when_detection_is_off(self, mock_sink):
        gate = MagicMock()
        cb = GStreamerCallbacks("cam_001", target_fps=0, detection_enabled=False, motion_gate=gate)
        with patch.object(gcb, "publish_frame") as mock_pub:
            cb.on_new_sample(mock_sink)
        gate.should_send.assert_not_called()
        mock_pub.assert_not_called()

    def test_returns_ok_on_successful_frame(self, callbacks, mock_sink):
        callbacks.last_processed_time = 0
        result = callbacks.on_new_sample(mock_sink)
        assert result == gcb.Gst.FlowReturn.OK

    def test_returns_error_when_pull_sample_is_none(self, callbacks):
        sink = MagicMock()
        sink.emit.return_value = None
        callbacks.last_processed_time = 0
        result = callbacks.on_new_sample(sink)
        assert result == gcb.Gst.FlowReturn.ERROR

    def test_returns_ok_when_frame_is_skipped(self, callbacks, mock_sink):
        callbacks.last_processed_time = time.time()
        result = callbacks.on_new_sample(mock_sink)
        assert result == gcb.Gst.FlowReturn.OK

    def test_published_frame_has_correct_shape_and_dtype(self, callbacks, mock_sink):
        callbacks.last_processed_time = 0
        with patch.object(gcb, "publish_frame") as mock_pub:
            callbacks.on_new_sample(mock_sink)
            frame = mock_pub.call_args[0][0]
            assert frame.shape == (480, 640, 3)
            assert frame.dtype == np.uint8

    def test_updates_last_processed_time_after_frame(self, callbacks, mock_sink):
        callbacks.last_processed_time = 0
        before = time.time()
        callbacks.on_new_sample(mock_sink)
        assert callbacks.last_processed_time >= before

    def test_does_not_update_last_processed_time_when_skipped(self, callbacks, mock_sink):
        callbacks.last_processed_time = time.time()
        original = callbacks.last_processed_time
        callbacks.on_new_sample(mock_sink)
        assert callbacks.last_processed_time == original


    def test_skipped_frame_still_counts_as_stream_alive(self, callbacks, mock_sink):
        callbacks.last_processed_time = time.time()  # throttled → frame skipped
        callbacks.last_frame_time = 0
        callbacks.on_new_sample(mock_sink)
        assert callbacks.last_frame_time > 0


class TestOnError:
    def test_calls_sys_exit_1(self, callbacks):
        message = MagicMock()
        message.parse_error.return_value = (MagicMock(message="pipeline error"), "debug")
        with patch("sys.exit") as mock_exit:
            callbacks.on_error(MagicMock(), message)
            mock_exit.assert_called_once_with(1)

    def test_quits_loop_with_failure_exit_code(self, callbacks):
        message = MagicMock()
        message.parse_error.return_value = (MagicMock(message="pipeline error"), "debug")
        callbacks.loop = MagicMock()
        callbacks.on_error(MagicMock(), message)
        callbacks.loop.quit.assert_called_once()
        assert callbacks.exit_code == 1


class TestOnEos:
    def test_quits_loop_with_failure_exit_code(self, callbacks):
        callbacks.loop = MagicMock()
        callbacks.on_eos(MagicMock(), MagicMock())
        callbacks.loop.quit.assert_called_once()
        assert callbacks.exit_code == 1


class TestCheckStall:
    def test_keeps_running_while_frames_arrive(self, callbacks):
        callbacks.loop = MagicMock()
        callbacks.last_frame_time = time.time()
        assert callbacks.check_stall(15) is True
        callbacks.loop.quit.assert_not_called()
        assert callbacks.exit_code == 0

    def test_stops_when_no_frames_within_timeout(self, callbacks):
        callbacks.loop = MagicMock()
        callbacks.last_frame_time = time.time() - 30
        assert callbacks.check_stall(15) is False
        callbacks.loop.quit.assert_called_once()
        assert callbacks.exit_code == 1

    def test_counts_startup_time_toward_timeout(self):
        cb = GStreamerCallbacks("cam_001", target_fps=1)
        cb.loop = MagicMock()
        # Freshly created and no frames yet: still within the grace window
        assert cb.check_stall(15) is True
