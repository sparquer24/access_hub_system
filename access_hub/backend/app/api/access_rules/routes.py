"""
Access rules administration: zones and their cameras, grants
(who may enter), the zones and hours a visit allows, the watchlist / blocklist and the
emergency override.

Organization-scoped; needs Access Control or Visitor Management. Reading needs
cameras:read (admins, security), writing cameras:update (admins). Every change is
written to the audit log.
"""
from datetime import datetime, time, timezone

from flask import Blueprint, current_app, request
from flask_jwt_extended import jwt_required

from ...extensions import db
from ...middlewares.rbac_middleware import require_any_permission, require_permission
from ...models import (
    AccessGrant, AccessWatchlist, AccessZone, Camera, Department, Employee, OrganizationVisitor,
    VisitorHistoryDetails,
)
from ...models.access import GRANT_SUBJECTS, SEVERITIES, WATCH_LEVELS, ZONE_POLICIES, ZONE_SCHEDULES
from ...services.access_rules_service import AccessRulesService
from ...utils import modules as mod
from ...utils.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from ...utils.helpers import STAFF_ROLES, assert_org_access, current_role_name, get_current_user, success_response

bp = Blueprint('access_rules', __name__, url_prefix='/api/v2/organizations')

MAX_EMERGENCY_MINUTES = 24 * 60


# ── helpers ─────────────────────────────────────────────────────────────────

def _guard(org_id):
    assert_org_access(org_id)
    if current_role_name() in STAFF_ROLES:
        raise ForbiddenError('Access denied: access rules are for administrators and security staff')
    mod.assert_module(org_id, mod.ACCESS_CONTROL, mod.VISITOR_MANAGEMENT)


def _user_id():
    user = get_current_user()  # a dict here, an ORM user where g.current_user was set by RBAC
    if not user:
        return None
    return user.get('id') if isinstance(user, dict) else getattr(user, 'id', None)


def _audit(action, entity_type, entity_id, org_id, old=None, new=None):
    try:
        from ...services.audit_service import AuditService
        AuditService.create_audit_log(user_id=_user_id(), action=action, entity_type=entity_type,
                                      entity_id=entity_id, old_values=old, new_values=new,
                                      organization_id=org_id, ip_address=request.remote_addr,
                                      user_agent=(request.user_agent.string or '')[:255])
    except Exception:
        db.session.rollback()
        current_app.logger.warning(f'[ACCESS] audit log failed for {action} {entity_type} {entity_id}')


def _body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError('A JSON object is required')
    return data


def _time(value, field):
    if value in (None, ''):
        return None
    try:
        hours, minutes = str(value).split(':')[:2]
        return time(int(hours), int(minutes))
    except (ValueError, TypeError):
        raise ValidationError(f'{field} must be HH:MM')


def _utc(value, field):
    """ISO date-time -> naive UTC (naive input is taken as UTC)."""
    if value in (None, ''):
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        raise ValidationError(f'{field} must be an ISO date-time')
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _bool(data, key, default):
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise ValidationError(f'{key} must be true or false')
    return value


def _choice(value, choices, field, allow_none=False):
    if value is None and allow_none:
        return None
    if value not in choices:
        raise ValidationError(f"{field} must be one of {', '.join(choices)}")
    return value


def _zone(org_id, zone_id):
    zone = AccessZone.query.filter_by(id=zone_id, organization_id=org_id).first()
    if zone is None:
        raise NotFoundError('Zone')
    return zone


def _zone_cameras(zone_ids):
    out = {}
    if zone_ids:
        for cam_id, zone_id in (db.session.query(Camera.id, Camera.zone_id)
                                .filter(Camera.zone_id.in_(zone_ids), Camera.deleted_at.is_(None)).all()):
            out.setdefault(zone_id, []).append(cam_id)
    return out


# Grants for one department / employee / visitor name it by id
_SUBJECT_MODELS = {'department': Department, 'employee': Employee, 'visitor': OrganizationVisitor}


def _grant_dicts(grants):
    """Grants as dicts, each with `subject_name`: the department, employee or visitor it is for."""
    wanted = {}
    for g in grants:
        if g.subject_type in _SUBJECT_MODELS and g.subject_id:
            wanted.setdefault(g.subject_type, set()).add(g.subject_id)
    names = {}
    for subject_type, ids in wanted.items():
        model = _SUBJECT_MODELS[subject_type]
        name = model.full_name if subject_type == 'employee' else model.name
        for subject_id, value in db.session.query(model.id, name).filter(model.id.in_(ids)).all():
            names[(subject_type, subject_id)] = value
    out = []
    for g in grants:
        item = g.to_dict()
        item['subject_name'] = names.get((g.subject_type, g.subject_id))
        out.append(item)
    return out


def _zone_grants(zone_ids):
    """{zone id: [grant dict]} in the order they were added."""
    out = {}
    if zone_ids:
        grants = (AccessGrant.query.filter(AccessGrant.zone_id.in_(zone_ids))
                  .order_by(AccessGrant.created_at).all())
        for item in _grant_dicts(grants):
            out.setdefault(item['zone_id'], []).append(item)
    return out


def _apply_zone(zone, data, creating):
    if creating or 'name' in data:
        name = (data.get('name') or '').strip()
        if not name or len(name) > 120:
            raise ValidationError('name is required (at most 120 characters)')
        zone.name = name
    if 'description' in data:
        zone.description = (data.get('description') or '')[:500] or None
    if creating or 'policy' in data:
        zone.policy = _choice(data.get('policy', 'staff_only'), ZONE_POLICIES, 'policy')
    if creating or 'schedule' in data:
        zone.schedule = _choice(data.get('schedule', 'always'), ZONE_SCHEDULES, 'schedule')
    if 'custom_start' in data:
        zone.custom_start = _time(data.get('custom_start'), 'custom_start')
    if 'custom_end' in data:
        zone.custom_end = _time(data.get('custom_end'), 'custom_end')
    if 'custom_days' in data:
        days = data.get('custom_days') or []
        if not isinstance(days, list) or any(d not in range(1, 8) for d in days):
            raise ValidationError('custom_days must be a list of weekdays 1 (Monday) to 7 (Sunday)')
        zone.custom_days = sorted(set(days))
    if zone.schedule == 'custom' and (zone.custom_start is None or zone.custom_end is None):
        raise ValidationError('custom_start and custom_end are required for custom hours')
    if 'alert_unknown' in data:
        zone.alert_unknown = _bool(data, 'alert_unknown', True)
    if 'severity' in data:
        zone.severity = _choice(data.get('severity') or None, SEVERITIES, 'severity', allow_none=True)
    if 'is_active' in data:
        zone.is_active = _bool(data, 'is_active', True)


def _name_taken(org_id, name, zone_id=None):
    query = AccessZone.query.filter(AccessZone.organization_id == org_id, AccessZone.name == name)
    if zone_id:
        query = query.filter(AccessZone.id != zone_id)
    return query.first() is not None


# ── zones ───────────────────────────────────────────────────────────────────

@bp.route('/<org_id>/access/zones', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def list_zones(org_id):
    """Zones of an organization with their camera ids and grants (who may enter)."""
    _guard(org_id)
    zones = AccessZone.query.filter_by(organization_id=org_id).order_by(AccessZone.name).all()
    zone_ids = [z.id for z in zones]
    cameras, grants = _zone_cameras(zone_ids), _zone_grants(zone_ids)
    out = []
    for z in zones:
        item = z.to_dict(cameras.get(z.id, []))
        item['grants'] = grants.get(z.id, [])
        out.append(item)
    return success_response({'zones': out})


@bp.route('/<org_id>/access/zones', methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
def create_zone(org_id):
    """Create a zone: {name, policy, schedule, custom_start, custom_end, custom_days, alert_unknown, severity}."""
    _guard(org_id)
    data = _body()
    zone = AccessZone(organization_id=org_id, created_by=_user_id())
    _apply_zone(zone, data, creating=True)
    if _name_taken(org_id, zone.name):
        raise ConflictError(f"A zone named '{zone.name}' already exists")
    db.session.add(zone)
    db.session.commit()
    _audit('create', 'access_zone', zone.id, org_id, new=zone.to_dict())
    return success_response(zone.to_dict([]), 'Zone created', 201)


@bp.route('/<org_id>/access/zones/<zone_id>', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def get_zone(org_id, zone_id):
    _guard(org_id)
    zone = _zone(org_id, zone_id)
    out = zone.to_dict(_zone_cameras([zone.id]).get(zone.id, []))
    out['grants'] = _grant_dicts(zone.grants.order_by(AccessGrant.created_at).all())
    return success_response(out)


@bp.route('/<org_id>/access/zones/<zone_id>', methods=['PUT'])
@jwt_required()
@require_permission('cameras:update')
def update_zone(org_id, zone_id):
    _guard(org_id)
    zone = _zone(org_id, zone_id)
    old = zone.to_dict()
    _apply_zone(zone, _body(), creating=False)
    if _name_taken(org_id, zone.name, zone.id):
        db.session.rollback()
        raise ConflictError(f"A zone named '{zone.name}' already exists")
    db.session.commit()
    _audit('update', 'access_zone', zone.id, org_id, old=old, new=zone.to_dict())
    return success_response(zone.to_dict(_zone_cameras([zone.id]).get(zone.id, [])), 'Zone updated')


@bp.route('/<org_id>/access/zones/<zone_id>', methods=['DELETE'])
@jwt_required()
@require_permission('cameras:update')
def delete_zone(org_id, zone_id):
    """Delete a zone and its grants; its cameras go back to the default (no-zone) rules."""
    _guard(org_id)
    zone = _zone(org_id, zone_id)
    old = zone.to_dict()
    Camera.query.filter_by(zone_id=zone.id).update({'zone_id': None}, synchronize_session=False)
    db.session.delete(zone)
    db.session.commit()
    _audit('delete', 'access_zone', zone_id, org_id, old=old)
    return success_response(None, 'Zone deleted')


@bp.route('/<org_id>/access/zones/<zone_id>/cameras', methods=['PUT'])
@jwt_required()
@require_permission('cameras:update')
def set_zone_cameras(org_id, zone_id):
    """{camera_ids}: exactly these cameras are in the zone (a camera is in one zone at most)."""
    _guard(org_id)
    zone = _zone(org_id, zone_id)
    camera_ids = _body().get('camera_ids')
    if not isinstance(camera_ids, list) or not all(isinstance(c, str) for c in camera_ids):
        raise ValidationError('camera_ids must be a list of camera ids')
    cameras = (Camera.query.filter(Camera.id.in_(camera_ids), Camera.organization_id == org_id,
                                   Camera.deleted_at.is_(None)).all() if camera_ids else [])
    if len(cameras) != len(set(camera_ids)):
        raise ValidationError("Some cameras don't exist in this organization")
    before = sorted(_zone_cameras([zone.id]).get(zone.id, []))
    Camera.query.filter(Camera.zone_id == zone.id, ~Camera.id.in_(camera_ids or [''])).update(
        {'zone_id': None}, synchronize_session=False)
    for cam in cameras:
        cam.zone_id = zone.id
    db.session.commit()
    _audit('update', 'access_zone_cameras', zone.id, org_id, old={'camera_ids': before},
           new={'camera_ids': sorted(camera_ids)})
    return success_response(zone.to_dict(sorted(camera_ids)), 'Zone cameras updated')


# ── grants ──────────────────────────────────────────────────────────────────

@bp.route('/<org_id>/access/zones/<zone_id>/grants', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def list_grants(org_id, zone_id):
    _guard(org_id)
    zone = _zone(org_id, zone_id)
    return success_response({'grants': _grant_dicts(zone.grants.order_by(AccessGrant.created_at).all())})


@bp.route('/<org_id>/access/zones/<zone_id>/grants', methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
def create_grant(org_id, zone_id):
    """{subject_type, subject_id | subject_value, any_time, valid_from, valid_until, note}."""
    _guard(org_id)
    zone = _zone(org_id, zone_id)
    data = _body()
    subject_type = _choice(data.get('subject_type'), GRANT_SUBJECTS, 'subject_type')
    subject_id = data.get('subject_id') or None
    subject_value = (data.get('subject_value') or '').strip() or None

    if subject_type in _SUBJECT_MODELS:
        model = _SUBJECT_MODELS[subject_type]
        if not subject_id or model.query.filter_by(id=subject_id, organization_id=org_id).first() is None:
            raise ValidationError(f'subject_id must be a {subject_type} of this organization')
        subject_value = None
    elif subject_type == 'all_employees':
        subject_id = subject_value = None
    else:
        if not subject_value:
            raise ValidationError(f'subject_value is required for {subject_type}')
        subject_id = None

    valid_from, valid_until = _utc(data.get('valid_from'), 'valid_from'), _utc(data.get('valid_until'), 'valid_until')
    if valid_from and valid_until and valid_until <= valid_from:
        raise ValidationError('valid_until must be after valid_from')
    grant = AccessGrant(organization_id=org_id, zone_id=zone.id, subject_type=subject_type,
                        subject_id=subject_id, subject_value=subject_value[:128] if subject_value else None,
                        any_time=_bool(data, 'any_time', False), valid_from=valid_from, valid_until=valid_until,
                        note=(data.get('note') or '')[:255] or None, created_by=_user_id())
    db.session.add(grant)
    db.session.commit()
    _audit('create', 'access_grant', grant.id, org_id, new=grant.to_dict())
    return success_response(_grant_dicts([grant])[0], 'Permission added', 201)


@bp.route('/<org_id>/access/grants/<grant_id>', methods=['DELETE'])
@jwt_required()
@require_permission('cameras:update')
def delete_grant(org_id, grant_id):
    _guard(org_id)
    grant = AccessGrant.query.filter_by(id=grant_id, organization_id=org_id).first()
    if grant is None:
        raise NotFoundError('Permission')
    old = grant.to_dict()
    db.session.delete(grant)
    db.session.commit()
    _audit('delete', 'access_grant', grant_id, org_id, old=old)
    return success_response(None, 'Permission removed')


# ── watchlist ───────────────────────────────────────────────────────────────

@bp.route('/<org_id>/access/watchlist', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def list_watchlist(org_id):
    _guard(org_id)
    entries = (AccessWatchlist.query.filter_by(organization_id=org_id)
               .order_by(AccessWatchlist.created_at.desc()).all())
    return success_response({'entries': [e.to_dict() for e in entries]})


@bp.route('/<org_id>/access/watchlist', methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
def create_watch(org_id):
    """{person_type: employee|visitor, employee_id | visitor_id, level: blocked|watch, reason, expires_at}."""
    _guard(org_id)
    data = _body()
    person_type = _choice(data.get('person_type'), ('employee', 'visitor'), 'person_type')
    model, key = (Employee, 'employee_id') if person_type == 'employee' else (OrganizationVisitor, 'visitor_id')
    person_id = data.get(key)
    if not person_id or model.query.filter_by(id=person_id, organization_id=org_id).first() is None:
        raise ValidationError(f'{key} must be a {person_type} of this organization')
    if AccessWatchlist.query.filter_by(organization_id=org_id, is_active=True, **{key: person_id}).first():
        raise ConflictError('This person is already on the watchlist')
    entry = AccessWatchlist(organization_id=org_id, person_type=person_type, created_by=_user_id(),
                            level=_choice(data.get('level', 'blocked'), WATCH_LEVELS, 'level'),
                            reason=(data.get('reason') or '')[:500] or None,
                            expires_at=_utc(data.get('expires_at'), 'expires_at'), **{key: person_id})
    db.session.add(entry)
    db.session.commit()
    _audit('create', 'access_watchlist', entry.id, org_id, new=entry.to_dict())
    return success_response(entry.to_dict(), 'Added to the watchlist', 201)


@bp.route('/<org_id>/access/watchlist/<entry_id>', methods=['PUT'])
@jwt_required()
@require_permission('cameras:update')
def update_watch(org_id, entry_id):
    """{level, reason, is_active, expires_at}."""
    _guard(org_id)
    entry = AccessWatchlist.query.filter_by(id=entry_id, organization_id=org_id).first()
    if entry is None:
        raise NotFoundError('Watchlist entry')
    old, data = entry.to_dict(), _body()
    if 'level' in data:
        entry.level = _choice(data.get('level'), WATCH_LEVELS, 'level')
    if 'reason' in data:
        entry.reason = (data.get('reason') or '')[:500] or None
    if 'is_active' in data:
        entry.is_active = _bool(data, 'is_active', True)
    if 'expires_at' in data:
        entry.expires_at = _utc(data.get('expires_at'), 'expires_at')
    db.session.commit()
    _audit('update', 'access_watchlist', entry.id, org_id, old=old, new=entry.to_dict())
    return success_response(entry.to_dict(), 'Watchlist entry updated')


@bp.route('/<org_id>/access/watchlist/<entry_id>', methods=['DELETE'])
@jwt_required()
@require_permission('cameras:update')
def delete_watch(org_id, entry_id):
    _guard(org_id)
    entry = AccessWatchlist.query.filter_by(id=entry_id, organization_id=org_id).first()
    if entry is None:
        raise NotFoundError('Watchlist entry')
    old = entry.to_dict()
    db.session.delete(entry)
    db.session.commit()
    _audit('delete', 'access_watchlist', entry_id, org_id, old=old)
    return success_response(None, 'Removed from the watchlist')


# ── visits ──────────────────────────────────────────────────────────────────

def _visit(org_id, visit_id):
    visit = VisitorHistoryDetails.query.filter_by(id=visit_id, organization_id=org_id).first()
    if visit is None:
        raise NotFoundError('Visit')
    return visit


def _visit_dict(visit):
    return {
        'visit_id': visit.id, 'zone_ids': sorted(z.id for z in visit.allowed_zones),
        'start_time': visit.access_start_time.strftime('%H:%M') if visit.access_start_time else None,
        'end_time': visit.access_end_time.strftime('%H:%M') if visit.access_end_time else None,
    }


@bp.route('/<org_id>/access/visits/<visit_id>', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def get_visit_access(org_id, visit_id):
    _guard(org_id)
    return success_response(_visit_dict(_visit(org_id, visit_id)))


@bp.route('/<org_id>/access/visits/<visit_id>', methods=['PUT'])
@jwt_required()
@require_any_permission('cameras:update', 'visitors:update')
def set_visit_access(org_id, visit_id):
    """{zone_ids, start_time, end_time}: the zones a visit allows and its daily visit hours."""
    _guard(org_id)
    visit = _visit(org_id, visit_id)
    old, data = _visit_dict(visit), _body()
    if 'zone_ids' in data:
        zone_ids = data.get('zone_ids') or []
        if not isinstance(zone_ids, list):
            raise ValidationError('zone_ids must be a list')
        zones = AccessZone.query.filter(AccessZone.id.in_(zone_ids), AccessZone.organization_id == org_id).all() \
            if zone_ids else []
        if len(zones) != len(set(zone_ids)):
            raise ValidationError("Some zones don't exist in this organization")
        visit.allowed_zones = zones
    if 'start_time' in data:
        visit.access_start_time = _time(data.get('start_time'), 'start_time')
    if 'end_time' in data:
        visit.access_end_time = _time(data.get('end_time'), 'end_time')
    if visit.access_start_time and visit.access_end_time and visit.access_end_time <= visit.access_start_time:
        raise ValidationError('end_time must be after start_time')
    db.session.commit()
    _audit('update', 'visit_access', visit.id, org_id, old=old, new=_visit_dict(visit))
    return success_response(_visit_dict(visit), 'Visit access updated')


# ── emergency override ──────────────────────────────────────────────────────

def _emergency_dict(org_id):
    until = AccessRulesService.emergency_until(org_id)
    active = bool(until and until > datetime.utcnow())
    return {'active': active, 'until': until.isoformat() + 'Z' if active else None}


@bp.route('/<org_id>/access/emergency', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def get_emergency(org_id):
    _guard(org_id)
    return success_response(_emergency_dict(org_id))


@bp.route('/<org_id>/access/emergency', methods=['POST'])
@jwt_required()
@require_permission('cameras:read')
def start_emergency(org_id):
    """{minutes}: suspend zone and time violations (blocklist, unknown people and spoofs still alert)."""
    _guard(org_id)
    minutes = _body().get('minutes')
    if not isinstance(minutes, int) or isinstance(minutes, bool) or not 1 <= minutes <= MAX_EMERGENCY_MINUTES:
        raise ValidationError(f'minutes must be a whole number from 1 to {MAX_EMERGENCY_MINUTES}')
    AccessRulesService.set_emergency(org_id, minutes)
    db.session.commit()
    state = _emergency_dict(org_id)
    _audit('emergency_start', 'access_emergency', org_id, org_id, new=state)
    return success_response(state, 'Emergency override started')


@bp.route('/<org_id>/access/emergency', methods=['DELETE'])
@jwt_required()
@require_permission('cameras:read')
def end_emergency(org_id):
    _guard(org_id)
    AccessRulesService.set_emergency(org_id, 0)
    db.session.commit()
    _audit('emergency_end', 'access_emergency', org_id, org_id)
    return success_response(_emergency_dict(org_id), 'Emergency override ended')
