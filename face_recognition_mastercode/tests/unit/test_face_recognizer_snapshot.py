"""Unit tests for face-recognizer/core/snapshot.py"""
import base64
import sys
from pathlib import Path

import cv2
import numpy as np

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

from core.snapshot import person_snapshot  # noqa: E402


def _decode(snapshot):
    return cv2.imdecode(np.frombuffer(base64.b64decode(snapshot), np.uint8), cv2.IMREAD_COLOR)


def test_crop_covers_head_and_shoulders():
    image = np.zeros((1080, 1920, 3), dtype=np.uint8)
    # 100x120 face centred at (960, 400): 3 face widths across, 3.2 face heights tall
    crop = _decode(person_snapshot(image, [960, 400, 100, 120]))
    assert crop.shape[:2] == (384, 300)


def test_crop_is_clipped_to_the_frame():
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    crop = _decode(person_snapshot(image, [10, 10, 40, 40]))
    assert crop.shape[0] <= 480 and crop.shape[1] <= 640
    assert crop.shape[:2] == (90, 70)  # x 0..70, y 0..90


def test_large_crop_is_scaled_down(monkeypatch):
    import core.snapshot as snapshot
    monkeypatch.setattr(snapshot, "SNAPSHOT_MAX_SIDE", 480)
    image = np.zeros((1080, 1920, 3), dtype=np.uint8)
    crop = _decode(person_snapshot(image, [960, 300, 400, 300]))
    assert max(crop.shape[:2]) == 480


def test_crop_kept_at_full_resolution_below_limit():
    # 1080p frame, face 160x180 px: the head-and-shoulders crop is 480x576 (< 640), not shrunk
    image = np.zeros((1080, 1920, 3), dtype=np.uint8)
    crop = _decode(person_snapshot(image, [960, 400, 160, 180]))
    assert crop.shape[:2] == (576, 480)


def test_default_snapshot_caps_at_640_and_decodes_cleanly():
    image = np.random.default_rng(3).integers(0, 255, (1080, 1920, 3), dtype=np.uint8)
    b64 = person_snapshot(image, [960, 400, 240, 280])
    crop = _decode(b64)
    assert max(crop.shape[:2]) == 640
    assert base64.b64decode(b64)[:2] == b"\xff\xd8"


def test_small_crop_is_never_enlarged():
    image = np.zeros((360, 640, 3), dtype=np.uint8)
    crop = _decode(person_snapshot(image, [320, 120, 40, 50]))
    assert crop.shape[:2] == (160, 120)


def test_bad_bbox_gives_none():
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    assert person_snapshot(image, None) is None
    assert person_snapshot(image, [5000, 5000, 10, 10]) is None
