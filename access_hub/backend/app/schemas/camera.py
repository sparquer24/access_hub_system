"""
Camera schemas for request/response validation.
"""

from marshmallow import Schema, fields, validate, validates, ValidationError, EXCLUDE
from . import TimestampMixin
from ..utils.url_safety import mask_url, safe_source_config


class CameraSchema(Schema, TimestampMixin):
    """
    Complete camera schema. The stream URL is never returned: it carries the camera's
    credentials. Responses get source_url_masked (rtsp://***@host/...) instead.
    """
    id = fields.String(dump_only=True)
    organization_id = fields.String(required=True)
    organization_name = fields.Method('get_organization_name', dump_only=True)
    location_id = fields.String(required=True)
    name = fields.String(required=True, validate=validate.Length(min=1, max=255))
    camera_type = fields.String(
        required=True,
        validate=validate.OneOf(['CHECK_IN', 'CHECK_OUT', 'CCTV'])
    )
    source_type = fields.String(
        required=True,
        validate=validate.OneOf(['IP_CAMERA', 'USB_CAMERA', 'RTSP_STREAM'])
    )
    source_url = fields.String(allow_none=True, load_only=True, validate=validate.Length(max=512))
    source_url_masked = fields.Method('get_source_url_masked', dump_only=True)
    has_source_url = fields.Method('get_has_source_url', dump_only=True)
    stream_url = fields.String(allow_none=True, validate=validate.Length(max=512))
    source_config = fields.Method('get_source_config', deserialize='load_source_config')
    detection_enabled = fields.Boolean(load_default=True)
    recognition_enabled = fields.Boolean(load_default=True)
    last_frame_at = fields.DateTime(dump_only=True)
    last_activity_at = fields.DateTime(dump_only=True)
    status_changed_at = fields.DateTime(dump_only=True)

    def get_organization_name(self, obj):
        org = getattr(obj, 'organization', None)
        return org.name if org else None

    def get_source_url_masked(self, obj):
        return mask_url(obj.source_url)

    def get_has_source_url(self, obj):
        return bool(obj.source_url)

    def get_source_config(self, obj):
        return safe_source_config(obj.source_config)

    def load_source_config(self, value):
        return value if isinstance(value, dict) else {}
    fps = fields.Integer(load_default=10, validate=validate.Range(min=1, max=60))
    resolution = fields.String(load_default='640x480', validate=validate.Length(max=20))
    confidence_threshold = fields.Float(load_default=0.6, validate=validate.Range(min=0.0, max=1.0))
    liveness_check_enabled = fields.Boolean(load_default=True)
    
    # Attendance Management Features
    attendance_enabled = fields.Boolean(load_default=True)
    visitor_tracking_enabled = fields.Boolean(load_default=False)
    people_logs_enabled = fields.Boolean(load_default=True)
    management_type = fields.String(
        load_default='ATTENDANCE',
        validate=validate.OneOf(['ATTENDANCE', 'VISITORS', 'PEOPLE_LOGS', 'MIXED'])
    )
    auto_check_out_hours = fields.Integer(load_default=12, validate=validate.Range(min=1, max=24))
    require_manual_approval = fields.Boolean(load_default=False)
    notification_enabled = fields.Boolean(load_default=True)
    
    # Live view
    live_view_enabled = fields.Boolean(load_default=True)
    face_overlay_enabled = fields.Boolean(load_default=True)
    overlay_show_names = fields.Boolean(load_default=True)
    overlay_show_confidence = fields.Boolean(load_default=False)
    
    is_active = fields.Boolean(load_default=True)
    last_heartbeat = fields.DateTime(dump_only=True)
    status = fields.String(dump_only=True)
    error_message = fields.String(dump_only=True)
    deleted_at = fields.DateTime(dump_only=True)
    
    # Nested location (dump_only) - using Method to convert SQLAlchemy object to dict
    location = fields.Method('get_location', dump_only=True)
    
    def get_location(self, obj):
        """Convert Location object to dict"""
        if hasattr(obj, 'location') and obj.location:
            return {
                'id': obj.location.id,
                'name': obj.location.name,
                'location_type': getattr(obj.location, 'location_type', None),
                'building': getattr(obj.location, 'building', None),
                'floor': getattr(obj.location, 'floor', None),
            }
        return None


class CameraCreateSchema(Schema):
    """Schema for creating a camera"""
    class Meta:
        unknown = EXCLUDE  # Ignore unknown fields (backward compatibility)
    
    organization_id = fields.String(required=True)
    location_id = fields.String(required=True)
    name = fields.String(required=True, validate=validate.Length(min=1, max=255))
    camera_type = fields.String(
        required=True,
        validate=validate.OneOf(['CHECK_IN', 'CHECK_OUT', 'CCTV'])
    )
    source_type = fields.String(
        required=True,
        validate=validate.OneOf(['IP_CAMERA', 'USB_CAMERA', 'RTSP_STREAM'])
    )
    source_url = fields.String(allow_none=True, validate=validate.Length(max=512))
    stream_url = fields.String(allow_none=True, validate=validate.Length(max=512))
    source_config = fields.Dict(load_default=dict)
    fps = fields.Integer(load_default=10, validate=validate.Range(min=1, max=60))
    resolution = fields.String(load_default='640x480', validate=validate.Length(max=20))
    confidence_threshold = fields.Float(load_default=0.6, validate=validate.Range(min=0.0, max=1.0))
    liveness_check_enabled = fields.Boolean(load_default=True)
    
    # Attendance Management Features
    attendance_enabled = fields.Boolean(load_default=True)
    visitor_tracking_enabled = fields.Boolean(load_default=False)
    people_logs_enabled = fields.Boolean(load_default=True)
    management_type = fields.String(
        load_default='ATTENDANCE',
        validate=validate.OneOf(['ATTENDANCE', 'VISITORS', 'PEOPLE_LOGS', 'MIXED'])
    )
    auto_check_out_hours = fields.Integer(load_default=12, validate=validate.Range(min=1, max=24))
    require_manual_approval = fields.Boolean(load_default=False)
    notification_enabled = fields.Boolean(load_default=True)
    
    # Live view
    live_view_enabled = fields.Boolean(load_default=True)
    face_overlay_enabled = fields.Boolean(load_default=True)
    overlay_show_names = fields.Boolean(load_default=True)
    overlay_show_confidence = fields.Boolean(load_default=False)

    # Processing controls
    is_active = fields.Boolean(load_default=True)
    detection_enabled = fields.Boolean(load_default=True)
    recognition_enabled = fields.Boolean(load_default=True)


class CameraUpdateSchema(Schema):
    """Schema for updating a camera"""
    location_id = fields.String()
    name = fields.String(validate=validate.Length(min=1, max=255))
    camera_type = fields.String(validate=validate.OneOf(['CHECK_IN', 'CHECK_OUT', 'CCTV']))
    source_type = fields.String(validate=validate.OneOf(['IP_CAMERA', 'USB_CAMERA', 'RTSP_STREAM']))
    source_url = fields.String(allow_none=True, validate=validate.Length(max=512))
    stream_url = fields.String(allow_none=True, validate=validate.Length(max=512))
    source_config = fields.Dict()
    fps = fields.Integer(validate=validate.Range(min=1, max=60))
    resolution = fields.String(validate=validate.Length(max=20))
    confidence_threshold = fields.Float(validate=validate.Range(min=0.0, max=1.0))
    liveness_check_enabled = fields.Boolean()
    
    # Attendance Management Features
    attendance_enabled = fields.Boolean()
    visitor_tracking_enabled = fields.Boolean()
    people_logs_enabled = fields.Boolean()
    management_type = fields.String(
        validate=validate.OneOf(['ATTENDANCE', 'VISITORS', 'PEOPLE_LOGS', 'MIXED'])
    )
    auto_check_out_hours = fields.Integer(validate=validate.Range(min=1, max=24))
    require_manual_approval = fields.Boolean()
    notification_enabled = fields.Boolean()
    
    # Live view
    live_view_enabled = fields.Boolean()
    face_overlay_enabled = fields.Boolean()
    overlay_show_names = fields.Boolean()
    overlay_show_confidence = fields.Boolean()

    is_active = fields.Boolean()
    detection_enabled = fields.Boolean()
    recognition_enabled = fields.Boolean()


class CameraListSchema(Schema):
    """Schema for camera list with filters"""
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(load_default=20, validate=validate.Range(min=1, max=1000))
    search = fields.String(load_default=None)
    organization_id = fields.String(load_default=None)
    location_id = fields.String(load_default=None)
    camera_type = fields.String(
        load_default=None,
        validate=validate.OneOf(['CHECK_IN', 'CHECK_OUT', 'CCTV'])
    )
    status = fields.String(load_default=None)
    is_active = fields.Boolean(load_default=None)


class CameraHeartbeatSchema(Schema):
    """Schema for camera heartbeat update"""
    status = fields.String(
        required=True,
        validate=validate.OneOf(['online', 'offline', 'error', 'connecting', 'disconnected'])
    )
    error_message = fields.String(allow_none=True)


class CameraLogListSchema(Schema):
    """Query parameters for a camera's logs"""
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(load_default=50, validate=validate.Range(min=1, max=200))
    status = fields.String(load_default=None)        # success,warning,error (comma-separated)
    event_type = fields.String(load_default=None)    # comma-separated
    since = fields.DateTime(load_default=None)


class CameraStatusListSchema(Schema):
    """Query parameters for the batch status endpoint"""
    organization_id = fields.String(load_default=None)
    ids = fields.String(load_default=None)  # optional comma-separated camera ids