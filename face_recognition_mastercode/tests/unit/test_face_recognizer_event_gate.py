"""Unit tests for face-recognizer/core/event_gate.py"""
import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "event_gate_under_test", Path(__file__).parents[2] / "face-recognizer" / "core" / "event_gate.py"
)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
EventGate = _mod.EventGate

KEY = ("AMS", "emp1", "AMS_A_01_entry")


class TestVoting:
    def test_single_sighting_is_not_an_event(self):
        gate = EventGate(min_hits=2, window=3, cooldown=30)
        assert gate.observe(KEY, 100.0) is None

    def test_second_sighting_within_window_is_an_event(self):
        gate = EventGate(min_hits=2, window=3, cooldown=30)
        gate.observe(KEY, 100.0)
        assert gate.observe(KEY, 101.5) == 100.0  # stamped with the first sighting

    def test_sightings_further_apart_than_window_do_not_add_up(self):
        gate = EventGate(min_hits=2, window=3, cooldown=30)
        gate.observe(KEY, 100.0)
        assert gate.observe(KEY, 104.0) is None
        assert gate.observe(KEY, 105.0) == 104.0

    def test_min_hits_three(self):
        gate = EventGate(min_hits=3, window=3, cooldown=30)
        assert gate.observe(KEY, 100.0) is None
        assert gate.observe(KEY, 100.2) is None
        assert gate.observe(KEY, 100.4) == 100.0

    def test_min_hits_one_records_immediately(self):
        gate = EventGate(min_hits=1, window=3, cooldown=30)
        assert gate.observe(KEY, 100.0) == 100.0

    def test_keys_are_independent(self):
        gate = EventGate(min_hits=2, window=3, cooldown=30)
        gate.observe(("AMS", "emp1", "cam"), 100.0)
        assert gate.observe(("AMS", "emp2", "cam"), 100.5) is None
        assert gate.observe(("AMS", "emp1", "other-cam"), 100.5) is None

    def test_out_of_order_frames_still_count(self):
        gate = EventGate(min_hits=2, window=3, cooldown=30)
        gate.observe(KEY, 101.0)
        assert gate.observe(KEY, 100.0) == 100.0


class TestCooldown:
    def test_no_repeat_event_within_cooldown(self):
        gate = EventGate(min_hits=2, window=3, cooldown=30)
        gate.observe(KEY, 100.0)
        gate.observe(KEY, 100.5)
        for t in (101, 102, 110, 125):
            assert gate.observe(KEY, float(t)) is None

    def test_new_event_after_cooldown_needs_fresh_votes(self):
        gate = EventGate(min_hits=2, window=3, cooldown=30)
        gate.observe(KEY, 100.0)
        gate.observe(KEY, 100.5)          # event at 100.5
        assert gate.observe(KEY, 131.0) is None
        assert gate.observe(KEY, 131.5) == 131.0


class TestMemory:
    def test_sweep_drops_stale_state(self):
        gate = EventGate(min_hits=2, window=3, cooldown=30)
        for n in range(500):
            gate.observe(("VMS", f"p{n}", "cam"), 100.0)   # each seen once
        gate.observe(KEY, 100.0)
        gate.observe(KEY, 100.5)                            # one event
        gate._sweep(1000.0)
        assert not gate._hits and not gate._last_event

    def test_sweep_runs_automatically(self):
        gate = EventGate(min_hits=2, window=3, cooldown=30)
        for n in range(999):
            gate.observe(("VMS", f"p{n}", "cam"), 100.0)
        gate.observe(KEY, 5000.0)  # 1000th observation triggers a sweep
        assert len(gate._hits) == 1


@pytest.mark.parametrize("min_hits", [0, -1])
def test_min_hits_floor_is_one(min_hits):
    assert EventGate(min_hits=min_hits).min_hits == 1
