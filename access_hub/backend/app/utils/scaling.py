"""
Running the backend as several gunicorn workers (BACKEND_WORKERS > 1).

One worker (the default) needs nothing here. With several:

  * Socket.IO events must reach clients connected to any worker, so the workers share a Redis
    message queue (socketio_queue_url);
  * work that must happen once, not once per worker (the Postgres LISTEN bridge, the camera health
    and payment sweeps) runs only in the worker holding a short Redis lock (Leader);
  * a live viewer is served by the worker it is connected to (events/live_view.py).

Clients must use the websocket transport: gunicorn workers share one listening socket, so a
long-polling Socket.IO session could land on a worker that doesn't know it.
"""
import os
import socket
import time
import uuid


def worker_count():
    """Number of gunicorn workers (BACKEND_WORKERS, passed as GUNICORN_WORKERS), at least 1."""
    try:
        return max(1, int(os.getenv('GUNICORN_WORKERS', '1')))
    except ValueError:
        return 1


def multi_worker():
    return worker_count() > 1


def socketio_queue_url():
    """Redis URL for the Socket.IO message queue; None with one worker (nothing to share)."""
    if not multi_worker():
        return None
    return os.getenv('SOCKETIO_REDIS_URL') or None


# Extend the lock only while we still own it (atomic: never extends somebody else's)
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


class Leader:
    """
    A named lock, held by one process at a time. `held()` takes it when free and keeps it while
    called more often than the TTL; a process that stops calling (or dies) loses it, and another
    takes over within `ttl` seconds.

    Without Redis, or with one worker, every process is the leader (nothing to coordinate).
    """

    def __init__(self, name, ttl_seconds=30, client=None):
        self.key = f'leader:{name}'
        self.ttl = max(3, int(ttl_seconds))
        self.owner = f'{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}'
        self._client = client
        self._client_failed_at = float('-inf')
        self._confirmed = float('-inf')   # last time Redis confirmed the lock is ours
        self._renew = None
        self._release = None

    # -- Redis ---------------------------------------------------------------------------
    def _redis(self):
        if self._client is not None:
            return self._client
        if time.monotonic() - self._client_failed_at < 5:
            return None
        url = os.getenv('REDIS_URL')
        if not url:
            return None
        try:
            import redis
            self._client = redis.Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)
        except Exception:
            self._client_failed_at = time.monotonic()
        return self._client

    def _scripts(self, client):
        if self._renew is None:
            self._renew = client.register_script(_RENEW)
            self._release = client.register_script(_RELEASE)

    # -- API -----------------------------------------------------------------------------
    def held(self, now=None):
        """True when this process is the leader (takes or renews the lock)."""
        if not multi_worker():
            return True
        now = time.monotonic() if now is None else now
        client = self._redis()
        if client is None:
            return self._within_grace(now)
        try:
            self._scripts(client)
            if self._renew(keys=[self.key], args=[self.owner, self.ttl]):
                self._confirmed = now
                return True
            if client.set(self.key, self.owner, nx=True, ex=self.ttl):
                self._confirmed = now
                return True
            self._confirmed = float('-inf')
            return False
        except Exception:
            # Redis unreachable: keep leading only while the lock would still be ours
            return self._within_grace(now)

    def _within_grace(self, now):
        return now - self._confirmed < self.ttl

    def release(self):
        """Give the lock up now (clean shutdown), so another worker takes over at once."""
        self._confirmed = float('-inf')
        client = self._client
        if client is None or not multi_worker():
            return
        try:
            self._scripts(client)
            self._release(keys=[self.key], args=[self.owner])
        except Exception:
            pass  # it expires on its own
