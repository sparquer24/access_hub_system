"""Unit tests for utils/stall_watchdog.py and utils/gpu_probe.py (object-detector copy;
face-recognizer/utils holds identical files)."""
import filecmp
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_ROOT = Path(__file__).parents[2]
_od_path = str(_ROOT / "object-detector")
if _od_path not in sys.path:
    sys.path.insert(0, _od_path)

from utils.gpu_probe import gpu_responds
from utils.stall_watchdog import StallWatchdog


@pytest.mark.parametrize("name", ["stall_watchdog.py", "gpu_probe.py"])
def test_service_copies_are_identical(name):
    assert filecmp.cmp(_ROOT / "object-detector" / "utils" / name,
                       _ROOT / "face-recognizer" / "utils" / name, shallow=False)


class TestStallWatchdog:
    def _dog(self, timeout=10):
        exit_fn = MagicMock()
        return StallWatchdog("test", timeout, MagicMock(), exit_fn=exit_fn), exit_fn

    def test_idle_never_exits(self):
        dog, exit_fn = self._dog()
        assert dog.check(now=1e9) is False
        exit_fn.assert_not_called()

    def test_work_within_limit_does_not_exit(self, monkeypatch):
        dog, exit_fn = self._dog(timeout=10)
        monkeypatch.setattr("utils.stall_watchdog.time.monotonic", lambda: 100.0)
        with dog.watch():
            assert dog.check(now=109.0) is False
        exit_fn.assert_not_called()

    def test_stuck_work_exits(self, monkeypatch):
        dog, exit_fn = self._dog(timeout=10)
        monkeypatch.setattr("utils.stall_watchdog.time.monotonic", lambda: 100.0)
        with dog.watch():
            assert dog.stalled_for(now=115.0) == pytest.approx(5.0)
            assert dog.check(now=115.0) is True
        exit_fn.assert_called_once_with(3)
        dog.logger.critical.assert_called_once()

    def test_finished_work_is_forgotten(self):
        dog, exit_fn = self._dog(timeout=10)
        with dog.watch():
            pass
        assert dog.check(now=1e12) is False
        exit_fn.assert_not_called()

    def test_work_that_raises_is_forgotten(self):
        dog, _ = self._dog()
        with pytest.raises(ValueError):
            with dog.watch():
                raise ValueError("boom")
        assert dog.stalled_for(now=1e12) == 0

    def test_zero_timeout_disables_thread(self):
        dog, _ = self._dog(timeout=0)
        assert dog.enabled is False
        assert dog.start()._thread is None


class TestGpuProbe:
    def test_success(self):
        assert gpu_responds("pass", 30) is True

    def test_failure_exit_code(self):
        log = MagicMock()
        assert gpu_responds("raise SystemExit(2)", 30, log) is False
        log.warning.assert_called_once()

    def test_hang_times_out(self):
        log = MagicMock()
        assert gpu_responds("import time; time.sleep(30)", 1, log) is False
        assert "no answer" in log.warning.call_args.args[0]
