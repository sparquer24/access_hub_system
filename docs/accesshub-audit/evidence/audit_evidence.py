"""
AUDIT EVIDENCE TESTS (2026-12-23) - not part of the repository.

Each test runs the real backend code against an in-memory SQLite database (the
backend's own test fixtures) and records what the code ACTUALLY does for one audit
scenario. A passing test means the behaviour described in its docstring was observed.

The file name does not start with test_, so a normal pytest run never collects it. Run it
explicitly from the repository root (any Python environment with the backend's requirements):

    cd access_hub/backend
    python -m pytest ../../docs/accesshub-audit/evidence/audit_evidence.py -q -s -p no:cacheprovider

It loads the backend's own test fixtures (access_hub/backend/tests/conftest.py: in-memory
SQLite, no Redis, no network) and touches no real database.

These tests describe the code as audited (commit 67ad7a5). After the Phase 0 fixes
(branch fix/audit-phase-0), the tests for fixed findings fail by design:
test_late_arriving_checkout_leaves_work_hours_zero (ATT-04) and the four access tests
(SEC-01, SEC-02, SEC-03). Their corrected behaviour is covered by
access_hub/backend/tests/test_audit_phase0.py.
"""
import os
import runpy
import sys
from datetime import datetime, time, timedelta

import pytest

_BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "access_hub", "backend"))
sys.path.insert(0, _BACKEND)
globals().update({k: v for k, v in runpy.run_path(os.path.join(_BACKEND, "tests", "conftest.py")).items()
                  if not k.startswith("__")})

# The backend starts a Postgres LISTEN thread once per process. On the tests' shared
# in-memory SQLite connection it fails every 2 s and its rollback can discard a test's
# uncommitted rows, so it is kept from starting here (test harness only).
import app.events.db_realtime as _db_realtime  # noqa: E402
_db_realtime._listener_started = True

from app import db
from app.extensions import bcrypt
from app.models import (AttendanceRecord, Camera, Department, Employee, Location, Organization,
                        PresenceEvent, Role, Shift, User)
from app.services.attendance_event_service import AttendanceEventService
from app.services.auth_service import AuthService
from app.services.onsite_service import OnsiteService
from app.utils.org_time import org_now


def _token(user):
    return AuthService.refresh_token(user.id)['access_token']


def _auth(user):
    return {'Authorization': f'Bearer {_token(user)}'}


@pytest.fixture
def world(app):
    perms = {
        'org_admin': {'*': ['*']},
        'employee': {'attendance': ['create', 'read'], 'leaves': ['create', 'read'], 'profile': ['read', 'update']},
        'manager': {'attendance': ['read', 'update', 'approve'], 'analytics': ['read'], 'employees': ['read']},
    }
    roles = {}
    for name, p in perms.items():
        roles[name] = Role(name=name, description=name, permissions=p)
        db.session.add(roles[name])
    db.session.flush()
    out = {'roles': roles}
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
                      grace_period_minutes=15, break_duration_minutes=60)
        night = Shift(organization_id=org.id, name='Night', start_time=time(22, 0), end_time=time(6, 0),
                      grace_period_minutes=15, is_night_shift=True)
        db.session.add_all([shift, night])
        db.session.flush()
        people = []
        for n in range(2):
            user = User(username=f'emp{n}_{code}', email=f'emp{n}@{code}.test',
                        password_hash=bcrypt.generate_password_hash('Password!1').decode(),
                        role_id=roles['employee'].id, organization_id=org.id, is_active=True)
            db.session.add(user)
            db.session.flush()
            emp = Employee(user_id=user.id, organization_id=org.id, department_id=dept.id,
                           employee_code=f'{code}{n}', full_name=f'Person {code}{n}', is_active=True,
                           shift_id=shift.id)
            db.session.add(emp)
            people.append((user, emp))
        cam_in = Camera(organization_id=org.id, location_id=loc.id, name='Gate In', camera_type='CHECK_IN',
                        source_type='IP_CAMERA', is_active=True)
        cam_out = Camera(organization_id=org.id, location_id=loc.id, name='Gate Out', camera_type='CHECK_OUT',
                         source_type='IP_CAMERA', is_active=True)
        db.session.add_all([cam_in, cam_out])
        db.session.commit()
        out[code] = {'org': org, 'people': people, 'in': cam_in, 'out': cam_out, 'shift': shift, 'night': night}
    return out


def _apply(emp, cam, kind, when):
    record, _ = AttendanceEventService.apply_camera_event(emp, cam, kind, when)
    db.session.commit()
    return record


# ── 1. Time inside the office ────────────────────────────────────────────────

def test_example_day_counts_breaks_as_office_time(world):
    """Audit example (in 09:00, out 11:00, in 11:30, out 13:00, in 14:00, out 18:00):
    expected 7h30 inside / 1h30 outside / 3 entries / 3 exits. The stored work_hours is
    9.0 (first in -> last out); no field holds entries, exits or time outside."""
    a = world['A']
    _, emp = a['people'][0]
    day = datetime(2026, 12, 21)
    for hh, mm, kind in ((9, 0, 'CHECK_IN'), (11, 0, 'CHECK_OUT'), (11, 30, 'CHECK_IN'),
                         (13, 0, 'CHECK_OUT'), (14, 0, 'CHECK_IN'), (18, 0, 'CHECK_OUT')):
        cam = a['in'] if kind == 'CHECK_IN' else a['out']
        record = _apply(emp, cam, kind, day.replace(hour=hh, minute=mm))
    rows = AttendanceRecord.query.filter_by(employee_id=emp.id).all()
    events = PresenceEvent.query.filter_by(employee_id=emp.id).all()
    print(f"\n[EVIDENCE] records={len(rows)} check_in={record.check_in_time.time()} "
          f"check_out={record.check_out_time.time()} work_hours={record.work_hours} "
          f"presence_events={len(events)} (IN={sum(e.event_type == 'CHECK_IN' for e in events)}, "
          f"OUT={sum(e.event_type == 'CHECK_OUT' for e in events)})")
    assert len(rows) == 1
    assert record.work_hours == 9.0          # expected 7.5
    assert len(events) == 6                  # the raw timeline IS kept
    assert not hasattr(record, 'total_entries') and not hasattr(record, 'time_outside')


def test_shift_break_minutes_not_subtracted(world):
    """Shift.break_duration_minutes=60 is stored but not used: 09:00-18:00 gives 9.0 h."""
    a = world['A']
    _, emp = a['people'][0]
    day = datetime(2026, 12, 21)
    _apply(emp, a['in'], 'CHECK_IN', day.replace(hour=9))
    record = _apply(emp, a['out'], 'CHECK_OUT', day.replace(hour=18))
    print(f"\n[EVIDENCE] break_duration_minutes={a['shift'].break_duration_minutes} work_hours={record.work_hours}")
    assert record.work_hours == 9.0


def test_late_arriving_checkout_leaves_work_hours_zero(world):
    """A delayed CHECK_OUT processed before the CHECK_IN (e.g. a backlog after a restart):
    work_hours stays 0 because only CHECK_OUT recomputes it."""
    a = world['A']
    _, emp = a['people'][0]
    day = datetime(2026, 12, 21)
    _apply(emp, a['out'], 'CHECK_OUT', day.replace(hour=18))
    record = _apply(emp, a['in'], 'CHECK_IN', day.replace(hour=9))
    print(f"\n[EVIDENCE] check_in={record.check_in_time.time()} check_out={record.check_out_time.time()} "
          f"work_hours={record.work_hours}")
    assert record.work_hours == 0.0          # expected 9.0


def test_checkout_camera_sighting_moves_departure(world):
    """Label-based CHECK_OUT camera: walking past it at 12:00 and again at 13:00 without
    leaving makes 13:00 the departure; a later re-entry does not clear it."""
    a = world['A']
    _, emp = a['people'][0]
    day = datetime(2026, 12, 21)
    _apply(emp, a['in'], 'CHECK_IN', day.replace(hour=9))
    _apply(emp, a['out'], 'CHECK_OUT', day.replace(hour=12))
    record = _apply(emp, a['out'], 'CHECK_OUT', day.replace(hour=13))
    record = _apply(emp, a['in'], 'CHECK_IN', day.replace(hour=13, minute=5))
    print(f"\n[EVIDENCE] check_in={record.check_in_time.time()} check_out={record.check_out_time.time()} "
          f"work_hours={record.work_hours}")
    assert record.check_out_time.hour == 13 and record.work_hours == 4.0


# ── 2. Current presence ──────────────────────────────────────────────────────

def test_onsite_roster_drops_person_after_first_return(world):
    """'Who is on site now' (Employee Management on): someone who went out and came back
    is listed as NOT on site, because the day's check_out stays set after re-entry."""
    a = world['A']
    _, emp = a['people'][0]
    now = org_now(a['org'].id).replace(second=0, microsecond=0)
    base = now.replace(hour=0, minute=1) if now.hour < 1 else now - timedelta(minutes=50)
    _apply(emp, a['in'], 'CHECK_IN', base)
    before = OnsiteService.get_onsite_roster(a['org'].id)['summary']['employees_count']
    _apply(emp, a['out'], 'CHECK_OUT', base + timedelta(minutes=10))
    _apply(emp, a['in'], 'CHECK_IN', base + timedelta(minutes=20))
    after = OnsiteService.get_onsite_roster(a['org'].id)['summary']['employees_count']
    print(f"\n[EVIDENCE] on site after first entry={before}; after exit + re-entry={after} (expected 1)")
    assert before == 1 and after == 0


# ── 3. Shifts ────────────────────────────────────────────────────────────────

def test_overnight_shift_split_into_two_days(world):
    """Night shift 22:00-06:00: two records, neither has both times; work_hours 0 on both."""
    a = world['A']
    _, emp = a['people'][0]
    emp.shift_id = a['night'].id
    db.session.commit()
    _apply(emp, a['in'], 'CHECK_IN', datetime(2026, 12, 21, 22, 0))
    _apply(emp, a['out'], 'CHECK_OUT', datetime(2026, 12, 22, 6, 0))
    rows = AttendanceRecord.query.filter_by(employee_id=emp.id).order_by(AttendanceRecord.date).all()
    print("\n[EVIDENCE] " + "; ".join(f"{r.date}: in={r.check_in_time} out={r.check_out_time} hours={r.work_hours}"
                                       for r in rows))
    assert len(rows) == 2 and all(r.work_hours == 0.0 for r in rows)


def test_night_shift_arrival_after_midnight_not_late(world):
    """Night shift starting 22:00: arriving at 00:30 (2.5 h late) is stored on the next date
    and compared with THAT date's 22:00 start, so late_minutes is 0."""
    a = world['A']
    _, emp = a['people'][0]
    emp.shift_id = a['night'].id
    db.session.commit()
    record = _apply(emp, a['in'], 'CHECK_IN', datetime(2026, 12, 22, 0, 30))
    print(f"\n[EVIDENCE] date={record.date} late_minutes={record.late_minutes} is_late={record.is_late}")
    assert record.late_minutes == 0


def test_late_minutes_exclude_grace_but_notification_includes_it(world):
    """Shift 09:00, grace 15, arrival 09:20: the record says 5 minutes late, while the
    late-arrival notification path (AttendanceService.check_in) computes 20."""
    a = world['A']
    _, emp = a['people'][0]
    record = _apply(emp, a['in'], 'CHECK_IN', datetime(2026, 12, 21, 9, 20))
    notified = int((record.check_in_time - datetime(2026, 12, 21, 9, 0)).total_seconds() / 60)
    print(f"\n[EVIDENCE] record.late_minutes={record.late_minutes}; notification formula gives {notified}")
    assert record.late_minutes == 5 and notified == 20


# ── 4. Organization isolation and roles ──────────────────────────────────────

def test_employee_reads_other_org_attendance_analytics(client, world):
    """/api/analytics/attendance takes organization_id from the query and only requires a
    login: an EMPLOYEE of org A gets org B's attendance summary."""
    user_a, _ = world['A']['people'][0]
    _, emp_b = world['B']['people'][0]
    _apply(emp_b, world['B']['in'], 'CHECK_IN', datetime(2026, 12, 21, 9, 0))
    res = client.get(f"/api/analytics/attendance?organization_id={world['B']['org'].id}"
                     f"&start_date=2026-12-21&end_date=2026-12-21", headers=_auth(user_a))
    body = res.get_json() or {}
    print(f"\n[EVIDENCE] employee of A -> analytics of B: HTTP {res.status_code}, keys={sorted((body.get('data') or {}).keys())[:8]}")
    assert res.status_code == 200 and body.get('success') is True


def test_employee_reads_other_org_organization_analytics(client, world):
    user_a, _ = world['A']['people'][0]
    res = client.get(f"/api/stats/organization-analytics?organization_id={world['B']['org'].id}",
                     headers=_auth(user_a))
    print(f"\n[EVIDENCE] employee of A -> /api/stats/organization-analytics of B: HTTP {res.status_code}")
    assert res.status_code == 200


def test_employee_reads_platform_wide_stats(client, world):
    """/api/stats/overview is refused to org admins but not to employees: global counts."""
    user_a, _ = world['A']['people'][0]
    res = client.get('/api/stats/overview', headers=_auth(user_a))
    body = res.get_json() or {}
    print(f"\n[EVIDENCE] employee -> /api/stats/overview: HTTP {res.status_code} organizations={body.get('organizations')}")
    assert res.status_code == 200 and (body.get('organizations') or {}).get('total') == 2


def test_employee_lists_colleagues_attendance(client, world):
    """GET /api/v2/attendance is scoped to the caller's organization but not to the
    caller: an employee sees every colleague's records."""
    a = world['A']
    (user0, emp0), (_, emp1) = a['people']
    _apply(emp1, a['in'], 'CHECK_IN', datetime(2026, 12, 21, 9, 0))
    res = client.get('/api/v2/attendance', headers=_auth(user0))
    items = ((res.get_json() or {}).get('data') or {}).get('items') or []
    print(f"\n[EVIDENCE] employee0 lists attendance: HTTP {res.status_code}, employees seen="
          f"{sorted({i.get('employee_id') == emp1.id and 'colleague' or 'self' for i in items})}")
    assert res.status_code == 200 and any(i.get('employee_id') == emp1.id for i in items)


def test_employee_cannot_read_other_org_attendance_list(client, world):
    """Control: the attendance list itself refuses another organization (403)."""
    user_a, _ = world['A']['people'][0]
    res = client.get(f"/api/v2/attendance?organization_id={world['B']['org'].id}", headers=_auth(user_a))
    print(f"\n[EVIDENCE] employee of A -> /api/v2/attendance?organization_id=B: HTTP {res.status_code}")
    assert res.status_code == 403
