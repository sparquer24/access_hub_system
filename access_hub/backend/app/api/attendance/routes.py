"""
Attendance API routes (v2).
"""

from datetime import datetime

from flask import Blueprint, request, g
from flask_jwt_extended import jwt_required
from ...utils.helpers import (
    success_response,
    error_response,
    paginate,
    validate_request,
    validate_query,
    get_current_user,
    scoped_organization_id
)
from ...utils.exceptions import NotFoundError, ForbiddenError
from ...schemas.attendance import (
    AttendanceRecordSchema,
    AttendanceListItemSchema,
    AttendanceCheckInSchema,
    AttendanceCheckOutSchema,
    AttendanceUpdateSchema,
    AttendanceListSchema,
    AttendanceApprovalSchema
)
from ...services.attendance_service import AttendanceService
from ...services.attendance_event_service import AttendanceEventService
from ...middlewares.rbac_middleware import require_permission
from ...models import Role
from ...extensions import db

bp = Blueprint('attendance_api', __name__, url_prefix='/api/v2/attendance')


def _check_organization(organization_id):
    """Super admins see every organization; everyone else only their own."""
    user = g.current_user
    role = Role.query.get(user['role_id']) if user.get('role_id') else None
    if (not role or role.name != 'super_admin') and organization_id != user.get('organization_id'):
        raise ForbiddenError('Access denied: record belongs to another organization')


def _guard_employee(employee_id):
    """Check-in/out: staff only for themselves, admins only in their own org.
    Was open: any employee could check in anyone, in any organization."""
    from ...models import Employee
    from ...utils.helpers import assert_self_or_org_admin
    employee = Employee.query.filter_by(id=employee_id).first() if employee_id else None
    if employee:
        assert_self_or_org_admin(employee)


# Roles that may read only their own attendance (SEC-03).
SELF_ONLY_ROLES = ('employee', 'visitor')


def _self_only_employee_id():
    """The caller's own employee id when their role may read only their own
    records; None for roles that read their whole organization. A self-only
    caller without an employee profile is refused."""
    from ...models import Employee
    user = g.current_user
    role = Role.query.get(user['role_id']) if user.get('role_id') else None
    if not role or role.name not in SELF_ONLY_ROLES:
        return None
    employee_id = db.session.query(Employee.id).filter(Employee.user_id == user['id']).scalar()
    if not employee_id:
        raise ForbiddenError('Access denied: no employee profile for this account')
    return employee_id


def _scoped_attendance(attendance_id):
    attendance = AttendanceService.get_attendance(attendance_id)
    _check_organization(attendance.organization_id)
    own = _self_only_employee_id()
    if own and attendance.employee_id != own:
        raise ForbiddenError('Access denied: you can only view your own attendance')
    return attendance


@bp.route('/check-in', methods=['POST'])
@jwt_required()
@require_permission('attendance:create')
@validate_request(AttendanceCheckInSchema)
def check_in():
    """
    Check-in an employee
    ---
    tags:
      - Attendance
    security:
      - Bearer: []
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required:
            - employee_id
          properties:
            employee_id:
              type: string
              example: "emp-uuid-123"
            camera_id:
              type: string
              example: "cam-uuid-456"
            location:
              type: object
              properties:
                latitude:
                  type: number
                longitude:
                  type: number
            device_info:
              type: object
            face_match_confidence:
              type: number
              format: float
              example: 0.95
            liveness_verified:
              type: boolean
              example: true
    responses:
      201:
        description: Check-in successful
        schema:
          $ref: '#/definitions/Success'
      400:
        $ref: '#/responses/BadRequestError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
      409:
        description: Employee already checked in today
    """
    data = request.validated_data
    current_user = get_current_user()
    
    _guard_employee(data.get('employee_id'))
    attendance = AttendanceService.check_in(data, current_user)
    
    schema = AttendanceRecordSchema()
    return success_response(
        data=schema.dump(attendance),
        message='Check-in successful',
        status_code=201
    )


@bp.route('/check-out', methods=['POST'])
@jwt_required()
@require_permission('attendance:create')
@validate_request(AttendanceCheckOutSchema)
def check_out():
    """
    Check-out an employee
    ---
    tags:
      - Attendance
    security:
      - Bearer: []
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required:
            - employee_id
          properties:
            employee_id:
              type: string
              example: "emp-uuid-123"
            camera_id:
              type: string
              example: "cam-uuid-456"
            location:
              type: object
              properties:
                latitude:
                  type: number
                longitude:
                  type: number
            device_info:
              type: object
    responses:
      200:
        description: Check-out successful
        schema:
          $ref: '#/definitions/Success'
      400:
        description: No check-in record found or employee not checked in
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
      409:
        description: Employee already checked out today
    """
    data = request.validated_data
    current_user = get_current_user()
    
    _guard_employee(data.get('employee_id'))
    attendance = AttendanceService.check_out(data, current_user)
    
    schema = AttendanceRecordSchema()
    return success_response(
        data=schema.dump(attendance),
        message='Check-out successful'
    )


@bp.route('', methods=['GET'])
@jwt_required()
@require_permission('attendance:read')
@validate_query(AttendanceListSchema)
def list_attendance():
    """
    List all attendance records with pagination and filters
    ---
    tags:
      - Attendance
    security:
      - Bearer: []
    parameters:
      - name: page
        in: query
        type: integer
        default: 1
        description: Page number
      - name: per_page
        in: query
        type: integer
        default: 20
        description: Items per page
      - name: search
        in: query
        type: string
        description: Search by employee name or code
      - name: organization_id
        in: query
        type: string
        description: Filter by organization ID
      - name: employee_id
        in: query
        type: string
        description: Filter by employee ID
      - name: department_id
        in: query
        type: string
        description: Filter by department ID
      - name: start_date
        in: query
        type: string
        format: date
        description: Filter by start date
      - name: end_date
        in: query
        type: string
        format: date
        description: Filter by end date
      - name: status
        in: query
        type: string
        enum: [present, absent, half_day, on_leave, holiday]
        description: Filter by attendance status
      - name: review_status
        in: query
        type: string
        enum: [auto_approved, pending, approved, rejected]
        description: Filter by review status
    responses:
      200:
        description: List of attendance records
        schema:
          type: object
          properties:
            success:
              type: boolean
              example: true
            message:
              type: string
              example: "Success"
            data:
              type: object
              properties:
                items:
                  type: array
                  items:
                    type: object
                pagination:
                  type: object
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    filters = request.validated_query
    page = filters.pop('page', 1)
    per_page = filters.pop('per_page', 20)
    
    # Tenant isolation: only super admins may list another organization (or all)
    organization_id = scoped_organization_id(filters.pop('organization_id', None))
    own = _self_only_employee_id()
    if own:
        # A colleague's records are refused; with no filter, only the caller's own.
        if filters.get('employee_id') and filters['employee_id'] != own:
            raise ForbiddenError('Access denied: you can only view your own attendance')
        filters['employee_id'] = own

    query = AttendanceService.list_attendance(filters, organization_id)
    result = paginate(query, page, per_page, AttendanceListItemSchema)
    
    return success_response(data=result)


@bp.route('/employee-summary', methods=['GET'])
@jwt_required()
@require_permission('attendance:read')
def attendance_employee_summary():
    """
    Per-employee attendance counts over a date range (one request for the whole organization)
    ---
    tags:
      - Attendance
    security:
      - Bearer: []
    parameters:
      - name: organization_id
        in: query
        type: string
        description: Required for super admins; others always get their own organization
      - name: start_date
        in: query
        type: string
        required: true
        description: YYYY-MM-DD
      - name: end_date
        in: query
        type: string
        required: true
        description: YYYY-MM-DD
    responses:
      200:
        description: "[{employee_id, days, present, half_day, absent, late}]"
      400:
        description: Missing organization or invalid dates
      403:
        $ref: '#/responses/ForbiddenError'
    """
    organization_id = scoped_organization_id(request.args.get('organization_id'))
    if _self_only_employee_id():
        raise ForbiddenError('Access denied: organization-wide attendance summary')
    if not organization_id:
        return error_response('organization_id is required', 400)
    try:
        start_date = datetime.strptime(request.args.get('start_date', ''), '%Y-%m-%d').date()
        end_date = datetime.strptime(request.args.get('end_date', ''), '%Y-%m-%d').date()
    except ValueError:
        return error_response('start_date and end_date must be YYYY-MM-DD', 400)
    if start_date > end_date:
        return error_response('start_date must be on or before end_date', 400)
    return success_response(data=AttendanceService.employee_summary(organization_id, start_date, end_date))


@bp.route('/<string:attendance_id>', methods=['GET'])
@jwt_required()
@require_permission('attendance:read')
def get_attendance(attendance_id):
    """
    Get attendance record by ID
    ---
    tags:
      - Attendance
    security:
      - Bearer: []
    parameters:
      - name: attendance_id
        in: path
        type: string
        required: true
        description: Attendance record ID
    responses:
      200:
        description: Attendance record details
        schema:
          $ref: '#/definitions/Success'
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    attendance = _scoped_attendance(attendance_id)

    schema = AttendanceRecordSchema()
    return success_response(data=schema.dump(attendance))


@bp.route('/<string:attendance_id>', methods=['PUT'])
@jwt_required()
@require_permission('attendance:update')
@validate_request(AttendanceUpdateSchema)
def update_attendance(attendance_id):
    """
    Update an attendance record
    ---
    tags:
      - Attendance
    security:
      - Bearer: []
    parameters:
      - name: attendance_id
        in: path
        type: string
        required: true
        description: Attendance record ID
      - in: body
        name: body
        schema:
          type: object
          properties:
            check_in_time:
              type: string
              format: date-time
            check_out_time:
              type: string
              format: date-time
            status:
              type: string
              enum: [present, absent, half_day, on_leave, holiday]
            notes:
              type: string
            review_status:
              type: string
              enum: [auto_approved, pending, approved, rejected]
    responses:
      200:
        description: Attendance record updated successfully
        schema:
          $ref: '#/definitions/Success'
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    data = request.validated_data
    _scoped_attendance(attendance_id)
    attendance = AttendanceService.update_attendance(attendance_id, data)
    
    schema = AttendanceRecordSchema()
    return success_response(
        data=schema.dump(attendance),
        message='Attendance record updated successfully'
    )


@bp.route('/<string:attendance_id>', methods=['DELETE'])
@jwt_required()
@require_permission('attendance:delete')
def delete_attendance(attendance_id):
    """
    Delete an attendance record
    ---
    tags:
      - Attendance
    security:
      - Bearer: []
    parameters:
      - name: attendance_id
        in: path
        type: string
        required: true
        description: Attendance record ID
    responses:
      200:
        description: Attendance record deleted successfully
        schema:
          $ref: '#/definitions/Success'
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    _scoped_attendance(attendance_id)
    AttendanceService.delete_attendance(attendance_id)

    return success_response(message='Attendance record deleted successfully')


@bp.route('/<string:attendance_id>/events', methods=['GET'])
@jwt_required()
@require_permission('attendance:read')
def list_attendance_events(attendance_id):
    """
    Camera events of an attendance record, with the person's snapshot
    ---
    tags:
      - Attendance
    security:
      - Bearer: []
    parameters:
      - name: attendance_id
        in: path
        type: string
        required: true
    responses:
      200:
        description: >
          Oldest first: [{id, event_type, timestamp, confidence, camera {id, name},
          location, image (data URL of the snapshot, or null)}]
      403:
        $ref: '#/responses/ForbiddenError'
      404:
        $ref: '#/responses/NotFoundError'
    """
    attendance = _scoped_attendance(attendance_id)
    return success_response(data=AttendanceEventService.list_for_record(attendance))


@bp.route('/events/<string:event_id>', methods=['DELETE'])
@jwt_required()
@require_permission('attendance:delete')
def delete_attendance_event(event_id):
    """
    Delete one camera event and its snapshot (the attendance times are not changed)
    ---
    tags:
      - Attendance
    security:
      - Bearer: []
    parameters:
      - name: event_id
        in: path
        type: string
        required: true
    responses:
      200:
        description: Event deleted
      403:
        $ref: '#/responses/ForbiddenError'
      404:
        $ref: '#/responses/NotFoundError'
    """
    event = AttendanceEventService.get_event(event_id)
    if not event:
        raise NotFoundError('Attendance event')
    _check_organization(event.organization_id)
    AttendanceEventService.delete_events([event])
    db.session.commit()
    return success_response(message='Attendance event deleted successfully')


@bp.route('/<string:attendance_id>/approve', methods=['POST'])
@jwt_required()
@require_permission('attendance:approve')
@validate_request(AttendanceApprovalSchema)
def approve_attendance(attendance_id):
    """
    Approve or reject an attendance record
    ---
    tags:
      - Attendance
    security:
      - Bearer: []
    parameters:
      - name: attendance_id
        in: path
        type: string
        required: true
        description: Attendance record ID
      - in: body
        name: body
        required: true
        schema:
          type: object
          required:
            - review_status
          properties:
            review_status:
              type: string
              enum: [approved, rejected]
              example: "approved"
            notes:
              type: string
              example: "Approved by manager"
    responses:
      200:
        description: Attendance record review updated successfully
        schema:
          $ref: '#/definitions/Success'
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    data = request.validated_data
    current_user = get_current_user()
    
    _scoped_attendance(attendance_id)
    attendance = AttendanceService.approve_attendance(attendance_id, data, current_user)
    
    schema = AttendanceRecordSchema()
    return success_response(
        data=schema.dump(attendance),
        message='Attendance record review updated successfully'
    )
