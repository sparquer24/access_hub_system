"""
Organization scoping of the camera pipeline's internal API (/api/internal/*) and of
face enrollment: a camera may only record attendance / alerts for its own organization.
"""
import json
from unittest.mock import patch

import pytest

from app import db
from app.models import (
    AttendanceRecord, Camera, Department, Employee, Location, Organization, OrganizationVisitor, Role, User,
)

KEY = "test-service-key"


@pytest.fixture
def data(app, monkeypatch):
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", KEY)
    monkeypatch.delenv("REQUIRE_EVENT_ORGANIZATION", raising=False)

    role = Role(name="employee", description="Employee")
    db.session.add(role)
    db.session.flush()

    orgs, employees, cameras = {}, {}, {}
    for code in ("A", "B"):
        org = Organization(name=f"Org {code}", code=f"ORG_{code}", organization_type="office",
                           subscription_tier="basic", is_active=True)
        db.session.add(org)
        db.session.flush()
        dept = Department(organization_id=org.id, name="Engineering", code="ENG", is_active=True)
        location = Location(organization_id=org.id, name="Main Gate", location_type="BOTH", floor="Ground Floor")
        db.session.add_all([dept, location])
        db.session.flush()
        user = User(email=f"emp@{code}.test", username=f"emp_{code}", password_hash="x", role_id=role.id,
                    organization_id=org.id, is_active=True)
        db.session.add(user)
        db.session.flush()
        employee = Employee(user_id=user.id, organization_id=org.id, department_id=dept.id,
                            employee_code=f"{code}001", full_name=f"Employee {code}", is_active=True)
        camera = Camera(organization_id=org.id, location_id=location.id, name="Gate In", camera_type="CHECK_IN",
                        source_type="IP_CAMERA", source_url=f"rtsp://{code}/in", is_active=True)
        db.session.add_all([employee, camera])
        db.session.flush()
        orgs[code], employees[code], cameras[code] = org, employee, camera

    no_attendance = Camera(organization_id=orgs["A"].id, location_id=cameras["A"].location_id, name="Lobby CCTV",
                           camera_type="CCTV", source_type="IP_CAMERA", attendance_enabled=False, is_active=True)
    inactive = Camera(organization_id=orgs["A"].id, location_id=cameras["A"].location_id, name="Old Gate",
                      camera_type="CHECK_IN", source_type="IP_CAMERA", is_active=False)
    visitor = OrganizationVisitor(organization_id=orgs["B"].id, name="Visitor B", phone="+910000000000")
    db.session.add_all([no_attendance, inactive, visitor])
    db.session.commit()

    return {
        "orgs": {k: v.id for k, v in orgs.items()},
        "employees": {k: v.id for k, v in employees.items()},
        "cameras": {k: v.id for k, v in cameras.items()},
        "no_attendance_camera": no_attendance.id,
        "inactive_camera": inactive.id,
        "visitor_b": visitor.id,
    }


def _event(client, key=KEY, **payload):
    body = {"event_type": "CHECK_IN", "timestamp": "2026-11-03T04:00:00", **payload}
    return client.post("/api/internal/attendance/event", json=body, headers={"X-Service-Key": key})


def _records(employee_id):
    return AttendanceRecord.query.filter_by(employee_id=employee_id).all()


class TestAttendanceEventScope:
    def test_camera_of_same_org_records_attendance_with_camera(self, client, data):
        resp = _event(client, employee_id=data["employees"]["A"], camera_id=data["cameras"]["A"])
        assert resp.status_code == 200
        [record] = _records(data["employees"]["A"])
        assert record.camera_id == data["cameras"]["A"]
        assert record.organization_id == data["orgs"]["A"]

    def test_camera_of_other_org_is_rejected(self, client, data):
        resp = _event(client, employee_id=data["employees"]["B"], camera_id=data["cameras"]["A"])
        assert resp.status_code == 403
        assert _records(data["employees"]["B"]) == []

    def test_organization_only_scope_is_enforced(self, client, data):
        resp = _event(client, employee_id=data["employees"]["B"], organization_id=data["orgs"]["A"])
        assert resp.status_code == 403
        assert _event(client, employee_id=data["employees"]["A"], organization_id=data["orgs"]["A"]).status_code == 200

    def test_organization_must_match_camera(self, client, data):
        resp = _event(client, employee_id=data["employees"]["A"], camera_id=data["cameras"]["A"],
                      organization_id=data["orgs"]["B"])
        assert resp.status_code == 403

    def test_unknown_camera_is_rejected(self, client, data):
        resp = _event(client, employee_id=data["employees"]["A"], camera_id="no-such-camera")
        assert resp.status_code == 404

    def test_inactive_camera_is_rejected(self, client, data):
        resp = _event(client, employee_id=data["employees"]["A"], camera_id=data["inactive_camera"])
        assert resp.status_code == 404

    def test_camera_with_attendance_disabled_is_rejected(self, client, data):
        resp = _event(client, employee_id=data["employees"]["A"], camera_id=data["no_attendance_camera"])
        assert resp.status_code == 409
        assert _records(data["employees"]["A"]) == []

    def test_unscoped_legacy_event_still_accepted(self, client, data):
        assert _event(client, employee_id=data["employees"]["B"]).status_code == 200

    def test_unscoped_event_rejected_when_scope_required(self, client, data, monkeypatch):
        monkeypatch.setenv("REQUIRE_EVENT_ORGANIZATION", "true")
        assert _event(client, employee_id=data["employees"]["B"]).status_code == 400

    def test_wrong_service_key_is_rejected(self, client, data):
        assert _event(client, key="wrong", employee_id=data["employees"]["A"]).status_code == 401


class TestVisitorAlertScope:
    def test_visitor_of_other_org_is_rejected(self, client, data):
        resp = client.post("/api/internal/visitor-alert", headers={"X-Service-Key": KEY}, json={
            "visitor_id": data["visitor_b"], "event_type": "authorised", "camera_id": data["cameras"]["A"],
        })
        assert resp.status_code == 403


class TestCameraConfig:
    def test_active_cameras_include_pipeline_config(self, client, data):
        resp = client.get("/api/internal/cameras/active", headers={"X-Service-Key": KEY})
        assert resp.status_code == 200
        cameras = {c["id"]: c for c in json.loads(resp.data)["data"]}
        assert data["inactive_camera"] not in cameras
        camera = cameras[data["cameras"]["A"]]
        assert camera["organization_id"] == data["orgs"]["A"]
        assert camera["camera_type"] == "CHECK_IN"
        assert camera["floor"] == "Ground Floor"
        assert camera["source_url"] == "rtsp://A/in"

    def test_active_cameras_filtered_by_organization(self, client, data):
        resp = client.get(f"/api/internal/cameras/active?organization_id={data['orgs']['B']}",
                          headers={"X-Service-Key": KEY})
        assert [c["id"] for c in json.loads(resp.data)["data"]] == [data["cameras"]["B"]]

    def test_camera_by_id(self, client, data):
        resp = client.get(f"/api/internal/cameras/{data['cameras']['B']}", headers={"X-Service-Key": KEY})
        assert json.loads(resp.data)["data"]["organization_id"] == data["orgs"]["B"]

    def test_camera_by_name_returns_organization(self, client, data):
        resp = client.get(f"/api/internal/cameras/by-name?name=Gate%20In&organization_id={data['orgs']['A']}",
                          headers={"X-Service-Key": KEY})
        assert json.loads(resp.data)["data"]["id"] == data["cameras"]["A"]

    def test_camera_endpoints_require_service_key(self, client, data):
        assert client.get("/api/internal/cameras/active").status_code == 401


class TestEnrollmentScope:
    def test_employee_enrollment_stored_with_their_organization(self, client, data):
        with patch("app.api.embedding_gen.routes._start") as start:
            resp = client.post("/api/v1/face/enroll", json={"entity_id": data["employees"]["B"], "img_b64": "abc"})
        assert resp.status_code == 202
        assert start.call_args.args[-1] == data["orgs"]["B"]

    def test_visitor_enrollment_stored_with_their_organization(self, client, data):
        with patch("app.api.embedding_gen.routes._start") as start:
            resp = client.post("/api/v1/face/enroll_VMS", json={"entity_id": data["visitor_b"], "img_b64": "abc"})
        assert resp.status_code == 202
        assert start.call_args.args[-1] == data["orgs"]["B"]

    def test_unknown_employee_is_not_enrolled(self, client, data):
        with patch("app.api.embedding_gen.routes._start") as start:
            resp = client.post("/api/v1/face/enroll", json={"entity_id": "nobody", "img_b64": "abc"})
        assert resp.status_code == 404
        start.assert_not_called()
