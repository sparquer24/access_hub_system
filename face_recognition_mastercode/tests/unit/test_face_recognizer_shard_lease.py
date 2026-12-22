"""Unit tests for face-recognizer/core/shard_lease.py"""
import sys
from pathlib import Path

import pytest

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

from core.shard_lease import LeaseLost, ShardLease  # noqa: E402


class FakeRedis:
    """Just enough Redis: SET NX EX, and the two lease scripts (told apart by their text)."""

    def __init__(self):
        self.data = {}
        self.down = False

    def set(self, key, value, nx=False, ex=None):
        if self.down:
            raise ConnectionError("redis down")
        if nx and key in self.data:
            return None
        self.data[key] = value
        return True

    def register_script(self, script):
        renew = "expire" in script

        def run(keys, args):
            if self.down:
                raise ConnectionError("redis down")
            if self.data.get(keys[0]) != args[0]:
                return 0
            if not renew:
                del self.data[keys[0]]
            return 1
        return run


@pytest.fixture
def redis():
    return FakeRedis()


def test_replicas_take_different_shards_and_extras_wait(redis):
    leases = [ShardLease(redis, 2, ttl_seconds=30) for _ in range(3)]
    assert [lease.claim() for lease in leases] == [0, 1, None]
    assert leases[2].shard is None


def test_standby_takes_over_when_the_owner_dies(redis):
    owner, standby = ShardLease(redis, 1), ShardLease(redis, 1)
    assert owner.claim() == 0 and standby.claim() is None
    del redis.data["recognizer:shard:0"]  # the lease expired: nobody renewed it
    assert standby.claim() == 0


def test_lease_is_renewed_only_when_a_third_of_the_ttl_has_passed(redis):
    lease = ShardLease(redis, 1, ttl_seconds=30)
    lease.claim(now=100.0)
    calls = []
    original = lease._renew
    lease._renew = lambda **kw: (calls.append(kw), original(**kw))[1]
    lease.keep(now=105.0)
    assert calls == []
    lease.keep(now=111.0)
    assert len(calls) == 1


def test_losing_the_shard_to_another_recognizer_raises(redis):
    lease = ShardLease(redis, 1, ttl_seconds=30)
    lease.claim(now=0.0)
    redis.data["recognizer:shard:0"] = "someone-else"
    with pytest.raises(LeaseLost):
        lease.keep(now=20.0)
    assert lease.shard is None


def test_short_redis_outage_is_tolerated_but_a_long_one_is_not(redis):
    lease = ShardLease(redis, 1, ttl_seconds=30)
    lease.claim(now=0.0)
    redis.down = True
    lease.keep(now=15.0)          # still inside the TTL: keep serving
    assert lease.shard == 0
    with pytest.raises(LeaseLost):
        lease.keep(now=31.0)      # the lease may have expired by now


def test_release_frees_the_shard_for_a_standby(redis):
    owner, standby = ShardLease(redis, 1), ShardLease(redis, 1)
    owner.claim()
    owner.release()
    assert standby.claim() == 0


def test_release_never_deletes_somebody_elses_lease(redis):
    owner = ShardLease(redis, 1)
    owner.claim()
    redis.data["recognizer:shard:0"] = "someone-else"
    owner.release()
    assert redis.data["recognizer:shard:0"] == "someone-else"
