"""
Exits the process when one unit of work never finishes.

A GPU call can hang without raising (seen on a laptop GPU capped at 10 W: the detector sat
at 100 % CPU for minutes, RabbitMQ dropped its connection, and nothing was logged because no
exception ever reached the reconnect loop). Docker only restarts a container whose process
exits, so the watchdog makes a stall an exit: the container restarts, and on startup the GPU
probe (utils/gpu_probe.py) moves the service to the CPU if the GPU still doesn't answer.

Same file in object-detector/utils and face-recognizer/utils (separate images).
"""
import os
import threading
import time
from contextlib import contextmanager


class StallWatchdog:
    def __init__(self, name, timeout_seconds, logger, check_every=5.0, exit_fn=None):
        self.name = name
        self.timeout = float(timeout_seconds)
        self.logger = logger
        self.check_every = check_every
        self._exit = exit_fn or os._exit  # os._exit: a hung thread would block a normal exit
        self._busy_since = None
        self._thread = None

    @property
    def enabled(self):
        return self.timeout > 0

    @contextmanager
    def watch(self):
        """Wrap one unit of work (one batch / one message)."""
        self._busy_since = time.monotonic()
        try:
            yield
        finally:
            self._busy_since = None

    def stalled_for(self, now=None):
        """Seconds the current unit of work has run past the limit, else 0."""
        since = self._busy_since
        if since is None:
            return 0.0
        over = (now if now is not None else time.monotonic()) - since - self.timeout
        return over if over > 0 else 0.0

    def check(self, now=None):
        """One watchdog tick; exits the process when the current work is stuck."""
        since = self._busy_since
        if since is None or self.stalled_for(now) <= 0:
            return False
        busy = (now if now is not None else time.monotonic()) - since
        self.logger.critical(
            f"{self.name}: one unit of work has been running for {busy:.0f}s (limit {self.timeout:.0f}s); "
            f"the process looks hung (often a stuck GPU call). Exiting so the container restarts.")
        self._exit(3)
        return True

    def start(self):
        if not self.enabled or self._thread is not None:
            return self
        def loop():
            while True:
                time.sleep(self.check_every)
                self.check()
        self._thread = threading.Thread(target=loop, name=f"{self.name}-watchdog", daemon=True)
        self._thread.start()
        self.logger.info(f"Stall watchdog on: exit if one unit of work takes over {self.timeout:.0f}s")
        return self
