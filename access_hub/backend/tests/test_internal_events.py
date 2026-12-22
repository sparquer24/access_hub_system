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


def test_person_evidence_and_anonymous_crowd_keep_distinct_photos(client, data):
    import base64
    from app.models import Alert, Notification, FloorLog
    camera = db.session.get(Camera, data['cameras']['A'])
    camera.source_config = {'person_evidence': True}
    camera.notification_enabled = True
    db.session.commit()
    def send(i):
        return client.post('/api/internal/visitor-alert', headers={'X-Service-Key': KEY}, json={
            'camera_id': camera.id, 'visitor_id': 'unknown', 'track_key': f'person-{i}',
            'event_type': 'person_unverified' if i % 2 else 'unauthorized',
            'snapshot': base64.b64encode(b'\xff\xd8' + bytes([i]) + b'\xff\xd9').decode('ascii'),
            'timestamp': '2026-11-03T04:00:00',
        }).get_json()
    events = [send(i) for i in range(20)]
    assert len({e['alert_id'] for e in events}) == 20
    assert send(1)['alert_id'] == events[1]['alert_id']
    assert Alert.query.count() == Notification.query.count() == 20
    assert FloorLog.query.filter_by(access_status='unverified').count() == 10
    assert len({row.annotated_image_base64 for row in Alert.query.all()}) == 20
    assert not AttendanceRecord.query.count()


def _employee_headers(data, code='A'):
    from app.services.auth_service import AuthService
    user_id = db.session.get(Employee, data['employees'][code]).user_id
    return {'Authorization': 'Bearer ' + AuthService.refresh_token(user_id)['access_token']}


def test_disable_stops_sessions_and_cameras_without_losing_settings(client, data):
    from app.services.organization_service import OrganizationService
    from app.models import TaskSession
    from app.utils.modules import org_modules
    from app.events.socket_auth import assert_socket_org_access
    from app.services.auth_service import AuthService
    from app.utils.exceptions import AuthenticationError
    headers = _employee_headers(data)
    org_id = data['orgs']['A']
    user = db.session.get(Employee, data['employees']['A']).user
    assert client.post('/api/employee/tasks/start', json={'task': 'Review'}, headers=headers).status_code == 200
    org = OrganizationService.update_organization(org_id, {'is_active': False})
    assert TaskSession.query.one().stopped_at
    assert not any(org_modules(org).values())
    assert client.get('/api/employee/tasks', headers=headers).status_code == 403
    with pytest.raises(AuthenticationError):
        AuthService.refresh_token(user.id)
    with pytest.raises(PermissionError):
        assert_socket_org_access(user, org_id)
    cameras = client.get('/api/internal/cameras/active', headers={'X-Service-Key': KEY}).get_json()['data']
    assert {c['organization_id'] for c in cameras} == {data['orgs']['B']}
    for scope in ({'camera_id': data['cameras']['A']}, {'organization_id': org_id}, {}):
        assert _event(client, employee_id=data['employees']['A'], **scope).status_code == 403
    assert not _records(data['employees']['A'])
    OrganizationService.update_organization(org_id, {'is_active': True})
    assert client.get('/api/employee/tasks', headers=headers).status_code == 200
    assert db.session.get(Camera, data['cameras']['A']).is_active
    assert not db.session.get(Camera, data['inactive_camera']).is_active


def test_timer_ownership_and_duplicate_requests(client, data):
    headers = _employee_headers(data)
    url = '/api/employee/tasks'
    assert client.post(url + '/start', json={'task': '  '}, headers=headers).status_code == 400
    started = client.post(url + '/start', json={'task': ' Research '}, headers=headers).get_json()['running']
    assert started['task'] == 'Research'
    assert client.get(url, headers=headers).get_json()['running']['id'] == started['id']
    assert client.post(url + '/start', json={'task': 'Call'}, headers=headers).status_code == 409
    assert client.post(url + '/stop', json=started, headers=_employee_headers(data, 'B')).status_code == 409
    result = client.post(url + '/stop', json=started, headers=headers).get_json()
    assert result['running'] is None and result['recent'][0]['task'] == 'Research'
    assert client.post(url + '/stop', json=started, headers=headers).status_code == 409


def test_task_report_clips_to_local_month_and_excludes_open_time(client, data, monkeypatch):
    from datetime import date, datetime
    from app.models import TaskSession
    from app.services import task_service
    org_id = data['orgs']['A']
    db.session.get(Organization, org_id).timezone = 'Asia/Kolkata'
    emp = db.session.get(Employee, data['employees']['A'])
    monkeypatch.setattr(task_service, 'org_today', lambda org: date(2026, 12, 9))
    for start, stop in [(17, 19), (20, 21), (22, None)]:
        db.session.add(TaskSession(organization_id=org_id, employee_id=emp.id, task='Review',
                                   started_at=datetime(2026, 11, 30, start),
                                   stopped_at=datetime(2026, 11, 30, stop) if stop else None))
    db.session.commit()
    assert task_service.task_report(org_id, 'another-department', 'this_month')['rows'] == []
    assert task_service.task_report(org_id, emp.department_id, 'last_month')['seconds'] == 5400
    emp.user.role = Role(name='manager', description='Manager')
    db.session.commit()
    report = client.get('/api/v2/manager/reports/tasks', headers=_employee_headers(data)).get_json()
    assert report['seconds'] == 5400
    assert report['rows'][0]['sessions'] == 2 and report['rows'][0]['running']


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

    def test_camera_with_attendance_disabled_only_logs_sighting(self, client, data):
        resp = _event(client, employee_id=data["employees"]["A"], camera_id=data["no_attendance_camera"])
        assert resp.status_code == 200
        result = resp.get_json()
        assert result["floor_log_id"]
        assert result["attendance_recorded"] is False
        assert result["attendance_skipped"] == "attendance is disabled for this camera"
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
    @pytest.fixture
    def enrollment_admin(self, data):
        from app.services.auth_service import AuthService
        role = Role(name="org_admin", description="Admin",
                    permissions={"employees": ["update"], "visitors": ["update"]})
        db.session.add(role)
        db.session.flush()
        admin = User(username="enroller", email="enroller@example.com", password_hash="unused",
                     role_id=role.id, organization_id=data["orgs"]["B"], is_active=True)
        db.session.add(admin)
        db.session.commit()
        return {"Authorization": "Bearer " + AuthService.refresh_token(admin.id)["access_token"]}

    def test_enrollment_requires_same_organization(self, client, data, enrollment_admin):
        with patch("app.api.embedding_gen.routes._start") as start:
            payload = {"entity_id": data["employees"]["A"], "img_b64": "abc"}
            assert client.post("/api/v1/face/enroll", json=payload).status_code == 401
            # The tenant filter hides the employee before the enrollment handler can load it.
            response = client.post("/api/v1/face/enroll", headers=enrollment_admin, json=payload)
            assert response.status_code == 404
        start.assert_not_called()

    def test_employee_enrollment_stored_with_their_organization(self, client, data, enrollment_admin):
        with patch("app.api.embedding_gen.routes._start") as start:
            resp = client.post("/api/v1/face/enroll", headers=enrollment_admin,
                               json={"entity_id": data["employees"]["B"], "img_b64": "abc"})
        assert resp.status_code == 202
        assert start.call_args.args[-1] == data["orgs"]["B"]

    def test_visitor_enrollment_stored_with_their_organization(self, client, data, enrollment_admin):
        with patch("app.api.embedding_gen.routes._start") as start:
            resp = client.post("/api/v1/face/enroll_VMS", headers=enrollment_admin,
                               json={"entity_id": data["visitor_b"], "img_b64": "abc"})
        assert resp.status_code == 202
        assert start.call_args.args[-1] == data["orgs"]["B"]

    def test_unknown_employee_is_not_enrolled(self, client, data, enrollment_admin):
        with patch("app.api.embedding_gen.routes._start") as start:
            resp = client.post("/api/v1/face/enroll", headers=enrollment_admin,
                               json={"entity_id": "nobody", "img_b64": "abc"})
        assert resp.status_code == 404
        start.assert_not_called()
