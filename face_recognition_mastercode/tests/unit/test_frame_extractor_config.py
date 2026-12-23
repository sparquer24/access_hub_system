"""Unit tests for frame-extractor/config.py (camera identity and schema-2 frame headers)"""
import json
import sys
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_fe_path = str(Path(__file__).parents[2] / "frame-extractor")
if _fe_path not in sys.path:
    sys.path.insert(0, _fe_path)

_ENV = ("CAMERA_ID", "CAMERA_NAME", "ORGANIZATION_ID", "ACCESS_HUB_URL", "INTERNAL_SERVICE_KEY",
        "USE_WEBCAM", "MAX_FPS", "RTSP_STREAM", "CAMERA_CONFIG_JSON", "ORGANIZATION_CODE",
        "CAMERA_DECODE_THREADS")

CAMERA = {
    "id": "3f1c-cam-uuid",
    "organization_id": "org-1",
    "name": "Main Gate Check-Out Cam",
    "source_url": "rtsp://cam/stream",
    "camera_type": "CHECK_OUT",
    "management_type": "ATTENDANCE",
    "fps": 10,
    "floor": "Ground Floor",
}


def _load(monkeypatch, **env):
    """Import config.py fresh with only the given env vars set (it reads them at import)."""
    for key in _ENV:
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    sys.modules.pop("config", None)
    import config
    return config


def _registered(monkeypatch, camera):
    resp = MagicMock()
    resp.read.return_value = json.dumps({"success": True, "data": camera}).encode()
    opened = MagicMock()
    opened.__enter__.return_value = resp
    opened.__exit__.return_value = False
    with patch("urllib.request.urlopen", return_value=opened):
        return _load(monkeypatch, ACCESS_HUB_URL="http://backend", CAMERA_NAME=camera["name"],
                     ORGANIZATION_ID=camera["organization_id"])


class TestLegacyCamera:
    def test_entry_camera_headers(self, monkeypatch):
        cfg = _load(monkeypatch, CAMERA_ID="AMS_A_01_entry")
        assert cfg.FRAME_HEADERS == {
            "schema": 2,
            "camera_key": "AMS_A_01_entry",
            "camera_id": "",
            "organization_id": "",
            "project": "AMS",
            "direction": "CHECK_IN",
            "floor": "01",
            "recognition": 1,
        }

    def test_exit_camera_is_check_out(self, monkeypatch):
        assert _load(monkeypatch, CAMERA_ID="AMS_A_01_exit").FRAME_HEADERS["direction"] == "CHECK_OUT"

    def test_organization_from_env(self, monkeypatch):
        cfg = _load(monkeypatch, CAMERA_ID="AMS_A_01_entry", ORGANIZATION_ID="org-9")
        assert cfg.FRAME_HEADERS["organization_id"] == "org-9"

    def test_placeholder_organization_ignored(self, monkeypatch):
        cfg = _load(monkeypatch, CAMERA_ID="AMS_A_01_entry", ORGANIZATION_ID="<org-id>")
        assert cfg.FRAME_HEADERS["organization_id"] == ""

    def test_fps_defaults_to_max(self, monkeypatch):
        assert _load(monkeypatch, CAMERA_ID="AMS_A_01_entry", MAX_FPS="3").TARGET_FPS == 3


class TestRegisteredCamera:
    def test_visitor_camera_defaults_and_explicit_switches(self, monkeypatch):
        camera = {**CAMERA, 'visitor_tracking_enabled': True}
        cfg = _registered(monkeypatch, camera)
        assert cfg.FRAME_HEADERS['person_evidence'] == 1
        cfg = _registered(monkeypatch, {**camera, 'source_config': {'person_evidence': False, 'crowd_mode': True}})
        assert 'person_evidence' not in cfg.FRAME_HEADERS
        assert cfg.FRAME_HEADERS['crowd_mode'] == 1

    def test_high_mount_uses_main_stream_and_requests_more_detail(self, monkeypatch):
        source = {'substream_url': 'rtsp://cam/low', 'high_mount': True}
        cfg = _registered(monkeypatch, {**CAMERA, 'source_config': source})
        assert cfg.RTSP_STREAM == CAMERA['source_url']
        assert cfg.FRAME_HEADERS['high_mount'] == 1
        cfg = _registered(monkeypatch, {**CAMERA, 'source_config': {**source, 'high_mount': False}})
        assert cfg.RTSP_STREAM == 'rtsp://cam/low'
        assert 'high_mount' not in cfg.FRAME_HEADERS

    def test_identity_and_scope_come_from_cameras_table(self, monkeypatch):
        cfg = _registered(monkeypatch, CAMERA)
        assert cfg.CAMERA_ID == "3f1c-cam-uuid"
        assert cfg.RTSP_STREAM == "rtsp://cam/stream"
        assert cfg.FRAME_HEADERS == {
            "schema": 2,
            "camera_key": "3f1c-cam-uuid",
            "camera_id": "3f1c-cam-uuid",
            "organization_id": "org-1",
            "project": "AMS",
            "direction": "CHECK_OUT",
            "floor": "Ground Floor",
            "recognition": 1,
        }

    def test_substream_preferred_when_configured(self, monkeypatch):
        cfg = _registered(monkeypatch, dict(CAMERA, source_config={"substream_url": "rtsp://cam/sub"}))
        assert cfg.RTSP_STREAM == "rtsp://cam/sub"

    def test_camera_fps_capped_at_max(self, monkeypatch):
        assert _registered(monkeypatch, CAMERA).TARGET_FPS == 5

    def test_lower_camera_fps_kept(self, monkeypatch):
        assert _registered(monkeypatch, dict(CAMERA, fps=2)).TARGET_FPS == 2

    def test_visitor_camera_is_vms(self, monkeypatch):
        cfg = _registered(monkeypatch, dict(CAMERA, management_type="VISITORS"))
        assert cfg.FRAME_HEADERS["project"] == "VMS"

    def test_cctv_camera_has_no_direction(self, monkeypatch):
        cfg = _registered(monkeypatch, dict(CAMERA, camera_type="CCTV"))
        assert cfg.FRAME_HEADERS["direction"] == "NONE"

    def test_unresolved_camera_exits_instead_of_using_defaults(self, monkeypatch):
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("down")), \
             patch("time.sleep"), pytest.raises(SystemExit):
            _load(monkeypatch, ACCESS_HUB_URL="http://backend", CAMERA_NAME="Gate", ORGANIZATION_ID="org-1")


class TestManagedCamera:
    """The camera manager hands the extractor its camera's full config (CAMERA_CONFIG_JSON)."""

    def test_config_from_manager_needs_no_lookup(self, monkeypatch):
        with patch("urllib.request.urlopen") as urlopen:
            cfg = _load(monkeypatch, CAMERA_CONFIG_JSON=json.dumps(CAMERA))
        urlopen.assert_not_called()
        assert cfg.CAMERA_ID == "3f1c-cam-uuid"
        assert cfg.FRAME_HEADERS["organization_id"] == "org-1"
        assert cfg.DETECTION_ENABLED and cfg.RECOGNITION_ENABLED

    def test_recognition_switched_off(self, monkeypatch):
        cfg = _load(monkeypatch, CAMERA_CONFIG_JSON=json.dumps(dict(CAMERA, recognition_enabled=False)))
        assert cfg.DETECTION_ENABLED
        assert not cfg.RECOGNITION_ENABLED
        assert cfg.FRAME_HEADERS["recognition"] == 0

    def test_detection_off_also_turns_recognition_off(self, monkeypatch):
        cfg = _load(monkeypatch, CAMERA_CONFIG_JSON=json.dumps(dict(CAMERA, detection_enabled=False)))
        assert not cfg.DETECTION_ENABLED
        assert not cfg.RECOGNITION_ENABLED

    def test_invalid_config_exits(self, monkeypatch):
        with pytest.raises(SystemExit) as exc:
            _load(monkeypatch, CAMERA_CONFIG_JSON=json.dumps({"id": "x"}))
        assert exc.value.code == 2

    def test_stream_credentials_not_logged(self, monkeypatch, caplog):
        secret = dict(CAMERA, source_url="rtsp://admin:hunter2@10.0.0.5/stream")
        with caplog.at_level("INFO"):
            _load(monkeypatch, CAMERA_CONFIG_JSON=json.dumps(secret))
        assert "hunter2" not in caplog.text


class TestDecodeThreads:
    def test_two_threads_by_default(self, monkeypatch):
        assert _load(monkeypatch).DECODE_THREADS == 2

    def test_zero_keeps_the_decoder_default(self, monkeypatch):
        assert _load(monkeypatch, CAMERA_DECODE_THREADS="0").DECODE_THREADS == 0

    def test_negative_means_default(self, monkeypatch):
        assert _load(monkeypatch, CAMERA_DECODE_THREADS="-3").DECODE_THREADS == 0
