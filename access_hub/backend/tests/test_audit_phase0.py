"""
Audit Phase 0 fixes (docs/accesshub-audit, 2026-12-23):

- SEC-01 / SEC-02: statistics are scoped to the caller's organization and permission;
  platform-wide totals are for super admins only.
- SEC-03: the employee role reads only its own attendance.
- ATT-06: a web check-in never stores the browser's face-match / liveness claims.
- ATT-04: camera events processed out of order give the same work hours.
- SEC-05: repeated wrong passwords lock the account for a while.
- ALR-01: non-critical alert notifications are capped per organization per hour.
"""
from datetime import datetime, time

import pytest

# The backend starts a Postgres LISTEN thread once per process; on the tests' shared
# in-memory SQLite connection it fails every 2 s and its rollback can discard a test's
# rows, so it is kept from starting in this module.
import app.events.db_realtime as _db_realtime
_db_realtime._listener_started = True

from app import db
from app.extensions import bcrypt
from app.models import (Alert, AttendanceRecord, Camera, Department, Employee, Location,
                        Notification, Organization, Role, Shift, User)
from app.services.attendance_event_service import AttendanceEventService
from app.services.auth_service import AuthService
from app.services.floor_log_service import FloorLogService
from app.utils import login_guard


def _auth(user):
    return {'Authorization': f"Bearer {AuthService.refresh_token(user.id)['access_token']}"}


@pytest.fixture
def world(app):
    perms = {
        'super_admin': {'*': ['*']},
        'employee': {'attendance': ['create', 'read'], 'leaves': ['create', 'read'], 'profile': ['read', 'update']},
        'manager': {'attendance': ['read', 'update', 'approve'], 'analytics': ['read'], 'employees': ['read']},
    }
    roles = {}
    for name, p in perms.items():
        roles[name] = Role(name=name, description=name, permissions=p)
        db.session.add(roles[name])
    db.session.flush()
    out = {'roles': roles}

    def make_user(username, role, org):
        user = User(username=username, email=f'{username}@example.test',
                    password_hash=bcrypt.generate_password_hash('Password!1').decode(),
                    role_id=roles[role].id, organization_id=org.id if org else None, is_active=True)
        db.session.add(user)
        db.session.flush()
        return user

    out['super'] = make_user('root', 'super_admin', None)
    for code in ('A', 'B'):
        org = Organization(name=f'Org {code}', code=f'ORG_{code}', organization_type='office',
                           is_active=True, timezone='UTC')
        db.session.add(org)
        db.session.flush()
        dept = Department(organization_id=org.id, name='Eng', code='ENG', is_active=True)
        loc = Location(organization_id=org.id, name='Main Gate', location_type='BOTH', floor='G')
        db.session.add_all([dept, loc])
        db.session.flush()
        shift = Shift(organization_id=org.id, name='Day', start_time=time(9, 0), end_time=time(18, 0),
                      grace_period_minutes=15)
        db.session.add(shift)
        db.session.flush()
        people = []
        for n in range(2):
            user = make_user(f'emp{n}_{code}', 'employee', org)
            emp = Employee(user_id=user.id, organization_id=org.id, department_id=dept.id,
                           employee_code=f'{code}{n}', full_name=f'Person {code}{n}', is_active=True,
                           shift_id=shift.id)
            db.session.add(emp)
            people.append((user, emp))
        manager = make_user(f'mgr_{code}', 'manager', org)
        cam_in = Camera(organization_id=org.id, location_id=loc.id, name='Gate In', camera_type='CHECK_IN',
                        source_type='IP_CAMERA', is_active=True)
        cam_out = Camera(organization_id=org.id, location_id=loc.id, name='Gate Out', camera_type='CHECK_OUT',
                         source_type='IP_CAMERA', is_active=True)
        db.session.add_all([cam_in, cam_out])
        db.session.commit()
        out[code] = {'org': org, 'people': people, 'manager': manager, 'in': cam_in, 'out': cam_out}
    return out


# ── SEC-01 / SEC-02: statistics ──────────────────────────────────────────────

@pytest.mark.parametrize('path', ['/api/analytics/attendance', '/api/stats/organization-analytics'])
def test_employee_cannot_read_organization_analytics(client, world, path):
    employee = world['A']['people'][0][0]
    for org in (world['A']['org'], world['B']['org']):
        resp = client.get(path, query_string={'organization_id': org.id}, headers=_auth(employee))
        assert resp.status_code == 403


@pytest.mark.parametrize('path', ['/api/analytics/attendance', '/api/stats/organization-analytics'])
def test_manager_reads_own_organization_only(client, world, path):
    manager = world['A']['manager']
    own = client.get(path, query_string={'organization_id': world['A']['org'].id}, headers=_auth(manager))
    assert own.status_code == 200
    other = client.get(path, query_string={'organization_id': world['B']['org'].id}, headers=_auth(manager))
    assert other.status_code == 403
    # Without a parameter a manager gets their own organization, never the overall view.
    if path.endswith('organization-analytics'):
        default = client.get(path, headers=_auth(manager))
        assert default.status_code == 200
        assert default.get_json().get('organization_id') == world['A']['org'].id


def test_super_admin_reads_any_organization_and_overall(client, world):
    root = world['super']
    resp = client.get('/api/analytics/attendance', query_string={'organization_id': world['B']['org'].id},
                      headers=_auth(root))
    assert resp.status_code == 200
    overall = client.get('/api/stats/organization-analytics', headers=_auth(root))
    assert overall.status_code == 200 and overall.get_json().get('scope') == 'overall'


@pytest.mark.parametrize('path', ['/api/stats/overview', '/api/stats/visitors/count'])
def test_platform_totals_for_super_admin_only(client, world, path):
    assert client.get(path, headers=_auth(world['A']['people'][0][0])).status_code == 403
    assert client.get(path, headers=_auth(world['A']['manager'])).status_code == 403
    assert client.get(path, headers=_auth(world['super'])).status_code == 200


# ── SEC-03: own attendance only ──────────────────────────────────────────────

def _camera_day(org, emp, day):
    for hh, kind, cam in ((9, 'CHECK_IN', org['in']), (18, 'CHECK_OUT', org['out'])):
        AttendanceEventService.apply_camera_event(emp, cam, kind, day.replace(hour=hh))
    db.session.commit()


def test_employee_lists_only_own_attendance(client, world):
    a = world['A']
    (me_user, me), (_, colleague) = a['people']
    _camera_day(a, me, datetime(2026, 12, 21))
    _camera_day(a, colleague, datetime(2026, 12, 21))

    resp = client.get('/api/v2/attendance', headers=_auth(me_user))
    assert resp.status_code == 200
    data = resp.get_json()['data']
    items = data.get('items', data) if isinstance(data, dict) else data
    assert {row['employee_id'] for row in items} == {me.id}

    asked = client.get('/api/v2/attendance', query_string={'employee_id': colleague.id}, headers=_auth(me_user))
    assert asked.status_code == 403

    theirs = AttendanceRecord.query.filter_by(employee_id=colleague.id).first()
    assert client.get(f'/api/v2/attendance/{theirs.id}', headers=_auth(me_user)).status_code == 403
    assert client.get(f'/api/v2/attendance/{theirs.id}/events', headers=_auth(me_user)).status_code == 403
    mine = AttendanceRecord.query.filter_by(employee_id=me.id).first()
    assert client.get(f'/api/v2/attendance/{mine.id}', headers=_auth(me_user)).status_code == 200


def test_manager_still_lists_whole_organization(client, world):
    a = world['A']
    for _, emp in a['people']:
        _camera_day(a, emp, datetime(2026, 12, 21))
    resp = client.get('/api/v2/attendance', headers=_auth(a['manager']))
    assert resp.status_code == 200
    data = resp.get_json()['data']
    items = data.get('items', data) if isinstance(data, dict) else data
    assert len({row['employee_id'] for row in items}) == 2


def test_employee_refused_organization_summary(client, world):
    me_user = world['A']['people'][0][0]
    resp = client.get('/api/v2/attendance/employee-summary',
                      query_string={'start_date': '2026-12-01', 'end_date': '2026-12-31'}, headers=_auth(me_user))
    assert resp.status_code == 403


# ── ATT-06: web check-in is never face-verified ──────────────────────────────

def test_web_check_in_ignores_face_match_claims(client, world):
    me_user, me = world['A']['people'][0]
    resp = client.post('/api/v2/attendance/check-in', headers=_auth(me_user), json={
        'employee_id': me.id, 'face_match_confidence': 0.98, 'liveness_verified': True,
        'device_info': {'source': 'web'},
    })
    assert resp.status_code in (200, 201), resp.get_json()
    record = AttendanceRecord.query.filter_by(employee_id=me.id).first()
    assert record.face_match_confidence is None
    assert record.liveness_verified is False


# ── ATT-04: order-independent camera events ─────────────────────────────────

@pytest.mark.parametrize('order', ['in_first', 'out_first'])
def test_work_hours_same_in_any_order(world, order):
    a = world['A']
    _, emp = a['people'][0]
    day = datetime(2026, 12, 21)
    events = [('CHECK_IN', a['in'], day.replace(hour=9)), ('CHECK_OUT', a['out'], day.replace(hour=18))]
    if order == 'out_first':
        events.reverse()
    for kind, cam, when in events:
        AttendanceEventService.apply_camera_event(emp, cam, kind, when)
        db.session.commit()
    record = AttendanceRecord.query.filter_by(employee_id=emp.id).one()
    assert record.work_hours == 9.0


def test_delayed_earlier_check_in_wins(world):
    a = world['A']
    _, emp = a['people'][0]
    day = datetime(2026, 12, 21)
    for kind, cam, hh in (('CHECK_IN', a['in'], 10), ('CHECK_OUT', a['out'], 18), ('CHECK_IN', a['in'], 9)):
        AttendanceEventService.apply_camera_event(emp, cam, kind, day.replace(hour=hh))
        db.session.commit()
    record = AttendanceRecord.query.filter_by(employee_id=emp.id).one()
    assert record.check_in_time.hour == 9 and record.work_hours == 9.0


def test_check_out_before_check_in_keeps_hours_unset(world):
    """An exit earlier than the entry (clock skew, wrong camera) must not give negative hours."""
    a = world['A']
    _, emp = a['people'][0]
    day = datetime(2026, 12, 21)
    AttendanceEventService.apply_camera_event(emp, a['out'], 'CHECK_OUT', day.replace(hour=8))
    AttendanceEventService.apply_camera_event(emp, a['in'], 'CHECK_IN', day.replace(hour=9))
    db.session.commit()
    record = AttendanceRecord.query.filter_by(employee_id=emp.id).one()
    assert not record.work_hours or record.work_hours > 0


# ── SEC-05: failed-login lockout ─────────────────────────────────────────────

def test_login_locks_after_repeated_failures(app, client, world):
    app.config.update(RATE_LIMIT_IN_TESTS=True, LOGIN_MAX_FAILURES=3, LOGIN_LOCKOUT_SECONDS=600)
    account = 'emp1_B'
    with app.app_context():
        login_guard.clear(account)
    try:
        for _ in range(3):
            bad = client.post('/api/v2/auth/login', json={'username': account, 'password': 'wrong'})
            assert bad.status_code == 401
        locked = client.post('/api/v2/auth/login', json={'username': account, 'password': 'Password!1'})
        assert locked.status_code == 429
        # Another account is unaffected.
        other = client.post('/api/v2/auth/login', json={'username': 'emp0_B', 'password': 'Password!1'})
        assert other.status_code == 200
    finally:
        with app.app_context():
            login_guard.clear(account)
            login_guard.clear('emp0_B')


def test_successful_login_resets_failures(app, client, world):
    app.config.update(RATE_LIMIT_IN_TESTS=True, LOGIN_MAX_FAILURES=3, LOGIN_LOCKOUT_SECONDS=600)
    account = 'emp1_A'
    with app.app_context():
        login_guard.clear(account)
    try:
        for _ in range(2):
            client.post('/api/v2/auth/login', json={'username': account, 'password': 'wrong'})
        assert client.post('/api/v2/auth/login', json={'username': account, 'password': 'Password!1'}).status_code == 200
        for _ in range(2):
            client.post('/api/v2/auth/login', json={'username': account, 'password': 'wrong'})
        assert client.post('/api/v2/auth/login', json={'username': account, 'password': 'Password!1'}).status_code == 200
    finally:
        with app.app_context():
            login_guard.clear(account)


# ── ALR-01: alert notifications ──────────────────────────────────────────────

def _alert(org, cam, severity):
    alert = Alert(organization_id=org.id, camera_id=cam.id, alert_type='unknown_visitor',
                  reason='unknown_person', severity=severity, alert_time=datetime.utcnow())
    db.session.add(alert)
    db.session.commit()
    return alert


def _alert_notifications(org):
    return Notification.query.filter_by(organization_id=org.id).count()


def test_info_and_warning_alerts_notify_under_the_cap(world):
    a = world['A']
    FloorLogService.notify_alert(_alert(a['org'], a['in'], 'info'))
    FloorLogService.notify_alert(_alert(a['org'], a['in'], 'warning'))
    db.session.commit()
    assert _alert_notifications(a['org']) == 2


def test_notifications_capped_per_hour_critical_always_sent(app, world):
    app.config['ALERT_NOTIFY_MAX_PER_HOUR'] = 3
    b = world['B']
    for severity in ('info', 'warning', 'warning', 'info', 'warning', 'warning'):
        FloorLogService.notify_alert(_alert(b['org'], b['in'], severity))
    db.session.commit()
    titles = [n.title for n in Notification.query.filter_by(organization_id=b['org'].id).all()]
    assert len(titles) == 4                       # 3 alerts + one "paused" notice
    assert sum('paused' in t for t in titles) == 1
    FloorLogService.notify_alert(_alert(b['org'], b['in'], 'critical'))
    db.session.commit()
    assert _alert_notifications(b['org']) == 5
