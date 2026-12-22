"""
Entrances API (v2): physical entrances, each camera's direction configuration at an
entrance (role, crossing lines, inside / outside zones, sensitivity), its validation and
activation, the configuration history, and the crossings they produce.

Every route is under /api/v2/organizations/<organization_id>/...: the caller must be allowed
that organization (super admins: any), and every camera, entrance and crossing is looked up
within it, so one organization's configuration can never read or change another's.
"""
from datetime import datetime

from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from ...middlewares.rbac_middleware import require_permission
from ...models import Camera
from ...services.entrance_service import EntranceService
from ...services.camera_log_service import CameraLogService
from ...utils.exceptions import NotFoundError, ValidationError
from ...utils.helpers import assert_org_access, get_current_user, success_response

bp = Blueprint('entrances_api', __name__)


def _actor():
    user = get_current_user() or {}
    return user.get('username') or user.get('email') or user.get('id')


def _camera(organization_id, camera_id):
    camera = Camera.query.filter_by(id=camera_id, organization_id=organization_id, deleted_at=None).first()
    if camera is None:
        raise NotFoundError('Camera')
    return camera


def _body():
    data = request.get_json(silent=True)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValidationError('JSON object expected')
    return data


def _config_response(camera):
    config = EntranceService.get_config(camera)
    return {
        'camera': {'id': camera.id, 'name': camera.name, 'camera_type': camera.camera_type,
                   'is_active': camera.is_active},
        'config': config.to_dict() if config else None,
        'status': config.status if config else 'not_configured',
    }


def _log_change(camera, message, details=None):
    CameraLogService.log(camera, 'entrance_config_changed', 'success', message, details, source='api', commit=True)


# ── entrances ────────────────────────────────────────────────────────────────

@bp.route('/<string:organization_id>/entrances/overview', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def entrances_overview(organization_id):
    """
    Entrances with their cameras, configuration status and camera health
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    parameters:
      - {name: organization_id, in: path, type: string, required: true}
    responses:
      200: {description: "{entrances: [...], unassigned_cameras: [...]}"}
    """
    assert_org_access(organization_id)
    return success_response(data=EntranceService.overview(organization_id))


@bp.route('/<string:organization_id>/entrances', methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
def create_entrance(organization_id):
    """
    Create an entrance (a physical gate, door or reception area)
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    parameters:
      - {name: organization_id, in: path, type: string, required: true}
      - in: body
        name: body
        schema:
          type: object
          required: [name]
          properties:
            name: {type: string, example: Main Gate}
            description: {type: string}
            location_id: {type: string}
            correlation_window_seconds: {type: number, example: 10}
            hold_seconds: {type: number, example: 4}
            realtime_delay_seconds: {type: number, example: 15}
            max_delay_seconds: {type: number, example: 300}
    responses:
      201: {description: Created}
    """
    assert_org_access(organization_id)
    entrance = EntranceService.create_entrance(organization_id, _body())
    return success_response(data=entrance.to_dict(), message='Entrance created', status_code=201)


@bp.route('/<string:organization_id>/entrances/<string:entrance_id>', methods=['PUT'])
@jwt_required()
@require_permission('cameras:update')
def update_entrance(organization_id, entrance_id):
    """
    Update an entrance
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    responses:
      200: {description: Updated}
    """
    assert_org_access(organization_id)
    entrance = EntranceService.get_entrance(entrance_id, organization_id)
    data = {k: v for k, v in _body().items() if k != 'organization_id'}
    return success_response(data=EntranceService.update_entrance(entrance, data).to_dict(), message='Entrance updated')


@bp.route('/<string:organization_id>/entrances/<string:entrance_id>', methods=['DELETE'])
@jwt_required()
@require_permission('cameras:update')
def delete_entrance(organization_id, entrance_id):
    """
    Delete an entrance (its cameras must be deactivated first)
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    responses:
      200: {description: Deleted}
    """
    assert_org_access(organization_id)
    EntranceService.delete_entrance(EntranceService.get_entrance(entrance_id, organization_id), actor=_actor())
    return success_response(message='Entrance deleted')


# ── one camera's configuration ───────────────────────────────────────────────

@bp.route('/<string:organization_id>/cameras/<string:camera_id>/entrance-config', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def get_entrance_config(organization_id, camera_id):
    """
    A camera's entrance configuration (draft, active version, status)
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    responses:
      200: {description: Configuration}
    """
    assert_org_access(organization_id)
    return success_response(data=_config_response(_camera(organization_id, camera_id)))


@bp.route('/<string:organization_id>/cameras/<string:camera_id>/entrance-config', methods=['PUT'])
@jwt_required()
@require_permission('cameras:update')
def save_entrance_config(organization_id, camera_id):
    """
    Save a camera's draft configuration (a change needs validation before it runs)
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    parameters:
      - in: body
        name: body
        schema:
          type: object
          required: [entrance_id, config]
          properties:
            entrance_id: {type: string}
            config:
              type: object
              description: >
                {role: ENTRY|EXIT|BOTH|MONITOR, lines: [{p1: [x,y], p2: [x,y], inside: 1|-1,
                kind: BOTH|ENTRY|EXIT}], inside_zone: [[x,y]...], outside_zone: [[x,y]...],
                sensitivity: 0-1, min_track_confidence: 0-1}. Coordinates are 0-1 of the frame.
    responses:
      200: {description: Saved}
      400: {description: Invalid geometry}
    """
    assert_org_access(organization_id)
    camera = _camera(organization_id, camera_id)
    data = _body()
    before = EntranceService.get_config(camera)
    before_version = before.version if before else None
    config = EntranceService.save_config(camera, data, actor=_actor())
    if config.version != before_version:
        _log_change(camera, f'Entrance configuration saved (version {config.version}, needs validation)',
                    {'version': config.version, 'entrance_id': config.entrance_id})
    return success_response(data=_config_response(camera), message='Configuration saved')


@bp.route('/<string:organization_id>/cameras/<string:camera_id>/entrance-config', methods=['DELETE'])
@jwt_required()
@require_permission('cameras:update')
def remove_entrance_config(organization_id, camera_id):
    """
    Remove a camera from its entrance (deactivate it first)
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    responses:
      200: {description: Removed}
    """
    assert_org_access(organization_id)
    camera = _camera(organization_id, camera_id)
    EntranceService.remove_config(camera, actor=_actor())
    _log_change(camera, 'Entrance configuration removed')
    return success_response(data=_config_response(camera), message='Configuration removed')


@bp.route('/<string:organization_id>/cameras/<string:camera_id>/entrance-config/validate', methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
def validate_entrance_config(organization_id, camera_id):
    """
    Validate the draft with sample walks drawn on the preview
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    parameters:
      - in: body
        name: body
        schema:
          type: object
          properties:
            samples:
              type: array
              items:
                type: object
                properties:
                  expected: {type: string, enum: [ENTRY, EXIT, NONE]}
                  points: {type: array, items: {type: array, items: {type: number}}}
                  label: {type: string}
    responses:
      200: {description: "Validation result in config.validation_result"}
    """
    assert_org_access(organization_id)
    camera = _camera(organization_id, camera_id)
    EntranceService.validate_samples(camera, _body().get('samples'), actor=_actor())
    return success_response(data=_config_response(camera))


@bp.route('/<string:organization_id>/cameras/<string:camera_id>/entrance-config/test-crossings', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def entrance_test_crossings(organization_id, camera_id):
    """
    Live test crossings of the current draft (someone walking through while it is being validated)
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    responses:
      200: {description: Test crossings, newest first}
    """
    assert_org_access(organization_id)
    camera = _camera(organization_id, camera_id)
    since = None
    if request.args.get('since'):
        try:
            since = datetime.fromisoformat(request.args['since'].replace('Z', ''))
        except ValueError:
            raise ValidationError('since must be an ISO date-time')
    items = [c.to_dict(include_snapshot=True) for c in EntranceService.test_crossings(camera, since=since)]
    return success_response(data=items)


@bp.route('/<string:organization_id>/cameras/<string:camera_id>/entrance-config/confirm-live-test',
          methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
def confirm_live_test(organization_id, camera_id):
    """
    Confirm that these live test crossings were classified correctly (validates the draft)
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    parameters:
      - in: body
        name: body
        schema: {type: object, properties: {crossing_ids: {type: array, items: {type: string}}}}
    responses:
      200: {description: "Validation result in config.validation_result"}
    """
    assert_org_access(organization_id)
    camera = _camera(organization_id, camera_id)
    EntranceService.confirm_live_test(camera, _body().get('crossing_ids'), actor=_actor())
    return success_response(data=_config_response(camera))


@bp.route('/<string:organization_id>/cameras/<string:camera_id>/entrance-config/activate', methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
def activate_entrance_config(organization_id, camera_id):
    """
    Activate the validated version: from now on this camera's attendance comes from crossings only
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    responses:
      200: {description: Activated}
      409: {description: Not validated}
    """
    assert_org_access(organization_id)
    camera = _camera(organization_id, camera_id)
    config = EntranceService.activate(camera, actor=_actor())
    _log_change(camera, f'Entrance configuration version {config.active_version} activated',
                {'version': config.active_version, 'entrance_id': config.entrance_id})
    return success_response(data=_config_response(camera), message='Configuration activated')


@bp.route('/<string:organization_id>/cameras/<string:camera_id>/entrance-config/deactivate', methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
def deactivate_entrance_config(organization_id, camera_id):
    """
    Deactivate: the camera goes back to its label-based (CHECK_IN / CHECK_OUT) behaviour
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    responses:
      200: {description: Deactivated}
    """
    assert_org_access(organization_id)
    camera = _camera(organization_id, camera_id)
    EntranceService.deactivate(camera, actor=_actor())
    _log_change(camera, 'Entrance configuration deactivated')
    return success_response(data=_config_response(camera), message='Configuration deactivated')


@bp.route('/<string:organization_id>/cameras/<string:camera_id>/entrance-config/history', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def entrance_config_history(organization_id, camera_id):
    """
    Every change of the camera's entrance configuration, newest first
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    responses:
      200: {description: History}
    """
    assert_org_access(organization_id)
    camera = _camera(organization_id, camera_id)
    return success_response(data=[h.to_dict() for h in EntranceService.history(camera)])


# ── crossings ────────────────────────────────────────────────────────────────

@bp.route('/<string:organization_id>/entrance-crossings', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def list_crossings(organization_id):
    """
    Crossings (one per physical crossing), newest first
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    parameters:
      - {name: entrance_id, in: query, type: string}
      - {name: status, in: query, type: string, description: "comma-separated: pending,recorded,uncertain,dismissed,ignored,test"}
      - {name: employee_id, in: query, type: string}
      - {name: limit, in: query, type: integer}
    responses:
      200: {description: Crossings}
    """
    assert_org_access(organization_id)
    try:
        limit = int(request.args.get('limit', 100))
    except ValueError:
        raise ValidationError('limit must be a number')
    items = EntranceService.list_crossings(organization_id, entrance_id=request.args.get('entrance_id'),
                                           status=request.args.get('status'),
                                           employee_id=request.args.get('employee_id'), limit=limit)
    return success_response(data=[c.to_dict() for c in items])


@bp.route('/<string:organization_id>/entrance-crossings/<string:crossing_id>', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def get_crossing(organization_id, crossing_id):
    """
    One crossing with its snapshot and every camera's view
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    responses:
      200: {description: Crossing}
    """
    assert_org_access(organization_id)
    return success_response(data=EntranceService.get_crossing(crossing_id, organization_id)
                            .to_dict(include_snapshot=True))


@bp.route('/<string:organization_id>/entrance-crossings/<string:crossing_id>/review', methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
def review_crossing(organization_id, crossing_id):
    """
    Decide an uncertain crossing: approve (record attendance, optionally with a corrected direction) or dismiss
    ---
    tags: [Entrances]
    security: [{Bearer: []}]
    parameters:
      - in: body
        name: body
        schema:
          type: object
          required: [action]
          properties:
            action: {type: string, enum: [approve, dismiss]}
            direction: {type: string, enum: [ENTRY, EXIT]}
            note: {type: string}
    responses:
      200: {description: Reviewed}
    """
    assert_org_access(organization_id)
    data = _body()
    crossing = EntranceService.get_crossing(crossing_id, organization_id)
    EntranceService.review(crossing, data.get('action'), direction=data.get('direction'),
                           note=data.get('note'), actor=_actor())
    return success_response(data=crossing.to_dict(), message='Crossing reviewed')
