"""
Unified floor log: every movement of employees, visitors and unrecognised people
on an organization's premises (cameras, reception, kiosk).

Organization-scoped (callers see only their own organization; super admins any),
limited to the person types the organization's modules include, and closed to
staff roles (employees see their own attendance elsewhere).
"""
from datetime import datetime

from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from ...services.floor_log_service import FloorLogService, PERSON_TYPES
from ...utils import modules as mod
from ...utils.exceptions import ForbiddenError
from ...utils.helpers import (
    STAFF_ROLES, assert_org_access, current_role_name, error_response, success_response,
)

bp = Blueprint('floor_logs', __name__, url_prefix='/api/v2/organizations')

PEOPLE_MODULES = (mod.EMPLOYEE_ATTENDANCE, mod.VISITOR_MANAGEMENT, mod.ACCESS_CONTROL)


def _guard(org_id):
    assert_org_access(org_id)
    if current_role_name() in STAFF_ROLES:
        raise ForbiddenError('Access denied: floor logs are for administrators and security staff')
    mod.assert_module(org_id, *PEOPLE_MODULES)


def _date_arg(name):
    value = request.args.get(name)
    if not value:
        return None
    return datetime.strptime(value, '%Y-%m-%d').date()


@bp.route('/<org_id>/floor-logs', methods=['GET'])
@jwt_required()
def list_floor_logs(org_id):
    """
    Floor log of an organization, newest first
    ---
    tags:
      - Floor Logs
    security:
      - Bearer: []
    parameters:
      - {name: org_id, in: path, type: string, required: true}
      - {name: person_type, in: query, type: string, description: "employee, visitor, unknown (comma-separated)"}
      - {name: access_status, in: query, type: string, enum: [authorized, unauthorized]}
      - {name: direction, in: query, type: string, enum: [ENTRY, EXIT, SEEN]}
      - {name: camera_id, in: query, type: string}
      - {name: location_id, in: query, type: string}
      - {name: source, in: query, type: string, enum: [camera, reception, kiosk, pre_registration]}
      - {name: q, in: query, type: string, description: "Name, employee code or phone"}
      - {name: date_from, in: query, type: string, format: date, description: "Organization-local date"}
      - {name: date_to, in: query, type: string, format: date}
      - {name: limit, in: query, type: integer, default: 50}
      - {name: offset, in: query, type: integer, default: 0}
    responses:
      200:
        description: "{logs, total, limit, offset, summary}"
      403:
        description: Another organization, staff role, or no people module enabled
    """
    _guard(org_id)
    try:
        filters = {
            'person_types': [t.strip().lower() for t in (request.args.get('person_type') or '').split(',') if t.strip()],
            'access_status': (request.args.get('access_status') or '').lower() or None,
            'direction': request.args.get('direction'),
            'camera_id': request.args.get('camera_id'),
            'location_id': request.args.get('location_id'),
            'employee_id': request.args.get('employee_id'),
            'visitor_id': request.args.get('visitor_id'),
            'source': request.args.get('source'),
            'floor': request.args.get('floor'),
            'q': request.args.get('q'),
            'date_from': _date_arg('date_from'),
            'date_to': _date_arg('date_to'),
            'limit': max(1, min(int(request.args.get('limit', 50)), 200)),
            'offset': max(0, int(request.args.get('offset', 0))),
        }
    except ValueError:
        return error_response('Invalid filter: dates are YYYY-MM-DD, limit/offset are numbers', 400)
    if filters['access_status'] not in (None, 'authorized', 'unauthorized'):
        return error_response('access_status must be authorized or unauthorized', 400)
    if any(t not in PERSON_TYPES for t in filters['person_types']):
        return error_response(f"person_type must be among {', '.join(PERSON_TYPES)}", 400)

    logs, total, summary = FloorLogService.list_logs(org_id, filters)
    return success_response({
        'logs': FloorLogService.serialize_many(logs),
        'total': total,
        'limit': filters['limit'],
        'offset': filters['offset'],
        'summary': summary,
    })


@bp.route('/<org_id>/floor-logs/<log_id>/snapshot', methods=['GET'])
@jwt_required()
def floor_log_snapshot(org_id, log_id):
    """
    Photo of the person for one floor log row (loaded on demand, not in lists)
    ---
    tags:
      - Floor Logs
    security:
      - Bearer: []
    responses:
      200:
        description: "{image: data URL}"
      404:
        description: No such row in this organization, or no photo
    """
    _guard(org_id)
    log = FloorLogService.get_log(org_id, log_id)
    if log is None:
        return error_response('Floor log not found', 404)
    modules = mod.modules_for_org_id(org_id)
    from ...services.floor_log_service import visible_person_types
    if log.person_type not in visible_person_types(modules):
        return error_response('Floor log not found', 404)
    image = FloorLogService.snapshot_data_url(log)
    if not image:
        return error_response('No photo for this entry', 404)
    return success_response({'image': image})
