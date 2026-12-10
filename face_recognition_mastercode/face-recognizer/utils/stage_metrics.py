"""
Per-stage, per-camera pipeline metrics, written to Redis for tools/perf_snapshot.py.

IMPORTANT: this file is duplicated in face-recognizer/utils/stage_metrics.py (each service is its
own Docker image). Keep both copies identical; a unit test checks it.

  perf:<stage>:<camera_key>   hash, TTL 120 s
    frames               cumulative frames this stage processed
    dropped_stale        cumulative frames dropped because they were older than MAX_FRAME_AGE_SECONDS
    dropped_superseded   cumulative frames dropped because a newer frame of the same camera was waiting
    dropped_unscheduled  cumulative newest frames not detected because other cameras had waited longer
                         (detector, round-robin); that camera's next frame gets priority
    wait_ms_avg / _max   time from frame capture (`ts` header) until this stage picked it up  (last window)
    infer_ms_avg         time this stage spent on the frame                                    (last window)
    age_ms_avg           frame age when this stage finished it, i.e. end-to-end so far         (last window)
    updated_at           unix time of the last flush

Cost: a few dict updates per frame; one small Redis pipeline every FLUSH_SECONDS for all cameras.
Redis problems are swallowed (backing off), metrics must never break the pipeline.
Disabled (no-op) unless PERF_METRICS_REDIS_URL is set.
"""
import os
import time

from utils.logger import setup_logger  # type: ignore

logger = setup_logger("StageMetrics")

KEY = "perf:{stage}:{camera}"
FLUSH_SECONDS = 2.0
KEY_TTL_SECONDS = 120
ERROR_BACKOFF_SECONDS = 10.0


def frame_age_seconds(headers, now=None, key="ts"):
    """
    Seconds since the frame was captured (its `ts` header), or None when unknown (legacy frames).
    key="detected_ts": seconds since the object detector finished with the frame.
    """
    ts = (headers or {}).get(key)
    if ts is None:
        return None
    try:
        age = (time.time() if now is None else now) - float(ts)
    except (TypeError, ValueError):
        return None
    return max(0.0, age)  # a slightly fast clock elsewhere must not produce negative ages


class StageMetrics:
    def __init__(self, stage, redis_url=None, redis_client=None, flush_seconds=FLUSH_SECONDS, ttl=KEY_TTL_SECONDS):
        self.stage = stage
        self.flush_seconds = flush_seconds
        self.ttl = ttl
        self.redis = redis_client
        url = os.getenv("PERF_METRICS_REDIS_URL", "") if redis_url is None else redis_url
        if self.redis is None and url:
            import redis  # type: ignore
            self.redis = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
        self.enabled = self.redis is not None
        self._window = {}          # camera -> running sums for the current window
        self._counts = {}          # camera -> {"frames", "dropped_stale", "dropped_superseded"} since last flush
        self._last_flush = time.monotonic()
        self._quiet_until = 0.0

    def _cam(self, camera):
        return camera or "unknown"

    def processed(self, camera, wait_ms=None, infer_ms=None, age_ms=None):
        """One frame finished by this stage."""
        if not self.enabled:
            return
        camera = self._cam(camera)
        w = self._window.setdefault(camera, {"n": 0, "wait_sum": 0.0, "wait_max": 0.0, "wait_n": 0,
                                             "infer_sum": 0.0, "infer_n": 0, "age_sum": 0.0, "age_n": 0})
        w["n"] += 1
        if wait_ms is not None:
            w["wait_sum"] += wait_ms
            w["wait_max"] = max(w["wait_max"], wait_ms)
            w["wait_n"] += 1
        if infer_ms is not None:
            w["infer_sum"] += infer_ms
            w["infer_n"] += 1
        if age_ms is not None:
            w["age_sum"] += age_ms
            w["age_n"] += 1
        self._count(camera, "frames")
        self._maybe_flush()

    def dropped(self, camera, reason):
        """One frame discarded. reason: 'stale' or 'superseded'."""
        if not self.enabled:
            return
        self._count(self._cam(camera), "dropped_" + reason)
        self._maybe_flush()

    def _count(self, camera, field):
        counts = self._counts.setdefault(camera, {})
        counts[field] = counts.get(field, 0) + 1

    def _maybe_flush(self):
        if time.monotonic() - self._last_flush >= self.flush_seconds:
            self.flush()

    def flush(self):
        now = time.monotonic()
        self._last_flush = now
        window, counts = self._window, self._counts
        self._window, self._counts = {}, {}
        if not counts or now < self._quiet_until:
            return
        try:
            pipe = self.redis.pipeline(transaction=False)
            for camera, c in counts.items():
                key = KEY.format(stage=self.stage, camera=camera)
                for field, value in c.items():
                    pipe.hincrby(key, field, value)
                fields = {"updated_at": f"{time.time():.3f}"}
                w = window.get(camera)
                if w:
                    if w["wait_n"]:
                        fields["wait_ms_avg"] = f"{w['wait_sum'] / w['wait_n']:.1f}"
                        fields["wait_ms_max"] = f"{w['wait_max']:.1f}"
                    if w["infer_n"]:
                        fields["infer_ms_avg"] = f"{w['infer_sum'] / w['infer_n']:.1f}"
                    if w["age_n"]:
                        fields["age_ms_avg"] = f"{w['age_sum'] / w['age_n']:.1f}"
                pipe.hset(key, mapping=fields)
                pipe.expire(key, self.ttl)
            pipe.execute()
        except Exception as e:
            logger.warning(f"Stage metrics unavailable: {e}")
            self._quiet_until = now + ERROR_BACKOFF_SECONDS
