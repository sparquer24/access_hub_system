"""
Organization-local time for attendance.

CONVENTION: attendance times (attendance_records.check_in_time / check_out_time,
attendance_events.timestamp) and attendance dates are stored as the
organization's LOCAL wall-clock time, without a timezone. That is what shift
start times (e.g. 09:00), the lateness rules, the seed data and every screen
already assume.

Anything that arrives in UTC — camera events from the recognizer, the server
clock — must go through these helpers before it is stored, otherwise:
  - a check-in before 05:30 IST lands on the previous day, and
  - lateness compares a UTC time with a local shift start, so in India no
    camera check-in is ever late.

LPR and visitor logs are separate and stay in UTC (their screens convert).
"""
from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ = "UTC"


@lru_cache(maxsize=256)
def _zone(name):
    try:
        return ZoneInfo(name or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TZ)


def org_timezone_name(organization_id):
    """The organization's IANA timezone, or UTC when unknown."""
    if not organization_id:
        return DEFAULT_TZ
    from ..models import Organization
    org = Organization.query.filter_by(id=organization_id).first()
    return (org.timezone if org and org.timezone else DEFAULT_TZ)


def org_zone(organization_id):
    return _zone(org_timezone_name(organization_id))


def utc_to_org_local(utc_dt, organization_id):
    """Naive UTC datetime -> naive organization-local datetime."""
    if utc_dt is None:
        return None
    if utc_dt.tzinfo is None:
        utc_dt = utc_dt.replace(tzinfo=timezone.utc)
    return utc_dt.astimezone(org_zone(organization_id)).replace(tzinfo=None)


def org_now(organization_id):
    """Current organization-local wall-clock time (naive)."""
    return datetime.now(org_zone(organization_id)).replace(tzinfo=None)


def org_today(organization_id):
    """Current date at the organization."""
    return org_now(organization_id).date()


def caller_org_today():
    """Today at the signed-in user's organization (UTC when they have none,
    e.g. a super admin). For request handlers that don't name an organization."""
    from flask import g
    from .helpers import get_current_user
    org_id = getattr(g, 'organization_id', None) or (get_current_user() or {}).get('organization_id')
    return org_today(org_id)
