"""
Which shard of cameras this recognizer process serves.

With RECOGNIZER_SHARDS=N the detector splits cameras over N queues (object_detection_0 ...). A
recognizer follows people in memory, so each queue must have exactly one consumer. Replicas claim a
shard with a short Redis lease and keep renewing it while they run:

  * start N replicas (docker compose deploy.replicas) and each takes a free shard, no per-replica config;
  * an extra replica waits as a standby and takes over a shard when its owner dies (the lease expires);
  * a replica that cannot renew (Redis was down too long, another replica took the shard) stops
    consuming at once instead of running a second tracker for the same cameras.
"""
import os
import socket
import time
import uuid

# Extend the lease only if we still own it (atomic, so we never extend somebody else's)
_RENEW = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('expire', KEYS[1], ARGV[2])
end
return 0
"""
_RELEASE = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
end
return 0
"""


class LeaseLost(Exception):
    """This process no longer owns its shard."""


class ShardLease:
    KEY = "recognizer:shard:{}"

    def __init__(self, client, shards, ttl_seconds=30):
        self.client = client
        self.shards = shards
        self.ttl = max(3, int(ttl_seconds))
        self.owner = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self.shard = None
        self._renewed = 0.0
        self._renew = client.register_script(_RENEW)
        self._release = client.register_script(_RELEASE)

    def claim(self, now=None):
        """Take the first free shard; returns its number, or None when all are taken."""
        for shard in range(self.shards):
            if self.client.set(self.KEY.format(shard), self.owner, nx=True, ex=self.ttl):
                self.shard = shard
                self._renewed = time.monotonic() if now is None else now
                return shard
        return None

    def keep(self, now=None):
        """Renew the lease (about three times per TTL). Raises LeaseLost when we no longer own it."""
        if self.shard is None:
            raise LeaseLost("no shard claimed")
        now = time.monotonic() if now is None else now
        if now - self._renewed < self.ttl / 3:
            return
        try:
            owned = self._renew(keys=[self.KEY.format(self.shard)], args=[self.owner, self.ttl])
        except Exception as e:  # Redis unreachable: keep going until the lease would have expired
            if now - self._renewed >= self.ttl:
                self.shard = None
                raise LeaseLost(f"could not renew the lease for {self.ttl}s: {e}")
            return
        if not owned:
            lost, self.shard = self.shard, None
            raise LeaseLost(f"shard {lost} is now owned by another recognizer")
        self._renewed = now

    def release(self):
        if self.shard is None:
            return
        try:
            self._release(keys=[self.KEY.format(self.shard)], args=[self.owner])
        except Exception:
            pass  # it expires on its own
        self.shard = None
