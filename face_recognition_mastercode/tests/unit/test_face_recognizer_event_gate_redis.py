"""
Tests for face-recognizer/core/event_gate.py RedisEventGate (event de-duplication shared
by several recognizer replicas).

The fallback tests are pure unit tests. The Lua-script tests need a real Redis and are
marked `integration`; they run when EVENT_GATE_TEST_REDIS_URL is set, e.g.
redis://redis:6379/15, and are skipped otherwise.
"""
import os
import random
import sys
import uuid
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

from core.event_gate import EventGate, RedisEventGate  # noqa: E402

TS = 1717000000.0
REDIS_URL = os.getenv("EVENT_GATE_TEST_REDIS_URL", "")


class TestFallback:
    def _gate(self, error):
        client = MagicMock()
        client.register_script.return_value = MagicMock(side_effect=error)
        return RedisEventGate(client, min_hits=1, window=3, cooldown=30, logger=MagicMock())

    def test_redis_error_falls_back_to_in_memory_gate(self):
        gate = self._gate(ConnectionError("redis down"))
        assert gate.observe(("AMS", "emp1", "cam"), TS) == TS
        assert gate.observe(("AMS", "emp1", "cam"), TS + 1) is None  # in-memory cooldown applies

    def test_fallback_is_logged(self):
        gate = self._gate(TimeoutError("slow"))
        gate.observe(("AMS", "emp1", "cam"), TS)
        gate.logger.warning.assert_called_once()

    def test_script_result_is_returned_as_float(self):
        client = MagicMock()
        client.register_script.return_value = MagicMock(return_value=b"1717000000.5")
        gate = RedisEventGate(client)
        assert gate.observe(("AMS", "emp1", "cam"), TS) == pytest.approx(1717000000.5)

    def test_key_parts_and_args_sent_to_script(self):
        client = MagicMock()
        script = client.register_script.return_value
        script.return_value = None
        RedisEventGate(client, min_hits=2, window=3, cooldown=30, prefix="p").observe(("AMS", "emp1", "cam-9"), TS)
        kwargs = script.call_args.kwargs
        assert kwargs["keys"] == ["p:hits:AMS:emp1:cam-9", "p:last:AMS:emp1:cam-9"]
        assert kwargs["args"][:4] == [TS, 3.0, 2, 30.0]


@pytest.mark.integration
@pytest.mark.skipif(not REDIS_URL, reason="EVENT_GATE_TEST_REDIS_URL not set")
class TestWithRedis:
    @pytest.fixture
    def client(self):
        redis = pytest.importorskip("redis")
        client = redis.Redis.from_url(REDIS_URL)
        client.ping()
        yield client

    @pytest.fixture
    def prefix(self, client):
        prefix = f"test_gate_{uuid.uuid4().hex}"
        yield prefix
        for key in client.scan_iter(f"{prefix}:*"):
            client.delete(key)

    def _gate(self, client, prefix, **kw):
        return RedisEventGate(client, prefix=prefix, **{"min_hits": 2, "window": 3, "cooldown": 30, **kw})

    def test_needs_min_hits_and_returns_first_sighting(self, client, prefix):
        gate = self._gate(client, prefix)
        key = ("AMS", "emp1", "cam")
        assert gate.observe(key, TS) is None
        assert gate.observe(key, TS + 0.4) == pytest.approx(TS)

    def test_cooldown_blocks_repeat_then_allows_after(self, client, prefix):
        gate = self._gate(client, prefix, min_hits=1)
        key = ("AMS", "emp1", "cam")
        assert gate.observe(key, TS) == TS
        assert gate.observe(key, TS + 5) is None
        assert gate.observe(key, TS + 31) == TS + 31

    def test_sightings_outside_window_do_not_count(self, client, prefix):
        gate = self._gate(client, prefix)
        key = ("AMS", "emp1", "cam")
        assert gate.observe(key, TS) is None
        assert gate.observe(key, TS + 4) is None  # TS dropped: more than 3 s apart

    def test_two_replicas_share_state(self, client, prefix):
        # One camera's frames alternate between two recognizers: one event, not two
        replica_a, replica_b = self._gate(client, prefix), self._gate(client, prefix)
        key = ("AMS", "emp1", "cam")
        events = [replica_a.observe(key, TS), replica_b.observe(key, TS + 0.2),
                  replica_a.observe(key, TS + 0.4), replica_b.observe(key, TS + 0.6)]
        assert [e for e in events if e is not None] == [pytest.approx(TS)]

    def test_matches_in_memory_gate(self, client, prefix):
        # Same random sightings through both gates must give the same decisions
        rng = random.Random(7)
        memory, shared = EventGate(2, 3, 30), self._gate(client, prefix)
        ts = TS
        for _ in range(300):
            ts += rng.choice([0.2, 0.5, 1.0, 2.5, 4.0, 12.0, 35.0])
            key = ("AMS", rng.choice(["emp1", "emp2"]), rng.choice(["cam-a", "cam-b"]))
            expected = memory.observe(key, ts)
            got = shared.observe(key, ts)
            assert (got is None) == (expected is None), (key, ts)
            if expected is not None:
                assert got == pytest.approx(expected)
