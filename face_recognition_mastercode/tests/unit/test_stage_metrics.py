"""Unit tests for utils/stage_metrics.py (object-detector copy; face-recognizer has an identical copy)."""
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_od_path = str(Path(__file__).parents[2] / "object-detector")
if _od_path not in sys.path:
    sys.path.insert(0, _od_path)

from utils.stage_metrics import StageMetrics, frame_age_seconds  # noqa: E402

ROOT = Path(__file__).parents[2]


class FakeRedis:
    def __init__(self, fail=False):
        self.fail = fail
        self.hashes = {}
        self.pipelines = 0

    def pipeline(self, transaction=False):
        self.pipelines += 1
        return FakePipe(self)


class FakePipe:
    def __init__(self, r):
        self.r, self.ops = r, []

    def hincrby(self, key, field, value):
        self.ops.append(("incr", key, field, value))

    def hset(self, key, mapping):
        self.ops.append(("set", key, mapping))

    def expire(self, key, ttl):
        self.ops.append(("exp", key, ttl))

    def execute(self):
        if self.r.fail:
            raise ConnectionError("redis down")
        for op in self.ops:
            if op[0] == "incr":
                h = self.r.hashes.setdefault(op[1], {})
                h[op[2]] = h.get(op[2], 0) + op[3]
            elif op[0] == "set":
                self.r.hashes.setdefault(op[1], {}).update(op[2])


def _metrics(redis=None, **kw):
    return StageMetrics("detector", redis_client=redis or FakeRedis(), flush_seconds=0, **kw)


def test_disabled_without_redis_is_a_noop(monkeypatch):
    monkeypatch.delenv("PERF_METRICS_REDIS_URL", raising=False)
    m = StageMetrics("detector")
    assert not m.enabled
    m.processed("cam", wait_ms=5)   # must not raise
    m.dropped("cam", "stale")
    m.flush()


def test_window_averages_and_cumulative_counters():
    r = FakeRedis()
    m = StageMetrics("detector", redis_client=r, flush_seconds=999)  # flush only when asked
    m.processed("camA", wait_ms=100, infer_ms=40, age_ms=150)
    m.processed("camA", wait_ms=300, infer_ms=60, age_ms=350)
    m.dropped("camA", "stale")
    m.dropped("camA", "superseded")
    m.dropped("camA", "superseded")
    m.flush()
    h = r.hashes["perf:detector:camA"]
    assert h["frames"] == 2
    assert h["dropped_stale"] == 1 and h["dropped_superseded"] == 2
    assert h["wait_ms_avg"] == "200.0" and h["wait_ms_max"] == "300.0"
    assert h["infer_ms_avg"] == "50.0" and h["age_ms_avg"] == "250.0"
    # counters keep accumulating across flushes, the averages describe the latest window only
    m.processed("camA", wait_ms=10, infer_ms=10, age_ms=20)
    m.flush()
    h = r.hashes["perf:detector:camA"]
    assert h["frames"] == 3 and h["wait_ms_avg"] == "10.0"


def test_cameras_are_kept_apart():
    r = FakeRedis()
    m = _metrics(r)
    m.processed("camA", wait_ms=1)
    m.processed("camB", wait_ms=2)
    assert "perf:detector:camA" in r.hashes and "perf:detector:camB" in r.hashes


def test_drop_only_camera_does_not_overwrite_averages():
    r = FakeRedis()
    m = StageMetrics("detector", redis_client=r, flush_seconds=999)
    m.processed("camA", wait_ms=100)
    m.flush()
    m.dropped("camA", "stale")
    m.flush()
    h = r.hashes["perf:detector:camA"]
    assert h["wait_ms_avg"] == "100.0" and h["dropped_stale"] == 1


def test_redis_failure_is_swallowed_and_backs_off():
    r = FakeRedis(fail=True)
    m = StageMetrics("detector", redis_client=r, flush_seconds=0)
    m.processed("camA", wait_ms=1)       # flush attempt fails, must not raise
    first = r.pipelines
    m.processed("camA", wait_ms=1)       # inside the back-off window: no new Redis call
    assert r.pipelines == first


def test_unknown_camera_label():
    r = FakeRedis()
    _metrics(r).processed(None, wait_ms=1)
    assert "perf:detector:unknown" in r.hashes


class TestFrameAge:
    def test_age_from_string_ts(self):
        assert frame_age_seconds({"ts": "100.0"}, now=102.5) == pytest.approx(2.5)

    def test_missing_or_bad_ts_is_unknown(self):
        assert frame_age_seconds({}, now=1) is None
        assert frame_age_seconds(None, now=1) is None
        assert frame_age_seconds({"ts": "abc"}, now=1) is None

    def test_clock_skew_never_negative(self):
        assert frame_age_seconds({"ts": "105"}, now=100) == 0.0

    def test_other_header_key(self):
        headers = {"ts": "90.0", "detected_ts": "99.0"}
        assert frame_age_seconds(headers, now=100, key="detected_ts") == pytest.approx(1.0)
        assert frame_age_seconds({"ts": "90.0"}, now=100, key="detected_ts") is None


def test_both_service_copies_are_identical():
    a = (ROOT / "object-detector/utils/stage_metrics.py").read_text(encoding="utf-8")
    b = (ROOT / "face-recognizer/utils/stage_metrics.py").read_text(encoding="utf-8")
    assert a == b, "keep object-detector/utils/stage_metrics.py and face-recognizer/utils/stage_metrics.py identical"
