"""
Organizations API routes (v2).
"""

from flask import Blueprint, request
from flask_jwt_extended import jwt_required
from ...utils.helpers import (
    success_response,
    error_response,
    paginate,
    validate_request,
    validate_query,
    get_current_user
)
from ...utils.exceptions import NotFoundError, ForbiddenError
from ...schemas.organization import (
    OrganizationSchema,
    OrganizationCreateSchema,
    OrganizationUpdateSchema,
    OrganizationListSchema
)
from ...services.organization_service import OrganizationService
from ...middlewares.rbac_middleware import require_permission, require_role
from ...utils.org_time import org_today

bp = Blueprint('organizations_api', __name__, url_prefix='/api/v2/organizations')


@bp.route('', methods=['POST'])
@jwt_required()
@require_permission('organizations:create')
@validate_request(OrganizationCreateSchema)
def create_organization():
    """
    Create a new organization
    ---
    tags:
      - Organizations
    security:
      - Bearer: []
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required:
            - name
            - code
          properties:
            name:
              type: string
              example: "Acme Corporation"
            code:
              type: string
              example: "ACME001"
            address:
              type: string
              example: "123 Main St, City, Country"
            contact_email:
              type: string
              example: "contact@acme.com"
            contact_phone:
              type: string
              example: "+1234567890"
            organization_type:
              type: string
              enum: [school, office, apartment, home, hospital, retail, warehouse, factory, hotel, restaurant, gym, other]
              example: "office"
            timezone:
              type: string
              example: "Asia/Kolkata"
            working_hours:
              type: object
              example: {"start": "09:00", "end": "18:00", "days": [1,2,3,4,5]}
            admin:
              type: object
              description: >
                The organization's first admin login, saved together with the
                organization (nothing is saved if either fails). Leave out
                password to get a temporary one back once, in admin_account.
              properties:
                username: {type: string, example: "acme.admin"}
                email: {type: string, example: "admin@acme.com"}
                password: {type: string, description: "8+ characters"}
    responses:
      201:
        description: Organization created successfully
        schema:
          $ref: '#/definitions/Success'
      400:
        $ref: '#/responses/BadRequestError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
      409:
        description: Organization with this code/name already exists
    """
    from ...extensions import db

    data = request.validated_data
    admin = data.pop('admin', None)

    if not admin:
        organization = OrganizationService.create_organization(data)
        return success_response(
            data=OrganizationSchema().dump(organization),
            message='Organization created successfully',
            status_code=201
        )

    # Organization and its admin login in one transaction: both or neither
    try:
        organization = OrganizationService.create_organization(data, commit=False)
        user, temporary_password, action, before = _save_admin_login(organization.id, {**admin, 'id': None})
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    _audit_admin_change(organization.id, user, action, before, admin, temporary_password)
    result = OrganizationSchema().dump(organization)
    result['admin_account'] = _admin_summary(user, temporary_password)
    return success_response(
        data=result,
        message='Organization and admin login created',
        status_code=201
    )


@bp.route('', methods=['GET'])
@jwt_required()
@require_permission('organizations:read')
@validate_query(OrganizationListSchema)
def list_organizations():
    """
    List all organizations with pagination and filters
    ---
    tags:
      - Organizations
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
        description: Search by name or code
      - name: organization_type
        in: query
        type: string
        enum: [school, office, apartment, home, hospital, retail, warehouse, factory, hotel, restaurant, gym, other]
        description: Filter by organization type
      - name: is_active
        in: query
        type: boolean
        description: Filter by active status
    responses:
      200:
        description: List of organizations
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
    
    query = OrganizationService.list_organizations(filters)
    if getattr(request, 'admin_org_id', None):
        from ...models import Organization
        query = query.filter(Organization.id == request.admin_org_id)
    result = paginate(query, page, per_page, OrganizationSchema)
    
    return success_response(data=result)


@bp.route('/<string:org_id>', methods=['GET'])
@jwt_required()
@require_permission('organizations:read')
def get_organization(org_id):
    """
    Get organization by ID
    ---
    tags:
      - Organizations
    security:
      - Bearer: []
    parameters:
      - name: org_id
        in: path
        type: string
        required: true
        description: Organization ID
    responses:
      200:
        description: Organization details
        schema:
          $ref: '#/definitions/Success'
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    # Return organization details along with relation counts
    stats = OrganizationService.get_organization_stats(org_id)
    return success_response(data=stats)


@bp.route('/<string:org_id>', methods=['PUT'])
@jwt_required()
@require_permission('organizations:update')
@validate_request(OrganizationUpdateSchema)
def update_organization(org_id):
    """
    Update an organization
    ---
    tags:
      - Organizations
    security:
      - Bearer: []
    parameters:
      - name: org_id
        in: path
        type: string
        required: true
        description: Organization ID
      - in: body
        name: body
        schema:
          type: object
          properties:
            name:
              type: string
            address:
              type: string
            contact_email:
              type: string
            contact_phone:
              type: string
            organization_type:
              type: string
              enum: [school, office, apartment, home, hospital, retail, warehouse, factory, hotel, restaurant, gym, other]
            timezone:
              type: string
            working_hours:
              type: object
            settings:
              type: object
            is_active:
              type: boolean
            admin:
              type: object
              description: >
                Admin login, saved together with the organization (nothing is
                saved if either fails). With id, changes that admin; without id,
                adds a new admin. A generated temporary password comes back once
                in admin_account.
              properties:
                id: {type: string, description: "An org_admin account of this organization"}
                username: {type: string}
                email: {type: string}
                password: {type: string, description: "8+ characters"}
                generate_password: {type: boolean}
    responses:
      200:
        description: Organization updated successfully
        schema:
          $ref: '#/definitions/Success'
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    from ...extensions import db

    data = request.validated_data
    admin = data.pop('admin', None)

    if not admin:
        organization = OrganizationService.update_organization(org_id, data)
        return success_response(
            data=OrganizationSchema().dump(organization),
            message='Organization updated successfully'
        )

    from ...utils.helpers import assert_org_access
    assert_org_access(org_id)
    try:
        organization = OrganizationService.update_organization(org_id, data, commit=False)
        user, temporary_password, action, before = _save_admin_login(org_id, admin)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    if 'is_active' in data:
        from ...services.camera_runtime_service import CameraRuntimeService
        CameraRuntimeService.publish_config(organization.cameras)
    _audit_admin_change(org_id, user, action, before, admin, temporary_password)
    result = OrganizationSchema().dump(organization)
    result['admin_account'] = _admin_summary(user, temporary_password)
    return success_response(data=result, message='Organization updated successfully')


@bp.route('/<string:org_id>', methods=['DELETE'])
@jwt_required()
@require_permission('organizations:delete')
def delete_organization(org_id):
    """
    Delete an organization (soft delete)
    ---
    tags:
      - Organizations
    security:
      - Bearer: []
    parameters:
      - name: org_id
        in: path
        type: string
        required: true
        description: Organization ID
      - name: hard_delete
        in: query
        type: boolean
        default: false
        description: Perform hard delete instead of soft delete
    responses:
      200:
        description: Organization deleted successfully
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
    OrganizationService.delete_organization(org_id, soft_delete=not hard_delete)
    
    return success_response(message='Organization deleted successfully')


@bp.route('/<string:org_id>/stats', methods=['GET'])
@jwt_required()
@require_permission('organizations:read')
def get_organization_stats(org_id):
    """
    Get organization statistics
    ---
    tags:
      - Organizations
    security:
      - Bearer: []
    parameters:
      - name: org_id
        in: path
        type: string
        required: true
        description: Organization ID
    responses:
      200:
        description: Organization statistics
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
                organization:
                  type: object
                departments_count:
                  type: integer
                employees_count:
                  type: integer
                locations_count:
                  type: integer
                cameras_count:
                  type: integer
                shifts_count:
                  type: integer
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    stats = OrganizationService.get_organization_stats(org_id)
    return success_response(data=stats)


@bp.route('/<string:org_id>/attendance/stats', methods=['GET'])
@jwt_required()
@require_permission('organizations:read')
def get_org_attendance_stats(org_id):
    """
    Get detailed attendance statistics for value-added dashboard
    """
    from ...services.attendance_service import AttendanceService
    from datetime import datetime, timedelta
    
    try:
        # Get last 30 days for trend
        end_date = org_today(org_id)
        start_date = end_date - timedelta(days=30)
        
        summary = AttendanceService.get_organization_attendance_summary(
            org_id, 
            start_date.isoformat(), 
            end_date.isoformat()
        )
        
        # Transform for frontend
        series = summary.get('series', [])
        
        # Calculate trend (compare last 7 days vs previous 7 days)
        last_7_days = series[-7:] if len(series) >= 7 else series
        prev_7_days = series[-14:-7] if len(series) >= 14 else []
        
        avg_rate_current = sum(d['present'] for d in last_7_days) / max(1, len(last_7_days) * summary.get('total_active_employees', 1)) * 100
        avg_rate_prev = sum(d['present'] for d in prev_7_days) / max(1, len(prev_7_days) * summary.get('total_active_employees', 1)) * 100 if prev_7_days else avg_rate_current
        
        trend_diff = round(avg_rate_current - avg_rate_prev, 1)
        
        
        # Format daily trend data for chart (Last 7 days)
        trend_data = []
        days_map = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
        for d in last_7_days:
            dt = datetime.strptime(d['date'], '%Y-%m-%d')
            trend_data.append({
                'name': days_map[dt.weekday()],
                'value': round((d['present'] / max(1, summary.get('total_active_employees', 1))) * 100)
            })

        # Calculate Punctuality Data (Last 5 days) for the chart
        # We need to use the daily summary from AttendanceService which includes late counts
        punctuality_data = []
        recent_days = series[-5:] if len(series) >= 5 else series
        
        for d in recent_days:
            dt = datetime.strptime(d['date'], '%Y-%m-%d')
            punctuality_data.append({
                'name': days_map[dt.weekday()],
                'onTime': max(0, d['present'] - d.get('late', 0)),
                'late': d.get('late', 0),
                'absent': d.get('absent', 0)
            })
        
        # Calculate Employee Trend (Last 6 months growth)
        from ...models import Employee
        from sqlalchemy import and_, or_, func
        from ...extensions import db
        from dateutil.relativedelta import relativedelta
        import calendar

        employee_trend = []
        today = org_today(org_id)
        
        # Iterate back 5 months + current month = 6 data points
        for i in range(5, -1, -1):
            # Target date is the last day of that month
            date_cursor = today - relativedelta(months=i)
            # Last day of the month
            last_day = calendar.monthrange(date_cursor.year, date_cursor.month)[1]
            target_date = date_cursor.replace(day=last_day)
            
            # Don't go into future (if today is mid-month)
            if target_date > today:
                target_date = today

            count = db.session.query(func.count(Employee.id)).filter(
                Employee.organization_id == org_id,
                func.date(Employee.created_at) <= target_date,
                or_(
                    Employee.deleted_at.is_(None),
                    func.date(Employee.deleted_at) > target_date
                )
            ).scalar()
            
            employee_trend.append({
                'name': target_date.strftime('%b'),
                'value': count
            })

        response_data = {
            'active_today': series[-1]['present'] if series else 0,
            'attendance_rate': round(avg_rate_current),
            'attendance_trend': trend_diff,
            'total_employees': summary.get('total_active_employees', 0),
            'trend_data': trend_data,
            'punctuality_data': punctuality_data,
            'employee_trend': employee_trend
        }
        
        return success_response(data=response_data)
        
    except Exception as e:
        import traceback
        print(f"Error getting attendance stats: {e}")
        print(traceback.format_exc())
        return error_response(str(e), 500)


@bp.route('/<string:org_id>/visitors/stats', methods=['GET'])
@jwt_required()
@require_permission('organizations:read')
def get_org_visitor_stats(org_id):
    """
    Get detailed visitor statistics
    """
    from ...services.visitor_service import VisitorService
    
    try:
        # Get today's snapshot
        dashboard_stats = VisitorService.get_dashboard_stats(org_id)
        
        # Get trends
        trends = VisitorService.get_visitor_trends(org_id)
        
        response_data = {
            'visitors_today': dashboard_stats.get('entries_today', 0),
            'active_visitors': dashboard_stats.get('active_visitors', 0),
            'monthly_trend': trends.get('monthly_trend', []),
            'weekly_activity': trends.get('weekly_activity', [])
        }
        
        return success_response(data=response_data)
        
    except Exception as e:
        print(f"Error getting visitor stats: {e}")
        return error_response(str(e), 500)


@bp.route('/<string:org_id>/departments/attendance', methods=['GET'])
@jwt_required()
@require_permission('organizations:read')
def get_org_department_stats(org_id):
    """
    Get department-wise attendance stats
    """
    from ...services.attendance_service import AttendanceService
    
    try:
        stats = AttendanceService.get_department_attendance_stats(org_id)
        return success_response(data=stats)
        
    except Exception as e:
        return error_response(str(e), 500)


@bp.route('/<string:org_id>/employees/attendance-summary', methods=['GET'])
@jwt_required()
@require_permission('employees:read')
def get_employees_attendance_summary(org_id):
    """
    Get attendance summary for all employees in an organization
    ---
    tags:
      - Organizations
      - Employees
    security:
      - Bearer: []
    parameters:
      - name: org_id
        in: path
        type: string
        required: true
        description: Organization ID
      - name: per_page
        in: query
        type: integer
        default: 50
        description: Number of records per page
      - name: page
        in: query
        type: integer
        default: 1
        description: Page number
      - name: month
        in: query
        type: string
        format: date
        description: Filter by month (YYYY-MM format)
    responses:
      200:
        description: Attendance summary for employees
        schema:
          type: object
          properties:
            success:
              type: boolean
            data:
              type: object
              properties:
                items:
                  type: array
                  items:
                    type: object
                    properties:
                      employee_id:
                        type: string
                      full_name:
                        type: string
                      employee_code:
                        type: string
                      department:
                        type: string
                      present_days:
                        type: integer
                      absent_days:
                        type: integer
                      leave_count:
                        type: integer
                      avg_hours_per_day:
                        type: number
                      attendance_percentage:
                        type: number
                pagination:
                  type: object
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    from ...services.attendance_service import AttendanceService
    from datetime import datetime, timedelta
    from ...models import Employee, AttendanceRecord, Department
    from sqlalchemy import func
    from ...extensions import db
    
    try:
        per_page = request.args.get('per_page', 50, type=int)
        page = request.args.get('page', 1, type=int)
        month = request.args.get('month')  # YYYY-MM format
        
        # Calculate date range
        if month:
            try:
                month_date = datetime.strptime(month, '%Y-%m')
                start_date = month_date.date()
                # Get last day of month
                if month_date.month == 12:
                    end_date = datetime(month_date.year + 1, 1, 1).date() - timedelta(days=1)
                else:
                    end_date = datetime(month_date.year, month_date.month + 1, 1).date() - timedelta(days=1)
            except ValueError:
                start_date = org_today(org_id).replace(day=1)
                end_date = org_today(org_id)
        else:
            # Default to current month
            today = org_today(org_id)
            start_date = today.replace(day=1)
            end_date = today
        
        # Get all active employees in organization
        employees_query = db.session.query(Employee).filter(
            Employee.organization_id == org_id,
            Employee.is_active.is_(True),
            Employee.deleted_at.is_(None)
        )
        
        # Apply department filter if provided
        department_filter = request.args.get('department_id')
        if department_filter:
            employees_query = employees_query.filter(Employee.department_id == department_filter)
        
        # Apply search filter if provided
        search = request.args.get('search')
        if search:
            employees_query = employees_query.filter(
                db.or_(
                    Employee.full_name.ilike(f'%{search}%'),
                    Employee.employee_code.ilike(f'%{search}%')
                )
            )
        
        total = employees_query.count()
        employees = employees_query.offset((page - 1) * per_page).limit(per_page).all()
        
        # Build attendance data for each employee
        items = []
        for emp in employees:
            # Get attendance records for date range
            attendance_recs = db.session.query(AttendanceRecord).filter(
                AttendanceRecord.employee_id == emp.id,
                AttendanceRecord.date >= start_date,
                AttendanceRecord.date <= end_date
            ).all()
            
            present_days = len(attendance_recs)
            total_days = (end_date - start_date).days + 1
            absent_days = max(0, total_days - present_days)
            
            # Calculate average hours
            avg_hours = 0.0
            if attendance_recs:
                hours_list = [float(r.work_hours or 0) for r in attendance_recs]
                avg_hours = sum(hours_list) / len(hours_list)
            
            attendance_pct = round((present_days / total_days * 100), 1) if total_days > 0 else 0
            
            # Get department info
            department_info = None
            if emp.department_id:
                dept = db.session.query(Department).filter_by(id=emp.department_id).first()
                if dept:
                    department_info = {
                        'id': dept.id,
                        'name': dept.name
                    }
            
            items.append({
                'employee_id': emp.id,
                'employee': {
                    'id': emp.id,
                    'full_name': emp.full_name,
                    'employee_code': emp.employee_code,
                    'department': department_info
                },
                'present_days': present_days,
                'absent_days': absent_days,
                'leave_count': 0,  # TODO: Calculate from leave requests
                'avg_hours_per_day': round(avg_hours, 1),
                'attendance_percentage': attendance_pct
            })
        
        pagination = {
            'page': page,
            'per_page': per_page,
            'total': total,
            'pages': (total + per_page - 1) // per_page
        }
        
        return success_response(
            data={
                'items': items,
                'pagination': pagination,
                'month': start_date.strftime('%Y-%m')
            },
            message='Attendance summary retrieved successfully'
        )
    
    except Exception as e:
        import traceback
        print(f"[get_employees_attendance_summary] Error: {e}")
        print(f"[get_employees_attendance_summary] Traceback: {traceback.format_exc()}")
        return error_response(f'Failed to retrieve attendance summary: {str(e)}', 500)


@bp.route('/<string:org_id>/employees/top-performers', methods=['GET'])
@jwt_required()
@require_permission('employees:read')
def get_top_performers(org_id):
    """
    Get top performers - employees with perfect attendance and minimal leaves
    ---
    tags:
      - Organizations
      - Employees
    security:
      - Bearer: []
    parameters:
      - name: org_id
        in: path
        type: string
        required: true
        description: Organization ID
      - name: month
        in: query
        type: string
        format: date
        description: Filter by month (YYYY-MM format)
      - name: limit
        in: query
        type: integer
        default: 10
        description: Number of top performers to return
    responses:
      200:
        description: Top performers list
    """
    from datetime import datetime, timedelta
    from ...models import Employee, AttendanceRecord, LeaveRequest, Department
    from ...extensions import db
    
    try:
        month = request.args.get('month')
        limit = request.args.get('limit', 10, type=int)
        
        # Calculate date range
        if month:
            try:
                month_date = datetime.strptime(month, '%Y-%m')
                start_date = month_date.date()
                # Get last day of month
                if month_date.month == 12:
                    end_date = datetime(month_date.year + 1, 1, 1).date() - timedelta(days=1)
                else:
                    end_date = datetime(month_date.year, month_date.month + 1, 1).date() - timedelta(days=1)
            except ValueError:
                start_date = org_today(org_id).replace(day=1)
                end_date = org_today(org_id)
        else:
            # Default to current month
            today = org_today(org_id)
            start_date = today.replace(day=1)
            end_date = today
        
        # Get all active employees in organization
        employees = db.session.query(Employee).filter(
            Employee.organization_id == org_id,
            Employee.is_active.is_(True),
            Employee.deleted_at.is_(None)
        ).all()
        
        punctual_employees = []
        low_leave_employees = []
        
        for emp in employees:
            # Get attendance records for date range
            attendance_recs = db.session.query(AttendanceRecord).filter(
                AttendanceRecord.employee_id == emp.id,
                AttendanceRecord.date >= start_date,
                AttendanceRecord.date <= end_date
            ).all()
            
            # Count late arrivals (check-in after 9:15 AM)
            late_count = 0
            present_days = 0
            for rec in attendance_recs:
                if rec.check_in_time:
                    present_days += 1
                    check_in = rec.check_in_time
                    # Check if late (after 9:15 AM)
                    if check_in.hour > 9 or (check_in.hour == 9 and check_in.minute > 15):
                        late_count += 1
            
            # Get leave requests
            leave_reqs = db.session.query(LeaveRequest).filter(
                LeaveRequest.employee_id == emp.id,
                LeaveRequest.organization_id == org_id,
                LeaveRequest.status == 'approved',
                LeaveRequest.start_date <= end_date,
                LeaveRequest.end_date >= start_date
            ).all()
            
            # Calculate leave days in this period
            total_leave_days = 0.0
            leave_types_count = {}
            for leave_req in leave_reqs:
                # Calculate overlap with month
                overlap_start = max(leave_req.start_date, start_date)
                overlap_end = min(leave_req.end_date, end_date)
                if overlap_start <= overlap_end:
                    days = (overlap_end - overlap_start).days + 1
                    total_leave_days += leave_req.total_days if leave_req.total_days else days
                    leave_types_count[leave_req.leave_type] = leave_types_count.get(leave_req.leave_type, 0) + (leave_req.total_days if leave_req.total_days else days)
            
            total_days = (end_date - start_date).days + 1
            attendance_pct = round((present_days / total_days * 100), 1) if total_days > 0 else 0
            
            # Get department name
            department = ''
            if emp.department_id:
                dept = db.session.query(Department).filter_by(id=emp.department_id).first()
                department = dept.name if dept else ''
            
            # Get user email
            email = ''
            if emp.user:
                email = emp.user.email or ''
            
            employee_data = {
                'employee_id': emp.id,
                'full_name': emp.full_name,
                'employee_code': emp.employee_code,
                'department': department,
                'email': email,
                'joining_date': emp.joining_date.isoformat() if emp.joining_date else None,
            }
            
            # Punctual employees: Present entire month with 0 or minimal late arrivals
            if present_days >= (total_days - 1) and late_count == 0:  # Allow 1 day absence
                punctual_employees.append({
                    **employee_data,
                    'present_days': present_days,
                    'late_arrivals': late_count,
                    'attendance_percentage': attendance_pct,
                    'score': present_days - late_count  # Score for sorting
                })
            
            # Low leave employees: Took minimal leave
            if total_leave_days <= 2:  # 2 days or less
                low_leave_employees.append({
                    **employee_data,
                    'leave_days': total_leave_days,
                    'leave_types': leave_types_count,
                    'score': -total_leave_days  # Negative for ascending sort
                })
        
        # Sort and limit
        punctual_employees = sorted(punctual_employees, key=lambda x: x['score'], reverse=True)[:limit]
        low_leave_employees = sorted(low_leave_employees, key=lambda x: x['score'], reverse=True)[:limit]
        
        # Remove score field from response
        for emp in punctual_employees:
            del emp['score']
        for emp in low_leave_employees:
            del emp['score']
        
        return success_response(
            data={
                'punctual_employees': punctual_employees,
                'low_leave_employees': low_leave_employees,
                'month': start_date.strftime('%Y-%m'),
                'total_employees': len(employees)
            },
            message='Top performers retrieved successfully'
        )
    
    except Exception as e:
        import traceback
        print(f"[get_top_performers] Error: {e}")
        print(f"[get_top_performers] Traceback: {traceback.format_exc()}")
        return error_response(f'Failed to retrieve top performers: {str(e)}', 500)


@bp.route('/<string:org_id>/employees/download', methods=['GET', 'POST'])
@jwt_required()
@require_permission('organizations:read')
def download_employees(org_id):
    """
    Download employee directory in PDF or Excel format
    
    Supports both GET (format as query param) and POST (format in body)
    ---
    tags:
      - Organizations
      - Employees
    security:
      - Bearer: []
    parameters:
      - name: org_id
        in: path
        type: string
        required: true
        description: Organization ID
      - name: format
        in: query
        type: string
        enum: ['pdf', 'excel']
        default: 'pdf'
        description: Export format (pdf or excel) - for GET requests
    requestBody:
      description: Download request with optional filters (for POST requests)
      content:
        application/json:
          schema:
            type: object
            properties:
              format:
                type: string
                enum: ['pdf', 'excel']
                default: 'pdf'
              status_filter:
                type: string
                enum: ['all', 'active', 'inactive']
                default: 'all'
              department_id:
                type: string
                description: Optional department filter
    responses:
      200:
        description: Employee directory file
      400:
        description: Invalid format specified
      404:
        $ref: '#/responses/NotFoundError'
      401:
        $ref: '#/responses/UnauthorizedError'
      403:
        $ref: '#/responses/ForbiddenError'
    """
    try:
        from ...models import Employee
        from ...extensions import db
        from ...utils.export import DataExporter
        
        # Get format from either query params (GET) or request body (POST)
        try:
            if request.method == 'POST':
                # For POST, safely get JSON body
                try:
                    data = request.get_json(force=True, silent=True) or {}
                except Exception as json_err:
                    print("[download_employees] JSON parse error: {}".format(json_err))
                    data = {}
                
                format = data.get('format', 'pdf').lower()
                status_filter = data.get('status_filter', 'all')
                department_id = data.get('department_id')
            else:
                # For GET, use query params
                format = request.args.get('format', 'pdf').lower()
                status_filter = request.args.get('status_filter', 'all')
                department_id = request.args.get('department_id')
            
            # Validate format
            if format not in ['pdf', 'excel']:
                return error_response('Invalid format. Use "pdf" or "excel"', 400)
            
            # Validate status_filter
            if status_filter not in ['all', 'active', 'inactive']:
                status_filter = 'all'
        
        except Exception as e:
            print("[download_employees] Request parsing error: {}".format(str(e)))
            return error_response('Invalid request format', 400)
        
        # Build query
        try:
            employees_query = db.session.query(Employee).filter(
                Employee.organization_id == org_id,
                Employee.deleted_at.is_(None)
            )
            
            # Apply status filter
            if status_filter == 'active':
                employees_query = employees_query.filter(Employee.is_active.is_(True))
            elif status_filter == 'inactive':
                employees_query = employees_query.filter(Employee.is_active.is_(False))
            
            # Apply department filter if provided
            if department_id:
                employees_query = employees_query.filter(Employee.department_id == department_id)
            
            employees = employees_query.all()
            
        except Exception as db_err:
            print("[download_employees] Database query error: {}".format(str(db_err)))
            import traceback
            print(traceback.format_exc())
            return error_response('Failed to fetch employees: {}'.format(str(db_err)), 500)
        
        if not employees:
            # Return empty file
            if format == 'pdf':
                return DataExporter.to_pdf([], filename=f'employees_{org_id}', title='Employee Directory')
            else:
                return DataExporter.to_excel([], filename=f'employees_{org_id}', sheet_name='Employees')
        
        # Prepare data for export
        try:
            employee_data = []
            for emp in employees:
                try:
                    # Get department name if exists
                    dept_name = 'N/A'
                    if emp.department:
                        dept_name = emp.department.name if emp.department.name else 'N/A'
                    
                    employee_data.append({
                        'Name': emp.full_name or 'N/A',
                        'Phone': emp.phone_number or 'N/A',
                        'Department': dept_name,
                        'Designation': emp.designation or 'N/A',
                        'Employment Type': emp.employment_type or 'N/A',
                        'Status': 'Active' if emp.is_active else 'Inactive'
                    })
                except Exception as emp_err:
                    print("[download_employees] Error processing employee {}: {}".format(emp.id if emp else 'unknown', str(emp_err)))
                    continue  # Skip this employee and continue with next
            
        except Exception as prep_err:
            print("[download_employees] Data preparation error: {}".format(str(prep_err)))
            import traceback
            print(traceback.format_exc())
            return error_response('Failed to prepare employee data: {}'.format(str(prep_err)), 500)
        
        # Export based on format
        try:
            columns = ['Name', 'Phone', 'Department', 'Designation', 'Employment Type', 'Status']
            
            if format == 'pdf':
                response = DataExporter.to_pdf(
                    employee_data,
                    filename='employees_{}.pdf'.format(org_id),
                    title='Employee Directory',
                    columns=columns
                )
            else:
                response = DataExporter.to_excel(
                    employee_data,
                    filename='employees_{}.xlsx'.format(org_id),
                    sheet_name='Employees',
                    columns=columns
                )
            
            if not response:
                return error_response('Failed to generate {}'.format(format.upper()), 500)
            
            return response
            
        except Exception as export_err:
            print("[download_employees] Export error: {}".format(str(export_err)))
            import traceback
            print(traceback.format_exc())
            return error_response('Failed to export to {}: {}'.format(format.upper(), str(export_err)), 500)
    
    except Exception as e:
        import traceback
        error_msg = str(e)
        tb = traceback.format_exc()
        print("\n[download_employees] UNHANDLED ERROR")
        print("[download_employees] Message: {}".format(error_msg))
        print("[download_employees] Traceback:\n{}".format(tb))
        print("[download_employees] Organization ID: {}".format(org_id))
        print("[download_employees] Method: {}".format(request.method))
        if request.method == 'POST':
            try:
                print("[download_employees] Body: {}".format(request.get_json()))
            except:
                pass
        else:
            print("[download_employees] Query String: {}".format(request.query_string.decode()))
        
        return error_response('Internal server error: {}'.format(error_msg), 500)

@bp.route('/<org_id>/on-site', methods=['GET'])
@jwt_required()
def get_onsite_roster(org_id):
    """
    Get live roster of everyone currently on site (employees, active visitors, vehicles)
    ---
    tags:
      - Organizations
    security:
      - Bearer: []
    parameters:
      - name: org_id
        in: path
        type: string
        required: true
        description: Organization ID
    responses:
      200:
        description: On-site roster retrieved successfully
    """
    try:
        from ...utils.helpers import assert_org_access
        assert_org_access(org_id)
        from ...services.onsite_service import OnsiteService
        data = OnsiteService.get_onsite_roster(org_id)
        return success_response(data, 200)
    except ValueError as e:
        return error_response(str(e), 404)
    except Exception as e:
        return error_response(str(e), 500)


# --- Sign-in accounts ---------------------------------------------------------
# Every login of an organization, with or without an employee record. This is
# where a super admin creates a new organization's first admin login, and where
# admins set usernames, passwords, roles and block or restore sign-in.
# Org admins may manage their own organization only (assert_org_access).

def _account_org(org_id):
    from ...utils.helpers import assert_org_access
    assert_org_access(org_id)
    return OrganizationService.get_organization(org_id)


def _audit_account(action, org_id, user_id, old_values, new_values):
    """Record who changed which login. Never fails the request: the change is already saved."""
    import logging
    from ...extensions import db
    from ...models import AuditLog
    caller = get_current_user() or {}
    try:
        db.session.add(AuditLog(
            user_id=caller.get('id'), organization_id=org_id, action=action,
            entity_type='User', entity_id=user_id,
            old_values=old_values, new_values=new_values,
            ip_address=request.remote_addr,
            user_agent=request.user_agent.string if request.user_agent else None,
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()
        logging.getLogger(__name__).exception('Could not write audit entry for account %s', user_id)


@bp.route('/<string:org_id>/accounts', methods=['GET'])
@jwt_required()
@require_role('super_admin', 'org_admin')
def list_organization_accounts(org_id):
    """
    List the organization's sign-in accounts
    ---
    tags:
      - Organizations
    security:
      - Bearer: []
    responses:
      200:
        description: Accounts (no passwords), admins first
    """
    from ...services.account_service import AccountService, account_summary
    _account_org(org_id)
    users = AccountService.list_accounts(org_id)
    return success_response(data={'items': [account_summary(u) for u in users]})


@bp.route('/<string:org_id>/accounts', methods=['POST'])
@jwt_required()
@require_role('super_admin', 'org_admin')
def create_organization_account(org_id):
    """
    Create a sign-in account in the organization
    ---
    tags:
      - Organizations
    security:
      - Bearer: []
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [username, email, role]
          properties:
            username: {type: string}
            email: {type: string}
            role: {type: string, enum: [org_admin, manager, team_lead, security, employee]}
            password: {type: string, description: "8+ characters; leave out to generate a temporary one"}
            login_enabled: {type: boolean, default: true}
    responses:
      201:
        description: Account created; temporary_password is included once when generated
    """
    from ...services.account_service import AccountService, account_summary
    _account_org(org_id)
    data = request.get_json(silent=True) or {}
    user, temporary_password = AccountService.create_account(org_id, data)
    _audit_account('create', org_id, user.id, None, {
        'username': user.username, 'email': user.email,
        'role': user.role.name if user.role else None,
        'login_enabled': bool(user.is_active),
    })
    return success_response(
        data=account_summary(user, temporary_password),
        message='Sign-in account created',
        status_code=201,
    )


@bp.route('/<string:org_id>/accounts/<string:user_id>', methods=['PUT'])
@jwt_required()
@require_role('super_admin', 'org_admin')
def update_organization_account(org_id, user_id):
    """
    Change a sign-in account: username, email, role, password, enabled
    ---
    tags:
      - Organizations
    security:
      - Bearer: []
    parameters:
      - in: body
        name: body
        schema:
          type: object
          properties:
            username: {type: string}
            email: {type: string}
            role: {type: string, enum: [org_admin, manager, team_lead, security, employee]}
            password: {type: string, description: "8+ characters"}
            generate_password: {type: boolean, description: "Return a new temporary password once"}
            login_enabled: {type: boolean}
    responses:
      200:
        description: Account updated; temporary_password is included only when generated
    """
    from ...services.account_service import AccountService, account_summary
    _account_org(org_id)
    user = AccountService.get_account(org_id, user_id)
    before = account_summary(user)
    data = request.get_json(silent=True) or {}
    caller = get_current_user() or {}
    temporary_password = AccountService.update_account(user, data, acting_user_id=caller.get('id'))
    after = account_summary(user)
    changed = {k: after[k] for k in ('username', 'email', 'role', 'login_enabled') if before[k] != after[k]}
    if temporary_password or data.get('password'):
        changed['password'] = 'reset'
    if changed:
        _audit_account('update', org_id, user.id, {k: before[k] for k in changed if k in before}, changed)
    return success_response(
        data=account_summary(user, temporary_password),
        message='Sign-in account updated',
    )



# --- Admin login saved with the organization form (create and edit) -------------

def _save_admin_login(org_id, admin):
    """
    Add or change the organization's admin login without committing; the caller
    commits it together with the organization. With admin['id'], change that
    org_admin's username, email or password; without, add a new org_admin.
    Errors name the form field at fault (admin_username, admin_email, ...).
    Returns (user, temporary_password, action, values_before).
    """
    from ...services.account_service import AccountService, account_summary
    from ...utils.exceptions import APIException, ValidationError

    try:
        if admin.get('id'):
            user = AccountService.get_account(org_id, admin['id'])
            if not user.role or user.role.name.lower() != 'org_admin':
                raise ValidationError('That account is not an admin of this organization', payload={'field': 'id'})
            before = account_summary(user)
            changes = {k: admin[k] for k in ('username', 'email', 'password', 'generate_password') if admin.get(k)}
            caller = get_current_user() or {}
            temporary_password = AccountService.update_account(
                user, changes, acting_user_id=caller.get('id'), commit=False)
            return user, temporary_password, 'update', before
        user, temporary_password = AccountService.create_account(
            org_id,
            {'username': admin.get('username'), 'email': admin.get('email'), 'password': admin.get('password'),
             'role': 'org_admin', 'login_enabled': True},
            commit=False)
        return user, temporary_password, 'create', None
    except APIException as e:
        field = (e.payload or {}).get('field')
        raise APIException(e.message, e.status_code,
                           {'errors': {f'admin_{field}': e.message}} if field else None)


def _admin_summary(user, temporary_password):
    from ...services.account_service import account_summary
    return account_summary(user, temporary_password)


def _audit_admin_change(org_id, user, action, before, admin, temporary_password):
    after = {'username': user.username, 'email': user.email, 'role': 'org_admin', 'login_enabled': bool(user.is_active)}
    if action == 'create':
        _audit_account('create', org_id, user.id, None, after)
        return
    changed = {k: after[k] for k in ('username', 'email') if before.get(k) != after[k]}
    if temporary_password or admin.get('password'):
        changed['password'] = 'reset'
    if changed:
        _audit_account('update', org_id, user.id, {k: before[k] for k in changed if k in before}, changed)
