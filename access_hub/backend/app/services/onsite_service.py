"""
"Who is on site now": employees, visitors and vehicles currently inside, for the
security gate, facility management and evacuation roll calls.

Each section follows the organization's modules:
  * employees — Employee Management (open attendance today, plus active employees
    whose latest camera sighting today is not an exit — covering monitor-only
    cameras, attendance-disabled cameras, and re-entry after check-out) or,
    without Employee Management, Access Control (latest floor log within 24 h
    isn't an exit);
  * visitors  — Visitor Management (open visits checked in within 24 h);
  * vehicles  — License Plate Recognition (entries without an exit).

Unknown sightings are intentionally excluded from `total_people` (they are
individual camera sightings, not deduplicated people); their daily count is
returned separately as `summary.unknown_sightings_today`.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from ..extensions import db
from ..models import (
    AttendanceRecord, Employee, FloorLog, LPRLog, VisitorHistoryDetails,
)
from ..utils import modules as mod
from ..utils.org_time import org_now, org_today, org_zone, utc_to_org_local

# A visit left open for longer than this is a missed check-out, not a person on site
OPEN_VISIT_HOURS = 24


def _minutes(since, now):
    if not since:
        return 0
    return max(0, int((now - since).total_seconds() // 60))


def _iso_utc(value):
    return (value.isoformat() + 'Z') if value else None


def _org_today_bounds_utc(org_id):
    """Organization-local today as naive UTC datetimes [start, end)."""
    today = org_today(org_id)
    zone = org_zone(org_id)
    start_local = datetime(today.year, today.month, today.day, tzinfo=zone)
    end_local = start_local + timedelta(days=1)
    return (
        start_local.astimezone(timezone.utc).replace(tzinfo=None),
        end_local.astimezone(timezone.utc).replace(tzinfo=None),
    )


def _floor_log_employee_entry(emp, log, arrived, now_utc, re_entered=False):
    return {
        'id': emp.id,
        'name': emp.full_name,
        'employee_code': emp.employee_code,
        'department': emp.department.name if emp.department else None,
        'designation': emp.designation,
        'phone': emp.phone_number,
        'location': log.camera.name if log.camera else log.floor,
        'check_in_time': _iso_utc(arrived),
        'last_seen_at': _iso_utc(log.last_seen_at),
        'duration_minutes': _minutes(arrived, now_utc),
        'source': 'floor_log',
        're_entered': re_entered,
    }


class OnsiteService:

    @staticmethod
    def _latest_employee_floor_logs(org_id, since, until=None):
        """Return (latest_by_emp_id, first_seen_by_emp_id) for employees in [since, until)."""
        base_filter = [
            FloorLog.organization_id == org_id,
            FloorLog.person_type == 'employee',
            FloorLog.employee_id.isnot(None),
            FloorLog.last_seen_at >= since,
        ]
        first_filter = [
            FloorLog.organization_id == org_id,
            FloorLog.person_type == 'employee',
            FloorLog.employee_id.isnot(None),
            FloorLog.first_seen_at >= since,
        ]
        if until is not None:
            base_filter.append(FloorLog.last_seen_at < until)
            first_filter.append(FloorLog.first_seen_at < until)

        latest = (db.session.query(FloorLog.employee_id, func.max(FloorLog.last_seen_at).label('seen'))
                  .filter(*base_filter)
                  .group_by(FloorLog.employee_id).subquery())
        rows = (FloorLog.query
                .join(latest, (FloorLog.employee_id == latest.c.employee_id) & (FloorLog.last_seen_at == latest.c.seen))
                .options(joinedload(FloorLog.employee).joinedload(Employee.department), joinedload(FloorLog.camera))
                .filter(FloorLog.organization_id == org_id)
                .all())
        first_seen = dict(db.session.query(FloorLog.employee_id, func.min(FloorLog.first_seen_at))
                          .filter(*first_filter)
                          .group_by(FloorLog.employee_id).all())

        # If two rows tie on the exact same timestamp, let EXIT win so we don't keep a departing person.
        latest_by_emp = {}
        for log in rows:
            prev = latest_by_emp.get(log.employee_id)
            if prev is None or (log.direction == 'EXIT' and prev.direction != 'EXIT'):
                latest_by_emp[log.employee_id] = log
        return latest_by_emp, first_seen

    @staticmethod
    def _employees_from_attendance(org_id):
        """Open attendance records today, plus active employees seen via floor log today."""
        today = org_today(org_id)
        now_local = org_now(org_id)
        now_utc = datetime.utcnow()
        start_utc, end_utc = _org_today_bounds_utc(org_id)

        records = (AttendanceRecord.query
                   .options(
                       joinedload(AttendanceRecord.employee).joinedload(Employee.department),
                       joinedload(AttendanceRecord.camera),
                   )
                   .filter(AttendanceRecord.organization_id == org_id,
                           AttendanceRecord.date == today)
                   .order_by(AttendanceRecord.check_in_time.desc().nullslast())
                   .all())

        latest_by_emp, first_seen = OnsiteService._latest_employee_floor_logs(org_id, start_utc, end_utc)

        out = []
        included_ids = set()
        checked_out_at = {}

        for r in records:
            emp = r.employee
            if emp is None or emp.deleted_at is not None or not emp.is_active:
                continue
            if r.check_out_time is not None:
                checked_out_at[emp.id] = r.check_out_time
                continue
            if r.check_in_time is None:
                continue
            latest_log = latest_by_emp.get(emp.id)
            camera_name = r.camera.name if r.camera else None
            if latest_log is not None:
                camera_name = (latest_log.camera.name if latest_log.camera else latest_log.floor) or camera_name
            included_ids.add(emp.id)
            out.append({
                'id': emp.id,
                'name': emp.full_name,
                'employee_code': emp.employee_code,
                'department': emp.department.name if emp.department else None,
                'designation': emp.designation,
                'phone': emp.phone_number,
                'location': camera_name,
                # Attendance times are organization-local wall clock
                'check_in_time': r.check_in_time.isoformat() if r.check_in_time else None,
                'last_seen_at': _iso_utc(latest_log.last_seen_at) if latest_log else None,
                'duration_minutes': _minutes(r.check_in_time, now_local),
                'source': 'attendance',
                're_entered': False,
            })

        # Add employees seen by cameras today who don't have an open attendance record:
        #   * no attendance record yet today (e.g. monitor/SEEN-only camera, attendance off,
        #     or door-line camera without a crossing event) and latest log isn't EXIT; or
        #   * checked out earlier today and later recorded an explicit ENTRY crossing.
        for emp_id, log in latest_by_emp.items():
            if emp_id in included_ids or log.reason == 'former_employee':
                continue
            emp = log.employee
            if emp is None or emp.deleted_at is not None or not emp.is_active:
                continue
            if emp_id in checked_out_at:
                local_seen = utc_to_org_local(log.last_seen_at, org_id)
                if log.direction != 'ENTRY' or not local_seen or local_seen <= checked_out_at[emp_id]:
                    continue
                arrived = log.first_seen_at
                out.append(_floor_log_employee_entry(emp, log, arrived, now_utc, re_entered=True))
            else:
                if log.direction == 'EXIT':
                    continue
                arrived = first_seen.get(emp_id) or log.first_seen_at
                out.append(_floor_log_employee_entry(emp, log, arrived, now_utc, re_entered=False))

        return out

    @staticmethod
    def _employees_from_floor_log(org_id):
        """Without attendance: employees whose latest movement within 24 h isn't an exit."""
        now = datetime.utcnow()
        since = now - timedelta(hours=OPEN_VISIT_HOURS)
        latest_by_emp, first_seen = OnsiteService._latest_employee_floor_logs(org_id, since)
        out = []
        for emp_id, log in latest_by_emp.items():
            emp = log.employee
            if (log.direction == 'EXIT' or log.reason == 'former_employee'
                    or emp is None or emp.deleted_at is not None or not emp.is_active):
                continue
            arrived = first_seen.get(emp_id) or log.first_seen_at
            out.append(_floor_log_employee_entry(emp, log, arrived, now))
        return out

    @staticmethod
    def _unknown_sightings_today(org_id):
        start_utc, end_utc = _org_today_bounds_utc(org_id)
        return (db.session.query(func.count(FloorLog.id))
                .filter(FloorLog.organization_id == org_id,
                        FloorLog.person_type == 'unknown',
                        FloorLog.first_seen_at >= start_utc,
                        FloorLog.first_seen_at < end_utc)
                .scalar()) or 0

    @staticmethod
    def _visitors(org_id):
        now = datetime.utcnow()  # visitor times are UTC
        visits = (VisitorHistoryDetails.query
                  .options(joinedload(VisitorHistoryDetails.visitor),
                           joinedload(VisitorHistoryDetails.allowed_location))
                  .filter(VisitorHistoryDetails.organization_id == org_id,
                          VisitorHistoryDetails.is_checked_in == True,  # noqa: E712
                          VisitorHistoryDetails.check_out_time.is_(None),
                          VisitorHistoryDetails.check_in_time >= now - timedelta(hours=OPEN_VISIT_HOURS))
                  .order_by(VisitorHistoryDetails.check_in_time.desc())
                  .all())
        out = []
        for v in visits:
            visitor = v.visitor
            loc = v.allowed_location
            out.append({
                'id': v.id,
                'visitor_id': v.visitor_id,
                'name': visitor.name if visitor else 'Visitor',
                'phone': visitor.phone if visitor else None,
                'pass_code': v.pass_code,
                'host_name': v.host_name,
                'purpose_of_visit': v.purpose_of_visit,
                'visitor_type': v.visitor_type,
                'allowed_floor': v.allowed_floor or (loc.floor if loc else None),
                'check_in_time': _iso_utc(v.check_in_time),
                'duration_minutes': _minutes(v.check_in_time, now),
            })
        return out

    @staticmethod
    def _vehicles(org_id):
        now = datetime.utcnow()  # LPR times are UTC
        logs = (LPRLog.query
                .filter(LPRLog.organization_id == org_id, LPRLog.direction == 'entry', LPRLog.exit_time.is_(None))
                .order_by(LPRLog.timestamp.desc())
                .limit(500).all())
        return [{
            'id': l.id,
            'vehicle_number': l.vehicle_number,
            'driver_name': l.driver_name,
            'driver_phone': l.driver_phone,
            'gate_name': l.gate_name,
            'category': l.category,
            'status': l.status,
            'entry_time': _iso_utc(l.timestamp),
            'duration_minutes': _minutes(l.timestamp, now),
        } for l in logs]

    @staticmethod
    def get_onsite_roster(org_id):
        modules = mod.modules_for_org_id(org_id)
        if modules is None:
            raise ValueError('Organization not found')

        sections = {
            'employees': bool(modules.get(mod.EMPLOYEE_ATTENDANCE) or modules.get(mod.ACCESS_CONTROL)),
            'visitors': bool(modules.get(mod.VISITOR_MANAGEMENT)),
            'vehicles': bool(modules.get(mod.LPR)),
        }
        if not sections['employees']:
            employees = []
        elif modules.get(mod.EMPLOYEE_ATTENDANCE):
            employees = OnsiteService._employees_from_attendance(org_id)
        else:
            employees = OnsiteService._employees_from_floor_log(org_id)
        visitors = OnsiteService._visitors(org_id) if sections['visitors'] else []
        vehicles = OnsiteService._vehicles(org_id) if sections['vehicles'] else []
        show_unknown = bool(modules.get(mod.ACCESS_CONTROL) or modules.get(mod.VISITOR_MANAGEMENT))
        unknown_sightings_today = OnsiteService._unknown_sightings_today(org_id) if show_unknown else 0

        employees_checked_in = sum(1 for e in employees if e.get('source') == 'attendance')
        employees_seen_only = len(employees) - employees_checked_in

        departments = Counter(e['department'] or 'General' for e in employees)
        floors = Counter(v['allowed_floor'] or 'Unassigned' for v in visitors)
        return {
            'summary': {
                'total_people': len(employees) + len(visitors),
                'employees_count': len(employees),
                'employees_checked_in_count': employees_checked_in,
                'employees_seen_only_count': employees_seen_only,
                'visitors_count': len(visitors),
                'vehicles_count': len(vehicles),
                'unknown_sightings_today': unknown_sightings_today,
                'department_breakdown': dict(departments),
                'floor_breakdown': dict(floors),
            },
            'sections': sections,
            'employees': employees,
            'visitors': visitors,
            'vehicles': vehicles,
            'last_updated': _iso_utc(datetime.utcnow()),
        }
