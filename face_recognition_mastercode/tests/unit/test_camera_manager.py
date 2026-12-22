"""Unit tests for frame-extractor/manager.py (one extractor process per enabled camera)"""
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_fe_path = str(Path(__file__).parents[2] / "frame-extractor")
if _fe_path not in sys.path:
    sys.path.insert(0, _fe_path)

import manager  # noqa: E402
from core.events import EVENT_PREFIX  # noqa: E402

CAMERA = {
    "id": "cam-1", "name": "Gate In", "organization_id": "org-1", "source_url": "rtsp://gate/in",
    "fps": 10, "camera_type": "CHECK_IN", "management_type": "ATTENDANCE", "floor": "Ground Floor",
    "detection_enabled": True, "recognition_enabled": True,
}


class FakeReporter:
    def __init__(self):
        self.statuses = []   # (camera_id, status, error)
        self.events = []     # (camera_id, event_type, status, message)

    def status(self, camera_id, status, error_message=None):
        self.statuses.append((camera_id, status, error_message))

    def event(self, camera_id, event_type, status, message, details=None, ts=None, source="manager"):
        self.events.append((camera_id, event_type, status, message))

    def close(self):
        pass

    def status_list(self, camera_id="cam-1"):
        return [s for c, s, _ in self.statuses if c == camera_id]

    def event_types(self, camera_id="cam-1"):
        return [t for c, t, _, _ in self.events if c == camera_id]


class FakeControl:
    def __init__(self, version=None, locked_by_other=()):
        self.version = version
        self.locked_by_other = set(locked_by_other)
        self.restarts = set()
        self.released = []
        self.cleared = []

    def config_version(self):
        return self.version

    def pop_restart_requests(self, ids):
        found = self.restarts & set(ids)
        self.restarts -= found
        return found

    def acquire(self, camera_id):
        return camera_id not in self.locked_by_other

    def release(self, camera_id):
        self.released.append(camera_id)

    def clear_live(self, camera_id):
        self.cleared.append(camera_id)


def _proc(exit_code=None, output=()):
    proc = MagicMock()
    proc.poll.return_value = exit_code
    proc.stdout = iter(output)
    return proc


def _event_line(event_type, status="success", message="", **details):
    return EVENT_PREFIX + json.dumps({"event_type": event_type, "status": status, "message": message,
                                      "details": details, "ts": 1.0})


@pytest.fixture
def popen():
    with patch.object(manager.subprocess, "Popen", side_effect=lambda *a, **k: _proc()) as p:
        yield p


@pytest.fixture(autouse=True)
def no_stagger(monkeypatch):
    """Tests start cameras together; the stagger has its own tests."""
    monkeypatch.setattr(manager, "START_STAGGER_SECONDS", 0.0)


@pytest.fixture
def no_threads():
    """Output relay threads are run inline by the tests that need them."""
    with patch.object(manager.threading, "Thread"):
        yield


@pytest.fixture
def mgr(popen, no_threads):
    return manager.CameraManager(reporter=FakeReporter(), control=FakeControl())


def _start(mgr, camera=CAMERA, now=0):
    mgr.sync([camera], now=now)
    managed = mgr.cameras[camera["id"]]
    managed.tick(now)
    return managed


class TestFetchActiveCameras:
    def _response(self, cameras):
        resp = MagicMock()
        resp.json.return_value = {"data": cameras}
        return resp

    def test_asks_the_backend_for_only_its_organizations(self, monkeypatch):
        monkeypatch.setattr(manager, "ORGANIZATION_IDS", {"org-2", "org-1"})
        cams = [dict(CAMERA, id="a", organization_id="org-1"), dict(CAMERA, id="b", organization_id="org-3")]
        with patch.object(manager.requests, "get", return_value=self._response(cams)) as get:
            result = manager.fetch_active_cameras()
        assert get.call_args.kwargs["params"] == {"organization_ids": "org-1,org-2"}
        assert [c["id"] for c in result] == ["a"]  # still filtered here as a safeguard

    def test_unfiltered_manager_sends_no_filter(self, monkeypatch):
        monkeypatch.setattr(manager, "ORGANIZATION_IDS", set())
        with patch.object(manager.requests, "get", return_value=self._response([CAMERA])) as get:
            assert manager.fetch_active_cameras() == [CAMERA]
        assert get.call_args.kwargs["params"] is None


class TestSync:
    def test_new_camera_gets_its_full_config(self, mgr, popen, monkeypatch):
        monkeypatch.setenv("CAMERA_ID", "AMS_A_01_entry")
        monkeypatch.setenv("USE_WEBCAM", "true")
        monkeypatch.setenv("CAMERA_NAME", "Other Cam")
        _start(mgr)

        env = popen.call_args.kwargs["env"]
        assert json.loads(env["CAMERA_CONFIG_JSON"]) == CAMERA
        for legacy in ("CAMERA_ID", "USE_WEBCAM", "CAMERA_NAME"):
            assert legacy not in env

    def test_started_camera_reports_connecting_and_logs_start(self, mgr):
        _start(mgr)
        assert mgr.reporter.status_list() == ["connecting"]
        assert mgr.reporter.event_types() == ["extraction_started"]

    def test_n_cameras_get_n_independent_processes(self, mgr, popen):
        cameras = [dict(CAMERA, id=f"cam-{i}", name=f"Cam {i}", organization_id=f"org-{i % 2}") for i in range(15)]
        mgr.sync(cameras, now=0)
        for managed in mgr.cameras.values():
            managed.tick(60)  # past the start stagger
        assert popen.call_count == 15
        configs = [json.loads(c.kwargs["env"]["CAMERA_CONFIG_JSON"]) for c in popen.call_args_list]
        assert sorted(c["id"] for c in configs) == sorted(c["id"] for c in cameras)
        # every process streams exactly its own camera, under its own organization
        by_id = {c["id"]: c for c in cameras}
        assert all(by_id[c["id"]]["organization_id"] == c["organization_id"] for c in configs)

    def test_cameras_that_appear_together_start_one_stagger_apart(self, mgr, popen, monkeypatch):
        monkeypatch.setattr(manager, "START_STAGGER_SECONDS", 1.0)
        cameras = [dict(CAMERA, id=f"cam-{i}", name=f"Cam {i}") for i in range(5)]
        mgr.sync(cameras, now=100)
        for managed in mgr.cameras.values():
            managed.tick(100)
        assert popen.call_count == 1  # only the first is due right away
        for managed in mgr.cameras.values():
            managed.tick(102.5)
        assert popen.call_count == 3
        for managed in mgr.cameras.values():
            managed.tick(104)
        assert popen.call_count == 5

    def test_camera_added_later_starts_immediately(self, mgr, popen, monkeypatch):
        monkeypatch.setattr(manager, "START_STAGGER_SECONDS", 5.0)
        mgr.sync([CAMERA], now=0)
        mgr.cameras["cam-1"].tick(0)
        mgr.sync([CAMERA, dict(CAMERA, id="cam-2", name="Two")], now=30)
        mgr.cameras["cam-2"].tick(30)
        assert popen.call_count == 2

    def test_camera_without_stream_url_is_not_started_and_logged_once(self, mgr):
        camera = dict(CAMERA, source_url=None)
        mgr.sync([camera], now=0)
        mgr.sync([camera], now=30)
        assert mgr.cameras == {}
        assert mgr.reporter.event_types() == ["stream_error"]

    def test_removed_camera_is_stopped_reported_offline_and_released(self, mgr):
        managed = _start(mgr)
        proc = managed.proc

        mgr.sync([], now=30)
        proc.terminate.assert_called_once()
        assert mgr.cameras == {}
        assert mgr.reporter.status_list()[-1] == "offline"
        assert "extraction_stopped" in mgr.reporter.event_types()
        assert mgr.control.released == ["cam-1"]
        # live keys are dropped only after the process is gone, so they can't be re-written
        assert mgr.control.cleared == ["cam-1"]

    def test_disabling_one_camera_leaves_the_others_running(self, mgr):
        other = dict(CAMERA, id="cam-2", name="Gate Out")
        mgr.sync([CAMERA, other], now=0)
        for m in mgr.cameras.values():
            m.tick(0)
        other_proc = mgr.cameras["cam-2"].proc

        mgr.sync([other], now=5)
        assert list(mgr.cameras) == ["cam-2"]
        other_proc.terminate.assert_not_called()

    def test_changed_settings_restart_the_extractor(self, mgr):
        old = _start(mgr).proc
        mgr.sync([dict(CAMERA, source_url="rtsp://gate/in-sub")], now=30)
        mgr.cameras["cam-1"].tick(30)

        old.terminate.assert_called_once()
        assert mgr.cameras["cam-1"].proc is not old

    def test_processing_switch_change_restarts_the_extractor(self, mgr):
        old = _start(mgr).proc
        mgr.sync([dict(CAMERA, recognition_enabled=False)], now=30)
        old.terminate.assert_called_once()

    def test_unchanged_settings_keep_the_extractor(self, mgr):
        proc = _start(mgr).proc
        mgr.sync([dict(CAMERA)], now=30)
        proc.terminate.assert_not_called()

    def test_camera_run_by_another_manager_is_not_started(self, popen, no_threads):
        mgr = manager.CameraManager(reporter=FakeReporter(), control=FakeControl(locked_by_other={"cam-1"}))
        managed = _start(mgr)
        managed.tick(1)
        popen.assert_not_called()
        assert mgr.reporter.event_types() == ["extraction_stopped"]  # logged once, not every tick


class TestControlChannel:
    def test_version_change_triggers_sync_but_first_read_does_not(self, mgr):
        mgr.control.version = b"1"
        assert mgr.control_changed() is False
        assert mgr.control_changed() is False
        mgr.control.version = b"2"
        assert mgr.control_changed() is True

    def test_restart_request_restarts_only_that_camera(self, mgr):
        other = dict(CAMERA, id="cam-2", name="Gate Out")
        mgr.sync([CAMERA, other], now=0)
        for m in mgr.cameras.values():
            m.tick(0)
        procs = {cid: m.proc for cid, m in mgr.cameras.items()}

        mgr.restart({"cam-1"}, now=5)
        procs["cam-1"].terminate.assert_called_once()
        procs["cam-2"].terminate.assert_not_called()
        mgr.cameras["cam-1"].tick(5)
        assert mgr.cameras["cam-1"].proc is not procs["cam-1"]

    def test_redis_lock_is_shared_and_renewed(self):
        client = MagicMock()
        client.set.return_value = None          # someone holds it ...
        client.get.return_value = manager.INSTANCE_ID.encode()  # ... and it's us
        control = manager.ControlChannel(client=client)
        assert control.acquire("cam-1") is True
        client.expire.assert_called_once()

        client.get.return_value = b"other-manager"
        assert control.acquire("cam-1") is False

    def test_redis_outage_falls_back_to_running_cameras(self):
        client = MagicMock()
        client.set.side_effect = ConnectionError("down")
        client.get.side_effect = ConnectionError("down")
        control = manager.ControlChannel(client=client)
        assert control.acquire("cam-1") is True
        assert control.config_version() is None


class TestStatusFromStreamEvents:
    def test_first_frame_makes_camera_online(self, mgr):
        managed = _start(mgr)
        managed._relay_output(_proc(output=[_event_line("stream_connected", message="RTSP stream connected (1920x1080)")]))
        assert mgr.reporter.status_list()[-1] == "online"
        assert "stream_connected" in mgr.reporter.event_types()

    def test_running_process_without_frames_is_not_online(self, mgr):
        managed = _start(mgr)
        managed.tick(120)
        assert "online" not in mgr.reporter.status_list()

    def test_working_stream_that_stops_is_disconnected(self, mgr):
        managed = _start(mgr)
        managed.on_event({"event_type": "stream_connected", "status": "success", "message": "ok"})
        managed.proc.poll.return_value = 1
        managed.tick(40)
        assert mgr.reporter.status_list()[-1] == "disconnected"
        assert "stream_lost" in mgr.reporter.event_types()

    def test_never_connecting_becomes_error_after_retries(self, mgr):
        managed = _start(mgr)
        statuses = []
        now = 0
        for _ in range(manager.ERROR_AFTER_FAILURES):
            managed.proc.poll.return_value = 1
            now += 1
            managed.tick(now)
            statuses.append(mgr.reporter.status_list()[-1])
            now = managed.next_start
            managed.tick(now)
        assert statuses[:-1] == ["connecting"] * (manager.ERROR_AFTER_FAILURES - 1)
        assert statuses[-1] == "error"

    def test_error_message_carries_extractor_error_without_credentials(self, mgr):
        managed = _start(mgr)
        managed._relay_output(_proc(output=[
            "2026 [ERROR] GStreamer: could not open rtsp://admin:hunter2@10.0.0.5/live",
        ]))
        managed.proc.poll.return_value = 1
        managed.tick(5)
        _, status, message = mgr.reporter.statuses[-1]
        assert "could not open" in message
        assert "hunter2" not in message

    def test_log_lines_are_relayed_without_credentials(self, mgr, capsys):
        managed = _start(mgr)
        managed._relay_output(_proc(output=["[INFO] pipeline rtsp://admin:hunter2@cam/live"]))
        out = capsys.readouterr().out
        assert "[Gate In]" in out and "hunter2" not in out

    def test_crash_is_logged_as_unexpected_termination(self, mgr):
        managed = _start(mgr)
        managed.proc.poll.return_value = -11  # SIGSEGV in a decoder
        managed.tick(5)
        crashed = [m for _, t, _, m in mgr.reporter.events if t == "process_crashed"]
        assert crashed and "SIGSEGV" in crashed[0]

    def test_crash_just_before_a_stop_is_still_logged(self, mgr):
        managed = _start(mgr)
        managed.proc.poll.return_value = -9
        mgr.sync([dict(CAMERA, recognition_enabled=False)], now=5)  # settings change stops it
        assert "process_crashed" in mgr.reporter.event_types()

    def test_deliberate_exit_is_not_a_crash(self, mgr):
        managed = _start(mgr)
        managed.proc.poll.return_value = 1
        managed.tick(5)
        assert "process_crashed" not in mgr.reporter.event_types()

    def test_heartbeat_repeats_current_status(self, mgr):
        managed = _start(mgr)
        managed.on_event({"event_type": "stream_connected", "status": "success", "message": "ok"})
        managed.last_report = 0
        managed.tick(manager.HEARTBEAT_SECONDS + 1)
        assert mgr.reporter.status_list()[-1] == "online"


class TestBackoff:
    def test_restart_backoff_doubles_and_is_capped(self, mgr):
        managed = _start(mgr)
        delays, now = [], 0.0
        for _ in range(8):
            managed.proc.poll.return_value = 1
            managed.tick(now)
            delays.append(managed.next_start - now)
            now = managed.next_start
            managed.tick(now)
        assert delays[:4] == [2, 4, 8, 16]
        assert max(delays) == manager.BACKOFF_MAX_SECONDS

    def test_not_restarted_before_backoff_expires(self, mgr, popen):
        managed = _start(mgr)
        managed.proc.poll.return_value = 1
        managed.tick(10)
        calls = popen.call_count
        managed.tick(11)
        assert popen.call_count == calls and managed.proc is None

    def test_stable_stream_resets_backoff(self, mgr):
        managed = _start(mgr)
        managed.failures = 4
        managed.on_event({"event_type": "stream_connected", "status": "success", "message": "ok"})
        managed.connected_at = 0
        managed.tick(manager.STABLE_SECONDS + 1)
        assert managed.failures == 0

    def test_reconnect_attempts_are_logged_sparsely(self, mgr):
        managed = _start(mgr)
        now = 0
        for _ in range(30):
            managed.proc.poll.return_value = 1
            managed.tick(now)
            now = managed.next_start
            managed.tick(now)
        attempts = mgr.reporter.event_types().count("reconnect_attempt")
        assert 5 <= attempts <= 9


class TestReporter:
    def test_failed_log_batch_is_kept_for_retry(self):
        with patch.object(manager.Reporter, "_run"):
            reporter = manager.Reporter()
        reporter.event("cam-1", "stream_lost", "error", "lost rtsp://u:p@h/x")
        with patch.object(manager, "send_logs", return_value=False) as send:
            reporter.flush()
        assert "u:p@" not in send.call_args.args[0][0]["message"]
        with patch.object(manager, "send_logs", return_value=True) as send:
            reporter.flush()
        assert len(send.call_args.args[0]) == 1

    def test_statuses_are_coalesced(self):
        with patch.object(manager.Reporter, "_run"):
            reporter = manager.Reporter()
        reporter.status("cam-1", "connecting")
        reporter.status("cam-1", "online")
        with patch.object(manager, "report_status", return_value=True) as report, \
             patch.object(manager, "send_logs", return_value=True):
            reporter.flush()
        report.assert_called_once_with("cam-1", "online", None)
