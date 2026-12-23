"""
Learning faces from the cameras.

Enrollment photos are taken close up; cameras see people small, from above, blurred, and at
night in IR. When a track is clearly confirmed as a person, the average of its faces (the
track's fused embedding) is offered to qdrant-api as an extra "camera" vector of that person,
so their next pass in front of the same camera matches far more easily. qdrant-api keeps it
only if it clearly matches the person's enrolled photos (POST /embedding/camera); this module
only decides which tracks are safe to offer, and sends in the background so a slow or down
qdrant-api never holds up a frame.
"""
import queue
import threading
import time

import numpy as np
import requests  # type: ignore

from utils.logger import setup_logger  # type: ignore

logger = setup_logger("CameraLearning")


class CameraLearner:
    def __init__(self, enabled, url, cooldown_seconds, send=None, clock=time.monotonic, max_pending=32):
        self.enabled = bool(enabled) and bool(url)
        self.url = url
        self.cooldown = float(cooldown_seconds)
        self.clock = clock
        self._send = send or self._post
        self._last = {}  # (organization, camera, identity) -> clock of the last offer
        self._queue = queue.Queue(maxsize=max_pending)
        self._thread = None
        self._session = requests.Session()

    def offer(self, organization_id, camera_id, identity, vector, lighting):
        """
        Queue one camera face of `identity` ((kind, person id)). False when it wasn't queued:
        disabled, offered for this person and camera within the cooldown, or the queue is full.
        """
        if not self.enabled or not organization_id or not camera_id or vector is None:
            return False
        now = self.clock()
        key = (organization_id, camera_id, identity)
        last = self._last.get(key)
        if last is not None and now - last < self.cooldown:
            return False
        body = {
            "person_id": identity[1], "person_type": identity[0], "organization_id": organization_id,
            "camera_id": camera_id, "lighting": lighting,
            "embedding": np.asarray(vector, dtype=np.float32).tolist(),
        }
        try:
            self._queue.put_nowait(body)
        except queue.Full:
            logger.warning("Camera learning queue full; face of %s=%s not offered", *identity)
            return False
        self._last[key] = now
        if len(self._last) > 5000:
            self._last = {k: t for k, t in self._last.items() if now - t < self.cooldown}
        self._start()
        return True

    def _start(self):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="camera-learning", daemon=True)
            self._thread.start()

    def _run(self):
        while True:
            body = self._queue.get()
            try:
                self._send(body)
            except Exception as e:  # never let the worker die
                logger.warning("Camera learning: offer for %s=%s failed: %s", body["person_type"], body["person_id"], e)

    def _post(self, body):
        r = self._session.post(self.url, json=body, timeout=10)
        r.raise_for_status()
        result = r.json()
        score, other = result.get("score"), result.get("other_score")
        logger.info("[LEARN] %s=%s camera %s (%s): %s (score %s, other person %s)",
                    body["person_type"], body["person_id"], body["camera_id"], body["lighting"],
                    result.get("reason"), "n/a" if score is None else "%.3f" % score,
                    "n/a" if other is None else "%.3f" % other)
