"""Unit tests for the model-free parts of face-recognizer/services/face_align.py"""
import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

# Other test modules stub cv2 when it is missing; warping needs the real one.
if isinstance(sys.modules.get("cv2"), MagicMock):
    del sys.modules["cv2"]
cv2 = pytest.importorskip("cv2")
pytest.importorskip("onnxruntime")

_ROOT = Path(__file__).parents[2]
_spec = importlib.util.spec_from_file_location(
    "face_align_under_test", _ROOT / "face-recognizer" / "services" / "face_align.py"
)
fa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fa)

REF = fa.ARCFACE_REF_LANDMARKS.astype(np.float64)


def _apply(M, pts):
    return pts @ M[:, :2].T + M[:, 2]


def test_backend_copy_is_identical_apart_from_header():
    a = (_ROOT / "face-recognizer" / "services" / "face_align.py").read_text().splitlines()
    backend = _ROOT.parent / "access_hub" / "backend" / "app" / "utils" / "face_align.py"
    if not backend.exists():
        pytest.skip("access_hub checkout not next to face_recognition_mastercode")
    b = backend.read_text().splitlines()
    diffs = [(x, y) for x, y in zip(a, b) if x != y]
    assert len(a) == len(b)
    assert len(diffs) == 1 and "IMPORTANT: this file is duplicated" in diffs[0][0]


class TestSimilarityTransform:
    def test_identity_on_reference_points(self):
        M = fa._similarity_transform(REF, REF)
        np.testing.assert_allclose(M, [[1, 0, 0], [0, 1, 0]], atol=1e-9)

    def test_recovers_rotation_scale_and_shift(self):
        theta, scale, shift = np.deg2rad(20), 2.5, np.array([300.0, 120.0])
        R = scale * np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
        src = REF @ R.T + shift  # landmarks of a rotated, larger, shifted face
        M = fa._similarity_transform(src, REF)
        np.testing.assert_allclose(_apply(M, src), REF, atol=1e-6)


class TestNormCrop:
    def test_output_is_112x112(self):
        img = np.zeros((480, 640, 3), dtype=np.uint8)
        assert fa.norm_crop(img, REF * 2 + 100).shape == (112, 112, 3)

    def test_landmarks_land_on_reference_positions(self):
        # Paint a dot at each landmark of a rotated/scaled face, then align it.
        img = np.zeros((600, 800, 3), dtype=np.uint8)
        theta, scale, shift = np.deg2rad(-15), 3.0, np.array([350.0, 150.0])
        R = scale * np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
        src = REF @ R.T + shift
        for x, y in src:
            cv2.circle(img, (int(round(x)), int(round(y))), 6, (255, 255, 255), -1)

        aligned = fa.norm_crop(img, src)
        for x, y in REF:
            assert aligned[int(round(y)), int(round(x))].max() == 255


class TestIou:
    def test_identical_boxes(self):
        assert fa._iou((0, 0, 10, 10), (0, 0, 10, 10)) == pytest.approx(1.0)

    def test_disjoint_boxes(self):
        assert fa._iou((0, 0, 10, 10), (20, 20, 30, 30)) == 0.0

    def test_half_overlap(self):
        assert fa._iou((0, 0, 10, 10), (5, 0, 15, 10)) == pytest.approx(50 / 150)
