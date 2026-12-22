"""
Person tracking sessions from the face recognizer, and one alert per person session:

  * /api/internal/person-session stores each session once; outcome no_face raises exactly one
    'person_no_face' alert (warning, never 'unauthorized'), with a bell notification;
  * the backend re-checks the no-face conditions (no usable face, person seen, exit confirmed);
  * unknown-person alerts with a session_id are one per session: two strangers in the merge
    window get two alerts, the same stranger's alert sent again is acknowledged as a duplicate;
  * the unique dedup_key holds even when two requests pass the "already there?" check at once;
  * alerts carry the tracking details (entry, exit, time in view, face detection) for the screen.
"""
import base64
from datetime import datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app import db
from app.models import Alert, Camera, FloorLog, Location, Notification, Organization, PersonTrackingSession
from app.services.floor_log_service import FloorLogService
from app.services.visitor_service import VisitorService
from app.utils import modules as mod

KEY = "test-service-key"
T0 = datetime(2026, 12, 21, 6, 0, 0)
JPEG = base64.b64encode(b"\xff\xd8body" + b"\x00" * 16).decode()


@pytest.fixture
def data(app, monkeypatch):
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", KEY)
    monkeypatch.delenv("REQUIRE_EVENT_ORGANIZATION", raising=False)
    monkeypatch.delenv("FLOOR_LOG_MERGE_SECONDS", raising=False)
    monkeypatch.delenv("NO_FACE_ALERTS_ENABLED", raising=False)
    monkeypatch.setattr(mod, "has_module", lambda organization_id, *keys: True)
    org = Organization(name="Org", code="ORG_SESSIONS", organization_type="office",
                       subscription_tier="basic", is_active=True)
    db.session.add(org)
    db.session.flush()
    gate = Location(organization_id=org.id, name="Main Gate", location_type="ENTRY", floor="Ground Floor")
    db.session.add(gate)
    db.session.flush()
    cam = Camera(organization_id=org.id, location_id=gate.id, name="Gate Cam", camera_type="CHECK_IN",
                 source_type="IP_CAMERA", visitor_tracking_enabled=True, is_active=True)
    cam2 = Camera(organization_id=org.id, location_id=gate.id, name="Lobby Cam", camera_type="CCTV",
                  source_type="IP_CAMERA", visitor_tracking_enabled=True, is_active=True)
    db.session.add_all([cam, cam2])
    db.session.commit()
    return {"org": org.id, "cam": cam.id, "cam2": cam2.id}


def _session(camera_id, sid="CAMX-BOOT1-P000001", **over):
    body = {
        "session_id": sid, "camera_id": camera_id, "outcome": "no_face", "reason": None,
        "entry_ts": T0.isoformat(), "exit_ts": (T0 + timedelta(seconds=6)).isoformat(),
        "duration_seconds": 6.0, "frames": 24, "person_frames": 24, "face_attempts": 24,
        "faces_detected": 0, "usable_faces": 0, "poor_quality_faces": 0, "recognition_errors": 0,
        "face_status": "never_detected", "exit_status": "confirmed", "person_type": None, "person_id": None,
        "confidence": None, "track_ids": [11, 14], "rejoins": 1, "appearance": "hair=black, shirt=blue, pants=black",
        "raise_alert": True, "snapshot": JPEG,
    }
    body.update(over)
    return body


def _post(client, path, body, key=KEY):
    return client.post(path, json=body, headers={"X-Service-Key": key})


def _unknown(client, camera_id, at, session_id=None):
    body = {"visitor_id": "unknown", "event_type": "unauthorized", "camera_id": camera_id,
            "timestamp": at.isoformat()}
    if session_id:
        body["session_id"] = session_id
    resp = _post(client, "/api/internal/visitor-alert", body)
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


class TestNoFaceAlert:
    def test_one_alert_with_tracking_details(self, client, data):
        resp = _post(client, "/api/internal/person-session", _session(data["cam"]))
        body = resp.get_json()
        assert resp.status_code == 200 and body["alert_created"] is True and body["duplicate"] is False
        alert = db.session.get(Alert, body["alert_id"])
        assert alert.alert_type == "person_no_face" and alert.severity == "warning"
        assert alert.reason == "no_face_detected" and alert.session_id == "CAMX-BOOT1-P000001"
        assert alert.alert_time == T0 + timedelta(seconds=6)  # when the exit was confirmed
        assert alert.annotated_image_base64 == JPEG
        row = PersonTrackingSession.query.one()
        assert row.outcome == "no_face" and row.alert_id == alert.id and row.track_ids == ["11", "14"]
        d = alert.to_dict()
        assert d["visitor_name"] == "Person (face not seen)"
        assert d["tracking"]["face_attempts"] == 24 and d["tracking"]["usable_faces"] == 0
        assert d["tracking"]["duration_seconds"] == 6.0 and d["tracking"]["exit_status"] == "confirmed"
        assert Notification.query.count() == 1
        # not an unauthorized / unknown-person alert, and no floor log row
        assert Alert.query.filter(Alert.alert_type.in_(["unknown_visitor", "unauthorized"])).count() == 0
        assert FloorLog.query.count() == 0

    def test_same_session_again_changes_nothing(self, client, data):
        first = _post(client, "/api/internal/person-session", _session(data["cam"])).get_json()
        again = _post(client, "/api/internal/person-session", _session(data["cam"])).get_json()
        assert again["duplicate"] is True and again["alert_created"] is False
        assert again["alert_id"] == first["alert_id"]
        assert Alert.query.count() == 1 and PersonTrackingSession.query.count() == 1
        assert Notification.query.count() == 1

    def test_two_people_two_alerts(self, client, data):
        _post(client, "/api/internal/person-session", _session(data["cam"], sid="CAMX-BOOT1-P000001"))
        _post(client, "/api/internal/person-session", _session(data["cam"], sid="CAMX-BOOT1-P000002"))
        assert Alert.query.filter_by(alert_type="person_no_face").count() == 2

    @pytest.mark.parametrize("over", [
        {"usable_faces": 1}, {"exit_status": "camera_lost"}, {"person_frames": 0}, {"raise_alert": False},
    ])
    def test_backend_refuses_an_alert_without_the_conditions(self, client, data, over):
        body = _post(client, "/api/internal/person-session", _session(data["cam"], **over)).get_json()
        assert body["alert_created"] is False and Alert.query.count() == 0
        assert PersonTrackingSession.query.count() == 1  # still recorded

    def test_switched_off(self, client, data, monkeypatch):
        monkeypatch.setenv("NO_FACE_ALERTS_ENABLED", "false")
        body = _post(client, "/api/internal/person-session", _session(data["cam"])).get_json()
        assert body["alert_created"] is False and PersonTrackingSession.query.count() == 1

    def test_organization_without_alert_modules(self, client, data, monkeypatch):
        monkeypatch.setattr(mod, "has_module", lambda organization_id, *keys: False)
        body = _post(client, "/api/internal/person-session", _session(data["cam"])).get_json()
        assert body["alert_created"] is False and Alert.query.count() == 0

    def test_recognition_switched_off_keeps_record_without_alert(self, client, data):
        db.session.get(Camera, data["cam"]).recognition_enabled = False
        db.session.commit()
        body = _post(client, "/api/internal/person-session", _session(data["cam"])).get_json()
        assert body["alert_created"] is False and PersonTrackingSession.query.count() == 1

    def test_recognized_session_is_only_recorded(self, client, data):
        body = _post(client, "/api/internal/person-session", _session(
            data["cam"], outcome="recognized", person_type="employee", person_id="emp-1", confidence=0.81,
            usable_faces=5, faces_detected=8, face_status="usable", raise_alert=False)).get_json()
        assert body["alert_created"] is False and Alert.query.count() == 0
        row = PersonTrackingSession.query.one()
        assert row.person_type == "employee" and row.person_id == "emp-1" and row.confidence == pytest.approx(0.81)

    def test_unknown_session_links_its_earlier_alert(self, client, data):
        earlier = _unknown(client, data["cam"], T0, session_id="CAMX-BOOT1-P000009")
        _post(client, "/api/internal/person-session", _session(
            data["cam"], sid="CAMX-BOOT1-P000009", outcome="unknown", usable_faces=4, raise_alert=False))
        assert PersonTrackingSession.query.one().alert_id == earlier["alert_id"]
        alert = db.session.get(Alert, earlier["alert_id"])
        assert alert.to_dict()["tracking"]["outcome"] == "unknown"

    def test_requires_key_and_session_id(self, client, data):
        assert _post(client, "/api/internal/person-session", _session(data["cam"]), key="wrong").status_code == 401
        assert _post(client, "/api/internal/person-session", _session(data["cam"], session_id="")).status_code == 400

    def test_bad_outcome_is_stored_as_uncertain(self, client, data):
        _post(client, "/api/internal/person-session", _session(data["cam"], outcome="weird", raise_alert=False))
        assert PersonTrackingSession.query.one().outcome == "uncertain"


class TestUnknownAlertPerSession:
    def test_two_strangers_in_the_merge_window_get_two_alerts(self, client, data):
        a = _unknown(client, data["cam"], T0, session_id="CAMX-B-P000001")
        b = _unknown(client, data["cam"], T0 + timedelta(seconds=5), session_id="CAMX-B-P000002")
        assert a["alert_created"] and b["alert_created"] and a["alert_id"] != b["alert_id"]

    def test_same_stranger_sent_again_is_a_duplicate(self, client, data):
        a = _unknown(client, data["cam"], T0, session_id="CAMX-B-P000001")
        again = _unknown(client, data["cam"], T0 + timedelta(seconds=1), session_id="CAMX-B-P000001")
        assert again["duplicate"] is True and again["alert_id"] == a["alert_id"]
        assert Alert.query.count() == 1 and FloorLog.query.count() == 1
        assert db.session.get(Alert, a["alert_id"]).sighting_count == 1
        assert Notification.query.count() == 1

    def test_same_session_on_another_camera_is_another_alert(self, client, data):
        _unknown(client, data["cam"], T0, session_id="CAMX-B-P000001")
        _unknown(client, data["cam2"], T0, session_id="CAMX-B-P000001")
        assert Alert.query.count() == 2

    def test_without_session_the_old_merge_still_applies(self, client, data):
        a = _unknown(client, data["cam"], T0)
        b = _unknown(client, data["cam"], T0 + timedelta(seconds=5))
        assert b["alert_created"] is False and b["alert_id"] == a["alert_id"]

    def test_overflow_alert_without_session_merges_into_the_open_alert(self, client, data):
        # beyond the recognizer's per-camera cap strangers come without a session
        _unknown(client, data["cam"], T0)
        _unknown(client, data["cam"], T0 + timedelta(seconds=2), session_id="CAMX-B-P000003")
        overflow = _unknown(client, data["cam"], T0 + timedelta(seconds=4))
        assert overflow["alert_created"] is False
        assert Alert.query.count() == 2


class TestDatabaseUniqueness:
    def test_duplicate_dedup_key_is_rejected(self, app, data):
        for _ in range(2):
            db.session.add(Alert(organization_id=data["org"], camera_id=data["cam"], alert_type="person_no_face",
                                 alert_time=T0, dedup_key="cam:s1:person_no_face", session_id="s1"))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    def test_many_alerts_without_a_key_are_fine(self, app, data):
        for _ in range(3):
            db.session.add(Alert(organization_id=data["org"], camera_id=data["cam"], alert_type="unknown_visitor",
                                 alert_time=T0))
        db.session.commit()
        assert Alert.query.count() == 3

    def test_race_past_the_check_returns_the_stored_alert(self, app, data, monkeypatch):
        cam = db.session.get(Camera, data["cam"])
        first, created = FloorLogService.raise_alert(
            organization_id=data["org"], camera=cam, visitor=None, alert_type="person_no_face",
            reason="no_face_detected", event_time=T0, snapshot=None, session_id="S-RACE")
        db.session.commit()
        assert created is True
        # A second worker that looked before the first one's commit: its check finds nothing
        monkeypatch.setattr(FloorLogService, "_alert_by_key", staticmethod(lambda key: None))
        second, created = FloorLogService.raise_alert(
            organization_id=data["org"], camera=cam, visitor=None, alert_type="person_no_face",
            reason="no_face_detected", event_time=T0 + timedelta(seconds=1), snapshot=None, session_id="S-RACE")
        db.session.commit()
        assert created is False and second.id == first.id
        assert db.session.query(Alert).filter(Alert.dedup_key.isnot(None)).count() == 1


class TestAlertList:
    def test_filter_by_category_and_tracking_in_the_list(self, client, data):
        _post(client, "/api/internal/person-session", _session(data["cam"]))
        _unknown(client, data["cam"], T0, session_id="CAMX-B-P000005")
        no_face = VisitorService.get_visitor_alerts(data["org"], {"alert_type": "person_no_face"})
        assert [a.alert_type for a in no_face] == ["person_no_face"]
        both = VisitorService.get_visitor_alerts(data["org"], {"alert_type": "person_no_face,unknown_visitor"})
        assert len(both) == 2
        assert VisitorService.get_visitor_alerts(data["org"], {"alert_type": ","})  # ignored, not an error

    def test_filter_known_and_unknown_person(self, client, data):
        _post(client, "/api/internal/person-session", _session(data["cam"]))
        known = Alert(organization_id=data["org"], employee_id="00000000-0000-0000-0000-0000000000e1",
                      camera_id=data["cam"], alert_type="blacklist_hit", severity="critical", alert_time=T0)
        db.session.add(known)
        db.session.commit()
        got = VisitorService.get_visitor_alerts(data["org"], {"person": "known"})
        assert [a.id for a in got] == [known.id]
        got = VisitorService.get_visitor_alerts(data["org"], {"person": "unknown"})
        assert [a.alert_type for a in got] == ["person_no_face"]

    def test_list_endpoint_filters_and_shows_tracking(self, app, client, data):
        from flask import g
        from app.extensions import bcrypt
        from app.models import Role, User
        from app.services.auth_service import AuthService

        def forget_user():  # the test app keeps one app context open; each request needs a fresh g
            g.pop("current_user", None)

        app.before_request_funcs.setdefault(None, []).insert(0, forget_user)
        role = Role(name="super_admin", description="super_admin", permissions={})
        db.session.add(role)
        db.session.commit()
        root = User(username="root", email="root@example.com", role_id=role.id, is_active=True,
                    password_hash=bcrypt.generate_password_hash("Password!1").decode("utf-8"))
        db.session.add(root)
        db.session.commit()
        auth = {"Authorization": f"Bearer {AuthService.refresh_token(root.id)['access_token']}"}
        _post(client, "/api/internal/person-session", _session(data["cam"]))
        known = Alert(organization_id=data["org"], employee_id="00000000-0000-0000-0000-0000000000e1",
                      camera_id=data["cam"], alert_type="blacklist_hit", severity="critical", alert_time=T0)
        db.session.add(known)
        db.session.commit()

        def alerts(query):
            res = client.get(f"/api/v2/organizations/{data['org']}/visitors/alerts?status=all&{query}", headers=auth)
            assert res.status_code == 200, res.get_json()
            return res.get_json()["data"]["alerts"]

        assert [a["id"] for a in alerts("person=known")] == [known.id]
        no_face = alerts("alert_type=person_no_face")
        assert len(no_face) == 1
        item = no_face[0]
        assert item["session_id"] == "CAMX-BOOT1-P000001"
        assert item["tracking"]["face_status"] == "never_detected"
        assert item["tracking"]["duration_seconds"] == 6.0
        assert {a["id"] for a in alerts("person=bogus")} == {known.id, item["id"]}  # unknown values ignored
