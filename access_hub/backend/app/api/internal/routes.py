import hmac
import os
import uuid
from datetime import datetime, timezone
from flask import Blueprint, request, jsonify, current_app
from ...models.camera import Camera
from ...models.organization import Organization
from ...services.camera_service import CameraService
from ...services.camera_log_service import CameraLogService
from ...services.camera_runtime_service import CameraRuntimeService
from ...services.attendance_event_service import AttendanceEventService
from ...utils.exceptions import APIException
from ...utils.url_safety import redact
from ...models.employee import Employee
from ...models.attendance import AttendanceRecord
from ...models.visitor import OrganizationVisitor
from ...extensions import db, socketio
from ...utils.org_time import utc_to_org_local
from ...utils.modules import has_module, EMPLOYEE_ATTENDANCE, active_org_id
from ...services.floor_log_service import FloorLogService, REASON_LABELS
from ...services.entrance_service import EntranceService

bp = Blueprint('internal', __name__, url_prefix='/api/internal')


def _require_service_key():
    """The X-Service-Key header matches INTERNAL_SERVICE_KEY (constant-time compare).
    These routes hand out camera credentials and record attendance: nginx only lets
    /api/internal/lpr/event through from outside; the pipeline calls the backend directly."""
    expected = os.getenv('INTERNAL_SERVICE_KEY', '')
    given = request.headers.get('X-Service-Key') or ''
    return bool(expected) and hmac.compare_digest(given.encode('utf-8'), expected.encode('utf-8'))


def _camera_config(camera):
    """Everything the camera pipeline needs to process this camera's frames."""
    return {
        'id':                       camera.id,
        'organization_id':          camera.organization_id,
        'name':                     camera.name,
        'source_url':               camera.source_url,
        'source_config':            camera.source_config or {},
        'camera_type':              camera.camera_type,
        'management_type':          camera.management_type,
        'attendance_enabled':       camera.attendance_enabled,
        'visitor_tracking_enabled': camera.visitor_tracking_enabled,
        'fps':                      camera.fps,
        'floor':                    camera.location.floor if camera.location else None,
        'is_active':                camera.is_active,
        'detection_enabled':        camera.detection_enabled,
        'recognition_enabled':      camera.recognition_enabled,
    }


def _active_cameras():
    return Camera.query.join(Camera.organization).filter(
        Camera.deleted_at.is_(None), Camera.is_active.is_(True),
        Organization.is_active.is_(True), Organization.deleted_at.is_(None))


def _reject_event(camera, status_code, message, kind, details=None):
    """Refuse a pipeline event; when the camera is known, the refusal goes to its log."""
    if camera is not None:
        CameraLogService.log(camera, 'event_rejected', 'warning', f"{kind} rejected: {message}",
                             details, source='backend', commit=True)
    return jsonify({'success': False, 'message': message}), status_code


def _event_camera(data):
    """
    Resolve which organization a pipeline event belongs to, from the camera that saw it.
    Returns (camera, organization_id, error_response). camera is None for legacy cameras
    configured only by env vars; organization_id is None when the event carries no scope.
    """
    camera_id = data.get('camera_id') or None
    org_id    = data.get('organization_id') or None

    if camera_id:
        camera = Camera.query.filter(Camera.id == camera_id, Camera.deleted_at == None).first()
        if not camera:
            return None, None, (jsonify({'success': False, 'message': f'Camera {camera_id} not found or inactive'}), 404)
        if not active_org_id(camera.organization_id):
            return None, None, (jsonify(success=False, message='Organization is inactive'), 403)
        if not camera.is_active:
            # A disabled camera must never produce events (frames still queued when it was disabled)
            return None, None, _reject_event(camera, 404, f'Camera {camera_id} not found or inactive', 'Event')
        if org_id and org_id != camera.organization_id:
            return None, None, _reject_event(camera, 403, 'organization_id does not match the camera', 'Event',
                                             {'claimed_organization_id': org_id})
        return camera, camera.organization_id, None

    if not org_id and os.getenv('REQUIRE_EVENT_ORGANIZATION', 'false').lower() == 'true':
        return None, None, (jsonify({'success': False, 'message': 'camera_id or organization_id required'}), 400)
    if org_id and not active_org_id(org_id):
        return None, None, (jsonify(success=False, message='Organization is inactive'), 403)
    return None, org_id, None


@bp.route('/cameras/by-name', methods=['GET'])
def get_camera_by_name():
    if not _require_service_key():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    name     = request.args.get('name')
    org_id   = request.args.get('organization_id')
    # Organization codes survive a reseed (ids are regenerated), so deployments can use them
    org_code = request.args.get('organization_code')

    if not name or not (org_id or org_code):
        return jsonify({'success': False, 'message': 'name and organization_id or organization_code required'}), 400

    if not org_id:
        organization = Organization.query.filter(db.func.lower(Organization.code) == org_code.lower()).first()
        if not organization:
            return jsonify({'success': False, 'message': f"Organization '{org_code}' not found"}), 404
        org_id = organization.id

    camera = _active_cameras().filter(Camera.name == name, Camera.organization_id == org_id).first()

    if not camera:
        return jsonify({'success': False, 'message': f"Camera '{name}' not found"}), 404

    return jsonify({'success': True, 'data': _camera_config(camera)}), 200


@bp.route('/cameras/active', methods=['GET'])
def list_active_cameras():
    """All active cameras (optionally one organization's), for the camera pipeline."""
    if not _require_service_key():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    query  = _active_cameras()
    org_id = request.args.get('organization_id')
    # A camera manager that serves only some organizations asks for just those
    org_ids = [o.strip() for o in (request.args.get('organization_ids') or '').split(',') if o.strip()]
    if org_id:
        query = query.filter(Camera.organization_id == org_id)
    if org_ids:
        query = query.filter(Camera.organization_id.in_(org_ids))
    cameras = query.all()

    # Periodic re-sync of the processing switches the pipeline enforces (in case Redis
    # lost them or a change was made directly in the database). No version bump: this
    # is the manager's own poll.
    everything = Camera.query.filter(Camera.deleted_at == None)
    if org_id:
        everything = everything.filter(Camera.organization_id == org_id)
    if org_ids:
        everything = everything.filter(Camera.organization_id.in_(org_ids))
    CameraRuntimeService.publish_config(everything.all(), bump=False)
    EntranceService.publish_all(org_id)

    return jsonify({'success': True, 'data': [_camera_config(c) for c in cameras]}), 200


@bp.route('/cameras/<string:camera_id>', methods=['GET'])
def get_camera(camera_id):
    if not _require_service_key():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    camera = _active_cameras().filter(Camera.id == camera_id).first()
    if not camera:
        return jsonify({'success': False, 'message': f"Camera '{camera_id}' not found"}), 404
    return jsonify({'success': True, 'data': _camera_config(camera)}), 200


@bp.route('/cameras/<string:camera_id>/heartbeat', methods=['POST'])
def camera_heartbeat(camera_id):
    """
    Stream status reported by the camera manager:
    {"status": connecting|online|disconnected|error|offline, "error_message"}.
    """
    if not _require_service_key():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    data = request.get_json(silent=True) or {}
    statuses = ('online', 'offline', 'error', 'connecting', 'disconnected')
    if data.get('status') not in statuses:
        return jsonify({'success': False, 'message': f"status must be one of {', '.join(statuses)}"}), 400
    if not Camera.query.join(Camera.organization).filter(
            Camera.id == camera_id, Camera.deleted_at.is_(None), Organization.is_active.is_(True)).first():
        return jsonify({'success': False, 'message': f"Camera '{camera_id}' not found"}), 404

    data['error_message'] = redact(data.get('error_message'))[:1000] if data.get('error_message') else None
    CameraService.update_heartbeat(camera_id, data)
    return jsonify({'success': True}), 200


@bp.route('/cameras/logs', methods=['POST'])
def ingest_camera_logs():
    """
    Camera events from the pipeline, batched:
    {"source": "manager", "events": [{camera_id, event_type, status, message, details?, ts?}]}
    At most 200 events per request; the organization is taken from each camera row.
    """
    if not _require_service_key():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    data = request.get_json(silent=True) or {}
    events = data.get('events')
    if not isinstance(events, list):
        return jsonify({'success': False, 'message': 'events (list) required'}), 400
    try:
        saved, skipped = CameraLogService.ingest(events, data.get('source') or 'manager')
    except APIException:
        raise
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f"Could not store camera logs: {e}")
        return jsonify({'success': False, 'message': 'Could not store camera logs'}), 500
    return jsonify({'success': True, 'saved': saved, 'skipped': skipped}), 200


def _event_time(data):
    """Camera event time as naive UTC (the recognizer sends UTC ISO timestamps)."""
    ts_str = data.get('timestamp')
    try:
        event_time = datetime.fromisoformat(ts_str) if ts_str else datetime.utcnow()
    except Exception:
        return datetime.utcnow()
    if event_time.tzinfo is not None:
        event_time = event_time.astimezone(timezone.utc).replace(tzinfo=None)
    return event_time


def _recognition_off(camera):
    return camera is not None and not (camera.detection_enabled and camera.recognition_enabled)


def _employee_event(data, camera, org_id, event_type=None):
    """
    A recognized employee. On a check-in / check-out camera with attendance on
    (and Employee Management enabled) it updates attendance; every sighting goes
    to the floor log, checked against the access rules (an alert on a violation
    never stops attendance). A deactivated or deleted employee gets no attendance
    but a former-employee alert.
    """
    employee_id = data.get('employee_id')
    kind = event_type or 'Presence'
    # Deactivated employees must not get attendance even if their face is still indexed
    employee = Employee.query.filter_by(id=employee_id, deleted_at=None, is_active=True).first()
    if not employee:
        former = Employee.query.filter_by(id=employee_id).first() if employee_id else None
        if former is not None and (not org_id or former.organization_id == org_id):
            if not active_org_id(former.organization_id):
                return jsonify(success=False, message='Organization is inactive'), 403
            return _former_employee_event(data, camera, former)
        return _reject_event(camera, 404, 'Employee not found or inactive', kind, {'employee_id': employee_id})

    if not active_org_id(employee.organization_id):
        return jsonify(success=False, message='Organization is inactive'), 403
    # A camera may only record its own organization's employees
    if org_id and employee.organization_id != org_id:
        current_app.logger.warning(
            f"[INTERNAL] Rejected {kind} for employee {employee_id} (org {employee.organization_id}) "
            f"from camera {camera.id if camera else '-'} of org {org_id}"
        )
        return _reject_event(camera, 403, "Employee does not belong to the camera's organization", kind,
                             {'employee_id': employee_id})

    event_time = _event_time(data)
    confidence = data.get('confidence')
    snapshot = data.get('snapshot')
    record = presence_event = None
    attendance_note = None

    if event_type in ('CHECK_IN', 'CHECK_OUT'):
        if camera is not None and not camera.attendance_enabled:
            attendance_note = 'attendance is disabled for this camera'
        elif not has_module(employee.organization_id, EMPLOYEE_ATTENDANCE):
            attendance_note = 'Employee Management is not enabled'
        else:
            # Cameras send UTC; attendance is stored in the organization's local time
            # (see utils/org_time.py), so the day and lateness follow the site's clock.
            local_time = utc_to_org_local(event_time, employee.organization_id)
            record, presence_event = AttendanceEventService.apply_camera_event(
                employee, camera, event_type, local_time,
                confidence=confidence, bbox=data.get('bbox'), snapshot=snapshot,
            )

    direction = {'CHECK_IN': 'ENTRY', 'CHECK_OUT': 'EXIT'}.get(event_type)
    log, alert, alert_created = FloorLogService.employee_sighting(
        employee=employee, camera=camera, event_time=event_time, confidence=confidence,
        snapshot=snapshot, presence_event=presence_event, attendance_record=record, direction=direction,
    )

    if camera:
        camera.last_activity_at = datetime.utcnow()
        what = event_type.replace('_', '-').lower() if record is not None else 'seen'
        CameraLogService.log(
            camera, 'recognition_result', 'success',
            f"{employee.full_name}: {what}" + (' recorded' if record is not None else ''),
            {'employee_id': employee.id, 'event_type': event_type or 'SEEN',
             'confidence': round(float(confidence), 3) if confidence is not None else None,
             'attendance_record_id': record.id if record is not None else None,
             'floor_log_id': log.id, 'attendance_skipped': attendance_note,
             'access_status': log.access_status, 'reason': log.reason,
             'alert_id': alert.id if alert else None},
            source='backend',
        )

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f"[INTERNAL] Could not store employee event: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

    FloorLogService.publish(log, alert, alert_created)
    if alert_created:
        FloorLogService.notify_alert(alert)
    message = f"{event_type} recorded for {employee_id}" if record is not None else f"Sighting logged for {employee_id}"
    return jsonify({
        'success': True, 'message': message, 'floor_log_id': log.id,
        'attendance_recorded': record is not None, 'attendance_skipped': attendance_note,
        'access_status': log.access_status, 'reason': log.reason,
        'alert_id': alert.id if alert else None, 'alert_created': alert_created,
    }), 200


def _former_employee_event(data, camera, employee):
    """A deactivated / deleted employee's face: no attendance, a former-employee alert."""
    event_time = _event_time(data)
    log, alert, alert_created = FloorLogService.former_employee_sighting(
        employee=employee, camera=camera, event_time=event_time,
        confidence=data.get('confidence'), snapshot=data.get('snapshot'),
    )
    if camera:
        camera.last_activity_at = datetime.utcnow()
        CameraLogService.log(
            camera, 'recognition_result', 'warning', f"Former employee {employee.full_name} seen",
            {'employee_id': employee.id, 'floor_log_id': log.id, 'alert_id': alert.id if alert else None},
            source='backend',
        )
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f"[INTERNAL] Could not store former-employee event: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500
    FloorLogService.publish(log, alert, alert_created)
    if alert_created:
        FloorLogService.notify_alert(alert)
    return jsonify({
        'success': True, 'message': f'Former employee {employee.id} seen', 'floor_log_id': log.id,
        'attendance_recorded': False, 'access_status': log.access_status, 'reason': log.reason,
        'alert_id': alert.id if alert else None, 'alert_created': alert_created,
    }), 200


def _visitor_event(data, camera, org_id, visitor_id):
    """A recognized visitor: authorized or not is decided here, never by the camera."""
    visitor = OrganizationVisitor.query.filter_by(id=visitor_id).first()
    if not visitor:
        return _reject_event(camera, 404, 'Visitor not found', 'Visitor event', {'visitor_id': visitor_id})
    if not active_org_id(visitor.organization_id):
        return jsonify(success=False, message='Organization is inactive'), 403
    # A camera may only report its own organization's visitors
    if org_id and visitor.organization_id != org_id:
        current_app.logger.warning(
            f"[INTERNAL] Rejected visitor event for {visitor_id} (org {visitor.organization_id}) from org {org_id}"
        )
        return _reject_event(camera, 403, "Visitor does not belong to the camera's organization", 'Visitor event',
                             {'visitor_id': visitor_id})

    event_time = _event_time(data)
    snapshot = data.get('snapshot') or data.get('annotated_image_base64')
    log, alert, alert_created = FloorLogService.visitor_sighting(
        visitor=visitor, camera=camera, event_time=event_time,
        confidence=data.get('confidence'), snapshot=snapshot,
    )
    if camera:
        camera.last_activity_at = datetime.utcnow()
        CameraLogService.log(
            camera, 'recognition_result', 'success' if log.access_status == 'authorized' else 'warning',
            f"Visitor {visitor.name}: {log.access_status}"
            + (f" ({REASON_LABELS.get(log.reason, log.reason)})" if log.access_status != 'authorized' else ''),
            {'visitor_id': visitor.id, 'floor_log_id': log.id, 'alert_id': alert.id if alert else None,
             'reason': log.reason},
            source='backend',
        )
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f"[INTERNAL] Could not store visitor event: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

    FloorLogService.publish(log, alert, alert_created)
    if alert_created:
        FloorLogService.notify_alert(alert)
    return jsonify({
        'success': True, 'floor_log_id': log.id, 'access_status': log.access_status, 'reason': log.reason,
        'alert_id': alert.id if alert else None, 'alert_created': alert_created,
    }), 200


def _unknown_event(data, camera, org_id):
    """
    Someone the cameras don't recognize: an unauthorized-entry alert, where enabled.
    event_type "spoof" (the recognizer's liveness check: a face on a photo or
    screen) raises a spoof alert instead.
    """
    org_id = org_id or data.get('organization_id')
    if not org_id:
        return jsonify({'success': False, 'message': 'organization_id or camera_id required for unknown person'}), 400
    event_time = _event_time(data)
    snapshot = data.get('snapshot') or data.get('annotated_image_base64')
    floor = None if camera else data.get('camera_floor')
    spoof = (data.get('event_type') or '').lower() == 'spoof'
    person_only = data.get('event_type') == 'person_unverified'
    track_key = data.get('track_key')
    if track_key is not None and (not isinstance(track_key, str) or not 1 <= len(track_key) <= 100):
        return jsonify(success=False, message='Invalid track key'), 400
    if person_only:
        if not camera or (camera.source_config or {}).get('person_evidence', camera.visitor_tracking_enabled) is not True:
            return jsonify(success=False, message='Person evidence disabled'), 409
        from ...services.attendance_event_service import _valid_jpeg
        if not _valid_jpeg(snapshot) or not track_key:
            return jsonify(success=False, message='Person evidence requires a snapshot and track'), 400
    log, alert, alert_created = FloorLogService.unknown_sighting(
        organization_id=org_id, camera=camera, event_time=event_time, snapshot=snapshot, floor=floor,
        spoof=spoof, person_only=person_only, track_key=track_key,
    )
    if log is None:
        # Organization without VMS / Access Control (or UNKNOWN_ALERTS_ALL_CAMERAS=false
        # and a camera that doesn't track visitors)
        return jsonify({'success': True, 'ignored': True,
                        'message': 'Unknown-person detection is off for this camera or organization'}), 200
    if camera:
        camera.last_activity_at = datetime.utcnow()
        CameraLogService.log(
            camera, 'recognition_result', 'warning',
            'Person detected without a clear face' if person_only else
            'Spoof attempt: face shown on a photo or screen' if spoof else 'Unknown person: unauthorized-entry alert',
            {'floor_log_id': log.id, 'alert_id': alert.id if alert else None,
             'alert_created': alert_created, 'reason': log.reason}, source='backend',
        )
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f"[INTERNAL] Could not store unknown-person event: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

    FloorLogService.publish(log, alert, alert_created)
    if alert_created:
        FloorLogService.notify_alert(alert)
    return jsonify({'success': True, 'floor_log_id': log.id, 'alert_id': alert.id if alert else None,
                    'alert_created': alert_created}), 200


@bp.route('/attendance/event', methods=['POST'])
def record_attendance_event():
    """
    A recognized employee at a check-in / check-out camera.
    Body: {employee_id, event_type: CHECK_IN|CHECK_OUT, timestamp, confidence?,
           camera_id?, organization_id?, bbox?, snapshot?}
    """
    if not _require_service_key():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    data       = request.get_json(silent=True) or {}
    event_type = data.get('event_type')   # CHECK_IN or CHECK_OUT
    if not data.get('employee_id') or event_type not in ('CHECK_IN', 'CHECK_OUT'):
        return jsonify({'success': False, 'message': 'employee_id and event_type (CHECK_IN|CHECK_OUT) required'}), 400

    camera, org_id, error = _event_camera(data)
    if error:
        return error
    if _recognition_off(camera):
        # Frames already in the queue when recognition was switched off
        return _reject_event(camera, 409, f'Face recognition is disabled for camera {camera.id}', event_type,
                             {'employee_id': data.get('employee_id')})
    if EntranceService.is_active_camera(camera):
        # This camera's attendance comes from boundary crossings (/entrance/crossing), never
        # from its CHECK_IN / CHECK_OUT label: being seen in front of it is a sighting only
        return _employee_event(data, camera, org_id, None)
    return _employee_event(data, camera, org_id, event_type)


@bp.route('/entrance/crossing', methods=['POST'])
def record_entrance_crossing():
    """
    A tracked person crossed a camera's configured entrance boundary (face recognizer,
    core/entrance_monitor.py).
    Body: {camera_id, organization_id?, direction: ENTRY|EXIT, capture_ts (unix seconds),
           employee_id?, frame_age_seconds?, track_id?, confidence?, config_version?,
           boundary_id?, test?, snapshot?}
    The views of every camera at the entrance are merged into one crossing
    (services/entrance_service.py); test crossings never touch attendance.
    """
    if not _require_service_key():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    data = request.get_json(silent=True) or {}
    if not data.get('camera_id'):
        return jsonify({'success': False, 'message': 'camera_id required'}), 400
    camera, _org_id, error = _event_camera(data)
    if error:
        return error
    if _recognition_off(camera) and not data.get('test'):
        return _reject_event(camera, 409, f'Face recognition is disabled for camera {camera.id}', 'Crossing',
                             {'employee_id': data.get('employee_id')})
    try:
        status, body = EntranceService.ingest(camera, data)
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f"[INTERNAL] Could not store crossing: {e}")
        return jsonify({'success': False, 'message': 'Could not store crossing'}), 500
    if status >= 400:
        return _reject_event(camera, status, body.get('message'), 'Crossing',
                             {'employee_id': data.get('employee_id'), 'direction': data.get('direction')})
    if not data.get('test') and not body.get('ignored'):
        CameraLogService.log(
            camera, 'entrance_crossing', 'success' if body.get('outcome') != 'conflict' else 'warning',
            f"{data.get('direction')} crossing: {body.get('outcome')}",
            {'employee_id': data.get('employee_id'), 'crossing_id': body.get('crossing_id'),
             'status': body.get('status')}, source='backend', commit=True,
        )
    return jsonify(body), status


@bp.route('/presence/event', methods=['POST'])
def record_presence_event():
    """
    Any person a camera recognized (or failed to), for the floor log and alerts.
    Body: {person_type: employee|visitor|unknown, employee_id? | visitor_id?,
           timestamp, confidence?, camera_id, organization_id?, bbox?, snapshot?,
           event_type?: CHECK_IN|CHECK_OUT (employees at gate cameras)}
    """
    if not _require_service_key():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    data = request.get_json(silent=True) or {}
    person_type = (data.get('person_type') or '').lower()
    if person_type not in ('employee', 'visitor', 'unknown'):
        person_type = 'employee' if data.get('employee_id') else 'visitor' if data.get('visitor_id') else 'unknown'

    camera, org_id, error = _event_camera(data)
    if error:
        return error
    if _recognition_off(camera):
        return _reject_event(camera, 409, f'Face recognition is disabled for camera {camera.id}', 'Presence')

    if person_type == 'employee':
        if not data.get('employee_id'):
            return jsonify({'success': False, 'message': 'employee_id required'}), 400
        event_type = data.get('event_type') if data.get('event_type') in ('CHECK_IN', 'CHECK_OUT') else None
        return _employee_event(data, camera, org_id, event_type)
    if person_type == 'visitor':
        if not data.get('visitor_id') or data.get('visitor_id') in ('unknown', 'unregistered'):
            return _unknown_event(data, camera, org_id)
        return _visitor_event(data, camera, org_id, data['visitor_id'])
    return _unknown_event(data, camera, org_id)


@bp.route('/visitor-alert', methods=['POST'])
def record_visitor_alert():
    """
    Visitor recognition from the camera pipeline (kept for older recognizers).
    Body: {visitor_id | "unknown", event_type?, camera_floor?, timestamp, camera_id?,
           organization_id?, snapshot?}. Whether a known visitor is authorized is
    decided by the backend from their visit, not by event_type.
    """
    if not _require_service_key():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    data       = request.get_json(silent=True) or {}
    visitor_id = data.get('visitor_id')
    event_type = (data.get('event_type') or '').lower()
    is_unknown = (visitor_id in ('unknown', 'unregistered', None, '')
                  or bool(data.get('is_unknown')) or event_type in ('unknown_visitor', 'unknown'))

    camera, org_id, error = _event_camera(data)
    if error:
        return error
    if _recognition_off(camera):
        return _reject_event(camera, 409, f'Face recognition is disabled for camera {camera.id}', 'Visitor alert')

    if is_unknown:
        return _unknown_event(data, camera, org_id)
    return _visitor_event(data, camera, org_id, visitor_id)


@bp.route('/lpr/event', methods=['POST'])
def record_lpr_event():
    """
    A number plate read at a gate camera — from the plate-reading pipeline or
    an ANPR camera that reads plates on-board and pushes them over HTTP.

    Body: {camera_id, vehicle_number, confidence?, direction? (entry|exit),
           gate_name?, plate_image_url?, vehicle_image_url?, processing_time_ms?}
    The camera decides the organization; CHECK_OUT cameras are exit gates.
    """
    if not _require_service_key():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    from ...services.lpr_service import lpr_service

    data = request.get_json(silent=True) or {}
    if not data.get('camera_id'):
        return jsonify({'success': False, 'message': 'camera_id is required'}), 400
    camera, org_id, error = _event_camera(data)
    if error:
        return error

    try:
        result, outcome = lpr_service.record_camera_read(camera, data)
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400

    if result.get('hotlist_alert') and outcome in ('entry', 'exit'):
        lpr_service.emit_alert(org_id, result)

    status = 201 if outcome in ('entry', 'exit') else 200
    return jsonify({'success': True, 'outcome': outcome, 'data': result}), status
