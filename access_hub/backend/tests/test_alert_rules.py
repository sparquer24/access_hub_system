"""
Camera alert rules (FloorLogService via /api/internal/visitor-alert):
  * repeat sightings of unknown people at one camera are counted on one open alert;
  * a face on a photo / screen is a 'spoof' alert, not an unknown person;
  * a visitor seen leaving shortly after checking out is not an alert.
"""
import base64
from datetime import date, datetime, timedelta

import pytest

from app import db
from app.models import Alert, Camera, FloorLog, Image, Location, Notification, Organization, OrganizationVisitor
from app.models.visitor import VisitorHistoryDetails
from app.utils import modules as mod

KEY = "test-service-key"
T0 = datetime(2026, 12, 7, 6, 0, 0)  # UTC; same local day in any org timezone used here


def _jpeg(tag):
    return base64.b64encode(b"\xff\xd8" + tag.encode() + b"\x00" * 16).decode()


@pytest.fixture
def data(app, monkeypatch):
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", KEY)
    monkeypatch.delenv("REQUIRE_EVENT_ORGANIZATION", raising=False)
    monkeypatch.delenv("FLOOR_LOG_MERGE_SECONDS", raising=False)
    monkeypatch.delenv("VISITOR_CHECKOUT_GRACE_MINUTES", raising=False)
    # Visitor Management on for every organization in these tests
    monkeypatch.setattr(mod, "has_module", lambda organization_id, *keys: True)

    org = Organization(name="Org", code="ORG_ALERTS", organization_type="office",
                       subscription_tier="basic", is_active=True)
    db.session.add(org)
    db.session.flush()
    gate_loc = Location(organization_id=org.id, name="Main Gate", location_type="EXIT", floor="Ground Floor")
    floor3 = Location(organization_id=org.id, name="Floor 3", location_type="BOTH", floor="3rd Floor")
    db.session.add_all([gate_loc, floor3])
    db.session.flush()
    exit_cam = Camera(organization_id=org.id, location_id=gate_loc.id, name="Exit Gate", camera_type="CHECK_OUT",
                      source_type="IP_CAMERA", visitor_tracking_enabled=True, is_active=True)
    other_cam = Camera(organization_id=org.id, location_id=floor3.id, name="Floor 3 CCTV", camera_type="CCTV",
                       source_type="IP_CAMERA", visitor_tracking_enabled=True, is_active=True)
    visitor = OrganizationVisitor(organization_id=org.id, name="Guest", phone="+910000000001")
    db.session.add_all([exit_cam, other_cam, visitor])
    db.session.flush()
    visit = VisitorHistoryDetails(
        visitor_id=visitor.id, organization_id=org.id, purpose_of_visit="Meeting",
        allowed_location_id=floor3.id, allowed_floor="3rd Floor", from_date=date(2026, 12, 7),
        to_date=date(2026, 12, 7), check_in_time=T0 - timedelta(hours=2),
        check_out_time=T0 - timedelta(minutes=5), is_checked_in=False,
    )
    db.session.add(visit)
    db.session.commit()
    return {"org": org.id, "exit_cam": exit_cam.id, "other_cam": other_cam.id,
            "visitor": visitor.id, "visit": visit.id}


def _sighting(client, camera_id, at, visitor_id="unknown", event_type="unauthorized", snapshot=None):
    body = {"visitor_id": visitor_id, "event_type": event_type, "camera_id": camera_id,
            "timestamp": at.isoformat()}
    if snapshot:
        body["snapshot"] = snapshot
    resp = client.post("/api/internal/visitor-alert", json=body, headers={"X-Service-Key": KEY})
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


class TestUnknownAlertMerge:
    def test_repeat_unknown_sightings_share_one_alert(self, client, data):
        first = _sighting(client, data["exit_cam"], T0, snapshot=_jpeg("a"))
        second = _sighting(client, data["exit_cam"], T0 + timedelta(seconds=10), snapshot=_jpeg("b"))
        third = _sighting(client, data["exit_cam"], T0 + timedelta(seconds=20), snapshot=_jpeg("c"))

        assert first["alert_created"] is True
        assert second["alert_created"] is False and third["alert_created"] is False
        assert second["alert_id"] == first["alert_id"] == third["alert_id"]
        alert = db.session.get(Alert, first["alert_id"])
        assert alert.sighting_count == 3
        assert alert.last_seen_at == T0 + timedelta(seconds=20)

    def test_merged_sightings_share_one_log_row_with_the_latest_photo(self, client, data):
        first = _sighting(client, data["exit_cam"], T0, snapshot=_jpeg("a"))
        assert not Image.query.filter_by(entity_type="floor_log", entity_id=first["floor_log_id"]).first()
        _sighting(client, data["exit_cam"], T0 + timedelta(seconds=10), snapshot=_jpeg("b"))
        third = _sighting(client, data["exit_cam"], T0 + timedelta(seconds=20), snapshot=_jpeg("c"))

        logs = FloorLog.query.filter_by(person_type="unknown").all()
        assert len(logs) == 1 and third["floor_log_id"] == first["floor_log_id"]
        assert logs[0].sighting_count == 3 and logs[0].alert_id == first["alert_id"]
        # The alert keeps the first face; the row shows the latest one
        assert db.session.get(Alert, first["alert_id"]).annotated_image_base64 == _jpeg("a")
        images = Image.query.filter_by(entity_type="floor_log", entity_id=first["floor_log_id"], deleted=False).all()
        assert [i.image_base64 for i in images] == [_jpeg("c")]

    def test_unknown_log_rows_split_when_the_alert_does(self, client, data):
        _sighting(client, data["exit_cam"], T0)
        _sighting(client, data["exit_cam"], T0 + timedelta(seconds=121))
        assert FloorLog.query.filter_by(person_type="unknown").count() == 2

    def test_new_alert_after_merge_window(self, client, data):
        first = _sighting(client, data["exit_cam"], T0)
        later = _sighting(client, data["exit_cam"], T0 + timedelta(seconds=121))
        assert later["alert_created"] is True and later["alert_id"] != first["alert_id"]

    def test_new_alert_on_another_camera(self, client, data):
        first = _sighting(client, data["exit_cam"], T0)
        other = _sighting(client, data["other_cam"], T0 + timedelta(seconds=5))
        assert other["alert_created"] is True and other["alert_id"] != first["alert_id"]

    def test_new_alert_once_the_open_one_is_handled(self, client, data):
        first = _sighting(client, data["exit_cam"], T0)
        db.session.get(Alert, first["alert_id"]).alert_status = "handled"
        db.session.commit()
        again = _sighting(client, data["exit_cam"], T0 + timedelta(seconds=10))
        assert again["alert_created"] is True


class TestSpoofAlert:
    def test_spoof_is_its_own_alert_type(self, client, data):
        result = _sighting(client, data["exit_cam"], T0, event_type="spoof")
        alert = db.session.get(Alert, result["alert_id"])
        assert alert.alert_type == "spoof" and alert.reason == "spoof_detected"
        log = db.session.get(FloorLog, result["floor_log_id"])
        assert log.reason == "spoof_detected" and log.access_status == "unauthorized"

    def test_spoof_and_unknown_alerts_are_not_merged(self, client, data):
        unknown = _sighting(client, data["exit_cam"], T0)
        spoof = _sighting(client, data["exit_cam"], T0 + timedelta(seconds=5), event_type="spoof")
        assert spoof["alert_created"] is True and spoof["alert_id"] != unknown["alert_id"]



class TestUnknownAlertsOnEveryCamera:
    @pytest.fixture
    def attendance_cam(self, data):
        cam = db.session.get(Camera, data["exit_cam"])
        cam.visitor_tracking_enabled = False  # an attendance-only camera
        db.session.commit()
        return cam.id

    def test_unknown_person_alerted_on_attendance_camera(self, client, data, attendance_cam):
        result = _sighting(client, attendance_cam, T0)
        assert result["alert_created"] is True
        assert db.session.get(Alert, result["alert_id"]).alert_type == "unknown_visitor"

    def test_spoof_alerted_on_attendance_camera(self, client, data, attendance_cam):
        result = _sighting(client, attendance_cam, T0, event_type="spoof")
        assert db.session.get(Alert, result["alert_id"]).alert_type == "spoof"

    def test_registered_visitor_rules_still_need_visitor_tracking(self, client, data, attendance_cam):
        at = T0 + timedelta(minutes=30)  # checked out long ago: unauthorized
        result = _sighting(client, attendance_cam, at, visitor_id=data["visitor"], event_type="authorised")
        assert result["access_status"] == "unauthorized" and result["alert_id"] is None

    def test_can_be_limited_to_visitor_tracking_cameras(self, client, data, attendance_cam, monkeypatch):
        monkeypatch.setenv("UNKNOWN_ALERTS_ALL_CAMERAS", "false")
        assert _sighting(client, attendance_cam, T0).get("ignored") is True
        assert Alert.query.count() == 0

    def test_needs_visitor_management_or_access_control(self, client, data, monkeypatch):
        monkeypatch.setattr(mod, "has_module", lambda organization_id, *keys: False)
        assert _sighting(client, data["other_cam"], T0).get("ignored") is True


class TestCameraNotificationSwitch:
    def test_bell_notification_for_a_new_alert(self, client, data):
        _sighting(client, data["exit_cam"], T0)
        assert Notification.query.filter_by(type="unknown_visitor").count() == 1

    def test_notifications_off_mutes_the_bell_but_keeps_the_alert(self, client, data):
        db.session.get(Camera, data["exit_cam"]).notification_enabled = False
        db.session.commit()
        result = _sighting(client, data["exit_cam"], T0, event_type="spoof")
        assert result["alert_created"] is True
        assert Notification.query.count() == 0


class TestCheckoutGrace:
    def test_visitor_leaving_just_after_checkout_is_authorized(self, client, data):
        result = _sighting(client, data["exit_cam"], T0, visitor_id=data["visitor"], event_type="authorised")
        assert result["access_status"] == "authorized"
        assert result["reason"] == "recently_checked_out"
        assert result["alert_id"] is None

    def test_after_grace_period_it_is_an_alert(self, client, data):
        at = T0 + timedelta(minutes=30)  # 35 min after checkout, grace is 20
        result = _sighting(client, data["exit_cam"], at, visitor_id=data["visitor"], event_type="authorised")
        assert result["access_status"] == "unauthorized"
        assert result["reason"] == "visit_expired"
        assert result["alert_created"] is True

    def test_grace_period_is_configurable(self, client, data, monkeypatch):
        monkeypatch.setenv("VISITOR_CHECKOUT_GRACE_MINUTES", "0")
        result = _sighting(client, data["exit_cam"], T0, visitor_id=data["visitor"], event_type="authorised")
        assert result["access_status"] == "unauthorized"

    def test_floor_rules_still_apply_during_grace(self, client, data):
        visit = db.session.get(VisitorHistoryDetails, data["visit"])
        visit.allowed_floor = "5th Floor"
        visit.allowed_location_id = db.session.get(Camera, data["exit_cam"]).location_id
        db.session.commit()
        result = _sighting(client, data["other_cam"], T0, visitor_id=data["visitor"], event_type="authorised")
        assert result["access_status"] == "unauthorized"
        assert result["reason"] == "floor_not_allowed"
