"""
Recognition counters and stage timings, logged as one "[STATS]" line every RECOGNITION_STATS_SECONDS.

Shows where the recognizer spends its time and how much track-based recognition saves:

  frames / faces        frames processed, face boxes in them
  skip_confirmed        faces not checked: their track is a confirmed, live person (RECOGNIZED_SKIP_SECONDS)
  skip_unknown          faces not checked: their track is a decided stranger, checked recently
  skip_unjudgeable      faces not checked: their track's face has been too small/turned to judge, checked recently
  aligned               faces given to SCRFD for landmarks
  embedded              faces given to ArcFace
  searched              embeddings looked up in Qdrant (faces + fused), per person type
  fused / fused_hits    fused track embeddings looked up / that matched someone
  confirmed             tracks confirmed as a person, by_fusion of them through the fused embedding
  confirm_s / frames    average time and frames from a track's first face to its confirmation
  events / dup_blocked  events recorded / repeats of an event a track had already recorded
  stranger_swaps        unknown tracks handed to a new track: another stranger stepped into the spot
  *_ms                  average time per call of each stage (align is per face)

Everything is in memory; snapshot() gives the cumulative totals (used by the benchmark).
"""
import time
from typing import Dict

_COUNTERS = ("frames", "faces", "skip_confirmed", "skip_unknown", "skip_unjudgeable", "aligned", "embedded",
             "crowded", "deferred", "body_blocked",
             "searched", "fused", "fused_hits", "confirmed", "by_fusion", "events", "dup_blocked",
             "stranger_swaps")
_TIMERS = ("align", "liveness", "embed", "search", "frame")


class RecognitionStats:
    def __init__(self, log_seconds=60.0, logger=None, clock=time.monotonic):
        self.log_seconds = float(log_seconds)
        self.logger = logger
        self.clock = clock
        self.total = self._empty()
        self.window = self._empty()
        self._last_log = clock()

    @staticmethod
    def _empty():
        # Counters are ints and timers floats; one dict of float-compatible numbers for both
        d: Dict[str, float] = {k: 0 for k in _COUNTERS}
        for t in _TIMERS:
            d[t + "_s"] = 0.0
            d[t + "_n"] = 0
        d["confirm_s"] = 0.0
        d["confirm_frames"] = 0
        return d

    def add(self, counter, n=1):
        if n:
            self.total[counter] += n
            self.window[counter] += n

    def time(self, stage, seconds, calls=1):
        for d in (self.total, self.window):
            d[stage + "_s"] += seconds
            d[stage + "_n"] += calls

    def confirmed(self, seconds, frames, by_fusion=False):
        self.add("confirmed")
        if by_fusion:
            self.add("by_fusion")
        for d in (self.total, self.window):
            d["confirm_s"] += max(0.0, float(seconds))
            d["confirm_frames"] += int(frames)

    def snapshot(self):
        return dict(self.total)

    @staticmethod
    def summary(d):
        """Derived figures (averages, saved share) of a counter dict."""
        out: Dict[str, object] = {k: d[k] for k in _COUNTERS}
        for t in _TIMERS:
            n = d[t + "_n"]
            out[t + "_ms"] = round(1000.0 * d[t + "_s"] / n, 2) if n else None
        if d["confirmed"]:
            out["confirm_s"] = round(d["confirm_s"] / d["confirmed"], 3)
            out["confirm_frames"] = round(d["confirm_frames"] / d["confirmed"], 2)
        skipped = d["skip_confirmed"] + d["skip_unknown"] + d["skip_unjudgeable"]
        out["checked_share"] = round(1.0 - skipped / d["faces"], 3) if d["faces"] else None
        return out

    def maybe_log(self):
        if self.log_seconds <= 0 or self.logger is None:
            return
        now = self.clock()
        if now - self._last_log < self.log_seconds:
            return
        elapsed = now - self._last_log
        self._last_log = now
        w, self.window = self.window, self._empty()
        if not w["frames"]:
            return
        s = self.summary(w)
        self.logger.info(
            "[STATS] %.0fs: frames=%d faces=%d checked=%s skipped(confirmed=%d unknown=%d unjudgeable=%d) "
            "aligned=%d embedded=%d searched=%d fused=%d/%d confirmed=%d (fusion %d, avg %ss / %s frames) "
            "events=%d dup_blocked=%d swaps=%d crowd(faces=%d deferred=%d body_blocked=%d) "
            "| ms align=%s liveness=%s embed=%s search=%s frame=%s",
            elapsed, s["frames"], s["faces"], s["checked_share"], s["skip_confirmed"], s["skip_unknown"],
            s["skip_unjudgeable"], s["aligned"], s["embedded"], s["searched"], s["fused_hits"], s["fused"],
            s["confirmed"], s["by_fusion"], s.get("confirm_s"), s.get("confirm_frames"), s["events"],
            s["dup_blocked"], s["stranger_swaps"], s["crowded"], s["deferred"], s["body_blocked"],
            s["align_ms"], s["liveness_ms"], s["embed_ms"], s["search_ms"], s["frame_ms"])
