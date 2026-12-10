"""
Marshmallow schemas for organization visitor management validation.
"""

import inspect
from marshmallow import Schema, fields, pre_dump

_WHOLE_PAGE = (
    {'pass_collection': True} if 'pass_collection' in inspect.signature(pre_dump).parameters
    else {'pass_many': True}
)


class VisitorCreateSchema(Schema):
    """
    Schema for creating a new visitor.
    
    This schema handles both visitor master data and visit history details.
    - Visitor fields: name, phone, email, gender
    - Visit history fields: purpose_of_visit, allowed_floor, allowed_tower, 
                           visitor_type, host_name, host_number, etc.
    """
    # VISITOR BASIC INFO (goes to visitors table)
    name = fields.String(required=True, validate=lambda x: len(x) > 0)
    phone = fields.String(required=True)  # Mapped to phone column in visitors table
    email = fields.Email(allow_none=True)
    gender = fields.String(allow_none=True)  # Male, Female, Other, Prefer not to say
    
    # VISIT HISTORY DETAILS (goes to visitor_history_details table)
    purpose_of_visit = fields.String(required=True)
    allowed_location_id = fields.String(required=True)  # Reference to locations table
    
    # Legacy fields for backward compatibility (optional during transition)
    allowed_floor = fields.String(allow_none=True)
    allowed_tower = fields.String(allow_none=True)  # Tower or zone for visitor access
    
    # Visitor type
    visitor_type = fields.String(required=False, load_default='guest')  # guest, contractor, vendor, etc.
    
    # Host information
    host_name = fields.String(allow_none=True)
    host_number = fields.String(allow_none=True)  # Host phone number
    
    # Duration dates (mapped to duration_date_from and duration_date_to in DB)
    from_date = fields.Date(allow_none=True)  # Visit start date
    to_date = fields.Date(allow_none=True)    # Visit end date
    
    # Image/Photo
    image_base64 = fields.String(allow_none=True)
    
    # Additional fields
    company_name = fields.String(allow_none=True)
    company_address = fields.String(allow_none=True)
    is_recurring = fields.Boolean(load_default=False)
    
    # Contractor / Work
    work_description = fields.String(allow_none=True)
    expected_duration_hours = fields.Integer(allow_none=True)
    
    # Delivery
    delivery_package_count = fields.Integer(allow_none=True)
    delivery_recipient_name = fields.String(allow_none=True)
    
    # VIP
    special_instructions = fields.String(allow_none=True)
    
    # Assets
    assets_carried = fields.List(fields.Dict(), allow_none=True)
    
    # Vehicle
    vehicle_number = fields.String(allow_none=True)
    vehicle_type = fields.String(allow_none=True)
    parking_slot = fields.String(allow_none=True)
    vehicle_photos = fields.List(fields.Dict(), allow_none=True)

    class Meta:
        strict = True


class VisitorUpdateSchema(Schema):
    """Schema for updating visitor profile and latest visit details"""
    name = fields.String()
    phone = fields.String()
    mobile_number = fields.String()
    email = fields.String(allow_none=True)
    gender = fields.String(allow_none=True)
    photo_base64 = fields.String(allow_none=True)
    image_base64 = fields.String(allow_none=True)
    purpose_of_visit = fields.String()
    allowed_location_id = fields.String(allow_none=True)
    allowed_floor = fields.String(allow_none=True)  # Legacy field
    allowed_tower = fields.String(allow_none=True)
    current_floor = fields.String(allow_none=True)
    visitor_type = fields.String()
    host_name = fields.String(allow_none=True)
    host_number = fields.String(allow_none=True)
    from_date = fields.Date(allow_none=True)
    to_date = fields.Date(allow_none=True)
    special_instructions = fields.String(allow_none=True)

    class Meta:
        strict = True


class VisitorResponseSchema(Schema):
    """
    Schema for visitor response.
    This merges both OrganizationVisitor and VisitorHistoryDetails data.
    """
    # VISITOR INFO (from visitors table - OrganizationVisitor)
    id = fields.String()
    organization_id = fields.String()
    name = fields.String()
    phone = fields.String()
    email = fields.String()
    gender = fields.String()

    # Face enrollment status
    face_enrollment_status = fields.String(attribute='enrollment_state', dump_only=True)
    face_enrollment_error = fields.String(attribute='enrollment_error', dump_only=True)
    face_enrollment_updated_at = fields.DateTime(dump_only=True)
    face_photos_enrolled = fields.Integer(dump_only=True)
    has_face_registered = fields.Boolean(dump_only=True)
    
    # VISIT HISTORY INFO (from visitor_history_details table - latest visit)
    visitor_id = fields.Method('get_visitor_id', dump_only=True)
    history_id = fields.Method('get_history_id', dump_only=True)
    visitor_type = fields.Method('get_visitor_type', dump_only=True)
    purpose_of_visit = fields.Method('get_purpose_of_visit', dump_only=True)
    allowed_location_id = fields.Method('get_allowed_location_id', dump_only=True)
    allowed_location = fields.Method('get_allowed_location', dump_only=True)
    allowed_floor = fields.Method('get_allowed_floor', dump_only=True)
    allowed_tower = fields.Method('get_allowed_tower', dump_only=True)
    host_name = fields.Method('get_host_name', dump_only=True)
    host_number = fields.Method('get_host_number', dump_only=True)
    from_date = fields.Method('get_from_date', dump_only=True)
    to_date = fields.Method('get_to_date', dump_only=True)
    
    # Check-in/Check-out status (from visitor_history_details)
    is_checked_in = fields.Method('get_is_checked_in', dump_only=True)
    check_in_time = fields.Method('get_check_in_time', dump_only=True)
    check_out_time = fields.Method('get_check_out_time', dump_only=True)
    
    # Photo/Image & Face Angles
    photo_id = fields.Method('get_photo_id', dump_only=True)
    photo_base64 = fields.Method('get_photo_base64', dump_only=True)
    image_base64 = fields.Method('get_photo_base64', dump_only=True)
    visitor_image = fields.Method('get_visitor_image', dump_only=True)
    face_angles = fields.Method('get_face_angles', dump_only=True)
    face_angles_count = fields.Method('get_face_angles_count', dump_only=True)
    
    # Additional fields
    company_name = fields.String()
    vehicle_number = fields.String()
    assets_carried = fields.Raw()
    delivery_package_count = fields.Integer()
    
    created_at = fields.DateTime()
    updated_at = fields.DateTime()

    def _get_latest_history(self, obj):
        """Helper to get the latest visit history"""
        if hasattr(obj, '_latest_history'):
            return obj._latest_history
        if hasattr(obj, 'visit_history') and obj.visit_history:
            return obj.visit_history[0] if obj.visit_history else None
        return None

    def get_visitor_id(self, obj):
        return obj.id if obj else None

    def get_history_id(self, obj):
        history = self._get_latest_history(obj)
        return history.id if history else None

    def get_visitor_type(self, obj):
        history = self._get_latest_history(obj)
        return history.visitor_type if history else None

    def get_purpose_of_visit(self, obj):
        history = self._get_latest_history(obj)
        return history.purpose_of_visit if history else None

    def get_allowed_floor(self, obj):
        history = self._get_latest_history(obj)
        if not history:
            return None
        if history.allowed_location:
            return history.allowed_location.floor or history.allowed_floor
        return history.allowed_floor

    def get_allowed_tower(self, obj):
        history = self._get_latest_history(obj)
        if not history:
            return None
        if history.allowed_location:
            return history.allowed_location.building or history.allowed_tower
        return history.allowed_tower
    
    def get_allowed_location_id(self, obj):
        history = self._get_latest_history(obj)
        return history.allowed_location_id if history else None

    def get_allowed_location(self, obj):
        """Get full location data"""
        history = self._get_latest_history(obj)
        if history and history.allowed_location:
            return {
                'id': history.allowed_location.id,
                'name': history.allowed_location.name,
                'building': history.allowed_location.building,
                'floor': history.allowed_location.floor,
                'area': history.allowed_location.area,
                'description': history.allowed_location.description
            }
        return None

    def get_host_name(self, obj):
        history = self._get_latest_history(obj)
        return history.host_name if history else None

    def get_host_number(self, obj):
        history = self._get_latest_history(obj)
        return history.host_number if history else None

    def get_from_date(self, obj):
        history = self._get_latest_history(obj)
        return history.from_date if history else None

    def get_to_date(self, obj):
        history = self._get_latest_history(obj)
        return history.to_date if history else None

    def get_is_checked_in(self, obj):
        history = self._get_latest_history(obj)
        return history.is_checked_in if history else False

    def get_check_in_time(self, obj):
        history = self._get_latest_history(obj)
        return history.check_in_time if history else None

    def get_check_out_time(self, obj):
        history = self._get_latest_history(obj)
        return history.check_out_time if history else None

    def get_photo_id(self, obj):
        """Get primary image ID for visitor"""
        if hasattr(obj, 'get_primary_image'):
            primary_image = obj.get_primary_image()
            return primary_image.id if primary_image else None
        return None

    def get_photo_base64(self, obj):
        """Get primary image base64 for visitor"""
        if hasattr(obj, 'get_primary_image'):
            primary_image = obj.get_primary_image()
            return primary_image.image_base64 if primary_image else None
        return None

    def get_visitor_image(self, obj):
        """Get visitor image as base64 (alias for photo_base64 for frontend compatibility)"""
        return self.get_photo_base64(obj)

    def get_face_angles(self, obj):
        if hasattr(obj, 'get_face_angles'):
            return obj.get_face_angles()
        return {}

    def get_face_angles_count(self, obj):
        angles = self.get_face_angles(obj)
        return len(angles) if isinstance(angles, dict) else 0

    class Meta:
        strict = True


class VisitorListItemSchema(VisitorResponseSchema):
    """
    Visitor list rows: loads primary photos & angle counts in batch so list pages stay fast
    while Edit / Get Visitor / Search return full face_angles.
    """
    class Meta:
        exclude = ('face_angles',)

    @pre_dump(**_WHOLE_PAGE)
    def _load_photos(self, data, many, **kwargs):
        from sqlalchemy import func
        from ..models import Image
        from ..utils.face_index import FACE_ANGLE

        rows = data if many else [data]
        ids = [v.id for v in rows]
        if not ids:
            self._photos = {}
            self._angle_counts = {}
            return data

        org_of = {v.id: v.organization_id for v in rows}
        images = Image.query.filter(
            Image.entity_type == 'visitor',
            Image.entity_id.in_(ids),
            Image.primary.is_(True),
            Image.deleted.is_(False),
            Image.is_active.is_(True),
        ).order_by(Image.created_at.desc()).all()
        self._photos = {}
        for img in images:
            if img.organization_id == org_of.get(img.entity_id) and img.entity_id not in self._photos:
                self._photos[img.entity_id] = img

        count_rows = Image.query.with_entities(
            Image.entity_id, func.count(Image.id)
        ).filter(
            Image.entity_type == 'visitor',
            Image.entity_id.in_(ids),
            Image.image_type == FACE_ANGLE,
            Image.deleted.is_(False),
            Image.is_active.is_(True),
        ).group_by(Image.entity_id).all()
        self._angle_counts = {entity_id: int(cnt) for entity_id, cnt in count_rows}
        return data

    def _photo(self, obj):
        return self._photos.get(obj.id) if hasattr(self, '_photos') else obj.get_primary_image()

    def get_photo_id(self, obj):
        photo = self._photo(obj)
        return photo.id if photo else None

    def get_photo_base64(self, obj):
        photo = self._photo(obj)
        return photo.image_base64 if photo else None

    def get_face_angles_count(self, obj):
        if hasattr(self, '_angle_counts'):
            return self._angle_counts.get(obj.id, 0)
        return super().get_face_angles_count(obj)


class VisitorListSchema(Schema):
    """Schema for visitor list response"""
    page = fields.Integer()
    limit = fields.Integer()
    total = fields.Integer()
    visitors = fields.Nested(VisitorResponseSchema, many=True)

    class Meta:
        strict = True


class VisitorMovementLogSchema(Schema):
    """Schema for visitor movement logs"""
    id = fields.String()
    visitor_id = fields.String()
    tower = fields.String(allow_none=True)
    floor = fields.String()
    status = fields.String(allow_none=True)
    entry_time = fields.DateTime()
    exit_time = fields.DateTime()
    created_at = fields.DateTime()

    class Meta:
        strict = True


class CheckInSchema(Schema):
    """Schema for check-in request"""
    current_floor = fields.String()

    class Meta:
        strict = True
