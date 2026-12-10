"""Unit tests for utils/frame_codec.py in object-detector and face-recognizer."""
import importlib.util
import sys
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

# Other test modules stub cv2 when it is missing; JPEG round-trips need the real one.
if isinstance(sys.modules.get("cv2"), MagicMock):
    del sys.modules["cv2"]
cv2 = pytest.importorskip("cv2")

_ROOT = Path(__file__).parents[2]


def _load(service):
    # Both services have a top-level "utils" package, so load each file by path.
    path = _ROOT / service / "utils" / "frame_codec.py"
    spec = importlib.util.spec_from_file_location(f"frame_codec_{service.replace('-', '_')}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CODECS = {name: _load(name) for name in ("object-detector", "face-recognizer")}


def test_both_services_use_identical_codec():
    a, b = (_ROOT / s / "utils" / "frame_codec.py" for s in CODECS)
    assert a.read_bytes() == b.read_bytes()


@pytest.fixture(params=list(CODECS))
def codec(request):
    return CODECS[request.param]


def _frame():
    rng = np.random.default_rng(0)
    # smooth gradient + mild noise so JPEG error stays small and measurable
    y, x = np.mgrid[0:120, 0:160]
    base = np.stack([x, y, (x + y) // 2], axis=-1).astype(np.int16)
    return np.clip(base + rng.integers(-3, 4, base.shape), 0, 255).astype(np.uint8)


class TestDecodeFrame:
    def test_jpeg_round_trip(self, codec):
        frame = _frame()
        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
        decoded = codec.decode_frame(jpeg.tobytes(), "jpeg")
        assert decoded.shape == frame.shape and decoded.dtype == np.uint8
        assert np.abs(decoded.astype(int) - frame.astype(int)).mean() < 3

    def test_jpeg_is_much_smaller_than_npy(self, codec):
        frame = _frame()
        _, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
        buf = BytesIO()
        np.save(buf, frame)
        assert len(jpeg.tobytes()) * 5 < len(buf.getvalue())

    def test_legacy_npy_still_supported(self, codec):
        frame = _frame()
        buf = BytesIO()
        np.save(buf, frame)
        np.testing.assert_array_equal(codec.decode_frame(buf.getvalue(), "npy"), frame)

    def test_missing_encoding_treated_as_npy(self, codec):
        buf = BytesIO()
        np.save(buf, _frame())
        assert codec.decode_frame(buf.getvalue(), None).shape == (120, 160, 3)

    def test_corrupt_jpeg_raises(self, codec):
        with pytest.raises(ValueError):
            codec.decode_frame(b"not a jpeg", "jpeg")

    def test_pickled_npy_rejected(self, codec):
        buf = BytesIO()
        np.save(buf, np.array([{"evil": 1}], dtype=object), allow_pickle=True)
        with pytest.raises(ValueError):
            codec.decode_frame(buf.getvalue(), "npy")
