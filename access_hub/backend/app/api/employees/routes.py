"""
Employees API routes (v2).
"""

from flask import Blueprint, request
from flask_jwt_extended import jwt_required
from marshmallow import Schema, fields, validate
from ...utils.helpers import (
    assert_org_access,
    assert_record_org,
    success_response,
    error_response,
    paginate,
    validate_request,
    validate_query,
    get_current_user,
    scoped_organization_id
)
from ...models import Employee
from ...utils.exceptions import NotFoundError, ForbiddenError
from ...schemas.employee import (
    EmployeeSchema,
    EmployeeListItemSchema,
    EmployeeCreateSchema,
    EmployeeUpdateSchema,
    EmployeeListSchema
)
from ...schemas.attendance import AttendanceRecordSchema, AttendanceListItemSchema
from ...services.employee_service import EmployeeService
from ...middlewares.rbac_middleware import require_permission, require_role

bp = Blueprint('Employees', __name__, url_prefix='/api/v2/employees')


class EmployeeAttendanceListSchema(Schema):
    """Schema for employee attendance list filters"""
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(load_default=20, validate=validate.Range(min=1, max=1000))
    start_date = fields.Date(load_default=None)
    end_date = fields.Date(load_default=None)
    status = fields.String(
        load_default=None,
        validate=validate.OneOf(['present', 'absent', 'late', 'half_day', 'on_leave'])
    )


@bp.route('', methods=['POST'])
@jwt_required()
@require_permission('employees:create')
@validate_request(EmployeeCreateSchema)
def create_employee():
    """
    Create a new employee
    ---
    tags:
      - Employees
    security:
      - Bearer: []
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required:
            - user_id
            - organization_id
            - department_id
            - employee_code
            - full_name
          properties:
            user_id:
              type: string
              example: "user-uuid-123"
            organization_id:
              type: string
              example: "org-uuid-123"
            department_id:
              type: string
              example: "dept-uuid-456"
            employee_code:
              type: string
              example: "EMP001"
            full_name:
              type: string
              example: "John Doe"
            gender:
              type: string
              enum: [male, female, other]
            date_of_birth:
              type: string
              format: date
            phone_number:
              type: string
            emergency_contact:
              type: object
            address:
              type: string
            joining_date:
              type: string
              format: date
            designation:
              type: string
            employment_type:
              type: string
              enum: [full_time, part_time, contract, intern]
            shift_id:
              type: string
    responses:
      201:
        description: Employee created successfully
        schema:
          $ref: '#/definitions/Success'
      400:
        $ref: '#/responses/BadRequestError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
      409:
        description: Employee with this code already exists
    """
    data = request.validated_data
    assert_org_access(data.get('organization_id'))
    employee = EmployeeService.create_employee(data)
    
    schema = EmployeeSchema()
    return success_response(
        data=schema.dump(employee),
        message='Employee created successfully',
        status_code=201
    )


@bp.route('', methods=['GET'])
@jwt_required()
@require_permission('employees:read')
@validate_query(EmployeeListSchema)
def list_employees():
    """
    List all employees with pagination and filters
    ---
    tags:
      - Employees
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
        description: Search by name, employee code, or phone
      - name: organization_id
        in: query
        type: string
        description: Filter by organization ID
      - name: department_id
        in: query
        type: string
        description: Filter by department ID
      - name: employment_type
        in: query
        type: string
        enum: [full_time, part_time, contract, intern]
        description: Filter by employment type
      - name: is_active
        in: query
        type: boolean
        description: Filter by active status
    responses:
      200:
        description: List of employees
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
    filters['organization_id'] = scoped_organization_id(filters.get('organization_id'))
    
    query = EmployeeService.list_employees(filters)
    result = paginate(query, page, per_page, EmployeeListItemSchema)
    
    return success_response(data=result)


@bp.route('/<string:employee_id>', methods=['GET'])
@jwt_required()
@require_permission('employees:read')
def get_employee(employee_id):
    """
    Get employee by ID
    ---
    tags:
      - Employees
    security:
      - Bearer: []
    parameters:
      - name: employee_id
        in: path
        type: string
        required: true
        description: Employee ID
    responses:
      200:
        description: Employee details
        schema:
          $ref: '#/definitions/Success'
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    employee = EmployeeService.get_employee(employee_id)
    
    schema = EmployeeSchema()
    return success_response(data=schema.dump(employee))


@bp.route('/<string:employee_id>', methods=['PUT'])
@jwt_required()
@require_permission('employees:update')
@validate_request(EmployeeUpdateSchema)
def update_employee(employee_id):
    """
    Update an employee
    ---
    tags:
      - Employees
    security:
      - Bearer: []
    parameters:
      - name: employee_id
        in: path
        type: string
        required: true
        description: Employee ID
      - in: body
        name: body
        schema:
          type: object
          properties:
            department_id:
              type: string
            full_name:
              type: string
            gender:
              type: string
              enum: [male, female, other]
            date_of_birth:
              type: string
              format: date
            phone_number:
              type: string
            emergency_contact:
              type: object
            address:
              type: string
            joining_date:
              type: string
              format: date
            designation:
              type: string
            employment_type:
              type: string
              enum: [full_time, part_time, contract, intern]
            shift_id:
              type: string
            is_active:
              type: boolean
    responses:
      200:
        description: Employee updated successfully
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
    assert_record_org(Employee, employee_id, data.get('organization_id'))
    employee = EmployeeService.update_employee(employee_id, data)
    
    schema = EmployeeSchema()
    return success_response(
        data=schema.dump(employee),
        message='Employee updated successfully'
    )


@bp.route('/<string:employee_id>', methods=['DELETE'])
@jwt_required()
@require_permission('employees:delete')
def delete_employee(employee_id):
    """
    Delete an employee (soft delete)
    ---
    tags:
      - Employees
    security:
      - Bearer: []
    parameters:
      - name: employee_id
        in: path
        type: string
        required: true
        description: Employee ID
      - name: hard_delete
        in: query
        type: boolean
        default: false
        description: Perform hard delete instead of soft delete
    responses:
      200:
        description: Employee deleted successfully
        schema:
          $ref: '#/definitions/Success'
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    hard_delete = request.args.get('hard_delete', 'false').lower() == 'true'
    assert_record_org(Employee, employee_id)
    EmployeeService.delete_employee(employee_id, soft_delete=not hard_delete)
    
    return success_response(message='Employee deleted successfully')



@bp.route('/<string:employee_id>/attendance', methods=['GET'])
@jwt_required()
@require_permission('employees:read')
@validate_query(EmployeeAttendanceListSchema)
def get_employee_attendance(employee_id):
    """
    Get attendance records for an employee
    ---
    tags:
      - Employees
    security:
      - Bearer: []
    parameters:
      - name: employee_id
        in: path
        type: string
        required: true
        description: Employee ID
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
        enum: [present, absent, late, half_day, on_leave]
        description: Filter by attendance status
    responses:
      200:
        description: List of attendance records
        schema:
          type: object
          properties:
            success:
              type: boolean
            message:
              type: string
            data:
              type: object
              properties:
                items:
                  type: array
                  items:
                    type: object
                pagination:
                  type: object
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    filters = request.validated_query
    page = filters.pop('page', 1)
    per_page = filters.pop('per_page', 20)
    
    query = EmployeeService.get_employee_attendance(employee_id, filters)
    result = paginate(query, page, per_page, AttendanceListItemSchema)
    
    return success_response(data=result)

# --- Sign-in access -----------------------------------------------------------
# Employees created in the app get a user account with a generated username and
# a random password nobody ever saw, so they could never sign in. Org admins set
# the username, role and a temporary password here (rules: services/account_service.py).


@bp.route('/<string:employee_id>/account', methods=['PUT'])
@jwt_required()
@require_role('org_admin', 'super_admin')
def update_employee_account(employee_id):
    """
    Set an employee's sign-in access: username, email, role, password, enabled
    ---
    tags:
      - Employees
    security:
      - Bearer: []
    parameters:
      - name: body
        in: body
        schema:
          type: object
          properties:
            username: {type: string}
            email: {type: string}
            role: {type: string, enum: [employee, team_lead, manager, security, org_admin]}
            password: {type: string, description: "8+ characters"}
            generate_password: {type: boolean, description: "Return a new temporary password once"}
            login_enabled: {type: boolean}
    responses:
      200:
        description: Account updated; temporary_password is included only when generated
    """
    from ...services.account_service import AccountService
    from ...utils.helpers import get_current_user, assert_record_org

    assert_record_org(Employee, employee_id)
    employee = Employee.query.filter_by(id=employee_id, deleted_at=None).first()
    if not employee or not employee.user:
        raise NotFoundError('Employee')
    user = employee.user
    data = request.get_json(silent=True) or {}
    caller = get_current_user() or {}

    temporary_password = AccountService.update_account(user, data, acting_user_id=caller.get('id'))
    result = {
        'username': user.username,
        'email': user.email,
        'role': user.role.name if user.role else None,
        'login_enabled': bool(user.is_active),
    }
    if temporary_password:
        result['temporary_password'] = temporary_password  # shown once, never stored in plain text
    return success_response(data=result, message='Sign-in access updated')
