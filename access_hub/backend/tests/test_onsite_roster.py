"""
On-site roster ("Who's Here Now"):
  * combines open attendance records with camera sightings today (monitor-only,
    attendance-disabled, and explicit re-entry after check-out);
  * keeps unknown sightings out of `total_people` and exposes their daily count
    separately as `summary.unknown_sightings_today`;
  * excludes former/deactivated employees and respects EXIT over ties.
"""
from datetime import datetime, timedelta

from app import db
from app.models import AttendanceRecord, Camera, Department, Employee, FloorLog, Location, Organization, Role, User
from app.services.onsite_service import OnsiteService
from app.utils.org_time import org_now, org_today

MODULES = {
    'employee_attendance': True,
    'visitor_management': True,
    'access_control': True,
    'lpr_integration': False,
    'event_management': False,
}


def _make_org(enabled_features=None, timezone='Asia/Kolkata'):
    role = Role(name='employee', permissions={})
    org = Organization(
        name='Roster Org',
        code='ROSTER01',
        organization_type='office',
        timezone=timezone,
        is_active=True,
        enabled_features=dict(MODULES if enabled_features is None else enabled_features),
    )
    db.session.add_all([role, org])
    db.session.flush()
    dept = Department(organization_id=org.id, name='Ops', code='OPS', is_active=True)
    loc = Location(organization_id=org.id, name='Main Gate', location_type='BOTH', floor='Ground Floor')
    db.session.add_all([dept, loc])
    db.session.flush()
    cam = Camera(
        organization_id=org.id,
        location_id=loc.id,
        name='Lobby Cam',
        source_type='RTSP_STREAM',
        source_url='rtsp://example/lobby',
        camera_type='CCTV',
        detection_enabled=True,
        recognition_enabled=True,
        attendance_enabled=False,
    )
    db.session.add(cam)
    db.session.flush()
    return org, dept, cam, role


def _make_emp(org, dept, role, code, active=True):
    user = User(
        username=f'user_{code.lower()}',
        email=f'{code.lower()}@example.test',
        password_hash='x',
        role_id=role.id,
        organization_id=org.id,
        is_active=active,
    )
    db.session.add(user)
    db.session.flush()
    emp = Employee(
        user_id=user.id,
        organization_id=org.id,
        department_id=dept.id,
        employee_code=code,
        full_name=f'Emp {code}',
        is_active=active,
    )
    db.session.add(emp)
    db.session.flush()
    return emp


def _make_log(org, cam, person_type='employee', employee=None, direction='SEEN',
              when=None, reason='employee', access_status='authorized'):
    ts = when or datetime.utcnow()
    log = FloorLog(
        organization_id=org.id,
        person_type=person_type,
        employee_id=employee.id if employee else None,
        person_name=employee.full_name if employee else 'Unknown person',
        access_status=access_status,
        reason=reason,
        direction=direction,
        source='camera',
        camera_id=cam.id,
        floor='Ground Floor',
        first_seen_at=ts,
        last_seen_at=ts,
        sighting_count=1,
    )
    db.session.add(log)
    db.session.flush()
    return log


def test_merges_attendance_and_camera_sightings_without_counting_unknowns(app):
    org, dept, cam, role = _make_org(timezone='UTC')
    now_utc = datetime.utcnow()
    today = org_today(org.id)
    now_local = org_now(org.id)

    # 1. Open attendance record -> included as 'attendance'
    e_att = _make_emp(org, dept, role, 'E1')
    db.session.add(AttendanceRecord(
        employee_id=e_att.id,
        organization_id=org.id,
        camera_id=cam.id,
        date=today,
        check_in_time=now_local - timedelta(hours=2),
        status='present',
    ))

    # 2. Seen-only employee (no attendance record) -> included as 'floor_log'
    e_seen = _make_emp(org, dept, role, 'E2')
    _make_log(org, cam, employee=e_seen, direction='SEEN', when=now_utc - timedelta(minutes=30))

    # 3. Employee with no attendance whose latest log is EXIT -> excluded
    e_left = _make_emp(org, dept, role, 'E3')
    _make_log(org, cam, employee=e_left, direction='ENTRY', when=now_utc - timedelta(hours=2))
    _make_log(org, cam, employee=e_left, direction='EXIT', when=now_utc - timedelta(minutes=10))

    # 4. Checked-out employee only SEEN afterwards (walking out) -> excluded
    e_out_seen = _make_emp(org, dept, role, 'E4')
    db.session.add(AttendanceRecord(
        employee_id=e_out_seen.id,
        organization_id=org.id,
        date=today,
        check_in_time=now_local - timedelta(hours=3),
        check_out_time=now_local - timedelta(minutes=20),
        status='present',
    ))
    _make_log(org, cam, employee=e_out_seen, direction='SEEN', when=now_utc - timedelta(minutes=15))

    # 5. Checked-out employee with explicit ENTRY afterwards -> included as re_entered
    e_reenter = _make_emp(org, dept, role, 'E5')
    db.session.add(AttendanceRecord(
        employee_id=e_reenter.id,
        organization_id=org.id,
        date=today,
        check_in_time=now_local - timedelta(hours=4),
        check_out_time=now_local - timedelta(minutes=30),
        status='present',
    ))
    _make_log(org, cam, employee=e_reenter, direction='ENTRY', when=now_utc - timedelta(minutes=5))

    # 6. Former / inactive employee -> excluded
    e_former = _make_emp(org, dept, role, 'E6', active=False)
    _make_log(org, cam, employee=e_former, direction='SEEN', when=now_utc - timedelta(minutes=5),
              reason='former_employee', access_status='unauthorized')

    # 7. Unknown sightings: 3 today, 1 yesterday -> tracked separately, not in total_people
    for m in (1, 2, 3):
        _make_log(org, cam, person_type='unknown', direction='SEEN',
                  when=now_utc - timedelta(minutes=m), reason='unregistered_person',
                  access_status='unauthorized')
    _make_log(org, cam, person_type='unknown', direction='SEEN',
              when=now_utc - timedelta(days=2), reason='unregistered_person',
              access_status='unauthorized')

    db.session.commit()

    roster = OnsiteService.get_onsite_roster(org.id)
    by_code = {e['employee_code']: e for e in roster['employees']}

    assert set(by_code.keys()) == {'E1', 'E2', 'E5'}
    assert by_code['E1']['source'] == 'attendance'
    assert by_code['E1']['re_entered'] is False
    assert by_code['E2']['source'] == 'floor_log'
    assert by_code['E2']['re_entered'] is False
    assert by_code['E5']['source'] == 'floor_log'
    assert by_code['E5']['re_entered'] is True

    summary = roster['summary']
    assert summary['total_people'] == 3
    assert summary['employees_count'] == 3
    assert summary['employees_checked_in_count'] == 1
    assert summary['employees_seen_only_count'] == 2
    assert summary['unknown_sightings_today'] == 3


def test_reentry_comparison_uses_org_local_time(app):
    # IST is UTC+05:30: check_out_time is local wall clock, FloorLog.last_seen_at is UTC.
    org, dept, cam, role = _make_org(timezone='Asia/Kolkata')
    now_utc = datetime.utcnow()
    now_local = org_now(org.id)
    today = org_today(org.id)

    emp = _make_emp(org, dept, role, 'IST1')
    # Checked out 10 minutes ago (org-local)
    db.session.add(AttendanceRecord(
        employee_id=emp.id,
        organization_id=org.id,
        date=today,
        check_in_time=now_local - timedelta(hours=2),
        check_out_time=now_local - timedelta(minutes=10),
        status='present',
    ))
    # ENTRY 2 minutes ago (UTC) -> strictly after check_out_time in IST, even though UTC hour < IST hour
    _make_log(org, cam, employee=emp, direction='ENTRY', when=now_utc - timedelta(minutes=2))
    db.session.commit()

    roster = OnsiteService.get_onsite_roster(org.id)
    assert len(roster['employees']) == 1
    assert roster['employees'][0]['employee_code'] == 'IST1'
    assert roster['employees'][0]['re_entered'] is True


def test_exit_wins_on_exact_timestamp_tie(app):
    org, dept, cam, role = _make_org(timezone='UTC')
    same_ts = datetime.utcnow() - timedelta(minutes=5)
    emp = _make_emp(org, dept, role, 'TIE1')
    _make_log(org, cam, employee=emp, direction='SEEN', when=same_ts)
    _make_log(org, cam, employee=emp, direction='EXIT', when=same_ts)
    db.session.commit()

    roster = OnsiteService.get_onsite_roster(org.id)
    assert roster['employees'] == []


def test_unknown_count_hidden_without_access_or_visitor_modules(app):
    org, dept, cam, role = _make_org(enabled_features={
        'employee_attendance': True,
        'visitor_management': False,
        'access_control': False,
        'lpr_integration': False,
        'event_management': False,
    }, timezone='UTC')
    _make_log(org, cam, person_type='unknown', direction='SEEN',
              when=datetime.utcnow() - timedelta(minutes=2), reason='unregistered_person',
              access_status='unauthorized')
    db.session.commit()

    roster = OnsiteService.get_onsite_roster(org.id)
    assert roster['summary']['unknown_sightings_today'] == 0
