"""Unit tests for object-detector/services/detector.py"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

for _mod in ("ultralytics", "torch", "torchvision", "cv2"):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

_od_path = str(Path(__file__).parents[2] / "object-detector")
if _od_path not in sys.path:
    sys.path.insert(0, _od_path)

from services.detector import ObjectDetector


@pytest.fixture(autouse=True)
def default_cpu(monkeypatch):
    sys.modules["torch"].cuda.is_available.return_value = False
    # The real probe starts a child process; tests decide its answer
    monkeypatch.setattr("services.detector.gpu_responds", lambda *a, **k: True)


@pytest.fixture
def detector(monkeypatch):
    monkeypatch.setattr("os.path.exists", lambda _: True)
    return ObjectDetector()


@pytest.fixture
def gpu_detector(monkeypatch):
    monkeypatch.setattr("os.path.exists", lambda _: True)
    sys.modules["torch"].cuda.is_available.return_value = True
    return ObjectDetector()


def _det(x1, y1, x2, y2, conf=0.9):
    return np.array([x1, y1, x2, y2, conf], dtype=float)


def _mock_results(*rows):
    boxes = MagicMock()
    boxes.data = list(rows)
    r0 = MagicMock()
    r0.boxes = boxes
    return [r0]


FRAME = np.zeros((480, 640, 3), dtype=np.uint8)


class TestObjectDetectorInit:
    def test_raises_when_model_file_missing(self, monkeypatch):
        monkeypatch.setattr("os.path.exists", lambda _: False)
        with pytest.raises(FileNotFoundError, match="Model not found"):
            ObjectDetector()

    def test_calls_yolo_with_model_path(self, monkeypatch):
        monkeypatch.setattr("os.path.exists", lambda _: True)
        mock_yolo = MagicMock()
        monkeypatch.setattr("services.detector.YOLO", mock_yolo)
        import config as cfg
        ObjectDetector()
        mock_yolo.assert_called_once_with(cfg.MODEL_PATH)

    def test_model_attribute_set_to_yolo_instance(self, monkeypatch):
        monkeypatch.setattr("os.path.exists", lambda _: True)
        instance = MagicMock()
        monkeypatch.setattr("services.detector.YOLO", MagicMock(return_value=instance))
        od = ObjectDetector()
        assert od.model is instance


class TestDetect:
    def test_returns_empty_list_when_results_empty(self, detector):
        detector.model.predict.return_value = []
        assert detector.detect(FRAME) == []

    def test_returns_empty_list_when_boxes_is_none(self, detector):
        r0 = MagicMock()
        r0.boxes = None
        detector.model.predict.return_value = [r0]
        assert detector.detect(FRAME) == []

    def test_returns_empty_list_when_no_boxes_attr(self, detector):
        r0 = MagicMock(spec=[])  # no attributes
        detector.model.predict.return_value = [r0]
        assert detector.detect(FRAME) == []

    def test_low_confidence_detection_excluded(self, detector):
        detector.model.predict.return_value = _mock_results(_det(10, 10, 50, 50, conf=0.3))
        assert detector.detect(FRAME) == []

    def test_confidence_below_threshold_excluded(self, detector):
        detector.model.predict.return_value = _mock_results(_det(10, 10, 50, 50, conf=0.399))
        assert detector.detect(FRAME) == []

    def test_confidence_at_threshold_included(self, detector):
        detector.model.predict.return_value = _mock_results(_det(10, 10, 50, 50, conf=0.4))
        assert len(detector.detect(FRAME)) == 1

    def test_zero_area_crop_excluded(self, detector):
        # x1 == x2 → zero-width crop → face_image.size == 0
        detector.model.predict.return_value = _mock_results(_det(10, 10, 10, 50, conf=0.9))
        assert detector.detect(FRAME) == []

    def test_correct_xywh_conversion(self, detector):
        detector.model.predict.return_value = _mock_results(_det(100, 200, 160, 280, conf=0.9))
        result = detector.detect(FRAME)
        assert result == [[130.0, 240.0, 60, 80]]

    def test_multiple_valid_detections_returned(self, detector):
        detector.model.predict.return_value = _mock_results(
            _det(0, 0, 40, 40, conf=0.9),
            _det(50, 50, 100, 100, conf=0.8),
        )
        assert len(detector.detect(FRAME)) == 2

    def test_mixed_valid_and_low_conf_detections(self, detector):
        detector.model.predict.return_value = _mock_results(
            _det(0, 0, 40, 40, conf=0.9),
            _det(50, 50, 100, 100, conf=0.1),
        )
        assert len(detector.detect(FRAME)) == 1

    def test_predict_called_with_cpu_device(self, detector):
        sys.modules["torch"].cuda.is_available.return_value = False
        detector.model.predict.return_value = []
        detector.detect(FRAME)
        _, kwargs = detector.model.predict.call_args
        assert kwargs["device"] == "cpu"

    def test_predict_called_with_cuda_device(self, gpu_detector):
        gpu_detector.model.predict.return_value = []
        gpu_detector.detect(FRAME)
        _, kwargs = gpu_detector.model.predict.call_args
        assert kwargs["device"] == "cuda"
        assert kwargs["half"] is True

    def test_predict_uses_the_configured_input_size(self, detector):
        import config as cfg
        detector.model.predict.return_value = []
        detector.detect(FRAME)
        assert detector.model.predict.call_args.kwargs["imgsz"] == cfg.DETECT_IMGSZ

    def test_high_mount_increases_detail_without_lowering_confidence(self, detector):
        import config as cfg
        detector.model.predict.return_value = []
        detector.detect_batch([FRAME], high_mount=True)
        options = detector.model.predict.call_args.kwargs
        assert options['imgsz'] >= max(cfg.DETECT_IMGSZ, 960)
        assert options['conf'] == cfg.FACE_DETECT_CONF

    def test_uses_gpu_follows_cuda_availability(self, detector, gpu_detector):
        assert gpu_detector.uses_gpu is True
        assert detector.uses_gpu is False

    def test_device_is_chosen_once_at_startup(self, gpu_detector):
        # A GPU that disappears later must not flip calls to another device mid-run
        sys.modules["torch"].cuda.is_available.return_value = False
        assert gpu_detector.uses_gpu is True

    def test_use_gpu_false_forces_cpu(self, monkeypatch):
        import services.detector as sd
        monkeypatch.setattr("os.path.exists", lambda _: True)
        monkeypatch.setattr(sd, "USE_GPU", False)
        sys.modules["torch"].cuda.is_available.return_value = True
        od = sd.ObjectDetector()
        assert od.device == "cpu"

    def test_unresponsive_gpu_falls_back_to_cpu(self, monkeypatch):
        import services.detector as sd
        monkeypatch.setattr("os.path.exists", lambda _: True)
        monkeypatch.setattr(sd, "gpu_responds", lambda *a, **k: False)
        sys.modules["torch"].cuda.is_available.return_value = True
        od = sd.ObjectDetector()
        assert od.device == "cpu"
        od.model.predict.return_value = []
        od.detect(FRAME)
        assert od.model.predict.call_args.kwargs["device"] == "cpu"

    def test_probe_skipped_when_timeout_is_zero(self, monkeypatch):
        import services.detector as sd
        probe = MagicMock(return_value=False)
        monkeypatch.setattr(sd, "gpu_responds", probe)
        monkeypatch.setattr(sd, "GPU_PROBE_TIMEOUT_SECONDS", 0)
        sys.modules["torch"].cuda.is_available.return_value = True
        assert sd.pick_device() == ("cuda", None)
        probe.assert_not_called()

    def test_probe_runs_the_real_model_and_is_valid_python(self):
        import services.detector as sd
        import config as cfg
        code = sd._probe_code()
        compile(code, "probe", "exec")
        assert repr(__import__("os").path.abspath(cfg.MODEL_PATH)) in code
        assert 'device="cuda"' in code and "half=True" in code

    def test_probe_not_run_without_cuda(self, monkeypatch):
        import services.detector as sd
        probe = MagicMock(return_value=True)
        monkeypatch.setattr(sd, "gpu_responds", probe)
        assert sd.pick_device() == ("cpu", "no CUDA device")
        probe.assert_not_called()

    def test_cpu_thread_cap_is_applied_when_there_is_no_gpu(self, monkeypatch):
        import config as cfg
        import services.detector as sd
        torch = sys.modules["torch"]
        torch.cuda.is_available.return_value = False
        torch.set_num_threads.reset_mock()
        monkeypatch.setattr("os.path.exists", lambda _: True)
        monkeypatch.setattr(sd, "TORCH_THREADS", 3)
        sd.ObjectDetector()
        torch.set_num_threads.assert_called_once_with(3)

    def test_thread_cap_is_reapplied_after_ultralytics_resets_it(self, detector, monkeypatch):
        import services.detector as sd
        torch = sys.modules["torch"]
        torch.cuda.is_available.return_value = False
        monkeypatch.setattr(sd, "TORCH_THREADS", 4)
        torch.get_num_threads.return_value = 8      # what select_device() leaves behind
        torch.set_num_threads.reset_mock()
        detector.model.predict.return_value = []
        detector.detect(FRAME)
        torch.set_num_threads.assert_called_once_with(4)

    def test_thread_cap_not_touched_when_already_right(self, detector, monkeypatch):
        import services.detector as sd
        torch = sys.modules["torch"]
        torch.cuda.is_available.return_value = False
        monkeypatch.setattr(sd, "TORCH_THREADS", 4)
        torch.get_num_threads.return_value = 4
        torch.set_num_threads.reset_mock()
        detector.model.predict.return_value = []
        detector.detect(FRAME)
        torch.set_num_threads.assert_not_called()

    def test_no_thread_cap_on_gpu_or_when_unset(self, monkeypatch):
        import services.detector as sd
        torch = sys.modules["torch"]
        monkeypatch.setattr("os.path.exists", lambda _: True)
        torch.cuda.is_available.return_value = True
        torch.set_num_threads.reset_mock()
        sd.ObjectDetector()
        torch.cuda.is_available.return_value = False
        monkeypatch.setattr(sd, "TORCH_THREADS", 0)
        sd.ObjectDetector()
        torch.set_num_threads.assert_not_called()

    def test_predict_receives_frame(self, detector):
        detector.model.predict.return_value = []
        detector.detect(FRAME)
        args, _ = detector.model.predict.call_args
        assert args[0] is FRAME


class TestWarmup:
    def test_runs_one_blank_inference(self, detector):
        import config as cfg
        detector.model.predict.return_value = []
        before = detector.model.predict.call_count
        detector.warmup()
        assert detector.model.predict.call_count == before + 1
        frame = detector.model.predict.call_args.args[0]
        assert frame.shape == (cfg.DETECT_IMGSZ, cfg.DETECT_IMGSZ, 3)

    def test_failure_is_not_fatal(self, detector):
        detector.model.predict.side_effect = RuntimeError("cuda gone")
        try:
            detector.warmup()  # must not raise
        finally:
            detector.model.predict.side_effect = None


class TestDetectBatch:
    def _results(self, *per_frame_rows):
        return [_mock_results(*rows)[0] for rows in per_frame_rows]

    def test_one_model_call_for_all_frames(self, detector):
        frames = [FRAME, FRAME.copy(), FRAME.copy()]
        detector.model.predict.return_value = self._results([], [], [])
        calls_before = detector.model.predict.call_count  # the YOLO stub is shared between tests
        detector.detect_batch(frames)

        assert detector.model.predict.call_count == calls_before + 1
        assert all(a is b for a, b in zip(detector.model.predict.call_args.args[0], frames))

    def test_boxes_returned_per_frame_in_order(self, detector):
        detector.model.predict.return_value = self._results(
            [_det(100, 200, 160, 280)],
            [],
            [_det(0, 0, 40, 40), _det(50, 50, 100, 100, conf=0.1)],
        )
        assert detector.detect_batch([FRAME, FRAME, FRAME]) == [
            [[130.0, 240.0, 60, 80]],
            [],
            [[20.0, 20.0, 40, 40]],
        ]

    def test_missing_results_give_empty_lists(self, detector):
        detector.model.predict.return_value = []
        assert detector.detect_batch([FRAME, FRAME]) == [[], []]

    def test_crop_check_uses_each_frames_own_size(self, detector):
        small = np.zeros((20, 20, 3), dtype=np.uint8)
        detector.model.predict.return_value = self._results([_det(30, 30, 60, 60)], [_det(30, 30, 60, 60)])
        # The box lies outside the small frame, so only the large frame keeps it
        assert detector.detect_batch([small, FRAME]) == [[], [[45.0, 45.0, 30, 30]]]

