"""Unit tests for frame-extractor/core/motion_gate.py (uses real OpenCV)."""
import sys
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

if isinstance(sys.modules.get("cv2"), MagicMock):
    del sys.modules["cv2"]
pytest.importorskip("cv2")

_fe_path = str(Path(__file__).parents[2] / "frame-extractor")
if _fe_path not in sys.path:
    sys.path.insert(0, _fe_path)

from core.motion_gate import MotionGate, MIN_KEEPALIVE_SECONDS  # noqa: E402


def scene(seed=0, h=1080, w=1920):
    """A static textured 'room'."""
    rng = np.random.default_rng(seed)
    base = rng.integers(60, 120, size=(h // 40, w // 40, 3), dtype=np.uint8)
    return np.kron(base, np.ones((40, 40, 1), dtype=np.uint8))


def with_person(frame, x=800, y=300, size=300):
    out = frame.copy()
    out[y:y + size, x:x + size] = 235   # a bright blob that is a few % of the frame
    return out


def gate(**kw):
    kw.setdefault("enabled", True)
    return MotionGate(**kw)


class TestDisabled:
    def test_always_sends_and_does_no_work(self):
        g = MotionGate(enabled=False)
        frame = scene()
        assert all(g.should_send(frame, now=t) for t in range(5))
        assert g._prev is None and g.skipped == 0


class TestStaticScene:
    def test_first_frame_is_sent(self):
        assert gate().should_send(scene(), now=0.0) is True

    def test_static_frames_are_skipped_between_keepalives(self):
        g, frame = gate(keepalive_seconds=1.0, hold_seconds=0.0), scene()
        results = [g.should_send(frame, now=t * 0.2) for t in range(11)]   # 5 fps for 2 s
        # sent: the first frame, then one per second at t=1.0 and t=2.0
        assert [i for i, r in enumerate(results) if r] == [0, 5, 10]
        assert g.skipped == 8

    def test_sensor_noise_is_not_motion(self):
        g = gate(hold_seconds=0.0, keepalive_seconds=100)
        rng = np.random.default_rng(1)
        frame = scene()
        g.should_send(frame, now=0.0)
        for t in range(1, 20):
            noisy = np.clip(frame.astype(np.int16) + rng.integers(-6, 7, frame.shape), 0, 255).astype(np.uint8)
            assert g.should_send(noisy, now=t * 0.2) is False

    def test_small_keepalive_cannot_be_disabled(self):
        assert gate(keepalive_seconds=0).keepalive_seconds == MIN_KEEPALIVE_SECONDS
        assert gate(keepalive_seconds=-5).keepalive_seconds == MIN_KEEPALIVE_SECONDS


class TestMotion:
    def test_a_person_walking_in_is_sent_immediately(self):
        g, empty = gate(keepalive_seconds=100, hold_seconds=0.0), scene()
        g.should_send(empty, now=0.0)
        assert g.should_send(empty, now=0.2) is False
        assert g.should_send(with_person(empty), now=0.4) is True

    def test_gate_stays_open_for_the_hold_time_after_motion(self):
        g, empty = gate(keepalive_seconds=100, hold_seconds=2.0), scene()
        person = with_person(empty)
        g.should_send(empty, now=0.0)
        g.should_send(person, now=0.2)                       # motion
        # the person now stands still: identical frames, but the gate is held open
        held = [g.should_send(person, now=0.2 + 0.2 * i) for i in range(1, 11)]
        assert all(held)                                    # up to 2.0 s after the motion
        assert g.should_send(person, now=2.6) is False      # then it closes
        assert g.should_send(person, now=2.8) is False

    def test_a_person_standing_still_is_still_sampled_by_the_keepalive(self):
        g, empty = gate(keepalive_seconds=1.0, hold_seconds=0.0), scene()
        person = with_person(empty)
        g.should_send(empty, now=0.0)
        g.should_send(person, now=0.2)
        sent = [t for t in range(2, 100) if g.should_send(person, now=t * 0.2)]
        # one frame per second for ~20 s: a still face keeps being recognized
        assert 18 <= len(sent) <= 21

    def test_small_change_below_threshold_is_ignored(self):
        g, empty = gate(keepalive_seconds=100, hold_seconds=0.0, min_changed_percent=0.5), scene()
        g.should_send(empty, now=0.0)
        tiny = empty.copy()
        tiny[500:520, 900:920] = 255                        # 20x20 of 1920x1080 = 0.02 %
        assert g.should_send(tiny, now=0.2) is False

    def test_global_lighting_change_counts_as_motion(self):
        g, frame = gate(keepalive_seconds=100, hold_seconds=0.0), scene()
        g.should_send(frame, now=0.0)
        assert g.should_send(np.clip(frame.astype(np.int16) + 60, 0, 255).astype(np.uint8), now=0.2) is True

    def test_resolution_change_resets_the_reference(self):
        g = gate(keepalive_seconds=100, hold_seconds=0.0)
        g.should_send(scene(), now=0.0)
        assert g.should_send(scene(h=720, w=1280), now=0.2) is True


def test_cost_per_frame_is_small():
    """The gate must be much cheaper than what it saves (a 1080p JPEG encode alone is ~10 ms)."""
    import time
    g, frame = gate(), scene()
    g.should_send(frame, now=0.0)
    started = time.perf_counter()
    for i in range(50):
        g.should_send(frame, now=i * 0.2)
    per_frame_ms = (time.perf_counter() - started) * 1000 / 50
    assert per_frame_ms < 2, f"motion gate too slow: {per_frame_ms:.2f} ms/frame"
