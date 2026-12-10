
"""
Attendance schemas for request/response validation.
"""
from marshmallow import Schema, fields, validate, ValidationError, post_load


class AttendanceRecordSchema(Schema):
    """Schema for Attendance Record"""
    include_photo = True

    id = fields.String(dump_only=True)
    employee_id = fields.String(required=True)
    organization_id = fields.String(dump_only=True)
    camera_id = fields.String(allow_none=True)
    date = fields.Date(required=True)
    check_in_time = fields.DateTime(allow_none=True)
    check_out_time = fields.DateTime(allow_none=True)
    status = fields.String(validate=validate.OneOf(['present', 'absent', 'late', 'half_day', 'on_leave', 'holiday']))
    work_hours = fields.Float()
    is_late = fields.Boolean(dump_only=True)
    late_minutes = fields.Integer(dump_only=True, allow_none=True)
    location_check_in = fields.Raw(allow_none=True)
    location_check_out = fields.Raw(allow_none=True)
    device_info = fields.Raw(allow_none=True)
    face_match_confidence = fields.Float(allow_none=True)
    liveness_verified = fields.Boolean()
    review_status = fields.String()
    notes = fields.String(allow_none=True)
    approved_by = fields.String(allow_none=True)
    
    # Nested objects (dump_only)
    employee = fields.Method('get_employee', dump_only=True)
    
    def get_employee(self, obj):
        """Get employee details with image_base64 for attendance response"""
        if not hasattr(obj, 'employee') or not obj.employee:
            return None
        
        emp = obj.employee
        employee_data = {
            'id': emp.id,
            'employee_code': getattr(emp, 'employee_code', None),
            'full_name': getattr(emp, 'full_name', None),
            'designation': getattr(emp, 'designation', None),
        }
        
        # Get primary image and add as image_base64 (single records only; see AttendanceListItemSchema)
        if self.include_photo and hasattr(emp, 'get_primary_image'):
            primary_image = emp.get_primary_image()
            employee_data['image_base64'] = primary_image.image_base64 if primary_image else None
        
        return employee_data


class AttendanceListItemSchema(AttendanceRecordSchema):
    """
    Attendance list rows: without the employee's photo, which made a 20-row page
    ~700 KB and cost a query per row. No list screen shows it.
    """
    include_photo = False


class AttendanceCheckInSchema(Schema):
    """Schema for attendance check-in"""
    employee_id = fields.String(required=True)
    camera_id = fields.String(allow_none=True)
    location = fields.Dict(allow_none=True)
    device_info = fields.Dict(allow_none=True)
    face_match_confidence = fields.Float(allow_none=True)
    liveness_verified = fields.Boolean(load_default=False)


class AttendanceCheckOutSchema(Schema):
    """Schema for attendance check-out"""
    employee_id = fields.String(required=True)
    camera_id = fields.String(allow_none=True)
    location = fields.Dict(allow_none=True)
    device_info = fields.Dict(allow_none=True)


class AttendanceUpdateSchema(Schema):
    """Schema for updating attendance record"""
    check_in_time = fields.DateTime(allow_none=True)
    check_out_time = fields.DateTime(allow_none=True)
    status = fields.String(
        validate=validate.OneOf(['present', 'absent', 'late', 'half_day', 'on_leave', 'holiday'])
    )
    notes = fields.String(allow_none=True)
    review_status = fields.String(
        validate=validate.OneOf(['auto_approved', 'pending', 'approved', 'rejected'])
    )


class AttendanceListSchema(Schema):
    """Schema for listing attendance records with filters"""
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(load_default=20, validate=validate.Range(min=1, max=1000))
    search = fields.String(load_default=None)
    organization_id = fields.String(load_default=None)
    employee_id = fields.String(load_default=None)
    department_id = fields.String(load_default=None)
    start_date = fields.Date(load_default=None)
    end_date = fields.Date(load_default=None)
    status = fields.String(
        load_default=None,
        validate=validate.OneOf(['present', 'absent', 'late', 'half_day', 'on_leave', 'holiday'])
    )
    review_status = fields.String(
        load_default=None,
        validate=validate.OneOf(['auto_approved', 'pending', 'approved', 'rejected'])
    )

    @post_load
    def validate_date_range(self, data, **kwargs):
        """Validate that start_date is not after end_date"""
        start_date = data.get('start_date')
        end_date = data.get('end_date')
        
        if start_date and end_date and start_date > end_date:
            raise ValidationError({'date_range': 'start_date must be before or equal to end_date'})
        
        return data


class AttendanceApprovalSchema(Schema):
    """Schema for approving/rejecting attendance"""
    review_status = fields.String(
        required=True,
        validate=validate.OneOf(['approved', 'rejected'])
    )
    notes = fields.String(allow_none=True)


# Alias for backward compatibility or alternative naming usage
AttendanceSchema = AttendanceRecordSchema
