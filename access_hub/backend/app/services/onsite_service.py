"""
"Who is on site now": employees, visitors and vehicles currently inside, for the
security gate, facility management and evacuation roll calls.

Each section follows the organization's modules:
  * employees — Employee Management (open attendance today) or, without it,
    Access Control (latest floor log today isn't an exit);
  * visitors  — Visitor Management (open visits checked in within 24 h);
  * vehicles  — License Plate Recognition (entries without an exit).
"""
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from ..extensions import db
from ..models import (
    AttendanceRecord, Employee, FloorLog, LPRLog, VisitorHistoryDetails,
)
from ..utils import modules as mod
from ..utils.org_time import org_now, org_today

# A visit left open for longer than this is a missed check-out, not a person on site
OPEN_VISIT_HOURS = 24


def _minutes(since, now):
    if not since:
        return 0
    return max(0, int((now - since).total_seconds() // 60))


def _iso_utc(value):
    return (value.isoformat() + 'Z') if value else None


class OnsiteService:

    @staticmethod
    def _employees_from_attendance(org_id):
        today = org_today(org_id)
        now_local = org_now(org_id)
        records = (AttendanceRecord.query
                   .options(joinedload(AttendanceRecord.employee).joinedload(Employee.department))
                   .filter(AttendanceRecord.organization_id == org_id,
                           AttendanceRecord.date == today,
                           AttendanceRecord.check_in_time.isnot(None),
                           AttendanceRecord.check_out_time.is_(None))
                   .order_by(AttendanceRecord.check_in_time.desc())
                   .all())
        out = []
        for r in records:
            emp = r.employee
            if emp is None or emp.deleted_at is not None:
                continue
            out.append({
                'id': emp.id,
                'name': emp.full_name,
                'employee_code': emp.employee_code,
                'department': emp.department.name if emp.department else None,
                'designation': emp.designation,
                'phone': emp.phone_number,
                'location': r.camera.name if getattr(r, 'camera', None) else None,
                # Attendance times are organization-local wall clock
                'check_in_time': r.check_in_time.isoformat() if r.check_in_time else None,
                'duration_minutes': _minutes(r.check_in_time, now_local),
                'source': 'attendance',
            })
        return out

    @staticmethod
    def _employees_from_floor_log(org_id):
        """Without attendance: employees whose latest movement today isn't an exit."""
        now = datetime.utcnow()
        since = now - timedelta(hours=OPEN_VISIT_HOURS)
        latest = (db.session.query(FloorLog.employee_id, func.max(FloorLog.last_seen_at).label('seen'))
                  .filter(FloorLog.organization_id == org_id, FloorLog.person_type == 'employee',
                          FloorLog.employee_id.isnot(None), FloorLog.last_seen_at >= since)
                  .group_by(FloorLog.employee_id).subquery())
        rows = (FloorLog.query
                .join(latest, (FloorLog.employee_id == latest.c.employee_id) & (FloorLog.last_seen_at == latest.c.seen))
                .options(joinedload(FloorLog.employee).joinedload(Employee.department), joinedload(FloorLog.camera))
                .filter(FloorLog.organization_id == org_id)
                .all())
        first_seen = dict(db.session.query(FloorLog.employee_id, func.min(FloorLog.first_seen_at))
                          .filter(FloorLog.organization_id == org_id, FloorLog.person_type == 'employee',
                                  FloorLog.first_seen_at >= since)
                          .group_by(FloorLog.employee_id).all())
        out, seen = [], set()
        for log in rows:
            emp = log.employee
            if log.direction == 'EXIT' or emp is None or emp.deleted_at is not None or emp.id in seen:
                continue
            seen.add(emp.id)
            arrived = first_seen.get(emp.id) or log.first_seen_at
            out.append({
                'id': emp.id,
                'name': emp.full_name,
                'employee_code': emp.employee_code,
                'department': emp.department.name if emp.department else None,
                'designation': emp.designation,
                'phone': emp.phone_number,
                'location': log.camera.name if log.camera else log.floor,
                'check_in_time': _iso_utc(arrived),
                'last_seen_at': _iso_utc(log.last_seen_at),
                'duration_minutes': _minutes(arrived, now),
                'source': 'floor_log',
            })
        return out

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

        departments = Counter(e['department'] or 'General' for e in employees)
        floors = Counter(v['allowed_floor'] or 'Unassigned' for v in visitors)
        return {
            'summary': {
                'total_people': len(employees) + len(visitors),
                'employees_count': len(employees),
                'visitors_count': len(visitors),
                'vehicles_count': len(vehicles),
                'department_breakdown': dict(departments),
                'floor_breakdown': dict(floors),
            },
            'sections': sections,
            'employees': employees,
            'visitors': visitors,
            'vehicles': vehicles,
            'last_updated': _iso_utc(datetime.utcnow()),
        }
