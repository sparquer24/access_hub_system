"""
Organization modules: which product areas an organization has switched on.

The single source of truth is `organizations.enabled_features` (set in the
organization form). Every module works on its own or with any combination of
the others:

    employee_attendance  Employee Management: attendance, shifts, leaves,
                         holidays, correction requests, payroll reports
    visitor_management   Visitor Management: check-in/out, pre-registration,
                         passes, kiosk, visitor alerts
    access_control       Access Control: unauthorized-person alerts, floor logs
                         for everyone, on-site roster
    lpr_integration      License Plate Recognition: vehicle register, lists
    event_management     Event Management: events, registrations, QR check-in

Shared building blocks are not modules: the employee directory (people whose
faces are authorized), locations, cameras and the floor log are used by
whichever modules are on. `subscription_tier` / `subscription_plan` are billing
labels and never decide access.
"""

from functools import wraps

from flask import g, request

EMPLOYEE_ATTENDANCE = 'employee_attendance'
VISITOR_MANAGEMENT = 'visitor_management'
ACCESS_CONTROL = 'access_control'
LPR = 'lpr_integration'
EVENT_MANAGEMENT = 'event_management'

MODULES = (EMPLOYEE_ATTENDANCE, VISITOR_MANAGEMENT, ACCESS_CONTROL, LPR, EVENT_MANAGEMENT)

MODULE_LABELS = {
    EMPLOYEE_ATTENDANCE: 'Employee Management',
    VISITOR_MANAGEMENT: 'Visitor Management',
    ACCESS_CONTROL: 'Access Control',
    LPR: 'License Plate Recognition',
    EVENT_MANAGEMENT: 'Event Management',
}

# A missing key keeps what the web app has always shown: attendance on unless it
# was switched off, everything else off.
_MISSING_KEY_DEFAULT = {
    EMPLOYEE_ATTENDANCE: True,
    VISITOR_MANAGEMENT: False,
    ACCESS_CONTROL: False,
    LPR: False,
    EVENT_MANAGEMENT: False,
}

# Modules added after module selection existed: never switched on by the
# "never configured -> everything on" fallback below.
_EXPLICIT_ONLY = (EVENT_MANAGEMENT,)


def modules_from_features(enabled_features):
    """{module: bool} for an organization's enabled_features JSON."""
    features = enabled_features if isinstance(enabled_features, dict) else {}
    if not features:
        # Never configured (created before module selection existed): keep
        # everything working rather than silently switching modules off.
        return {key: key not in _EXPLICIT_ONLY for key in MODULES}
    return {key: bool(features.get(key, _MISSING_KEY_DEFAULT[key])) for key in MODULES}


def org_modules(organization):
    """{module: bool} for an Organization row (all False when it doesn't exist)."""
    if organization is None:
        return {key: False for key in MODULES}
    return modules_from_features(organization.enabled_features)


def modules_for_org_id(organization_id):
    """Cached per request: several checks in one request cost one query."""
    if not organization_id:
        return None
    cache = getattr(g, '_org_modules_cache', None)
    if cache is None:
        cache = {}
        try:
            g._org_modules_cache = cache
        except RuntimeError:  # outside an app context
            pass
    if organization_id not in cache:
        from ..models import Organization
        org = Organization.query.filter_by(id=str(organization_id)).first()
        cache[organization_id] = org_modules(org) if org else None
    return cache[organization_id]


def has_module(organization_id, *keys):
    """True when the organization has any of `keys` switched on."""
    modules = modules_for_org_id(organization_id)
    return bool(modules) and any(modules.get(k) for k in keys)


def module_disabled_message(keys):
    names = ' or '.join(MODULE_LABELS.get(k, k) for k in keys)
    return f"{names} is not enabled for this organization"


def assert_module(organization_id, *keys):
    """Raise 403 unless the organization has any of `keys` switched on."""
    from .exceptions import ForbiddenError
    if not has_module(organization_id, *keys):
        raise ForbiddenError(module_disabled_message(keys))


def request_organization_id():
    """
    The organization a request is about: the URL (org_id / organization_id),
    then ?organization_id=, then a JSON body's organization_id, then the
    caller's own organization. None for a super admin working across all
    organizations.
    """
    view_args = request.view_args or {}
    org_id = view_args.get('org_id') or view_args.get('organization_id')
    if org_id:
        return org_id
    org_id = request.args.get('organization_id')
    if org_id:
        return org_id
    if request.is_json:
        body = request.get_json(silent=True)
        if isinstance(body, dict) and body.get('organization_id'):
            return body['organization_id']
    from .helpers import get_current_user
    user = get_current_user() or {}
    return user.get('organization_id')


def guard_blueprint(bp, *keys, exempt=()):
    """
    Refuse every request of a blueprint (403) when the organization it is about
    doesn't have any of `keys`. Endpoints in `exempt` (view function names) skip
    the check. Requests with no organization (super admin, all organizations)
    pass; per-organization data is still filtered by the routes themselves.
    """
    @bp.before_request
    def _require_modules():
        if request.method == 'OPTIONS':
            return None
        endpoint = (request.endpoint or '').rsplit('.', 1)[-1]
        if endpoint in exempt:
            return None
        org_id = request_organization_id()
        if org_id and not has_module(org_id, *keys):
            from flask import jsonify
            return jsonify({
                'success': False,
                'message': module_disabled_message(keys),
                'error_code': 'MODULE_DISABLED',
                'modules_required': list(keys),
            }), 403
        return None

    return _require_modules


def require_module(*keys):
    """Route decorator: 403 unless the request's organization has any of `keys`."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            org_id = request_organization_id()
            if org_id and not has_module(org_id, *keys):
                from flask import jsonify
                return jsonify({
                    'success': False,
                    'message': module_disabled_message(keys),
                    'error_code': 'MODULE_DISABLED',
                    'modules_required': list(keys),
                }), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator
