"""
Camera manager: runs one frame extractor per enabled camera in the cameras table.

Adding, editing, enabling, disabling or deleting a camera in the web app is all that's
needed; no docker-compose or code change per camera.

Sync
  * Every CAMERA_POLL_SECONDS it reads GET /api/internal/cameras/active.
  * Every CAMERA_CONTROL_POLL_SECONDS it reads one Redis key (cam:config_version) that the
    backend bumps on every camera change, and syncs at once when it changed, so a camera
    disabled in the UI stops within seconds. Restart requests (cam:restart:<id>) are read
    in the same round trip.
  * new camera -> start an extractor; removed/disabled -> stop it; stream settings or
    processing switches changed -> restart it.

Isolation and recovery
  * Each extractor is its own process: a crashing decoder or a hung stream affects only
    that camera. Exits are restarted with exponential backoff (2 s .. 60 s).
  * One worker per camera, also across several managers (e.g. one per site): a camera is
    only started while this manager holds its Redis lock cam:worker:<id>.

Status (reported to the backend; based on real stream events from the extractor)
  connecting   - extractor started, no frame yet
  online       - the stream delivered a frame (extractor event "stream_connected")
  disconnected - a stream that was working stopped; reconnecting with backoff
  error        - ERROR_AFTER_FAILURES attempts in a row never produced a frame
                 (bad URL, wrong credentials, unreachable camera); still retried
  offline      - camera no longer run (disabled, deleted, manager shutting down)

Every lifecycle event (extraction started/stopped, stream connected/lost/error, reconnect
attempts, unexpected process termination) goes to the camera's log in the web app.
Status reports and logs are sent from a background thread, so a slow or unreachable
backend never delays stream handling.

Cost: one ~60-100 MB process per camera (GStreamer + decoder), CPU proportional to the
decoded resolution; the manager itself is a single light process.
"""
import collections
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid

import requests

from core.events import parse as parse_event
from utils.logger import setup_logger
from utils.redaction import redact

logger = setup_logger("CameraManager")

ACCESS_HUB_URL = os.getenv("ACCESS_HUB_URL", "http://fullstack-backend:5001").rstrip("/")
SERVICE_KEY = os.getenv("INTERNAL_SERVICE_KEY", "")
POLL_SECONDS = int(os.getenv("CAMERA_POLL_SECONDS", 30))
CONTROL_POLL_SECONDS = float(os.getenv("CAMERA_CONTROL_POLL_SECONDS", 2))
HEARTBEAT_SECONDS = int(os.getenv("CAMERA_HEARTBEAT_SECONDS", 60))
BACKOFF_MIN_SECONDS = float(os.getenv("CAMERA_BACKOFF_MIN_SECONDS", 2))
BACKOFF_MAX_SECONDS = float(os.getenv("CAMERA_BACKOFF_MAX_SECONDS", 60))
# Attempts in a row without a single frame before the camera is shown as "error"
ERROR_AFTER_FAILURES = int(os.getenv("CAMERA_ERROR_AFTER_FAILURES", 3))
# A stream that stays up this long resets the backoff (a flapping camera keeps backing off)
STABLE_SECONDS = int(os.getenv("CAMERA_STABLE_SECONDS", 60))
CAMERA_STATE_REDIS_URL = os.getenv("CAMERA_STATE_REDIS_URL", "")
WORKER_LOCK_SECONDS = int(os.getenv("CAMERA_WORKER_LOCK_SECONDS", 30))
# Cameras that appear together (start-up, a new organization) start this many seconds apart, so
# 150 cameras don't launch 150 Python + GStreamer processes and RTSP sessions in the same second.
START_STAGGER_SECONDS = max(0.0, float(os.getenv("CAMERA_START_STAGGER_SECONDS", 0.25)))
# Optional: only run these organizations' cameras (comma-separated ids), e.g. one manager per site.
ORGANIZATION_IDS = {o.strip() for o in os.getenv("CAMERA_ORGANIZATION_IDS", "").split(",") if o.strip()}

INSTANCE_ID = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
_HEADERS = {"X-Service-Key": SERVICE_KEY}
# Settings the extractor reads at start-up; a change in any of them needs a restart.
_RESTART_FIELDS = ("name", "organization_id", "source_url", "source_config", "fps", "camera_type",
                   "management_type", "floor", "detection_enabled", "recognition_enabled")
# Single-camera env vars that must not leak into managed extractors.
_LEGACY_ENV = ("CAMERA_ID", "RTSP_STREAM", "USE_WEBCAM", "WEBCAM_STREAM", "CAMERA_NAME",
               "ORGANIZATION_ID", "ORGANIZATION_CODE", "CAMERA_CONFIG_JSON")
_LOG_EVERY_RECONNECT_UNTIL = 5   # then every 10th attempt, so a dead camera doesn't flood its log

CONFIG_VERSION_KEY = "cam:config_version"
RESTART_KEY = "cam:restart:{}"
WORKER_KEY = "cam:worker:{}"
STATE_KEY = "cam:state:{}"      # written by the extractor (core/camera_state.py)
PREVIEW_KEY = "cam:preview:{}"


def fetch_active_cameras():
    """Active cameras from the backend, or None if it can't be reached (keep what's running)."""
    try:
        # The backend filters too, so a manager that serves a few organizations doesn't download
        # (and republish the processing switches of) every camera of every organization.
        params = {"organization_ids": ",".join(sorted(ORGANIZATION_IDS))} if ORGANIZATION_IDS else None
        resp = requests.get(f"{ACCESS_HUB_URL}/api/internal/cameras/active", headers=_HEADERS,
                            params=params, timeout=10)
        resp.raise_for_status()
        cameras = resp.json()["data"]
    except (requests.RequestException, ValueError, KeyError) as e:
        logger.warning(f"Could not load active cameras: {e}")
        return None
    if ORGANIZATION_IDS:
        cameras = [c for c in cameras if c.get("organization_id") in ORGANIZATION_IDS]
    return cameras


def report_status(camera_id, status, error_message=None):
    try:
        requests.post(
            f"{ACCESS_HUB_URL}/api/internal/cameras/{camera_id}/heartbeat",
            json={"status": status, "error_message": redact(error_message) if error_message else None},
            headers=_HEADERS,
            timeout=5,
        ).raise_for_status()
        return True
    except requests.RequestException as e:
        logger.warning(f"Could not report status '{status}' for camera {camera_id}: {e}")
        return False


def send_logs(events):
    try:
        requests.post(f"{ACCESS_HUB_URL}/api/internal/cameras/logs",
                      json={"source": "manager", "events": events}, headers=_HEADERS, timeout=10).raise_for_status()
        return True
    except requests.RequestException as e:
        logger.warning(f"Could not send {len(events)} camera log event(s): {e}")
        return False


def fingerprint(camera):
    return json.dumps({k: camera.get(k) for k in _RESTART_FIELDS}, sort_keys=True)


class Reporter:
    """
    Status reports and log events to the backend, from a background thread.
    Statuses are coalesced (only the latest per camera is sent); events are buffered
    (bounded, oldest dropped) and sent in batches, and kept for a retry when the backend is down.
    """
    MAX_BUFFER = 2000
    BATCH = 200

    def __init__(self, flush_seconds=2.0):
        self.flush_seconds = flush_seconds
        self._lock = threading.Lock()
        self._statuses = {}
        self._events = collections.deque(maxlen=self.MAX_BUFFER)
        self._wake = threading.Event()
        self._stopped = False
        self._thread = threading.Thread(target=self._run, name="camera-reporter", daemon=True)
        self._thread.start()

    def status(self, camera_id, status, error_message=None):
        with self._lock:
            self._statuses[camera_id] = (status, error_message)
        self._wake.set()

    def event(self, camera_id, event_type, status, message, details=None, ts=None, source="manager"):
        with self._lock:
            self._events.append({
                "camera_id": camera_id, "event_type": event_type, "status": status,
                "message": redact(message), "details": details or {}, "ts": ts or time.time(), "source": source,
            })

    def flush(self):
        with self._lock:
            statuses, self._statuses = self._statuses, {}
        for camera_id, (status, error) in statuses.items():
            if not report_status(camera_id, status, error):
                with self._lock:
                    self._statuses.setdefault(camera_id, (status, error))
        while True:
            with self._lock:
                batch = [self._events.popleft() for _ in range(min(self.BATCH, len(self._events)))]
            if not batch:
                return
            if not send_logs(batch):
                with self._lock:
                    self._events.extendleft(reversed(batch))
                return

    def _run(self):
        while not self._stopped:
            self._wake.wait(self.flush_seconds)
            self._wake.clear()
            try:
                self.flush()
            except Exception:
                logger.exception("Camera reporter flush failed")

    def close(self):
        self._stopped = True
        self._wake.set()
        self._thread.join(timeout=5)
        try:
            self.flush()
        except Exception:
            pass


class ControlChannel:
    """
    Redis control plane shared with the backend. Every method degrades gracefully: without
    Redis the manager falls back to its periodic poll and assumes it is the only manager.
    """

    def __init__(self, url=CAMERA_STATE_REDIS_URL, client=None):
        self.redis = client
        if self.redis is None and url:
            import redis  # type: ignore
            self.redis = redis.Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1)
        self._warned = False

    def _fail(self, e):
        if not self._warned:
            logger.warning(f"Camera control channel (Redis) unavailable: {e}")
            self._warned = True

    def config_version(self):
        if self.redis is None:
            return None
        try:
            value = self.redis.get(CONFIG_VERSION_KEY)
            self._warned = False
            return value
        except Exception as e:
            self._fail(e)
            return None

    def pop_restart_requests(self, camera_ids):
        if self.redis is None or not camera_ids:
            return set()
        ids = list(camera_ids)
        try:
            values = self.redis.mget([RESTART_KEY.format(c) for c in ids])
            requested = {c for c, v in zip(ids, values) if v}
            if requested:
                self.redis.delete(*[RESTART_KEY.format(c) for c in requested])
            return requested
        except Exception as e:
            self._fail(e)
            return set()

    def acquire(self, camera_id):
        """Take or renew this manager's lock on a camera. False = another manager runs it."""
        if self.redis is None:
            return True
        key = WORKER_KEY.format(camera_id)
        try:
            if self.redis.set(key, INSTANCE_ID, nx=True, ex=WORKER_LOCK_SECONDS):
                return True
            owner = self.redis.get(key)
            owner = owner.decode() if isinstance(owner, bytes) else owner
            if owner == INSTANCE_ID:
                self.redis.expire(key, WORKER_LOCK_SECONDS)
                return True
            return False
        except Exception as e:
            self._fail(e)
            return True

    def clear_live(self, camera_id):
        """Drop a stopped camera's frame state and preview. Called after its extractor has
        exited, so nothing can write them again (the backend's own clear on delete can race
        with an extractor that is still shutting down)."""
        if self.redis is None:
            return
        try:
            self.redis.delete(STATE_KEY.format(camera_id), PREVIEW_KEY.format(camera_id))
        except Exception as e:
            self._fail(e)

    def release(self, camera_id):
        if self.redis is None:
            return
        key = WORKER_KEY.format(camera_id)
        try:
            owner = self.redis.get(key)
            if (owner.decode() if isinstance(owner, bytes) else owner) == INSTANCE_ID:
                self.redis.delete(key)
        except Exception as e:
            self._fail(e)


def _exit_description(code):
    if code is not None and code < 0:
        try:
            return f"killed by signal {signal.Signals(-code).name}"
        except ValueError:
            return f"killed by signal {-code}"
    return f"exit code {code}"


class ManagedCamera:
    """One camera's extractor process, its restart backoff and its reported status."""

    def __init__(self, camera, reporter, control):
        self.camera = camera
        self.id = camera["id"]
        self.name = camera["name"]
        self.fingerprint = fingerprint(camera)
        self.reporter = reporter
        self.control = control
        self.proc = None
        self.started_at = None
        self.starts = 0
        self.failures = 0
        self.next_start = 0.0
        self.status = None
        self.last_report = 0.0
        self.last_lock = 0.0
        self.last_error = None
        self.connected = False      # this run delivered a frame
        self.connected_at = None
        self.detecting = False      # this run sent frames to detection
        self.stream_event = False   # this run already reported why the stream ended
        self.lock_warned = False

    # ── reporting ────────────────────────────────────────────────────────────

    def _set_status(self, status, error_message=None, now=None):
        self.status = status
        self.last_report = now if now is not None else time.time()
        self.reporter.status(self.id, status, error_message)

    def _event(self, event_type, status, message, **details):
        self.reporter.event(self.id, event_type, status, message, details)

    # ── process lifecycle ────────────────────────────────────────────────────

    def _env(self):
        env = {k: v for k, v in os.environ.items() if k not in _LEGACY_ENV}
        env.update({
            "CAMERA_CONFIG_JSON": json.dumps(self.camera),
            "ACCESS_HUB_URL": ACCESS_HUB_URL,
            "INTERNAL_SERVICE_KEY": SERVICE_KEY,
        })
        return env

    def start(self, now):
        if not self.control.acquire(self.id):
            if not self.lock_warned:
                logger.warning(f"'{self.name}' ({self.id}) is run by another camera manager; not starting it here")
                self._event("extraction_stopped", "warning",
                            "Not started here: another camera manager is already processing this camera",
                            manager=INSTANCE_ID)
                self.lock_warned = True
            self.next_start = now + WORKER_LOCK_SECONDS
            return
        self.lock_warned = False
        self.last_lock = now

        self.starts += 1
        if self.failures == 0:
            logger.info(f"Starting extractor for '{self.name}' ({self.id})")
            self._event("extraction_started", "success", "Frame extraction started",
                        detection=self.camera.get("detection_enabled", True),
                        recognition=self.camera.get("recognition_enabled", True), manager=INSTANCE_ID)
        elif self.failures <= _LOG_EVERY_RECONNECT_UNTIL or self.failures % 10 == 0:
            self._event("reconnect_attempt", "warning", f"Reconnecting to the stream (attempt {self.failures + 1})",
                        attempt=self.failures + 1)

        self.last_error = None
        self.connected = self.detecting = self.stream_event = False
        self.connected_at = None
        self.proc = subprocess.Popen(
            [sys.executable, "-u", "main.py"], cwd=APP_DIR, env=self._env(),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
        )
        self.started_at = now
        if self.status not in ("disconnected", "error"):
            self._set_status("connecting", now=now)
        threading.Thread(target=self._relay_output, args=(self.proc,), daemon=True).start()

    def _relay_output(self, proc):
        """Forward the extractor's log lines (prefixed with the camera) and act on its events."""
        for line in proc.stdout:
            line = line.rstrip()
            event = parse_event(line)
            if event is not None:
                self.on_event(event)
                continue
            line = redact(line)
            print(f"[{self.name}] {line}", flush=True)
            if "[ERROR]" in line:
                self.last_error = line.split("[ERROR]", 1)[1].strip()[:500]

    def on_event(self, event):
        kind = event["event_type"]
        if kind == "stream_connected":
            self.connected = True
            self.connected_at = time.time()
            self.last_error = None
            self._set_status("online")
        elif kind == "detection_started":
            self.detecting = True
        elif kind in ("stream_error", "stream_lost"):
            self.stream_event = True
            self.last_error = event.get("message")
            if kind == "stream_error" and not self.connected and self.failures + 1 > _LOG_EVERY_RECONNECT_UNTIL \
                    and (self.failures + 1) % 10 != 0:
                return  # repeated identical connection failures: keep the log readable
        self.reporter.event(self.id, kind, event.get("status", "warning"), event.get("message", kind),
                            event.get("details"), event.get("ts"), source="extractor")

    def stop(self, reason="stopped"):
        if self.proc is None:
            return
        logger.info(f"Stopping extractor for '{self.name}' ({self.id}): {reason}")
        code = self.proc.poll()
        if code is not None and code not in (0, 1, 2):
            # It died on its own just before this stop; don't let the stop hide the crash
            self._event("process_crashed", "error",
                        f"Extractor terminated unexpectedly ({_exit_description(code)})", exit_code=code)
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc = None
        if self.detecting:
            self._event("detection_stopped", "warning", f"Face detection stopped: {reason}")
        self._event("extraction_stopped", "warning", f"Frame extraction stopped: {reason}", reason=reason)
        self.connected = self.detecting = False

    def _on_exit(self, code, now):
        self.proc = None
        self.failures += 1
        delay = min(BACKOFF_MIN_SECONDS * 2 ** (self.failures - 1), BACKOFF_MAX_SECONDS)
        self.next_start = now + delay
        how = _exit_description(code)

        # Exit 1 = the extractor gave up on the stream on purpose (error, EOS, stall);
        # 2 = bad configuration. Anything else (signals, other codes) is a crash.
        if code not in (0, 1, 2):
            self._event("process_crashed", "error", f"Extractor terminated unexpectedly ({how})", exit_code=code)
        if self.detecting:
            self._event("detection_stopped", "warning", "Face detection stopped: stream ended")

        if self.connected:
            status = "disconnected"
            if not self.stream_event:
                self._event("stream_lost", "error", f"Stream lost ({how})", exit_code=code)
        else:
            status = "error" if self.failures >= ERROR_AFTER_FAILURES else "connecting"
        message = f"{self.last_error or 'Stream stopped'} ({how}); retrying in {delay:.0f}s"
        logger.warning(f"'{self.name}' {message}")
        self.connected = self.detecting = False
        self._set_status(status, message, now)

    def tick(self, now):
        """Restart a failed extractor when its backoff has passed; keep the status and lock current."""
        if self.proc is not None:
            code = self.proc.poll()
            if code is not None:
                self._on_exit(code, now)
            else:
                if (self.connected and self.failures and self.connected_at is not None
                        and now - self.connected_at >= STABLE_SECONDS):
                    self.failures = 0
                if now - self.last_lock >= WORKER_LOCK_SECONDS / 3:
                    self.control.acquire(self.id)
                    self.last_lock = now
        if self.proc is None and now >= self.next_start:
            self.start(now)
        if self.status is not None and now - self.last_report >= HEARTBEAT_SECONDS:
            self._set_status(self.status, self.last_error if self.status in ("error", "disconnected") else None, now)


class CameraManager:
    def __init__(self, reporter=None, control=None):
        self.reporter = reporter if reporter is not None else Reporter()
        self.control = control if control is not None else ControlChannel()
        self.cameras = {}
        self.running = True
        self._config_version = None
        self._unconfigured = set()

    def _managed(self, camera):
        return ManagedCamera(camera, self.reporter, self.control)

    def _remove(self, camera_id, reason):
        managed = self.cameras.pop(camera_id)
        managed.stop(reason)
        self.reporter.status(camera_id, "offline")
        self.control.clear_live(camera_id)
        self.control.release(camera_id)

    def sync(self, active, now):
        """Start, stop or restart extractors so they match the active camera list."""
        wanted = {}
        for camera in active:
            if camera.get("source_url"):
                wanted[camera["id"]] = camera
                self._unconfigured.discard(camera["id"])
            elif camera["id"] not in self._unconfigured:
                self._unconfigured.add(camera["id"])
                logger.warning(f"Camera '{camera['name']}' ({camera['id']}) has no source_url; not started")
                self.reporter.event(camera["id"], "stream_error", "warning",
                                    "No stream URL configured; camera not started")

        for camera_id in [cid for cid in self.cameras if cid not in wanted]:
            self._remove(camera_id, "camera disabled or deleted")

        launched = 0
        for camera_id, camera in wanted.items():
            managed = self.cameras.get(camera_id)
            if managed is not None and managed.fingerprint != fingerprint(camera):
                logger.info(f"Settings changed for '{camera['name']}'; restarting")
                managed.stop("settings changed")
                managed = None
            if managed is None:
                managed = self.cameras[camera_id] = self._managed(camera)
                managed.next_start = now + launched * START_STAGGER_SECONDS
                launched += 1

    def restart(self, camera_ids, now):
        for camera_id in camera_ids:
            managed = self.cameras.get(camera_id)
            if managed is None:
                continue
            managed.stop("restart requested")
            managed.failures = 0
            managed.next_start = now

    def control_changed(self):
        """True when the backend changed a camera since the last check."""
        version = self.control.config_version()
        if version is None or version == self._config_version:
            return False
        first = self._config_version is None
        self._config_version = version
        return not first

    def shutdown(self, *_):
        self.running = False

    def run(self):
        signal.signal(signal.SIGTERM, self.shutdown)
        signal.signal(signal.SIGINT, self.shutdown)
        logger.info(f"Camera manager {INSTANCE_ID} started (poll every {POLL_SECONDS}s, "
                    f"control every {CONTROL_POLL_SECONDS}s, backend {ACCESS_HUB_URL})")
        next_poll = next_control = 0.0
        while self.running:
            now = time.time()
            if now >= next_control:
                next_control = now + CONTROL_POLL_SECONDS
                if self.control_changed():
                    next_poll = 0.0
                self.restart(self.control.pop_restart_requests(self.cameras.keys()), now)
            if now >= next_poll:
                active = fetch_active_cameras()
                if active is not None:
                    self.sync(active, now)
                next_poll = now + POLL_SECONDS
            for managed in list(self.cameras.values()):
                managed.tick(now)
            time.sleep(0.5)

        logger.info("Shutting down; stopping all extractors")
        for camera_id in list(self.cameras):
            self._remove(camera_id, "camera manager shutting down")
        self.reporter.close()


if __name__ == "__main__":
    CameraManager().run()
