"""
Cameras API routes (v2).

Configuration (CRUD, enable/disable, processing switches), live health
(status, preview thumbnail, live view) and camera logs. Every endpoint is scoped
to the caller's organization; super admins may act on any organization.
Stream URLs are write-only: responses carry source_url_masked.
"""

import time

import redis
from flask import Blueprint, request, current_app, make_response
from flask_jwt_extended import jwt_required
from ...utils.helpers import (
    assert_org_access,
    assert_record_org,
    scoped_organization_id,
    success_response,
    error_response,
    validate_request,
    validate_query,
    get_current_user
)
from ...models import Camera
from ...schemas.camera import (
    CameraSchema,
    CameraCreateSchema,
    CameraUpdateSchema,
    CameraListSchema,
    CameraHeartbeatSchema,
    CameraLogListSchema,
    CameraStatusListSchema,
)
from ...services.camera_service import CameraService
from ...services.camera_log_service import CameraLogService
from ...services.camera_runtime_service import CameraRuntimeService
from ...services.live_view_service import LiveViewService
from ...middlewares.rbac_middleware import require_permission

bp = Blueprint('cameras_api', __name__, url_prefix='/api/v2/cameras')

# Upper bound for one batch status request (the UI asks for one organization's cameras)
MAX_STATUS_CAMERAS = 500


def _actor():
    user = get_current_user() or {}
    return user.get('username') or user.get('email') or user.get('id')


def _camera_for(camera_id):
    """The camera, if it exists and the caller may access its organization (404 / 403 otherwise)."""
    camera = CameraService.get_camera(camera_id)
    assert_org_access(camera.organization_id)
    return camera


def _dump(camera, runtime=None):
    data = CameraSchema().dump(camera)
    data['runtime'] = runtime if runtime is not None else CameraRuntimeService.describe_many([camera])[camera.id]
    return data


@bp.route('', methods=['POST'])
@jwt_required()
@require_permission('cameras:create')
@validate_request(CameraCreateSchema)
def create_camera():
    """
    Register a camera
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    description: >
      The camera starts streaming automatically (camera manager) when it is enabled and has
      an rtsp:// source_url. No Docker or code change is needed per camera.
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [organization_id, location_id, name, camera_type, source_type]
          properties:
            organization_id: {type: string}
            location_id: {type: string, description: Must belong to the same organization}
            name: {type: string, example: "Main Gate Camera 1"}
            camera_type: {type: string, enum: [CHECK_IN, CHECK_OUT, CCTV]}
            source_type: {type: string, enum: [IP_CAMERA, USB_CAMERA, RTSP_STREAM]}
            source_url: {type: string, example: "rtsp://user:pass@192.168.1.100:554/stream", description: Write-only}
            stream_url: {type: string}
            source_config: {type: object, description: "e.g. {substream_url: rtsp://...}"}
            fps: {type: integer, example: 10}
            is_active: {type: boolean}
            detection_enabled: {type: boolean}
            recognition_enabled: {type: boolean}
    responses:
      201: {description: Camera created}
      400: {description: Invalid stream URL or location of another organization}
      403: {description: Another organization}
      409: {description: Camera with this name already exists}
    """
    data = request.validated_data
    assert_org_access(data.get('organization_id'))
    camera = CameraService.create_camera(data, actor=_actor())
    return success_response(data=_dump(camera), message='Camera created successfully', status_code=201)


@bp.route('', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
@validate_query(CameraListSchema)
def list_cameras():
    """
    List cameras with their live status
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    parameters:
      - {name: page, in: query, type: integer, default: 1}
      - {name: per_page, in: query, type: integer, default: 20}
      - {name: search, in: query, type: string}
      - {name: organization_id, in: query, type: string, description: Super admins only; others always get their own}
      - {name: location_id, in: query, type: string}
      - {name: camera_type, in: query, type: string, enum: [CHECK_IN, CHECK_OUT, CCTV]}
      - {name: status, in: query, type: string}
      - {name: is_active, in: query, type: boolean}
    responses:
      200:
        description: items (each with a runtime object, see GET /status) and pagination
    """
    filters = dict(request.validated_query)
    page = filters.pop('page', 1)
    per_page = filters.pop('per_page', 20)
    organization_id = scoped_organization_id(filters.pop('organization_id', None))

    pagination = CameraService.list_cameras(filters, organization_id).paginate(
        page=page, per_page=per_page, error_out=False)
    runtime = CameraRuntimeService.describe_many(pagination.items)
    items = [_dump(c, runtime[c.id]) for c in pagination.items]
    return success_response(data={
        'items': items,
        'pagination': {
            'page': pagination.page,
            'per_page': pagination.per_page,
            'total': pagination.total,
            'pages': pagination.pages,
            'has_next': pagination.has_next,
            'has_prev': pagination.has_prev,
        },
    })


@bp.route('/status', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
@validate_query(CameraStatusListSchema)
def list_camera_status():
    """
    Live status of an organization's cameras (lightweight, for polling)
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    description: >
      One database query and one Redis round trip regardless of the number of cameras.
      connection_status: online | connecting | disconnected | error | offline | disabled | not_configured.
      "online" requires a frame from the stream within the last 20 s; a registered camera is
      never reported online just because it exists.
      processing_status: processing | waiting | paused | stopped.
      preview_ts changes when a newer thumbnail is available (GET /<id>/preview).
    parameters:
      - {name: organization_id, in: query, type: string}
      - {name: ids, in: query, type: string, description: Optional comma-separated camera ids}
    responses:
      200: {description: "{items: [runtime status], server_time}"}
    """
    params = request.validated_query
    organization_id = scoped_organization_id(params.get('organization_id'))
    query = Camera.query.filter(Camera.deleted_at == None)
    if organization_id:
        query = query.filter(Camera.organization_id == organization_id)
    if params.get('ids'):
        query = query.filter(Camera.id.in_([i for i in params['ids'].split(',') if i][:MAX_STATUS_CAMERAS]))
    cameras = query.limit(MAX_STATUS_CAMERAS).all()
    statuses = CameraRuntimeService.describe_many(cameras)
    return success_response(data={'items': list(statuses.values()), 'server_time': time.time()})


@bp.route('/<string:camera_id>', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def get_camera(camera_id):
    """
    Get camera by ID, with its live status
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    parameters:
      - {name: camera_id, in: path, type: string, required: true}
    responses:
      200: {description: Camera details}
      403: {description: Another organization}
      404: {description: Not found}
    """
    return success_response(data=_dump(_camera_for(camera_id)))


@bp.route('/<string:camera_id>/status', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def get_camera_status(camera_id):
    """
    Live status of one camera (connection, processing, counters)
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    parameters:
      - {name: camera_id, in: path, type: string, required: true}
    responses:
      200: {description: Runtime status}
    """
    camera = _camera_for(camera_id)
    return success_response(data=CameraRuntimeService.describe_many([camera])[camera.id])


@bp.route('/<string:camera_id>/preview', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def get_camera_preview(camera_id):
    """
    Latest thumbnail of the camera's own stream (JPEG)
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    produces:
      - image/jpeg
    description: >
      Small JPEG (default 320 px wide) refreshed every few seconds by the frame extractor
      while the camera is enabled. 204 when no recent frame exists (disconnected / disabled).
      Supports If-None-Match, so unchanged previews cost a 304.
    parameters:
      - {name: camera_id, in: path, type: string, required: true}
    responses:
      200: {description: JPEG image}
      204: {description: No preview available}
      304: {description: Not modified}
    """
    camera = _camera_for(camera_id)
    if not camera.is_active:
        return '', 204
    try:
        jpeg, ts = CameraRuntimeService.preview(camera)
    except redis.RedisError as e:
        current_app.logger.warning(f"Preview unavailable for camera {camera_id}: {e}")
        return error_response('Preview service is unreachable', 503)
    if not jpeg:
        return '', 204

    etag = f'"{camera.id}-{ts}"'
    if request.headers.get('If-None-Match') == etag:
        response = make_response('', 304)
    else:
        response = make_response(jpeg)
        response.headers['Content-Type'] = 'image/jpeg'
    response.headers['ETag'] = etag
    response.headers['Cache-Control'] = 'private, no-cache'
    response.headers['X-Frame-Timestamp'] = str(ts)
    return response


@bp.route('/<string:camera_id>/logs', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
@validate_query(CameraLogListSchema)
def get_camera_logs(camera_id):
    """
    Camera logs (configuration changes, stream and processing events), newest first
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    parameters:
      - {name: camera_id, in: path, type: string, required: true}
      - {name: page, in: query, type: integer, default: 1}
      - {name: per_page, in: query, type: integer, default: 50}
      - {name: status, in: query, type: string, description: "success,warning,error"}
      - {name: event_type, in: query, type: string, description: Comma-separated event types}
      - {name: since, in: query, type: string, format: date-time}
    responses:
      200: {description: "items: [{event_type, status, message, details, source, created_at}], pagination"}
    """
    camera = _camera_for(camera_id)
    params = request.validated_query
    pagination = CameraLogService.query(
        camera.id, params.get('status'), params.get('event_type'), params.get('since')
    ).paginate(page=params['page'], per_page=params['per_page'], error_out=False)
    return success_response(data={
        'items': [log.to_dict() for log in pagination.items],
        'pagination': {
            'page': pagination.page,
            'per_page': pagination.per_page,
            'total': pagination.total,
            'pages': pagination.pages,
            'has_next': pagination.has_next,
            'has_prev': pagination.has_prev,
        },
    })


@bp.route('/<string:camera_id>', methods=['PUT'])
@jwt_required()
@require_permission('cameras:update')
@validate_request(CameraUpdateSchema)
def update_camera(camera_id):
    """
    Update a camera
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    description: >
      Only include fields to change. A masked or empty source_url keeps the current one.
      Stream-related changes restart that camera's stream within seconds; other cameras
      are not affected.
    parameters:
      - {name: camera_id, in: path, type: string, required: true}
      - in: body
        name: body
        schema:
          type: object
          properties:
            name: {type: string}
            location_id: {type: string}
            camera_type: {type: string, enum: [CHECK_IN, CHECK_OUT, CCTV]}
            source_url: {type: string}
            fps: {type: integer}
            is_active: {type: boolean}
            detection_enabled: {type: boolean}
            recognition_enabled: {type: boolean}
    responses:
      200: {description: Camera updated}
    """
    data = request.validated_data
    assert_record_org(Camera, camera_id, data.get('organization_id'))
    camera = CameraService.update_camera(camera_id, data, actor=_actor())
    return success_response(data=_dump(camera), message='Camera updated successfully')


@bp.route('/<string:camera_id>/enable', methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
def enable_camera(camera_id):
    """
    Enable a camera (stream + processing start)
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    parameters:
      - {name: camera_id, in: path, type: string, required: true}
    responses:
      200: {description: Enabled}
    """
    _camera_for(camera_id)
    camera = CameraService.set_enabled(camera_id, True, actor=_actor())
    return success_response(data=_dump(camera), message='Camera enabled')


@bp.route('/<string:camera_id>/disable', methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
def disable_camera(camera_id):
    """
    Disable a camera (stream, detection, recognition and attendance stop)
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    parameters:
      - {name: camera_id, in: path, type: string, required: true}
    responses:
      200: {description: Disabled}
    """
    _camera_for(camera_id)
    camera = CameraService.set_enabled(camera_id, False, actor=_actor())
    return success_response(data=_dump(camera), message='Camera disabled')


@bp.route('/<string:camera_id>/restart', methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
def restart_camera(camera_id):
    """
    Restart the camera's stream and processing
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    parameters:
      - {name: camera_id, in: path, type: string, required: true}
    responses:
      202: {description: Restart queued}
      400: {description: Camera is disabled}
      503: {description: Control channel unavailable}
    """
    _camera_for(camera_id)
    if not CameraService.request_restart(camera_id, actor=_actor()):
        return error_response('Pipeline control channel is unavailable', 503)
    return success_response(message='Restart requested', status_code=202)


@bp.route('/<string:camera_id>', methods=['DELETE'])
@jwt_required()
@require_permission('cameras:delete')
def delete_camera(camera_id):
    """
    Delete a camera (soft delete); its stream is stopped and its live data cleared
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    parameters:
      - {name: camera_id, in: path, type: string, required: true}
      - {name: hard_delete, in: query, type: boolean, default: false}
    responses:
      200: {description: Deleted}
    """
    hard_delete = request.args.get('hard_delete', 'false').lower() == 'true'
    assert_record_org(Camera, camera_id)
    CameraService.delete_camera(camera_id, soft_delete=not hard_delete, actor=_actor())
    return success_response(message='Camera deleted successfully')


@bp.route('/<string:camera_id>/heartbeat', methods=['POST'])
@jwt_required()
@require_permission('cameras:update')
@validate_request(CameraHeartbeatSchema)
def update_camera_heartbeat(camera_id):
    """
    Report camera status manually (the camera manager uses /api/internal)
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    parameters:
      - {name: camera_id, in: path, type: string, required: true}
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [status]
          properties:
            status: {type: string, enum: [online, offline, error, connecting, disconnected]}
            error_message: {type: string}
    responses:
      200: {description: Updated}
    """
    data = request.validated_data
    assert_record_org(Camera, camera_id)
    camera = CameraService.update_heartbeat(camera_id, data)
    return success_response(data=_dump(camera), message='Camera heartbeat updated successfully')


@bp.route('/<string:camera_id>/live', methods=['GET'])
@jwt_required()
@require_permission('cameras:read')
def get_camera_live(camera_id):
    """
    Latest live frame of a camera, with the faces found in it
    ---
    tags:
      - Cameras
    security:
      - Bearer: []
    description: >
      Poll this endpoint (a few times per second) to show a camera's live view. Frames come
      from the face recognition pipeline, which only publishes them while the camera is being
      watched, so the first call after a while returns available=false for a second or two.
    parameters:
      - {name: camera_id, in: path, type: string, required: true}
      - {name: since, in: query, type: number, required: false}
    responses:
      200: {description: "available, ts, age_seconds, width, height, changed, image, faces"}
    """
    camera = _camera_for(camera_id)

    settings = {
        'live_view_enabled': camera.live_view_enabled,
        'face_overlay_enabled': camera.face_overlay_enabled,
        'overlay_show_names': camera.overlay_show_names,
        'overlay_show_confidence': camera.overlay_show_confidence,
    }
    if not LiveViewService.is_configured():
        return success_response(data={'server_enabled': False, 'available': False, 'settings': settings})
    if not camera.live_view_enabled or not camera.is_active:
        return success_response(data={'server_enabled': True, 'available': False, 'settings': settings})

    since = request.args.get('since', type=float)
    try:
        frame = LiveViewService.get_latest(camera, since)
    except redis.RedisError as e:
        current_app.logger.warning(f"Live view unavailable for camera {camera_id}: {e}")
        return error_response('Live view service is unreachable', 503)

    return success_response(data={'server_enabled': True, 'settings': settings, **frame})
