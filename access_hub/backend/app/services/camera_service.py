"""
Business logic for Camera management.

Every change is logged to camera_logs and pushed to the pipeline through Redis
(CameraRuntimeService.publish_config), so enabling/disabling a camera or one of its
processing stages takes effect within seconds, without code or Docker changes.
"""

from datetime import datetime

from sqlalchemy import and_

from ..extensions import db
from ..models import Camera, Organization, Location
from ..utils.exceptions import NotFoundError, ConflictError, ValidationError
from ..utils.url_safety import is_masked, validate_stream_url, validate_browser_url
from .camera_log_service import CameraLogService
from .camera_runtime_service import CameraRuntimeService, _f

# Fields whose change is worth naming in the "camera updated" log (values are safe to show)
_LOGGED_FIELDS = ("name", "location_id", "camera_type", "source_type", "fps", "resolution",
                  "confidence_threshold", "management_type", "attendance_enabled",
                  "visitor_tracking_enabled", "people_logs_enabled", "live_view_enabled")
# Fields the camera manager needs to restart the stream for
_STREAM_FIELDS = ("source_url", "source_config", "fps", "camera_type", "management_type", "location_id", "name")
_HEARTBEAT_STATUSES = ("online", "offline", "error", "connecting", "disconnected")


def _check_location(location_id, organization_id):
    location = Location.query.filter_by(id=location_id, deleted_at=None).first()
    if not location:
        raise NotFoundError(f"Location '{location_id}'")
    if location.organization_id != organization_id:
        # A camera must never be attached to another organization's site
        raise ValidationError("Location belongs to another organization")
    return location


def _check_stream_url(url):
    error = validate_stream_url(url)
    if error:
        raise ValidationError(error)


def _check_browser_url(url):
    error = validate_browser_url(url)
    if error:
        raise ValidationError(error)


def _check_source_config(config, current=None):
    """URLs in source_config (substream_url: the camera manager opens it instead of
    source_url) get the stream URL checks; values unchanged from `current` are kept as is."""
    if not isinstance(config, dict):
        return
    current = current or {}
    for key, value in config.items():
        if isinstance(value, str) and "://" in value and value != current.get(key):
            error = validate_stream_url(value.strip())
            if error:
                raise ValidationError(f"{key}: {error}")


class CameraService:
    """Service class for camera operations"""

    @staticmethod
    def create_camera(data, actor=None):
        """Create a new camera"""
        org = Organization.query.filter_by(id=data['organization_id'], deleted_at=None).first()
        if not org:
            raise NotFoundError(f"Organization '{data['organization_id']}'")
        _check_location(data['location_id'], data['organization_id'])
        if data.get('source_url'):
            data['source_url'] = data['source_url'].strip()
            _check_stream_url(data['source_url'])
        _check_source_config(data.get('source_config'))
        if data.get('stream_url'):
            data['stream_url'] = data['stream_url'].strip()
            _check_browser_url(data['stream_url'])

        existing = Camera.query.filter(
            and_(
                Camera.organization_id == data['organization_id'],
                Camera.name == data['name'],
                Camera.deleted_at == None
            )
        ).first()
        if existing:
            raise ConflictError(f"Camera with name '{data['name']}' already exists in this organization")

        camera = Camera(**data)
        camera.status = 'offline'
        camera.status_changed_at = datetime.utcnow()
        db.session.add(camera)
        db.session.flush()
        CameraLogService.log(
            camera, 'camera_created', 'success', f"Camera '{camera.name}' registered",
            {'camera_type': camera.camera_type, 'enabled': camera.is_active, 'actor': actor}, source='api',
        )
        db.session.commit()
        CameraRuntimeService.publish_config([camera])
        return camera

    @staticmethod
    def get_camera(camera_id):
        """Get camera by ID"""
        camera = Camera.query.filter_by(id=camera_id, deleted_at=None).first()
        if not camera:
            raise NotFoundError('Camera')
        return camera

    @staticmethod
    def list_cameras(filters, organization_id=None):
        """List cameras with filters. organization_id is the caller's scope (None = all, super admin)."""
        query = Camera.query.filter_by(deleted_at=None)
        if organization_id:
            query = query.filter_by(organization_id=organization_id)

        if filters.get('search'):
            query = query.filter(Camera.name.ilike(f"%{filters['search']}%"))
        if filters.get('location_id'):
            query = query.filter_by(location_id=filters['location_id'])
        if filters.get('camera_type'):
            query = query.filter_by(camera_type=filters['camera_type'])
        if filters.get('status'):
            query = query.filter_by(status=filters['status'])
        if filters.get('is_active') is not None:
            query = query.filter_by(is_active=filters['is_active'])

        return query.order_by(Camera.created_at.desc(), Camera.id)

    @staticmethod
    def update_camera(camera_id, data, actor=None):
        """Update a camera; logs what changed and notifies the pipeline."""
        camera = CameraService.get_camera(camera_id)
        data = dict(data)

        # The API only ever hands out masked URLs; one sent back unchanged means "keep it"
        for key in ('source_url',):
            if key in data and (is_masked(data[key]) or data[key] == ''):
                data.pop(key)
        if isinstance(data.get('source_config'), dict):
            config = dict(data['source_config'])
            current = camera.source_config or {}
            for key, value in list(config.items()):
                if isinstance(value, str) and is_masked(value):
                    config[key] = current.get(key)
            data['source_config'] = config
            _check_source_config(config, current)
        if data.get('source_url'):
            data['source_url'] = data['source_url'].strip()
            _check_stream_url(data['source_url'])
        if data.get('stream_url') and data['stream_url'] != camera.stream_url:
            data['stream_url'] = data['stream_url'].strip()
            _check_browser_url(data['stream_url'])
        if 'location_id' in data and data['location_id'] != camera.location_id:
            _check_location(data['location_id'], camera.organization_id)

        if 'name' in data and data['name'] != camera.name:
            existing = Camera.query.filter(
                and_(
                    Camera.organization_id == camera.organization_id,
                    Camera.name == data['name'],
                    Camera.deleted_at == None,
                    Camera.id != camera_id
                )
            ).first()
            if existing:
                raise ConflictError(f"Camera with name '{data['name']}' already exists in this organization")

        before = {k: getattr(camera, k) for k in set(data) | {'is_active', 'detection_enabled', 'recognition_enabled'}}
        for key, value in data.items():
            setattr(camera, key, value)
        changed = [k for k in data if before.get(k) != getattr(camera, k)]
        if not changed:
            return camera

        camera.updated_at = datetime.utcnow()
        CameraService._log_changes(camera, before, changed, actor)
        if 'is_active' in changed:
            camera.status = 'connecting' if camera.is_active else 'offline'
            camera.status_changed_at = datetime.utcnow()
            camera.error_message = None
        db.session.commit()
        CameraRuntimeService.publish_config([camera])
        return camera

    @staticmethod
    def _log_changes(camera, before, changed, actor):
        switches = {
            'is_active': ('camera_enabled', 'camera_disabled', 'Camera enabled: stream and processing start',
                          'Camera disabled: stream, detection, recognition and attendance stopped'),
            'detection_enabled': ('detection_enabled', 'detection_disabled', 'Face detection enabled',
                                  'Face detection disabled: frames are read for the preview only'),
            'recognition_enabled': ('recognition_enabled', 'recognition_disabled', 'Face recognition enabled',
                                    'Face recognition disabled: no attendance or visitor events'),
        }
        for field, (on_type, off_type, on_msg, off_msg) in switches.items():
            if field in changed:
                on = bool(getattr(camera, field))
                CameraLogService.log(camera, on_type if on else off_type, 'success' if on else 'warning',
                                     on_msg if on else off_msg, {'actor': actor}, source='api')

        rest = [k for k in changed if k not in switches]
        if rest:
            details = {'actor': actor, 'fields': rest}
            for k in rest:
                if k in _LOGGED_FIELDS:
                    details[k] = {'from': before.get(k), 'to': getattr(camera, k)}
            if 'source_url' in rest:
                details['source_url'] = 'changed'
            restart = any(k in _STREAM_FIELDS for k in rest)
            message = f"Camera settings updated: {', '.join(rest)}"
            if restart and camera.is_active:
                message += " (stream restarts with the new settings)"
            CameraLogService.log(camera, 'camera_updated', 'success', message, details, source='api')

    @staticmethod
    def set_enabled(camera_id, enabled, actor=None):
        return CameraService.update_camera(camera_id, {'is_active': bool(enabled)}, actor)

    @staticmethod
    def request_restart(camera_id, actor=None):
        camera = CameraService.get_camera(camera_id)
        if not camera.is_active:
            raise ValidationError('Camera is disabled; enable it to start processing')
        queued = CameraRuntimeService.request_restart(camera.id)
        CameraLogService.log(camera, 'restart_requested', 'success' if queued else 'warning',
                             'Pipeline restart requested' if queued
                             else 'Restart requested, but the pipeline control channel is unavailable',
                             {'actor': actor}, source='api', commit=True)
        return queued

    @staticmethod
    def delete_camera(camera_id, soft_delete=True, actor=None):
        """Delete a camera (soft delete by default). Its stream is stopped and live data cleared."""
        camera = CameraService.get_camera(camera_id)

        if soft_delete:
            camera.deleted_at = datetime.utcnow()
            camera.is_active = False
            camera.status = "offline"
            camera.status_changed_at = datetime.utcnow()
            CameraLogService.log(camera, 'camera_deleted', 'warning', f"Camera '{camera.name}' deleted",
                                 {'actor': actor}, source='api')
            db.session.commit()
            CameraRuntimeService.publish_config([camera])
        else:
            camera.deleted_at = datetime.utcnow()
            camera.is_active = False
            CameraRuntimeService.publish_config([camera])  # stop the stream before the row goes
            db.session.delete(camera)  # camera_logs cascade
            db.session.commit()
        CameraRuntimeService.clear(camera_id)
        return True

    @staticmethod
    def update_heartbeat(camera_id, data):
        """
        Status report from the camera manager. Live frame/activity times are copied from
        Redis into the row so they survive a Redis restart.
        """
        camera = CameraService.get_camera(camera_id)
        status = data['status']
        if status not in _HEARTBEAT_STATUSES:
            raise ValidationError(f"status must be one of {', '.join(_HEARTBEAT_STATUSES)}")

        now = datetime.utcnow()
        camera.last_heartbeat = now
        if camera.status != status:
            camera.status = status
            camera.status_changed_at = now
        camera.error_message = data.get('error_message') or None

        runtime = CameraRuntimeService.fetch([camera.id])
        if runtime and camera.id in runtime:
            state, proc, _ = runtime[camera.id]
            frame_ts = _f(state.get('last_frame_at'))
            if frame_ts:
                camera.last_frame_at = datetime.utcfromtimestamp(frame_ts)
            activity_ts = _f(proc.get('last_recognition_at'))
            if activity_ts:
                activity = datetime.utcfromtimestamp(activity_ts)
                if not camera.last_activity_at or activity > camera.last_activity_at:
                    camera.last_activity_at = activity

        db.session.commit()
        return camera
