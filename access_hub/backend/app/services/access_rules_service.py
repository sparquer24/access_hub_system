"""
Access rules engine.

For every camera sighting it answers: is this person allowed here, now? And if not,
which alert, with which severity? FloorLogService calls it and stays the only writer
of floor logs and alerts.

    who      employee (department, role, designation, employment type) | visitor (visit) | unknown
    where    the camera's zone (cameras without a zone keep the old visitor floor rules)
    when     the zone's open hours (always | working hours, not on holidays | custom), visit hours
    may?     zone policy + grants (+ validity) + the visit's allowed zones + watchlist
    result   Decision(access_status, reason, alert_type, severity); alert_type None = no alert

Policies: public (anyone, visitors even before check-in), staff_only (employees; visitors
need the zone in their visit, else the floor rule), restricted (grant or visit zone needed),
no_entry (nobody without an explicit grant).

An emergency override (organization setting `access_emergency_until`) suspends zone and
time violations; blocklist, unknown people and spoofs are still alerted.
"""
from datetime import datetime, time, timedelta
from typing import NamedTuple, Optional

from sqlalchemy import extract, or_

from ..extensions import db
from ..models import AccessGrant, AccessWatchlist, Holiday, Organization
from ..utils.org_time import utc_to_org_local

# Reasons suspended by the emergency override and waived in public zones
ZONE_TIME_REASONS = ('zone_not_allowed', 'zone_no_entry', 'zone_restricted', 'after_hours',
                     'outside_visit_hours', 'floor_not_allowed')
VISIT_REASONS = ('no_active_visit', 'visit_expired')


class Decision(NamedTuple):
    access_status: str              # authorized | unauthorized
    reason: Optional[str]
    alert_type: Optional[str] = None  # None: nothing to alert
    severity: Optional[str] = None


def _parse_hhmm(value):
    if isinstance(value, time):
        return value
    try:
        hours, minutes = str(value).split(':')[:2]
        return time(int(hours), int(minutes))
    except (ValueError, AttributeError):
        return None


def _within(start, end, now_t):
    """now_t in [start, end); overnight windows (22:00-06:00) wrap past midnight."""
    if start is None or end is None:
        return True
    if start <= end:
        return start <= now_t < end
    return now_t >= start or now_t < end


class AccessRulesService:

    # ── lookups ─────────────────────────────────────────────────────────────

    @staticmethod
    def zone_for(camera):
        zone = getattr(camera, 'zone', None) if camera is not None else None
        return zone if zone is not None and zone.is_active else None

    @staticmethod
    def watch_entry(organization_id, now_utc, employee_id=None, visitor_id=None):
        """The person's active watchlist entry (blocked before watch), or None."""
        if not employee_id and not visitor_id:
            return None
        query = AccessWatchlist.query.filter(
            AccessWatchlist.organization_id == organization_id,
            AccessWatchlist.is_active.is_(True),
            or_(AccessWatchlist.expires_at.is_(None), AccessWatchlist.expires_at > now_utc),
        )
        query = query.filter(AccessWatchlist.employee_id == employee_id) if employee_id \
            else query.filter(AccessWatchlist.visitor_id == visitor_id)
        entries = query.all()
        return next((e for e in entries if e.level == 'blocked'), entries[0] if entries else None)

    @staticmethod
    def emergency_until(organization_id):
        org = db.session.get(Organization, organization_id)
        raw = ((org.settings or {}) if org else {}).get('access_emergency_until')
        if not raw:
            return None
        try:
            return datetime.fromisoformat(str(raw).rstrip('Z'))
        except ValueError:
            return None

    @staticmethod
    def emergency_active(organization_id, now_utc):
        until = AccessRulesService.emergency_until(organization_id)
        return bool(until and until > now_utc)

    @staticmethod
    def _is_holiday(organization_id, day):
        return db.session.query(Holiday.id).filter(
            Holiday.organization_id == organization_id,
            or_(Holiday.date == day,
                (Holiday.is_recurring.is_(True)
                 & (extract('month', Holiday.date) == day.month)
                 & (extract('day', Holiday.date) == day.day))),
        ).first() is not None

    @staticmethod
    def zone_open(zone, organization_id, local_dt):
        """Whether `zone` is open at organization-local `local_dt`."""
        if zone.schedule == 'custom':
            days = zone.custom_days or []
            if days and local_dt.isoweekday() not in days:
                return False
            return _within(zone.custom_start, zone.custom_end, local_dt.time())
        if zone.schedule == 'working_hours':
            org = db.session.get(Organization, organization_id)
            hours = (org.working_hours or {}) if org else {}
            if not hours:
                return True  # no working hours configured: nothing to compare with
            days = hours.get('days') or [1, 2, 3, 4, 5]
            if local_dt.isoweekday() not in days:
                return False
            if AccessRulesService._is_holiday(organization_id, local_dt.date()):
                return False
            return _within(_parse_hhmm(hours.get('start')), _parse_hhmm(hours.get('end')), local_dt.time())
        return True

    @staticmethod
    def _grants(zone, now_utc):
        return [g for g in zone.grants
                if (g.valid_from is None or g.valid_from <= now_utc)
                and (g.valid_until is None or g.valid_until >= now_utc)]

    @staticmethod
    def employee_grant(zone, employee, now_utc):
        """The best grant letting `employee` into `zone` (any-time grants first), or None."""
        role = ''
        if employee.user is not None and employee.user.role is not None:
            role = (employee.user.role.name or '').lower()
        designation = (employee.designation or '').strip().casefold()
        matches = []
        for g in AccessRulesService._grants(zone, now_utc):
            t, value = g.subject_type, (g.subject_value or '').strip()
            if (t == 'all_employees'
                    or (t == 'department' and g.subject_id == employee.department_id)
                    or (t == 'employee' and g.subject_id == employee.id)
                    or (t == 'role' and value.lower() == role and role)
                    or (t == 'designation' and value.casefold() == designation and designation)
                    or (t == 'employment_type' and value == (employee.employment_type or ''))):
                matches.append(g)
        return max(matches, key=lambda g: g.any_time, default=None)

    @staticmethod
    def visitor_grant(zone, visitor, visit, now_utc):
        visitor_type = (visit.visitor_type if visit is not None else '') or ''
        matches = [g for g in AccessRulesService._grants(zone, now_utc)
                   if (g.subject_type == 'visitor' and g.subject_id == visitor.id)
                   or (g.subject_type == 'visitor_type' and (g.subject_value or '') == visitor_type and visitor_type)]
        return max(matches, key=lambda g: g.any_time, default=None)

    @staticmethod
    def _zone_severity(zone, default):
        return zone.severity if zone is not None and zone.severity else default

    # ── visitors ────────────────────────────────────────────────────────────

    @staticmethod
    def visit_hours_ok(visit, organization_id, event_time_utc):
        if visit is None or (visit.access_start_time is None and visit.access_end_time is None):
            return True
        local = utc_to_org_local(event_time_utc, organization_id)
        start = visit.access_start_time or time(0, 0)
        end = visit.access_end_time or time(23, 59, 59)
        return start <= local.time() <= end

    @staticmethod
    def visitor_zone_check(visitor, visit, camera, event_time_utc):
        """
        Location check of a visitor with an open visit, by zone: (allowed, reason), or
        None to fall back to the old floor rule (camera without a zone, or a staff-only
        zone and a visit that lists no zones).
        """
        zone = AccessRulesService.zone_for(camera)
        if zone is None:
            return None
        if zone.policy == 'public':
            ok, reason = True, None
        else:
            allowed_ids = {z.id for z in (visit.allowed_zones or [])} if visit is not None else set()
            grant = AccessRulesService.visitor_grant(zone, visitor, visit, event_time_utc)
            if zone.id in allowed_ids or grant is not None:
                ok, reason = True, None
            elif zone.policy == 'staff_only' and not allowed_ids:
                return None
            else:
                ok, reason = False, ('zone_no_entry' if zone.policy == 'no_entry' else 'zone_not_allowed')
            if ok and not (grant is not None and grant.any_time):
                local = utc_to_org_local(event_time_utc, visitor.organization_id)
                if not AccessRulesService.zone_open(zone, visitor.organization_id, local):
                    ok, reason = False, 'after_hours'
        return ok, reason

    @staticmethod
    def decide_visitor(visitor, camera, event_time_utc, status, reason):
        """Final decision for a recognized visitor, given authorize_visitor's (status, reason)."""
        org_id = visitor.organization_id
        watch = AccessRulesService.watch_entry(org_id, event_time_utc, visitor_id=visitor.id)
        if watch is not None and watch.level == 'blocked':
            return Decision('unauthorized', 'blocklisted', 'blocklist', 'critical')

        zone = AccessRulesService.zone_for(camera)
        if status == 'unauthorized' and zone is not None and zone.policy == 'public' \
                and reason in VISIT_REASONS + ('outside_visit_hours',):
            status, reason = 'authorized', 'public_zone'  # e.g. walking to reception before check-in
        if status == 'unauthorized' and reason in ZONE_TIME_REASONS \
                and AccessRulesService.emergency_active(org_id, event_time_utc):
            status, reason = 'authorized', 'emergency_override'

        if status == 'unauthorized':
            if reason == 'zone_no_entry' or (reason == 'zone_not_allowed' and zone is not None
                                             and zone.policy == 'restricted'):
                severity = AccessRulesService._zone_severity(zone, 'critical')
            elif reason in ZONE_TIME_REASONS:
                severity = AccessRulesService._zone_severity(zone, 'warning')
            else:
                severity = 'warning'
            return Decision('unauthorized', reason, 'unauthorized', severity)
        if watch is not None:
            return Decision('authorized', reason, 'watchlist', 'warning')
        return Decision('authorized', reason)

    # ── employees ───────────────────────────────────────────────────────────

    @staticmethod
    def decide_employee(employee, camera, event_time_utc):
        """Decision for a recognized (active) employee seen by `camera`."""
        org_id = employee.organization_id
        watch = AccessRulesService.watch_entry(org_id, event_time_utc, employee_id=employee.id)
        if watch is not None and watch.level == 'blocked':
            return Decision('unauthorized', 'blocklisted', 'blocklist', 'critical')
        watched = Decision('authorized', 'employee', 'watchlist', 'warning') if watch is not None \
            else Decision('authorized', 'employee')

        zone = AccessRulesService.zone_for(camera)
        if zone is None or AccessRulesService.emergency_active(org_id, event_time_utc):
            return watched

        grant = AccessRulesService.employee_grant(zone, employee, event_time_utc)
        if zone.policy in ('restricted', 'no_entry') and grant is None:
            reason = 'zone_no_entry' if zone.policy == 'no_entry' else 'zone_restricted'
            return Decision('unauthorized', reason, 'restricted_zone',
                            AccessRulesService._zone_severity(zone, 'critical'))
        if not (grant is not None and grant.any_time):
            local = utc_to_org_local(event_time_utc, org_id)
            if not AccessRulesService.zone_open(zone, org_id, local):
                return Decision('unauthorized', 'after_hours', 'after_hours',
                                AccessRulesService._zone_severity(zone, 'warning'))
        return watched

    # ── unknown people ──────────────────────────────────────────────────────

    @staticmethod
    def unknown_alert_wanted(camera):
        zone = AccessRulesService.zone_for(camera)
        return zone is None or zone.alert_unknown

    @staticmethod
    def unknown_severity(camera, spoof=False):
        if spoof:
            return 'critical'
        zone = AccessRulesService.zone_for(camera)
        return 'critical' if zone is not None and zone.policy in ('restricted', 'no_entry') else 'warning'

    # ── emergency override ──────────────────────────────────────────────────

    @staticmethod
    def set_emergency(organization_id, minutes):
        """Start (minutes > 0) or end (0) the emergency override; the caller commits."""
        org = db.session.get(Organization, organization_id)
        settings = dict(org.settings or {})
        if minutes and minutes > 0:
            until = datetime.utcnow() + timedelta(minutes=int(minutes))
            settings['access_emergency_until'] = until.isoformat() + 'Z'
        else:
            until = None
            settings.pop('access_emergency_until', None)
        org.settings = settings  # reassign: JSON columns don't track in-place changes
        return until
