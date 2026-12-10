"""
Attendance Change Requests API routes (v2).
"""

from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from ...utils.helpers import (
    success_response,
    error_response,
    paginate,
    validate_request,
    validate_query,
    get_current_user as _current_user_dict,
)


def get_current_user():
    """This module reads the caller as a User model (.employee, .role.name,
    .organization_id), but the shared helper returns a dict, so every route
    here crashed with a 500. Load the model once per request."""
    from ...models import User
    user = _current_user_dict()
    return User.query.get(user['id']) if user else None


def _body(spec):
    """Validate the JSON body against one of this module's dict schemas.
    validate_request is a decorator; calling it like a function here made
    create, update and review crash on every request."""
    from datetime import date
    from ...utils.exceptions import ValidationError
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        raise ValidationError('Request body must be a JSON object')
    missing = [k for k in spec.get('required', []) if data.get(k) in (None, '')]
    if missing:
        raise ValidationError(f'Missing required field(s): {", ".join(missing)}')
    clean = {}
    for key, rule in spec.get('properties', {}).items():
        if key not in data or data[key] is None:
            continue
        value = data[key]
        kind = rule.get('type')
        if kind == 'object' and not isinstance(value, dict):
            raise ValidationError(f'{key} must be an object')
        if kind == 'string':
            if not isinstance(value, str):
                raise ValidationError(f'{key} must be text')
            if len(value) < rule.get('min_length', 0):
                raise ValidationError(f'{key} must be at least {rule["min_length"]} characters')
            if 'max_length' in rule and len(value) > rule['max_length']:
                raise ValidationError(f'{key} must be at most {rule["max_length"]} characters')
            if rule.get('format') == 'date':
                try:
                    date.fromisoformat(value)
                except ValueError:
                    raise ValidationError(f'{key} must be a date (YYYY-MM-DD)')
        if rule.get('allowed_values') and value not in rule['allowed_values']:
            raise ValidationError(f'{key} must be one of: {", ".join(rule["allowed_values"])}')
        clean[key] = value
    return clean


def _list_filters():
    """Query filters from ATTENDANCE_CHANGE_REQUEST_LIST_SCHEMA (a plain dict
    describing the params). validate_query is a decorator, so calling it like
    a function here crashed both list routes."""
    from ...utils.exceptions import ValidationError
    spec = ATTENDANCE_CHANGE_REQUEST_LIST_SCHEMA['properties']
    filters = {}
    for key, rule in spec.items():
        raw = request.args.get(key)
        if raw in (None, ''):
            continue
        if rule.get('type') == 'integer':
            try:
                value = int(raw)
            except ValueError:
                raise ValidationError(f'{key} must be a number')
            value = max(value, rule.get('min_value', value))
            value = min(value, rule.get('max_value', value))
        else:
            value = raw
            allowed = rule.get('allowed_values')
            if allowed and value not in allowed:
                raise ValidationError(f'{key} must be one of: {", ".join(allowed)}')
        if value == 'all':
            continue
        filters[key] = value
    return filters


def _page(query, page, per_page):
    """The list routes here need model objects (to_dict with options) and a
    'meta' block; the shared paginate() returns dicts under 'pagination', so
    all three list routes crashed."""
    result = query.paginate(page=page, per_page=per_page, error_out=False)
    return {
        'items': result.items,
        'meta': {
            'page': result.page,
            'per_page': result.per_page,
            'total_items': result.total,
            'total_pages': result.pages,
            'has_next': result.has_next,
            'has_prev': result.has_prev,
        },
    }


def _paged_response(results, meta):
    from ...utils.responses import success_response as success_with_pagination
    return success_with_pagination(data=results, pagination=meta)


def _same_org_change_request(request_id):
    """Approving rewrites attendance; it must stay inside the caller's organization."""
    from ...models.attendance_change_request import AttendanceChangeRequest
    from ...utils.helpers import assert_org_access
    change_request = AttendanceChangeRequest.query.filter_by(id=request_id).first()
    if change_request:
        assert_org_access(change_request.organization_id)
from ...schemas.attendance_change_request import (
    ATTENDANCE_CHANGE_REQUEST_SCHEMA,
    ATTENDANCE_CHANGE_REQUEST_UPDATE_SCHEMA,
    ATTENDANCE_CHANGE_REQUEST_APPROVAL_SCHEMA,
    ATTENDANCE_CHANGE_REQUEST_LIST_SCHEMA
)
from ...services.attendance_change_request_service import AttendanceChangeRequestService
from ...middlewares.rbac_middleware import require_permission, require_role

bp = Blueprint('attendance_change_requests_api', __name__, url_prefix='/api/v2/attendance-change-requests')


@bp.route('', methods=['POST'])
@jwt_required()
def create_change_request():
    """
    Create a new attendance change request
    ---
    tags:
      - Attendance Change Requests
    security:
      - Bearer: []
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required:
            - request_date
            - request_type
            - requested_changes
            - reason
          properties:
            request_date:
              type: string
              format: date
              example: "2024-01-15"
            request_type:
              type: string
              enum: [manual_checkin, time_correction, status_change]
            attendance_record_id:
              type: string
            requested_changes:
              type: object
              example: {"check_in_time": "2024-01-15T09:00:00", "check_out_time": "2024-01-15T17:00:00"}
            reason:
              type: string
              example: "Forgot to check in due to urgent meeting"
    responses:
      201:
        description: Change request created successfully
      400:
        $ref: '#/responses/BadRequestError'
      401:
        $ref: '#/responses/UnauthorizedError'
      409:
        description: Conflicting change request exists
    """
    data = _body(ATTENDANCE_CHANGE_REQUEST_SCHEMA)
    
    # Get current user and employee
    current_user = get_current_user()
    employee_id = current_user.employee.id if current_user.employee else None
    
    if not employee_id:
        return error_response('Employee profile not found', 404)
    
    data['employee_id'] = employee_id
    
    try:
        change_request = AttendanceChangeRequestService.create_change_request(data)
        return success_response(
            message='Attendance change request created successfully',
            data=change_request.to_dict(include_employee=True, include_attendance=True),
            status_code=201
        )
    except Exception as e:
        return error_response(str(e), getattr(e, 'status_code', 500))


@bp.route('', methods=['GET'])
@jwt_required()
def list_change_requests():
    """
    List all attendance change requests with pagination and filters
    ---
    tags:
      - Attendance Change Requests
    security:
      - Bearer: []
    parameters:
      - name: page
        in: query
        type: integer
        default: 1
      - name: per_page
        in: query
        type: integer
        default: 10
      - name: employee_id
        in: query
        type: string
      - name: status
        in: query
        type: string
        enum: [pending, approved, rejected, all]
        default: all
      - name: request_type
        in: query
        type: string
        enum: [manual_checkin, time_correction, status_change, all]
      - name: start_date
        in: query
        type: string
        format: date
      - name: end_date
        in: query
        type: string
        format: date
    responses:
      200:
        description: List of attendance change requests
      401:
        $ref: '#/responses/UnauthorizedError'
    """
    filters = _list_filters()
    
    # Get current user
    current_user = get_current_user()
    
    # Add organization filter for tenant isolation
    if current_user.organization_id:
        filters['organization_id'] = current_user.organization_id
    
    # If employee role, filter by their own requests
    if current_user.role.name == 'employee' and current_user.employee:
        filters['employee_id'] = current_user.employee.id
    
    # Get query
    query = AttendanceChangeRequestService.list_change_requests(filters)
    
    # Paginate
    page = filters.get('page', 1)
    per_page = filters.get('per_page', 10)
    pagination = _page(query, page, per_page)
    
    # Serialize results
    results = [req.to_dict(include_employee=True, include_attendance=True) for req in pagination['items']]
    
    return _paged_response(results, pagination['meta'])


@bp.route('/<request_id>', methods=['GET'])
@jwt_required()
def get_change_request(request_id):
    """
    Get attendance change request by ID
    ---
    tags:
      - Attendance Change Requests
    security:
      - Bearer: []
    parameters:
      - name: request_id
        in: path
        type: string
        required: true
    responses:
      200:
        description: Attendance change request details
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    try:
        change_request = AttendanceChangeRequestService.get_change_request(request_id)
        
        # Check access permission
        current_user = get_current_user()
        if current_user.role.name == 'employee':
            if not current_user.employee or change_request.employee_id != current_user.employee.id:
                return error_response('Forbidden', 403)
        
        return success_response(
            data=change_request.to_dict(include_employee=True, include_attendance=True)
        )
    except Exception as e:
        return error_response(str(e), getattr(e, 'status_code', 500))


@bp.route('/<request_id>', methods=['PUT'])
@jwt_required()
def update_change_request(request_id):
    """
    Update an attendance change request (only if pending)
    ---
    tags:
      - Attendance Change Requests
    security:
      - Bearer: []
    parameters:
      - name: request_id
        in: path
        type: string
        required: true
      - in: body
        name: body
        schema:
          type: object
          properties:
            requested_changes:
              type: object
            reason:
              type: string
    responses:
      200:
        description: Change request updated successfully
      400:
        $ref: '#/responses/BadRequestError'
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    data = _body(ATTENDANCE_CHANGE_REQUEST_UPDATE_SCHEMA)
    
    try:
        change_request = AttendanceChangeRequestService.get_change_request(request_id)
        
        # Check access permission
        current_user = get_current_user()
        if current_user.role.name == 'employee':
            if not current_user.employee or change_request.employee_id != current_user.employee.id:
                return error_response('Forbidden', 403)
        
        updated_request = AttendanceChangeRequestService.update_change_request(request_id, data)
        
        return success_response(
            message='Change request updated successfully',
            data=updated_request.to_dict(include_employee=True, include_attendance=True)
        )
    except Exception as e:
        return error_response(str(e), getattr(e, 'status_code', 500))


@bp.route('/<request_id>', methods=['DELETE'])
@jwt_required()
def delete_change_request(request_id):
    """
    Delete an attendance change request (only if pending)
    ---
    tags:
      - Attendance Change Requests
    security:
      - Bearer: []
    parameters:
      - name: request_id
        in: path
        type: string
        required: true
    responses:
      200:
        description: Change request deleted successfully
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    try:
        change_request = AttendanceChangeRequestService.get_change_request(request_id)
        
        # Check access permission
        current_user = get_current_user()
        if current_user.role.name == 'employee':
            if not current_user.employee or change_request.employee_id != current_user.employee.id:
                return error_response('Forbidden', 403)
        
        AttendanceChangeRequestService.delete_change_request(request_id)
        
        return success_response(message='Change request deleted successfully')
    except Exception as e:
        return error_response(str(e), getattr(e, 'status_code', 500))


@bp.route('/<request_id>/approve', methods=['POST'])
@jwt_required()
@require_role('manager', 'org_admin', 'super_admin')
def approve_change_request(request_id):
    """
    Approve an attendance change request
    ---
    tags:
      - Attendance Change Requests
    security:
      - Bearer: []
    parameters:
      - name: request_id
        in: path
        type: string
        required: true
      - in: body
        name: body
        schema:
          type: object
          properties:
            approval_notes:
              type: string
    responses:
      200:
        description: Change request approved successfully
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    data = request.get_json(silent=True) or {}
    approval_notes = data.get('approval_notes') or data.get('notes')
    
    try:
        current_user = get_current_user()
        approver_id = current_user.id
        
        _same_org_change_request(request_id)
        change_request = AttendanceChangeRequestService.approve_change_request(
            request_id,
            approver_id,
            approval_notes
        )
        
        return success_response(
            message='Change request approved successfully',
            data=change_request.to_dict(include_employee=True, include_attendance=True)
        )
    except Exception as e:
        return error_response(str(e), getattr(e, 'status_code', 500))


@bp.route('/<request_id>/reject', methods=['POST'])
@jwt_required()
@require_role('manager', 'org_admin', 'super_admin')
def reject_change_request(request_id):
    """
    Reject an attendance change request
    ---
    tags:
      - Attendance Change Requests
    security:
      - Bearer: []
    parameters:
      - name: request_id
        in: path
        type: string
        required: true
      - in: body
        name: body
        required: true
        schema:
          type: object
          required:
            - approval_notes
          properties:
            approval_notes:
              type: string
    responses:
      200:
        description: Change request rejected successfully
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    data = request.get_json(silent=True) or {}
    # The frontend sends 'notes'; older callers send 'approval_notes'
    approval_notes = data.get('approval_notes') or data.get('notes') or 'Request rejected'
    
    try:
        current_user = get_current_user()
        approver_id = current_user.id
        
        _same_org_change_request(request_id)
        change_request = AttendanceChangeRequestService.reject_change_request(
            request_id,
            approver_id,
            approval_notes
        )
        
        return success_response(
            message='Change request rejected',
            data=change_request.to_dict(include_employee=True, include_attendance=True)
        )
    except Exception as e:
        return error_response(str(e), getattr(e, 'status_code', 500))


@bp.route('/my-requests', methods=['GET'])
@jwt_required()
def get_my_change_requests():
    """
    Get current employee's attendance change requests
    ---
    tags:
      - Attendance Change Requests
    security:
      - Bearer: []
    parameters:
      - name: status
        in: query
        type: string
        enum: [pending, approved, rejected, all]
        default: all
      - name: page
        in: query
        type: integer
        default: 1
      - name: per_page
        in: query
        type: integer
        default: 10
    responses:
      200:
        description: List of employee's change requests
      401:
        $ref: '#/responses/UnauthorizedError'
    """
    current_user = get_current_user()
    
    if not current_user.employee:
        return error_response('Employee profile not found', 404)
    
    filters = _list_filters()
    filters['employee_id'] = current_user.employee.id
    filters['organization_id'] = current_user.organization_id
    
    query = AttendanceChangeRequestService.list_change_requests(filters)
    
    page = filters.get('page', 1)
    per_page = filters.get('per_page', 10)
    pagination = _page(query, page, per_page)
    
    results = [req.to_dict(include_attendance=True) for req in pagination['items']]
    
    return _paged_response(results, pagination['meta'])


@bp.route('/pending', methods=['GET'])
@jwt_required()
@require_role('manager', 'org_admin', 'super_admin')
def get_pending_change_requests():
    """
    Get pending attendance change requests for approval
    ---
    tags:
      - Attendance Change Requests
    security:
      - Bearer: []
    parameters:
      - name: page
        in: query
        type: integer
        default: 1
      - name: per_page
        in: query
        type: integer
        default: 10
    responses:
      200:
        description: List of pending change requests
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    current_user = get_current_user()
    
    filters = {
        'status': 'pending',
        'organization_id': current_user.organization_id,
        'page': request.args.get('page', 1, type=int),
        'per_page': request.args.get('per_page', 10, type=int)
    }
    
    query = AttendanceChangeRequestService.list_change_requests(filters)
    
    pagination = _page(query, filters['page'], filters['per_page'])
    
    results = [req.to_dict(include_employee=True, include_attendance=True) for req in pagination['items']]
    
    return _paged_response(results, pagination['meta'])
