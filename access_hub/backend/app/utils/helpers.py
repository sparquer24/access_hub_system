"""
Utility helper functions for the VMS application.
"""

from flask import jsonify, request
from functools import wraps
from marshmallow import ValidationError as MarshmallowValidationError
from .exceptions import ValidationError


def success_response(data=None, message='Success', status_code=200):
    """Create a success response"""
    response = {
        'success': True,
        'message': message
    }
    if data is not None:
        response['data'] = data
    return jsonify(response), status_code


def error_response(message='Error', status_code=400, errors=None):
    """Create an error response"""
    response = {
        'success': False,
        'message': message
    }
    if errors:
        response['errors'] = errors
    return jsonify(response), status_code


def paginate(query, page, per_page, schema=None):
    """
    Paginate a SQLAlchemy query and return formatted response.
    
    Args:
        query: SQLAlchemy query object
        page: Current page number
        per_page: Items per page
        schema: Marshmallow schema for serialization (optional)
    
    Returns:
        dict: Paginated response with items, pagination metadata
    """
    pagination = query.paginate(
        page=page,
        per_page=per_page,
        error_out=False
    )
    
    # Serialize items
    if schema and not any(isinstance(item, tuple) for item in pagination.items):
        # The whole page at once, so schemas can batch-load related rows (pre_dump pass_many)
        items = schema(many=True).dump(pagination.items)
    elif schema:
        # Handle cases where items are tuples (e.g., with counts)
        processed_items = []
        for item in pagination.items:
            if isinstance(item, tuple):
                # First element is the model, rest are counts
                obj = item[0]
                obj_dict = schema().dump(obj)
                
                # Add count fields if they exist
                # Order: employees_count, cameras_count, locations_count, departments_count
                if len(item) > 1:
                    obj_dict['employees_count'] = int(item[1]) if item[1] is not None else 0
                if len(item) > 2:
                    obj_dict['cameras_count'] = int(item[2]) if item[2] is not None else 0
                if len(item) > 3:
                    obj_dict['locations_count'] = int(item[3]) if item[3] is not None else 0
                if len(item) > 4:
                    obj_dict['departments_count'] = int(item[4]) if item[4] is not None else 0
                
                processed_items.append(obj_dict)
            else:
                processed_items.append(schema().dump(item))
        items = processed_items
    else:
        items = [item.to_dict() if hasattr(item, 'to_dict') else item for item in pagination.items]
    
    return {
        'items': items,
        'pagination': {
            'page': pagination.page,
            'per_page': pagination.per_page,
            'total_items': pagination.total,
            'total_pages': pagination.pages,
            'has_next': pagination.has_next,
            'has_prev': pagination.has_prev,
        }
    }


def validate_request(schema_class):
    """
    Decorator to validate request data using a Marshmallow schema.
    
    Usage:
        @validate_request(MySchema)
        def my_route():
            # request.validated_data will contain the validated data
            pass
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            schema = schema_class()
            
            # Get request data
            if request.is_json:
                data = request.get_json()
            elif request.method == 'GET':
                data = request.args.to_dict()
            else:
                data = request.form.to_dict()
            
            # Validate data
            try:
                validated_data = schema.load(data)
                request.validated_data = validated_data
            except MarshmallowValidationError as err:
                raise ValidationError('Validation failed', payload={'errors': err.messages})
            
            return f(*args, **kwargs)
        
        return decorated_function
    return decorator


def validate_query(schema_class):
    """
    Decorator to validate query parameters using a Marshmallow schema.
    
    Usage:
        @validate_query(MyFilterSchema)
        def my_route():
            # request.validated_query will contain the validated query params
            pass
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            schema = schema_class()
            
            # Get query parameters
            data = request.args.to_dict()
            
            # Convert known boolean fields
            for field in data:
                if data[field].lower() in ['true', 'false']:
                    data[field] = data[field].lower() == 'true'
            
            # Validate data
            try:
                validated_query = schema.load(data)
                request.validated_query = validated_query
            except MarshmallowValidationError as err:
                raise ValidationError('Invalid query parameters', payload={'errors': err.messages})
            
            return f(*args, **kwargs)
        
        return decorated_function
    return decorator


def get_current_user():
    """
    Current authenticated user from the request context. Routes guarded only by
    @jwt_required() never set g.current_user, so load it from the token here;
    without that, tenant checks on those routes would see no user at all.
    """
    from flask import g
    user = getattr(g, 'current_user', None)
    if user is None:
        try:
            from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
            verify_jwt_in_request(optional=True)
            user_id = get_jwt_identity()
            if user_id:
                from ..models import User
                u = User.query.filter_by(id=user_id, is_active=True).first()
                if u:
                    user = {
                        'id': u.id,
                        'email': u.email,
                        'username': u.username,
                        'organization_id': u.organization_id,
                        'role_id': u.role_id,
                        'is_active': u.is_active,
                    }
                    g.current_user = user
        except Exception:
            user = None
    return user


def get_current_org_id():
    """Get current organization ID from request context"""
    from flask import g
    user = get_current_user()
    if not user:
        return None
    # g.current_user is a dict (set by require_permission)
    return user.get('organization_id') if isinstance(user, dict) else getattr(user, 'organization_id', None)


def assert_org_access(organization_id):
    """
    Writes: super admins may act on any organization; everyone else only on
    their own. Raises ForbiddenError otherwise.
    """
    from ..models import Role
    from .exceptions import ForbiddenError

    from .modules import active_org_id
    if organization_id and not active_org_id(organization_id):
        raise ForbiddenError('Organization is inactive or unavailable')
    user = get_current_user() or {}
    role = Role.query.get(user['role_id']) if user.get('role_id') else None
    if role and role.name == 'super_admin':
        return
    own = user.get('organization_id')
    if not own or str(organization_id) != str(own):
        raise ForbiddenError('Access denied: another organization')


STAFF_ROLES = ('employee', 'team_lead', 'visitor')


def current_role_name():
    """Lowercase role name of the caller ('' when unknown)."""
    from ..models import Role
    user = get_current_user() or {}
    role = Role.query.get(user['role_id']) if user.get('role_id') else None
    return role.name.lower() if role else ''


def assert_self_or_org_admin(employee):
    """
    Writes on a person's own records (attendance, leave): staff roles may act
    only on themselves; managers and admins on anyone in their own
    organization; super admins on anyone.
    """
    from .exceptions import ForbiddenError

    assert_org_access(employee.organization_id)
    if current_role_name() in STAFF_ROLES:
        user = get_current_user() or {}
        if str(employee.user_id) != str(user.get('id')):
            raise ForbiddenError('Access denied: you can only change your own records')


def assert_record_org(model, record_id, new_organization_id=None):
    """
    Update/delete guard: the existing record must belong to the caller's
    organization, and an update may not move it into another one. A missing
    record is left to the service layer to report as 404.
    """
    record = model.query.get(record_id)
    if record is not None:
        assert_org_access(record.organization_id)
    if new_organization_id:
        assert_org_access(new_organization_id)


def scoped_organization_id(requested=None):
    """
    The organization a list request may read. Super admins get the one they asked
    for (None = all); everyone else always gets their own, and asking for another is refused.
    """
    from ..models import Role
    from .exceptions import ForbiddenError

    user = get_current_user() or {}
    role = Role.query.get(user['role_id']) if user.get('role_id') else None
    if role and role.name == 'super_admin':
        return requested
    own = user.get('organization_id')
    if requested and requested != own:
        raise ForbiddenError('Access denied: another organization')
    if not own:
        raise ForbiddenError('Access denied: no organization')
    return own
