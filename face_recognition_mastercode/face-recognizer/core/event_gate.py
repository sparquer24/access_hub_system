import uuid
from collections import defaultdict, deque


class EventGate:
    """
    Decides when a sighting becomes a recorded event (attendance check-in, visitor alert).

    A single frame can mis-match (motion blur, partial face, someone similar-looking),
    so an identity must be seen in at least `min_hits` frames within `window` seconds
    before an event is recorded. After that, the same identity on the same camera is
    ignored for `cooldown` seconds, since the camera keeps seeing them frame after frame.

    Keys are whatever identifies "this person on this camera",
    e.g. ("AMS", employee_id, camera) or ("VMS", "unknown", camera).
    """

    def __init__(self, min_hits=2, window=3.0, cooldown=30.0):
        self.min_hits = max(1, int(min_hits))
        self.window = float(window)
        self.cooldown = float(cooldown)
        self._max_cooldown = self.cooldown
        self._hits = defaultdict(deque)   # key -> timestamps of recent sightings
        self._last_event = {}             # key -> timestamp of the last recorded event
        self._observations = 0
        self._present = {}

    def present(self, key, ts, *, accepted=False):
        """Only a successfully delivered match starts a continuous visit."""
        self._observations += 1
        if self._observations % 1000 == 0:
            self._sweep(ts)
        last = self._present.get(key)
        if not accepted and (last is None or ts - last >= self.cooldown):
            return False
        self._present[key] = ts if last is None else max(last, ts)
        return True

    def observe(self, key, ts, cooldown=None):
        """
        Register one sighting of `key` at frame time `ts` (call at most once per key per
        frame). Returns the timestamp to record the event at (the first sighting in the
        window, i.e. when the person actually arrived), or None if no event yet.
        """
        cd = self.cooldown if cooldown is None else float(cooldown)
        if cd > self._max_cooldown:
            self._max_cooldown = cd

        self._observations += 1
        if self._observations % 1000 == 0:
            self._sweep(ts)

        last = self._last_event.get(key)
        if last is not None and abs(ts - last) < cd:
            return None

        hits = self._hits[key]
        hits.append(ts)
        # Keep only sightings inside the window around this frame (frames can arrive
        # slightly out of order, hence abs()).
        recent = [t for t in hits if abs(ts - t) <= self.window]
        hits.clear()
        hits.extend(recent)

        if len(hits) < self.min_hits:
            return None

        first_seen = min(hits)
        self._last_event[key] = ts
        del self._hits[key]
        return first_seen

    def _sweep(self, now):
        """Drop stale state so memory doesn't grow with every face ever seen."""
        for key in [k for k, t in self._present.items() if now - t >= self.cooldown]:
            del self._present[key]
        for key in [k for k, h in self._hits.items() if not h or abs(now - max(h)) > self.window]:
            del self._hits[key]
        for key in [k for k, t in self._last_event.items() if abs(now - t) > self._max_cooldown]:
            del self._last_event[key]


# Atomic EventGate.observe on Redis, so several recognizer replicas share one view
# of who was seen where. KEYS: sightings zset, last-event key.
# ARGV: ts, window, min_hits, cooldown, unique member for this sighting.
_OBSERVE_LUA = """
local ts, window, min_hits, cooldown = tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3]), tonumber(ARGV[4])
local last = redis.call('GET', KEYS[2])
if last and math.abs(ts - tonumber(last)) < cooldown then
    return false
end
redis.call('ZADD', KEYS[1], ts, ARGV[5])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', '(' .. (ts - window))
redis.call('ZREMRANGEBYSCORE', KEYS[1], '(' .. (ts + window), '+inf')
redis.call('EXPIRE', KEYS[1], math.ceil(window) + 1)
if redis.call('ZCARD', KEYS[1]) < min_hits then
    return false
end
local first = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')[2]
redis.call('SET', KEYS[2], ARGV[1], 'EX', math.ceil(cooldown) + 1)
redis.call('DEL', KEYS[1])
return first
"""


_PRESENT_LUA = """
local last = tonumber(redis.call('GET', KEYS[1]))
local ts, gap = tonumber(ARGV[1]), tonumber(ARGV[2])
if ARGV[3] == '0' and (not last or ts - last >= gap) then return 0 end
if not last or ts > last then
    redis.call('SET', KEYS[1], ARGV[1], 'EX', math.ceil(gap) + 1)
end
return 1
"""


class RedisEventGate:
    """
    EventGate with its state in Redis, for running several recognizer replicas:
    RabbitMQ spreads one camera's frames across replicas, so an in-memory gate per
    replica would miss min_hits and record the same event once per replica.
    If Redis can't be reached, falls back to an in-memory EventGate so events keep flowing.
    """

    def __init__(self, client, min_hits=2, window=3.0, cooldown=30.0, prefix="event_gate", logger=None):
        self.client = client
        self.min_hits = max(1, int(min_hits))
        self.window = float(window)
        self.cooldown = float(cooldown)
        self.prefix = prefix
        self.logger = logger
        self._script = client.register_script(_OBSERVE_LUA)
        self._fallback = EventGate(min_hits, window, cooldown)
        self._presence_script = client.register_script(_PRESENT_LUA)

    def present(self, key, ts, *, accepted=False):
        name = ":".join(str(part) for part in key)
        try:
            active = bool(self._presence_script(keys=[f"{self.prefix}:present:{name}"],
                                                args=[ts, self.cooldown, int(accepted)]))
        except Exception:
            return self._fallback.present(key, ts, accepted=accepted)
        if active:
            self._fallback.present(key, ts, accepted=True)
        return active

    def observe(self, key, ts, cooldown=None):
        name = ":".join(str(part) for part in key)
        cd = self.cooldown if cooldown is None else float(cooldown)
        try:
            first = self._script(
                keys=[f"{self.prefix}:hits:{name}", f"{self.prefix}:last:{name}"],
                args=[ts, self.window, self.min_hits, cd, f"{ts}:{uuid.uuid4().hex}"],
            )
        except Exception as e:  # redis down / network error: don't lose events
            if self.logger:
                self.logger.warning(f"Event gate Redis unavailable ({e}); using in-memory gate")
            return self._fallback.observe(key, ts, cooldown=cooldown)
        return float(first) if first is not None else None
