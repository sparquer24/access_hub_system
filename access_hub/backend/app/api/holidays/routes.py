"""
Holidays API routes (v2).
Org-scoped holiday calendar — public, restricted, optional holidays.
"""

from flask import Blueprint, request
from flask_jwt_extended import jwt_required
from ...utils.helpers import (
    assert_org_access,
    success_response,
    error_response,
    paginate,
    validate_request,
    validate_query,
    get_current_user,
)
from ...models import Holiday
from ...extensions import db
from ...utils.exceptions import NotFoundError, ForbiddenError
from ...schemas.holiday import (
    HolidaySchema,
    HolidayCreateSchema,
    HolidayUpdateSchema,
    HolidayListSchema,
)
from ...middlewares.rbac_middleware import require_permission
from datetime import datetime, date as date_type
import uuid

bp = Blueprint('holidays_api', __name__, url_prefix='/api/v2/holidays')


def _get_holiday_or_404(holiday_id):
    h = Holiday.query.filter_by(id=holiday_id).first()
    if not h:
        raise NotFoundError('Holiday')
    return h


@bp.route('', methods=['GET'])
@jwt_required()
@require_permission('shifts:read')
@validate_query(HolidayListSchema)
def list_holidays():
    """List holidays for an organization, optionally filtered by year."""
    filters = request.validated_query
    page = filters.pop('page', 1)
    per_page = filters.pop('per_page', 50)

    current_user = get_current_user()
    org_id = filters.get('organization_id') or (current_user.get('organization_id') if current_user else None)

    query = Holiday.query
    if org_id:
        query = query.filter_by(organization_id=org_id)

    if filters.get('year'):
        yr = int(filters['year'])
        # Match by year of the date column
        query = query.filter(
            db.extract('year', Holiday.date) == yr
        )

    if filters.get('holiday_type'):
        query = query.filter_by(holiday_type=filters['holiday_type'])

    query = query.order_by(Holiday.date.asc())
    result = paginate(query, page, per_page, HolidaySchema)
    return success_response(data=result)


@bp.route('', methods=['POST'])
@jwt_required()
@require_permission('shifts:create')
@validate_request(HolidayCreateSchema)
def create_holiday():
    """Create a new holiday for an organization."""
    data = request.validated_data
    assert_org_access(data.get('organization_id'))

    holiday = Holiday(
        id=str(uuid.uuid4()),
        organization_id=data['organization_id'],
        name=data['name'],
        date=data['date'],
        holiday_type=data.get('holiday_type', 'public'),
        description=data.get('description'),
        is_recurring=data.get('is_recurring', False),
    )
    db.session.add(holiday)
    db.session.commit()

    schema = HolidaySchema()
    return success_response(
        data=schema.dump(holiday),
        message='Holiday created successfully',
        status_code=201
    )


@bp.route('/<string:holiday_id>', methods=['GET'])
@jwt_required()
@require_permission('shifts:read')
def get_holiday(holiday_id):
    """Get a holiday by ID."""
    holiday = _get_holiday_or_404(holiday_id)
    schema = HolidaySchema()
    return success_response(data=schema.dump(holiday))


@bp.route('/<string:holiday_id>', methods=['PUT'])
@jwt_required()
@require_permission('shifts:update')
@validate_request(HolidayUpdateSchema)
def update_holiday(holiday_id):
    """Update a holiday."""
    holiday = _get_holiday_or_404(holiday_id)
    data = request.validated_data

    for key, value in data.items():
        setattr(holiday, key, value)
    holiday.updated_at = datetime.utcnow()
    db.session.commit()

    schema = HolidaySchema()
    return success_response(
        data=schema.dump(holiday),
        message='Holiday updated successfully'
    )


@bp.route('/<string:holiday_id>', methods=['DELETE'])
@jwt_required()
@require_permission('shifts:delete')
def delete_holiday(holiday_id):
    """Delete a holiday."""
    holiday = _get_holiday_or_404(holiday_id)
    db.session.delete(holiday)
    db.session.commit()
    return success_response(message='Holiday deleted successfully')
