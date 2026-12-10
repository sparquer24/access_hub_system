"""
Motion gate: skip sending frames of a static scene to the detector.

A face-recognition gate camera looks at an empty corridor most of the day, yet every sampled
frame costs a full-size JPEG encode, a RabbitMQ message, a YOLO inference (the most expensive
step by far on a CPU) and a recognizer pass. This compares each frame with the previous one on a
tiny blurred grayscale copy (about 1 ms) and sends only frames where something changed.

It is built so that it cannot hide a person:
  * motion          -> frame sent, and the gate stays open for `hold_seconds` afterwards, so a
                       person who stops in front of the camera is still recognized;
  * no motion at all -> one frame every `keepalive_seconds` is sent anyway (a person standing
                       still before the first comparison, a slow fade, a missed change).
  * the first frame, and any change of resolution, are always sent.

Off by default (`MOTION_GATE_ENABLED`, or `source_config.motion_gate` per camera). Before turning it
on for a site, check on that camera that known people are still recognized.
"""
import time

import cv2  # type: ignore
import numpy as np

# Never let the keepalive be switched off: a gate that can stay closed forever hides people.
MIN_KEEPALIVE_SECONDS = 0.2


class MotionGate:
    def __init__(self, enabled=False, min_changed_percent=0.5, pixel_threshold=25,
                 keepalive_seconds=1.0, hold_seconds=2.0, width=160):
        self.enabled = enabled
        self.min_changed_percent = float(min_changed_percent)   # % of pixels that must change
        self.pixel_threshold = int(pixel_threshold)             # gray-level change that counts (0-255)
        self.keepalive_seconds = max(MIN_KEEPALIVE_SECONDS, float(keepalive_seconds))
        self.hold_seconds = max(0.0, float(hold_seconds))
        self.width = max(16, int(width))
        self._prev = None
        self._last_motion = float("-inf")
        self._last_sent = float("-inf")
        self.sent = 0
        self.skipped = 0

    def _small_gray(self, frame):
        # Every Nth pixel instead of cv2.resize(INTER_AREA): measured 0.25 ms vs 1.9 ms on 1080p, and
        # the blur below removes the aliasing that plain subsampling would otherwise leave as noise.
        step = max(1, frame.shape[1] // self.width)
        small = np.ascontiguousarray(frame[::step, ::step])
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small
        # Blur so sensor noise and compression shimmer don't count as motion
        return cv2.GaussianBlur(gray, (5, 5), 0)

    def should_send(self, frame, now=None):
        """True when this frame should go to the detector."""
        if not self.enabled:
            return True
        now = time.monotonic() if now is None else now
        gray = self._small_gray(frame)
        if self._prev is None or self._prev.shape != gray.shape:
            moving = True
        else:
            changed = np.count_nonzero(cv2.absdiff(gray, self._prev) > self.pixel_threshold)
            moving = changed * 100.0 / gray.size >= self.min_changed_percent
        self._prev = gray
        if moving:
            self._last_motion = now
        send = (now - self._last_motion <= self.hold_seconds) or (now - self._last_sent >= self.keepalive_seconds)
        if send:
            self._last_sent = now
            self.sent += 1
        else:
            self.skipped += 1
        return send
