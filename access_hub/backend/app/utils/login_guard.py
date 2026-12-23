"""
Failed-login lockout (SEC-05).

After LOGIN_MAX_FAILURES wrong passwords for one account, further attempts for that
account are refused for LOGIN_LOCKOUT_SECONDS (counted from the last failure), even
with the right password. Keyed by account rather than IP: behind an office NAT many
people share one IP, and X-Forwarded-For can be forged. A success clears the count.

Uses Redis when it is reachable and a per-process counter otherwise, like
utils.event_helpers.rate_limit.
"""
import time

from flask import current_app

from . import event_helpers

DEFAULT_MAX_FAILURES = 10
DEFAULT_LOCKOUT_SECONDS = 15 * 60


def _settings():
    cfg = current_app.config
    return (int(cfg.get('LOGIN_MAX_FAILURES', DEFAULT_MAX_FAILURES)),
            int(cfg.get('LOGIN_LOCKOUT_SECONDS', DEFAULT_LOCKOUT_SECONDS)))


def _key(account):
    return f'ah:login_fail:{(account or "").strip().lower()}'


def _enabled():
    cfg = current_app.config
    return not cfg.get('TESTING') or cfg.get('RATE_LIMIT_IN_TESTS')


def failures(account):
    """Failed attempts for `account` inside the current lockout window."""
    key = _key(account)
    client = event_helpers._redis()
    if client is not None:
        try:
            return int(client.get(key) or 0)
        except Exception:
            pass
    with event_helpers._memory_lock:
        count, expires = event_helpers._memory_hits.get(key, (0, 0))
        return count if expires >= time.time() else 0


def is_locked(account):
    if not _enabled() or not account:
        return False
    max_failures, _ = _settings()
    return failures(account) >= max_failures


def record_failure(account):
    if not _enabled() or not account:
        return
    _, lockout = _settings()
    key = _key(account)
    client = event_helpers._redis()
    if client is not None:
        try:
            pipe = client.pipeline()
            pipe.incr(key)
            pipe.expire(key, lockout)
            pipe.execute()
            return
        except Exception:
            pass
    now = time.time()
    with event_helpers._memory_lock:
        count, expires = event_helpers._memory_hits.get(key, (0, now))
        count = count + 1 if expires >= now else 1
        event_helpers._memory_hits[key] = (count, now + lockout)


def clear(account):
    if not account:
        return
    key = _key(account)
    client = event_helpers._redis()
    if client is not None:
        try:
            client.delete(key)
        except Exception:
            pass
    with event_helpers._memory_lock:
        event_helpers._memory_hits.pop(key, None)


def locked_message():
    minutes = max(1, _settings()[1] // 60)
    return f'Too many failed sign-in attempts. Please wait {minutes} minutes and try again.'
