"""
Direction-based attendance at physical entrances (services/entrance_service.py,
api/entrances, /api/internal/entrance/crossing).

Covers the acceptance criteria that the backend decides: two opposite-side cameras ->
one attendance event; ENTRY / EXIT from crossings; organizations configured differently
and isolated; stale footage; slightly different capture times; two employees together;
configuration changes not rewriting history; conflicting views -> uncertain.
"""
import time
from datetime import datetime, timedelta

import pytest

from app import db
from app.models import (
    AttendanceRecord, Camera, Department, Employee, Location, Organization, Role, User,
)
from app.models.entrance import CameraEntranceConfig, CameraEntranceConfigHistory, EntranceCrossing
from app.services.auth_service import AuthService
from app.services.entrance_service import EntranceService
from app.utils import crossing_geometry as geo

KEY = "test-service-key"

# A vertical door line in the middle of the frame. inside=+1 is the right-hand side of
# p1 -> p2 (top -> bottom), i.e. the LEFT half of the image (y points down).
LINE_INSIDE_LEFT = {"id": "door", "p1": [0.5, 0.1], "p2": [0.5, 0.9], "inside": 1, "kind": "BOTH"}
LINE_INSIDE_RIGHT = {**LINE_INSIDE_LEFT, "inside": -1}
RIGHT_TO_LEFT = [[0.9, 0.5], [0.8, 0.5], [0.7, 0.5], [0.6, 0.5], [0.45, 0.5], [0.35, 0.5], [0.25, 0.5], [0.15, 0.5]]
LEFT_TO_RIGHT = list(reversed(RIGHT_TO_LEFT))
STANDING = [[0.52, 0.5], [0.49, 0.51], [0.51, 0.49], [0.48, 0.5], [0.52, 0.5], [0.5, 0.5]] * 3
WALK_INSIDE = [[0.3, 0.2], [0.25, 0.4], [0.3, 0.6], [0.2, 0.8], [0.35, 0.7], [0.3, 0.3]]


def _cfg(role="BOTH", line=LINE_INSIDE_LEFT, **extra):
    return {"role": role, "lines": [line], "sensitivity": 0.5, "min_track_confidence": 0.5, **extra}


@pytest.fixture
def w(app, monkeypatch):
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", KEY)
    monkeypatch.delenv("REQUIRE_EVENT_ORGANIZATION", raising=False)
    roles = {
        "org_admin": Role(name="org_admin", permissions={"cameras": ["create", "read", "update", "delete"]}),
        "security": Role(name="security", permissions={"cameras": ["read"]}),
        "employee": Role(name="employee", permissions={}),
    }
    db.session.add_all(roles.values())
    db.session.flush()
    out = {"orgs": {}, "cameras": {}, "employees": {}, "tokens": {}}
    for code in ("A", "B"):
        org = Organization(name=f"Org {code}", code=f"ORG_{code}", organization_type="office",
                           subscription_tier="basic", is_active=True)
        db.session.add(org)
        db.session.flush()
        dept = Department(organization_id=org.id, name="Eng", code="ENG", is_active=True)
        loc = Location(organization_id=org.id, name="Reception", location_type="BOTH", floor="Ground")
        db.session.add_all([dept, loc])
        db.session.flush()
        admin = User(email=f"admin@{code}.test", username=f"admin_{code}", password_hash="x",
                     role_id=roles["org_admin"].id, organization_id=org.id, is_active=True)
        guard = User(email=f"guard@{code}.test", username=f"guard_{code}", password_hash="x",
                     role_id=roles["security"].id, organization_id=org.id, is_active=True)
        db.session.add_all([admin, guard])
        db.session.flush()
        cams = {}
        for name, ctype in (("Main Gate Check-In Cam", "CHECK_IN"), ("Main Gate Check-Out Cam", "CHECK_OUT")):
            cam = Camera(organization_id=org.id, location_id=loc.id, name=name, camera_type=ctype,
                         source_type="IP_CAMERA", source_url=f"rtsp://{code}/{ctype}", is_active=True)
            db.session.add(cam)
            db.session.flush()
            cams[ctype] = cam.id
        emps = []
        for n in (1, 2):
            user = User(email=f"e{n}@{code}.test", username=f"e{n}_{code}", password_hash="x",
                        role_id=roles["employee"].id, organization_id=org.id, is_active=True)
            db.session.add(user)
            db.session.flush()
            emp = Employee(user_id=user.id, organization_id=org.id, department_id=dept.id,
                           employee_code=f"{code}00{n}", full_name=f"Employee {code}{n}", is_active=True)
            db.session.add(emp)
            db.session.flush()
            emps.append(emp.id)
        out["orgs"][code] = org.id
        out["cameras"][code] = cams
        out["employees"][code] = emps
        out["tokens"][code] = AuthService.refresh_token(admin.id)["access_token"]
        out["tokens"][code + "_guard"] = AuthService.refresh_token(guard.id)["access_token"]
    db.session.commit()
    return out


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _api(client, w, org, method, path, token=None, **kwargs):
    token = token or w["tokens"][org]
    return getattr(client, method)(f"/api/v2/organizations/{w['orgs'][org]}{path}", headers=_h(token), **kwargs)


def _setup_entrance(client, w, org, roles):
    """Entrance 'Main Gate' with the two cameras configured, validated and active. roles: {CHECK_IN: cfg, ...}"""
    resp = _api(client, w, org, "post", "/entrances", json={"name": "Main Gate", "hold_seconds": 4,
                                                          "correlation_window_seconds": 10})
    assert resp.status_code == 201, resp.get_json()
    entrance_id = resp.get_json()["data"]["id"]
    for ctype, cfg in roles.items():
        cam = w["cameras"][org][ctype]
        resp = _api(client, w, org, "put", f"/cameras/{cam}/entrance-config",
                    json={"entrance_id": entrance_id, "config": cfg})
        assert resp.status_code == 200, resp.get_json()
        assert resp.get_json()["data"]["status"] == "validation_required"
        samples = _samples_for(cfg)
        resp = _api(client, w, org, "post", f"/cameras/{cam}/entrance-config/validate", json={"samples": samples})
        assert resp.status_code == 200, resp.get_json()
        assert resp.get_json()["data"]["status"] == "configured", resp.get_json()["data"]["config"]["validation_result"]
        resp = _api(client, w, org, "post", f"/cameras/{cam}/entrance-config/activate")
        assert resp.status_code == 200, resp.get_json()
        assert resp.get_json()["data"]["status"] == "active"
    return entrance_id


def _samples_for(cfg):
    norm = geo.normalize_config(cfg)
    inside_left = norm["lines"][0]["inside"] == 1
    entry_path = RIGHT_TO_LEFT if inside_left else LEFT_TO_RIGHT
    exit_path = LEFT_TO_RIGHT if inside_left else RIGHT_TO_LEFT
    samples = [{"expected": "NONE", "points": STANDING}]
    if geo.role_allows(norm["role"], "ENTRY"):
        samples.append({"expected": "ENTRY", "points": entry_path})
    else:
        samples.append({"expected": "NONE", "points": entry_path})
    if geo.role_allows(norm["role"], "EXIT"):
        samples.append({"expected": "EXIT", "points": exit_path})
    else:
        samples.append({"expected": "NONE", "points": exit_path})
    return samples


def _cross(client, w, org, ctype, direction, ts, employee=0, version=None, **extra):
    body = {"camera_id": w["cameras"][org][ctype], "direction": direction, "capture_ts": ts,
            "employee_id": w["employees"][org][employee], "confidence": 0.8, "frame_age_seconds": 0.5,
            "track_id": "7", **extra}
    if version is not None:
        body["config_version"] = version
    return client.post("/api/internal/entrance/crossing", json=body, headers={"X-Service-Key": KEY})


def _finalize(seconds=5):
    return EntranceService.finalize_due(datetime.utcnow() + timedelta(seconds=seconds))


def _records(employee_id):
    return AttendanceRecord.query.filter_by(employee_id=employee_id).all()


def _crossings(org_id):
    return EntranceCrossing.query.filter(EntranceCrossing.organization_id == org_id,
                                         EntranceCrossing.status != "test").all()


BOTH_CAMS = {"CHECK_IN": _cfg("BOTH", LINE_INSIDE_LEFT), "CHECK_OUT": _cfg("BOTH", LINE_INSIDE_RIGHT)}


# ── geometry (criteria 2, 3, 4, 5) ───────────────────────────────────────────

class TestGeometry:
    def test_crossing_into_the_inside_side_is_one_entry(self):
        found = geo.classify_path(geo.normalize_config(_cfg()), RIGHT_TO_LEFT)
        assert [c["direction"] for c in found] == ["ENTRY"]

    def test_crossing_out_is_one_exit(self):
        found = geo.classify_path(geo.normalize_config(_cfg()), LEFT_TO_RIGHT)
        assert [c["direction"] for c in found] == ["EXIT"]

    def test_standing_at_the_entrance_gives_nothing(self):
        assert geo.classify_path(geo.normalize_config(_cfg()), STANDING) == []

    def test_walking_around_inside_gives_nothing(self):
        assert geo.classify_path(geo.normalize_config(_cfg()), WALK_INSIDE) == []

    def test_appearing_inside_and_leaving_the_frame_gives_nothing(self):
        assert geo.classify_path(geo.normalize_config(_cfg()), RIGHT_TO_LEFT[4:]) == []

    def test_single_jitter_frame_does_not_cross(self):
        path = [[0.8, 0.5], [0.7, 0.5], [0.4, 0.5], [0.7, 0.5], [0.8, 0.5]]
        assert geo.classify_path(geo.normalize_config(_cfg()), path) == []

    def test_walking_around_the_end_of_the_line_is_not_a_crossing(self):
        path = [[0.8, 0.5], [0.8, 0.98], [0.5, 0.99], [0.2, 0.98], [0.2, 0.5], [0.2, 0.4]]
        assert geo.classify_path(geo.normalize_config(_cfg()), path) == []

    def test_role_filters_directions(self):
        cfg = geo.normalize_config(_cfg("ENTRY"))
        assert [c["allowed"] for c in geo.classify_path(cfg, LEFT_TO_RIGHT)] == [False]

    def test_zones_only_configuration(self):
        cfg = geo.normalize_config({"role": "BOTH", "lines": [],
                                    "inside_zone": [[0, 0], [0.4, 0], [0.4, 1], [0, 1]],
                                    "outside_zone": [[0.6, 0], [1, 0], [1, 1], [0.6, 1]]})
        assert [c["direction"] for c in geo.classify_path(cfg, RIGHT_TO_LEFT)] == ["ENTRY"]
        assert geo.classify_path(cfg, WALK_INSIDE) == []

    def test_line_needs_zone_agreement_when_zones_are_drawn(self):
        # Inside zone only covers the top half: a crossing at the bottom never reaches "in"
        cfg = geo.normalize_config(_cfg(inside_zone=[[0, 0], [0.5, 0], [0.5, 0.4], [0, 0.4]]))
        bottom = [[x, 0.8] for x, _ in RIGHT_TO_LEFT]
        assert geo.classify_path(cfg, bottom) == []
        top = [[x, 0.2] for x, _ in RIGHT_TO_LEFT]
        assert [c["direction"] for c in geo.classify_path(cfg, top)] == ["ENTRY"]

    def test_invalid_configurations_are_refused(self):
        for bad in ({"role": "SIDEWAYS", "lines": [LINE_INSIDE_LEFT]},
                    {"role": "BOTH", "lines": []},
                    {"role": "BOTH", "lines": [{**LINE_INSIDE_LEFT, "p2": [0.5, 0.11]}]},
                    {"role": "BOTH", "lines": [{**LINE_INSIDE_LEFT, "p1": [1.5, 0.1]}]},
                    {"role": "BOTH", "lines": [LINE_INSIDE_LEFT], "sensitivity": 3}):
            with pytest.raises(geo.ConfigError):
                geo.normalize_config(bad)

    def test_backend_and_recognizer_copies_are_identical(self):
        import pathlib
        here = pathlib.Path(__file__).resolve()
        backend = here.parents[1] / "app" / "utils" / "crossing_geometry.py"
        recognizer = here.parents[3] / "face_recognition_mastercode" / "face-recognizer" / "core" / "crossing_geometry.py"
        if not recognizer.exists():
            pytest.skip("face recognizer sources not present")
        assert backend.read_bytes().replace(b"\r\n", b"\n") == recognizer.read_bytes().replace(b"\r\n", b"\n")


# ── configuration lifecycle (criteria 6, 10) ─────────────────────────────────

class TestConfiguration:
    def test_save_validate_activate_and_history(self, client, w):
        _setup_entrance(client, w, "A", {"CHECK_IN": _cfg()})
        cam = w["cameras"]["A"]["CHECK_IN"]
        actions = [h.action for h in CameraEntranceConfigHistory.query.filter_by(camera_id=cam)
                   .order_by(CameraEntranceConfigHistory.created_at.asc()).all()]
        assert actions == ["saved", "validated", "activated"]

    def test_failed_validation_blocks_activation(self, client, w):
        entrance = _api(client, w, "A", "post", "/entrances", json={"name": "Gate"}).get_json()["data"]["id"]
        cam = w["cameras"]["A"]["CHECK_IN"]
        _api(client, w, "A", "put", f"/cameras/{cam}/entrance-config", json={"entrance_id": entrance, "config": _cfg()})
        # The admin expects ENTRY for a walk the line calls EXIT: the line's inside side is wrong
        resp = _api(client, w, "A", "post", f"/cameras/{cam}/entrance-config/validate",
                    json={"samples": [{"expected": "ENTRY", "points": LEFT_TO_RIGHT},
                                      {"expected": "EXIT", "points": RIGHT_TO_LEFT}]})
        data = resp.get_json()["data"]
        assert data["status"] == "validation_required"
        assert data["config"]["validation_result"]["passed"] is False
        assert _api(client, w, "A", "post", f"/cameras/{cam}/entrance-config/activate").status_code == 409

    def test_validation_must_cover_every_allowed_direction(self, client, w):
        entrance = _api(client, w, "A", "post", "/entrances", json={"name": "Gate"}).get_json()["data"]["id"]
        cam = w["cameras"]["A"]["CHECK_IN"]
        _api(client, w, "A", "put", f"/cameras/{cam}/entrance-config", json={"entrance_id": entrance, "config": _cfg()})
        resp = _api(client, w, "A", "post", f"/cameras/{cam}/entrance-config/validate",
                    json={"samples": [{"expected": "ENTRY", "points": RIGHT_TO_LEFT}]})
        result = resp.get_json()["data"]["config"]["validation_result"]
        assert result["passed"] is False and result["missing_directions"] == ["EXIT"]

    def test_editing_an_active_config_keeps_the_active_version_running(self, client, w):
        _setup_entrance(client, w, "A", {"CHECK_IN": _cfg()})
        cam = w["cameras"]["A"]["CHECK_IN"]
        config = CameraEntranceConfig.query.filter_by(camera_id=cam).first()
        entrance_id = config.entrance_id
        resp = _api(client, w, "A", "put", f"/cameras/{cam}/entrance-config",
                    json={"entrance_id": entrance_id, "config": _cfg(line=LINE_INSIDE_RIGHT)})
        data = resp.get_json()["data"]
        assert data["status"] == "validation_required"
        assert data["config"]["version"] == 2 and data["config"]["active_version"] == 1
        assert data["config"]["active_config"]["lines"][0]["inside"] == 1
        # Saving the same thing again is not a new version
        resp = _api(client, w, "A", "put", f"/cameras/{cam}/entrance-config",
                    json={"entrance_id": entrance_id, "config": _cfg(line=LINE_INSIDE_RIGHT)})
        assert resp.get_json()["data"]["config"]["version"] == 2

    def test_config_change_does_not_rewrite_history(self, client, w):
        _setup_entrance(client, w, "A", {"CHECK_IN": _cfg()})
        cam = w["cameras"]["A"]["CHECK_IN"]
        emp = w["employees"]["A"][0]
        t0 = time.time() - 60
        assert _cross(client, w, "A", "CHECK_IN", "ENTRY", t0, version=1).status_code == 200
        _finalize()
        [record] = _records(emp)
        check_in = record.check_in_time

        # New version: the line now says the other side is inside
        entrance_id = CameraEntranceConfig.query.filter_by(camera_id=cam).first().entrance_id
        _api(client, w, "A", "put", f"/cameras/{cam}/entrance-config",
             json={"entrance_id": entrance_id, "config": _cfg(line=LINE_INSIDE_RIGHT)})
        _api(client, w, "A", "post", f"/cameras/{cam}/entrance-config/validate",
             json={"samples": _samples_for(_cfg(line=LINE_INSIDE_RIGHT))})
        assert _api(client, w, "A", "post", f"/cameras/{cam}/entrance-config/activate").status_code == 200

        # A view still made with version 1 after the change is refused; version 2 is used
        assert _cross(client, w, "A", "CHECK_IN", "EXIT", time.time() - 2, version=1).status_code == 409
        assert _cross(client, w, "A", "CHECK_IN", "EXIT", time.time() - 2, version=2).status_code == 200
        _finalize()
        [record] = _records(emp)
        assert record.check_in_time == check_in  # untouched
        assert record.check_out_time is not None
        versions = sorted(c.config_version for c in _crossings(w["orgs"]["A"]))
        assert versions == [1, 2]

    def test_deactivate_returns_to_label_behaviour(self, client, w):
        _setup_entrance(client, w, "A", {"CHECK_IN": _cfg()})
        cam = w["cameras"]["A"]["CHECK_IN"]
        emp = w["employees"]["A"][0]
        label_event = {"employee_id": emp, "event_type": "CHECK_IN", "camera_id": cam,
                       "timestamp": datetime.utcnow().isoformat()}
        # While active, the camera's label never records attendance
        resp = client.post("/api/internal/attendance/event", json=label_event, headers={"X-Service-Key": KEY})
        assert resp.status_code == 200 and resp.get_json()["attendance_recorded"] is False
        assert _records(emp) == []
        assert _api(client, w, "A", "post", f"/cameras/{cam}/entrance-config/deactivate").status_code == 200
        resp = client.post("/api/internal/attendance/event", json=label_event, headers={"X-Service-Key": KEY})
        assert resp.get_json()["attendance_recorded"] is True

    def test_read_only_role_cannot_change_configuration(self, client, w):
        cam = w["cameras"]["A"]["CHECK_IN"]
        assert _api(client, w, "A", "get", "/entrances/overview", token=w["tokens"]["A_guard"]).status_code == 200
        assert _api(client, w, "A", "post", "/entrances", json={"name": "X"},
                    token=w["tokens"]["A_guard"]).status_code == 403
        assert _api(client, w, "A", "post", f"/cameras/{cam}/entrance-config/activate",
                    token=w["tokens"]["A_guard"]).status_code == 403


# ── tenant isolation (criterion 6) ───────────────────────────────────────────

class TestTenantIsolation:
    def test_org_b_cannot_read_or_change_org_a(self, client, w):
        _setup_entrance(client, w, "A", {"CHECK_IN": _cfg()})
        cam_a = w["cameras"]["A"]["CHECK_IN"]
        b = w["tokens"]["B"]
        assert _api(client, w, "A", "get", "/entrances/overview", token=b).status_code == 403
        assert _api(client, w, "A", "get", f"/cameras/{cam_a}/entrance-config", token=b).status_code == 403
        # Org A's camera through org B's own URL: refused. The org-admin scope
        # (middleware/org_admin.py) answers 403 first; without it the route's own lookup gives 404.
        assert _api(client, w, "B", "get", f"/cameras/{cam_a}/entrance-config").status_code in (403, 404)
        assert _api(client, w, "B", "post", f"/cameras/{cam_a}/entrance-config/deactivate").status_code in (403, 404)
        # ... and org A's configuration is untouched
        assert _api(client, w, "A", "get", f"/cameras/{cam_a}/entrance-config").get_json()["data"]["status"] == "active"

    def test_entrance_of_another_org_cannot_be_used(self, client, w):
        entrance_a = _api(client, w, "A", "post", "/entrances", json={"name": "Gate"}).get_json()["data"]["id"]
        cam_b = w["cameras"]["B"]["CHECK_IN"]
        resp = _api(client, w, "B", "put", f"/cameras/{cam_b}/entrance-config",
                    json={"entrance_id": entrance_a, "config": _cfg()})
        assert resp.status_code == 404

    def test_crossing_for_employee_of_other_org_is_refused(self, client, w):
        _setup_entrance(client, w, "A", {"CHECK_IN": _cfg()})
        body = {"camera_id": w["cameras"]["A"]["CHECK_IN"], "direction": "ENTRY", "capture_ts": time.time(),
                "employee_id": w["employees"]["B"][0]}
        resp = client.post("/api/internal/entrance/crossing", json=body, headers={"X-Service-Key": KEY})
        assert resp.status_code == 403
        assert EntranceCrossing.query.count() == 0

    def test_two_orgs_with_opposite_roles_work_independently(self, client, w):
        # Org A: Check-In cam = ENTRY, Check-Out cam = EXIT. Org B: the same cameras swapped.
        _setup_entrance(client, w, "A", {"CHECK_IN": _cfg("ENTRY"), "CHECK_OUT": _cfg("EXIT")})
        _setup_entrance(client, w, "B", {"CHECK_IN": _cfg("EXIT"), "CHECK_OUT": _cfg("ENTRY")})
        now = time.time() - 30
        # Org A, "Check-In" cam sees an ENTRY: recorded. Org B, "Check-In" cam: ENTRY is not its role.
        assert _cross(client, w, "A", "CHECK_IN", "ENTRY", now).get_json()["outcome"] == "new"
        assert _cross(client, w, "B", "CHECK_IN", "ENTRY", now).get_json().get("ignored") is True
        # Org B, "Check-Out" cam is its ENTRY camera
        assert _cross(client, w, "B", "CHECK_OUT", "ENTRY", now).get_json()["outcome"] == "new"
        _finalize()
        [rec_a] = _records(w["employees"]["A"][0])
        [rec_b] = _records(w["employees"]["B"][0])
        assert rec_a.check_in_time and rec_a.check_out_time is None
        assert rec_b.check_in_time and rec_b.check_out_time is None
        assert {c.organization_id for c in EntranceCrossing.query.all()} == set(w["orgs"].values())


# ── crossings (criteria 1, 4, 5, 7, 8, 9) ────────────────────────────────────

class TestCrossings:
    def test_two_opposite_cameras_one_crossing_one_attendance_event(self, client, w):
        _setup_entrance(client, w, "A", BOTH_CAMS)
        t = time.time() - 20
        r1 = _cross(client, w, "A", "CHECK_IN", "ENTRY", t)
        r2 = _cross(client, w, "A", "CHECK_OUT", "ENTRY", t + 1.4)  # the other camera, slightly later
        assert r1.get_json()["outcome"] == "new" and r2.get_json()["outcome"] == "merged"
        assert _finalize() == 1
        [crossing] = _crossings(w["orgs"]["A"])
        assert crossing.status == "recorded" and len(crossing.observations) == 2
        [record] = _records(w["employees"]["A"][0])
        assert record.check_in_time is not None
        from app.models import PresenceEvent
        assert PresenceEvent.query.filter_by(employee_id=w["employees"]["A"][0]).count() == 1

    def test_late_second_view_after_recording_merges_instead_of_duplicating(self, client, w):
        _setup_entrance(client, w, "A", BOTH_CAMS)
        t = time.time() - 20
        _cross(client, w, "A", "CHECK_IN", "ENTRY", t)
        _finalize()
        # The other camera is behind: its view of the same crossing arrives after it was recorded
        assert _cross(client, w, "A", "CHECK_OUT", "ENTRY", t + 2, frame_age_seconds=12).get_json()["outcome"] == "merged"
        _finalize()
        assert len(_crossings(w["orgs"]["A"])) == 1

    def test_entry_and_exit_events(self, client, w):
        _setup_entrance(client, w, "A", BOTH_CAMS)
        emp = w["employees"]["A"][0]
        t = time.time() - 120
        _cross(client, w, "A", "CHECK_IN", "ENTRY", t, frame_age_seconds=0.4)
        _cross(client, w, "A", "CHECK_OUT", "EXIT", time.time() - 3, frame_age_seconds=0.4)
        # Delay of the first one is ~120 s (arrival - capture) because the test posts it late;
        # within max_delay (300 s) it is recorded, marked delayed.
        _finalize()
        crossings = sorted(_crossings(w["orgs"]["A"]), key=lambda c: c.capture_time)
        assert [c.direction for c in crossings] == ["ENTRY", "EXIT"]
        assert [c.status for c in crossings] == ["recorded", "recorded"]
        assert crossings[0].delayed is True and crossings[1].delayed is False
        [record] = _records(emp)
        assert record.check_in_time is not None and record.check_out_time is not None
        assert record.check_out_time > record.check_in_time

    def test_attendance_uses_capture_time_not_processing_time(self, client, w):
        _setup_entrance(client, w, "A", BOTH_CAMS)
        from app.utils.org_time import utc_to_org_local
        captured = datetime.utcnow() - timedelta(seconds=90)
        ts = (captured - datetime(1970, 1, 1)).total_seconds()
        _cross(client, w, "A", "CHECK_IN", "ENTRY", ts, frame_age_seconds=88)
        _finalize()
        [record] = _records(w["employees"]["A"][0])
        expected = utc_to_org_local(captured, w["orgs"]["A"])
        assert abs((record.check_in_time - expected).total_seconds()) < 1

    def test_stale_footage_is_never_recorded_as_attendance(self, client, w):
        _setup_entrance(client, w, "A", BOTH_CAMS)
        # Camera reports a 546 s frame delay
        _cross(client, w, "A", "CHECK_IN", "ENTRY", time.time() - 546, frame_age_seconds=546)
        _finalize()
        [crossing] = _crossings(w["orgs"]["A"])
        assert crossing.status == "uncertain" and crossing.uncertain_reason == "stale_footage"
        assert _records(w["employees"]["A"][0]) == []

    def test_stale_crossing_can_be_approved_by_an_admin(self, client, w):
        _setup_entrance(client, w, "A", BOTH_CAMS)
        _cross(client, w, "A", "CHECK_IN", "ENTRY", time.time() - 546, frame_age_seconds=546)
        _finalize()
        crossing = _crossings(w["orgs"]["A"])[0]
        resp = _api(client, w, "A", "post", f"/entrance-crossings/{crossing.id}/review",
                    json={"action": "approve", "note": "checked the recording"})
        assert resp.status_code == 200 and resp.get_json()["data"]["status"] == "recorded"
        [record] = _records(w["employees"]["A"][0])
        assert record.check_in_time is not None

    def test_conflicting_directions_from_two_cameras_are_uncertain(self, client, w):
        _setup_entrance(client, w, "A", BOTH_CAMS)
        t = time.time() - 10
        _cross(client, w, "A", "CHECK_IN", "ENTRY", t)
        assert _cross(client, w, "A", "CHECK_OUT", "EXIT", t + 1).get_json()["outcome"] == "conflict"
        _finalize()
        [crossing] = _crossings(w["orgs"]["A"])
        assert crossing.status == "uncertain" and crossing.uncertain_reason == "conflicting_directions"
        assert _records(w["employees"]["A"][0]) == []
        # Dismissed by the admin: nothing recorded
        _api(client, w, "A", "post", f"/entrance-crossings/{crossing.id}/review", json={"action": "dismiss"})
        assert db.session.get(EntranceCrossing, crossing.id).status == "dismissed"

    def test_same_camera_going_back_is_a_new_crossing(self, client, w):
        _setup_entrance(client, w, "A", BOTH_CAMS)
        t = time.time() - 10
        _cross(client, w, "A", "CHECK_IN", "ENTRY", t)
        assert _cross(client, w, "A", "CHECK_IN", "EXIT", t + 3).get_json()["outcome"] == "new"

    def test_two_employees_crossing_together_get_separate_events(self, client, w):
        _setup_entrance(client, w, "A", BOTH_CAMS)
        t = time.time() - 10
        for employee in (0, 1):
            _cross(client, w, "A", "CHECK_IN", "ENTRY", t, employee=employee)
            _cross(client, w, "A", "CHECK_OUT", "ENTRY", t + 0.8, employee=employee)
        _finalize()
        crossings = _crossings(w["orgs"]["A"])
        assert len(crossings) == 2 and {c.status for c in crossings} == {"recorded"}
        for emp in w["employees"]["A"]:
            assert len(_records(emp)) == 1

    def test_views_far_apart_are_separate_crossings(self, client, w):
        _setup_entrance(client, w, "A", BOTH_CAMS)
        t = time.time() - 100
        _cross(client, w, "A", "CHECK_IN", "ENTRY", t)
        assert _cross(client, w, "A", "CHECK_OUT", "ENTRY", t + 30).get_json()["outcome"] == "new"

    def test_held_until_the_window_passes(self, client, w):
        _setup_entrance(client, w, "A", BOTH_CAMS)
        _cross(client, w, "A", "CHECK_IN", "ENTRY", time.time() - 1)
        assert EntranceService.finalize_due(datetime.utcnow()) == 0  # still waiting for the other camera
        assert _records(w["employees"]["A"][0]) == []
        assert _finalize() == 1

    def test_camera_without_config_cannot_post_crossings(self, client, w):
        resp = _cross(client, w, "A", "CHECK_IN", "ENTRY", time.time())
        assert resp.status_code == 409

    def test_unconfigured_camera_keeps_label_attendance(self, client, w):
        emp = w["employees"]["A"][0]
        resp = client.post("/api/internal/attendance/event", headers={"X-Service-Key": KEY}, json={
            "employee_id": emp, "event_type": "CHECK_IN", "camera_id": w["cameras"]["A"]["CHECK_IN"],
            "timestamp": datetime.utcnow().isoformat()})
        assert resp.get_json()["attendance_recorded"] is True


# ── live test of a draft ─────────────────────────────────────────────────────

class TestLiveValidation:
    def test_test_crossings_validate_without_touching_attendance(self, client, w):
        entrance = _api(client, w, "A", "post", "/entrances", json={"name": "Gate"}).get_json()["data"]["id"]
        cam = w["cameras"]["A"]["CHECK_IN"]
        _api(client, w, "A", "put", f"/cameras/{cam}/entrance-config", json={"entrance_id": entrance, "config": _cfg()})
        ids = []
        for direction in ("ENTRY", "EXIT"):
            resp = _cross(client, w, "A", "CHECK_IN", direction, time.time() - 1, test=True, version=1)
            assert resp.status_code == 200 and resp.get_json()["test"] is True
            ids.append(resp.get_json()["crossing_id"])
        listed = _api(client, w, "A", "get", f"/cameras/{cam}/entrance-config/test-crossings").get_json()["data"]
        assert {c["id"] for c in listed} == set(ids)
        resp = _api(client, w, "A", "post", f"/cameras/{cam}/entrance-config/confirm-live-test",
                    json={"crossing_ids": ids})
        assert resp.get_json()["data"]["status"] == "configured"
        assert _records(w["employees"]["A"][0]) == []
        assert _crossings(w["orgs"]["A"]) == []

    def test_live_test_needs_both_directions_for_a_both_camera(self, client, w):
        entrance = _api(client, w, "A", "post", "/entrances", json={"name": "Gate"}).get_json()["data"]["id"]
        cam = w["cameras"]["A"]["CHECK_IN"]
        _api(client, w, "A", "put", f"/cameras/{cam}/entrance-config", json={"entrance_id": entrance, "config": _cfg()})
        cid = _cross(client, w, "A", "CHECK_IN", "ENTRY", time.time() - 1, test=True, version=1).get_json()["crossing_id"]
        resp = _api(client, w, "A", "post", f"/cameras/{cam}/entrance-config/confirm-live-test",
                    json={"crossing_ids": [cid]})
        data = resp.get_json()["data"]
        assert data["status"] == "validation_required"
        assert data["config"]["validation_result"]["missing_directions"] == ["EXIT"]


class TestOverview:
    def test_overview_lists_cameras_with_status(self, client, w):
        _setup_entrance(client, w, "A", {"CHECK_IN": _cfg()})
        data = _api(client, w, "A", "get", "/entrances/overview").get_json()["data"]
        [entrance] = data["entrances"]
        [item] = entrance["cameras"]
        assert item["camera"]["id"] == w["cameras"]["A"]["CHECK_IN"]
        assert item["display_status"] in ("active", "camera_unavailable")
        assert [c["camera"]["id"] for c in data["unassigned_cameras"]] == [w["cameras"]["A"]["CHECK_OUT"]]
