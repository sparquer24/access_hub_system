"""Camera-down alerts (CameraHealthService.sweep), judged from database state (no Redis in tests)."""
from datetime import datetime, timedelta

import pytest

from app import db
from app.models import Camera, CameraLog, Location, Notification, Organization
from app.services.camera_health_service import CameraHealthService


@pytest.fixture
def org(app, monkeypatch):
    monkeypatch.delenv("CAMERA_DOWN_ALERT_MINUTES", raising=False)
    monkeypatch.delenv("CAMERA_STATE_REDIS_URL", raising=False)
    monkeypatch.delenv("LIVE_VIEW_REDIS_URL", raising=False)
    o = Organization(name="Org", code="ORG_HEALTH", organization_type="office",
                     subscription_tier="basic", is_active=True)
    db.session.add(o)
    db.session.flush()
    loc = Location(organization_id=o.id, name="Lobby", location_type="BOTH", floor="Ground Floor")
    db.session.add(loc)
    db.session.commit()
    return {"org": o.id, "loc": loc.id}


def _camera(org, name, frame_minutes_ago=None, online=False, **kw):
    now = datetime.utcnow()
    kw.setdefault("is_active", True)
    cam = Camera(organization_id=org["org"], location_id=org["loc"], name=name, camera_type="CCTV",
                 source_type="RTSP_STREAM", source_url=f"rtsp://cam/{name}",
                 status="online" if online else "disconnected",
                 last_heartbeat=now if online else None,
                 last_frame_at=(now - timedelta(minutes=frame_minutes_ago)) if frame_minutes_ago is not None else now,
                 **kw)
    db.session.add(cam)
    db.session.commit()
    return cam


def _go_online(cam):
    cam.status, cam.last_heartbeat, cam.last_frame_at = "online", datetime.utcnow(), datetime.utcnow()
    db.session.commit()


def _logs(cam, event_type):
    return CameraLog.query.filter_by(camera_id=cam.id, event_type=event_type).count()


class TestCameraDownAlert:
    def test_camera_down_past_threshold_is_alerted_once(self, org):
        cam = _camera(org, "Gate", frame_minutes_ago=10)
        assert CameraHealthService.sweep()["down"] == [cam.id]
        assert CameraHealthService.sweep()["down"] == []  # not repeated
        assert _logs(cam, "camera_down_alert") == 1
        notes = Notification.query.filter_by(type="camera_offline").all()
        assert len(notes) == 1 and "Gate" in notes[0].title

    def test_short_outage_is_not_alerted(self, org):
        _camera(org, "Gate", frame_minutes_ago=2)
        assert CameraHealthService.sweep()["down"] == []
        assert Notification.query.count() == 0

    def test_recovery_is_notified_once(self, org):
        cam = _camera(org, "Gate", frame_minutes_ago=10)
        CameraHealthService.sweep()
        _go_online(cam)
        assert CameraHealthService.sweep()["recovered"] == [cam.id]
        assert CameraHealthService.sweep()["recovered"] == []
        assert Notification.query.filter_by(type="camera_online").count() == 1
        # ... and a later outage is alerted again
        cam.status, cam.last_heartbeat = "disconnected", None
        cam.last_frame_at = datetime.utcnow() - timedelta(minutes=8)
        db.session.commit()
        assert CameraHealthService.sweep()["down"] == [cam.id]

    def test_online_camera_is_left_alone(self, org):
        _camera(org, "Gate", online=True)
        assert CameraHealthService.sweep() == {"down": [], "recovered": []}

    def test_disabled_and_unconfigured_cameras_are_not_monitored(self, org):
        _camera(org, "Off", frame_minutes_ago=30, is_active=False)
        cam = _camera(org, "Blank", frame_minutes_ago=30)
        cam.source_url = None
        db.session.commit()
        assert CameraHealthService.sweep()["down"] == []

    def test_several_cameras_share_one_notification(self, org):
        _camera(org, "A", frame_minutes_ago=10)
        _camera(org, "B", frame_minutes_ago=10)
        assert len(CameraHealthService.sweep()["down"]) == 2
        notes = Notification.query.filter_by(type="camera_offline").all()
        assert len(notes) == 1 and notes[0].title == "2 cameras offline"

    def test_notifications_off_logs_without_notifying(self, org):
        cam = _camera(org, "Quiet", frame_minutes_ago=10, notification_enabled=False)
        assert CameraHealthService.sweep()["down"] == [cam.id]
        assert _logs(cam, "camera_down_alert") == 1
        assert Notification.query.count() == 0

    def test_threshold_is_configurable_and_zero_turns_it_off(self, org, monkeypatch):
        _camera(org, "Gate", frame_minutes_ago=10)
        monkeypatch.setenv("CAMERA_DOWN_ALERT_MINUTES", "15")
        assert CameraHealthService.sweep()["down"] == []
        monkeypatch.setenv("CAMERA_DOWN_ALERT_MINUTES", "0")
        assert CameraHealthService.sweep()["down"] == []
