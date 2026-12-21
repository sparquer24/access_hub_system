"""Offline onboarding rehearsal. Only the demo launcher requests a database snapshot."""
import base64
import os
import sqlite3
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

from flask import g
from PIL import Image, ImageDraw

from app import db
from app.models import (Alert, AttendanceRecord, Camera, Department, Employee,
                        FloorLog, Location, Notification, OrganizationVisitor, Role, User)
from app.models.visitor import VisitorHistoryDetails
from app.services.auth_service import AuthService


def sample_snapshot(number):
    image = Image.new('RGB', (180, 120), '#153453')
    draw = ImageDraw.Draw(image)
    draw.rectangle((65, 9, 115, 91), outline='#51e8cb', width=3)
    draw.text((14, 98), f'SYNTHETIC TRACK {number:02}', fill='white')
    buf = BytesIO()
    image.save(buf, 'JPEG')
    return base64.b64encode(buf.getvalue()).decode('ascii')


def test_demo_onboarding(app, client, setup_test_data, monkeypatch):
    assert str(db.engine.url) == 'sqlite:///:memory:'
    # The test fixture holds one app context across different sign-ins.
    def clear_identity():
        g.pop('current_user', None)

    app.before_request_funcs.setdefault(None, []).insert(0, clear_identity)
    monkeypatch.setenv('INTERNAL_SERVICE_KEY', 'demo-service')
    service = {'X-Service-Key': 'demo-service'}
    root = {'Authorization': 'Bearer ' + setup_test_data['token']}
    setup_test_data['user'].role.permissions = {'*': ['*'], 'organizations': ['create', 'read', 'update']}
    employee = Role(name='employee', description='Employee')
    db.session.add_all([employee, Role(name='org_admin', description='Admin',
                                       permissions={'organizations': ['read']})])
    db.session.commit()

    base = '/api/v2/organizations'
    response = client.post(base, headers=root, json={
        'name': 'Access Hub Demo Lab', 'code': 'DEMO20', 'organization_type': 'office',
        'timezone': 'Asia/Kolkata',
        'admin': {'username': 'demo.admin', 'email': 'demo.admin@example.com'},
    })
    assert response.status_code == 201
    data = response.get_json()['data']
    org = data['id']
    login = client.post('/api/v2/auth/login', json={
        'username': 'demo.admin', 'password': data['admin_account']['temporary_password']})
    assert login.status_code == 200
    body = login.get_json()
    account = body.get('data') or body
    assert account['user']['organization_id'] == org
    admin = {'Authorization': 'Bearer ' + account['access_token']}
    listing = client.get(base, headers=admin).get_json()['data']['items']
    assert [item['id'] for item in listing] == [org]
    assert client.get(base + '/' + setup_test_data['org1'].id, headers=admin).status_code == 403
    assert client.get('/api/stats/overview', headers=admin).status_code == 403

    dept = Department(organization_id=org, name='Engineering', code='ENG', is_active=True)
    gate = Location(organization_id=org, name='Gate', location_type='BOTH', floor='Ground Floor')
    db.session.add_all([dept, gate])
    db.session.flush()
    camera = Camera(organization_id=org, location_id=gate.id, name='Crowd Gate',
                    camera_type='CHECK_IN', source_type='IP_CAMERA', is_active=True,
                    attendance_enabled=True, visitor_tracking_enabled=True, notification_enabled=True,
                    source_config={'high_mount': True, 'crowd_mode': True, 'person_evidence': True})
    db.session.add(camera)
    now = datetime.utcnow()
    employees, visitors = [], []
    for i in range(1, 21):
        user = User(username=f'demo{i}', email=f'demo{i}@example.com', password_hash='unused',
                    organization_id=org, role_id=employee.id, is_active=True)
        guest = OrganizationVisitor(organization_id=org, name=f'Guest {i}', phone=f'+91000000{i:04}')
        db.session.add_all([user, guest])
        db.session.flush()
        staff = Employee(organization_id=org, user_id=user.id, department_id=dept.id,
                         employee_code=f'E{i:03}', full_name=f'Employee {i}', is_active=True)
        visit = VisitorHistoryDetails(
            visitor_id=guest.id, organization_id=org, purpose_of_visit='Meeting',
            allowed_location_id=gate.id, allowed_floor=gate.floor, is_checked_in=True,
            check_in_time=now - timedelta(hours=1), from_date=now.date() - timedelta(days=1),
            to_date=now.date() + timedelta(days=1))
        db.session.add_all([staff, visit])
        db.session.flush()
        employees.append(staff.id)
        visitors.append(guest.id)
    db.session.commit()
    common = dict(organization_id=org, camera_id=camera.id, timestamp=now.isoformat())

    def send(route, **payload):
        result = client.post('/api/internal/' + route, headers=service, json={**common, **payload})
        assert result.status_code == 200, result.get_json()
        return result.get_json()

    for staff_id, guest_id in zip(employees, visitors):
        send('attendance/event', employee_id=staff_id, event_type='CHECK_IN', confidence=0.95)
        send('visitor-alert', visitor_id=guest_id, event_type='authorised')
    logs = FloorLog.query.filter_by(person_type='visitor').all()
    assert len(logs) == 20
    assert {row.visitor_id for row in logs} == set(visitors)

    def anonymous(i):
        return send('visitor-alert', visitor_id='unknown', event_type='person_unverified',
                    track_key=f'track-{i}', snapshot=sample_snapshot(i))['alert_id']

    alerts = [anonymous(i) for i in range(20)]
    assert len(set(alerts)) == 20 and anonymous(0) == alerts[0]
    assert Alert.query.count() == Notification.query.count() == 20
    assert len({row.annotated_image_base64 for row in Alert.query.all()}) == 20
    assert FloorLog.query.filter_by(access_status='unverified').count() == 20
    records = AttendanceRecord.query.all()
    assert len(records) == 20 and {r.employee_id for r in records} == set(employees)

    auth = {'Authorization': 'Bearer ' + AuthService.refresh_token(user.id)['access_token']}
    tasks = '/api/employee/tasks'
    started = client.post(tasks + '/start', headers=auth, json={'task': 'Gate review'}).get_json()
    stopped = client.post(tasks + '/stop', headers=auth, json=started['running']).get_json()
    assert stopped['running'] is None and stopped['recent'][0]['task'] == 'Gate review'
    for active in (False, True):
        assert client.put(base + '/' + org, headers=root, json={'is_active': active}).status_code == 200
        assert client.get(tasks, headers=auth).status_code == (200 if active else 403)

    destination = os.getenv('ACCESS_HUB_DEMO_DIR')
    if destination:
        db.session.remove()
        path = Path(destination) / 'demo.sqlite'
        path.touch(exist_ok=False)
        with db.engine.connect() as source, sqlite3.connect(path) as target:
            source.connection.driver_connection.backup(target)
        target.close()
