from flask import Blueprint, request, jsonify

from flask_jwt_extended import jwt_required, get_jwt_identity

from datetime import datetime

from ...utils.helpers import (

    success_response,

    error_response,

    validate_request,

    get_current_user,

    assert_org_access

)

from ...utils.exceptions import NotFoundError, ForbiddenError, ValidationError

from ...schemas.visitor import (

    VisitorCreateSchema,

    VisitorUpdateSchema,

    VisitorResponseSchema,

    VisitorListItemSchema,

    VisitorListSchema,

    VisitorMovementLogSchema

)

from ...services.visitor_service import VisitorService

from ...middlewares.rbac_middleware import require_permission

from ...models import OrganizationVisitor, VisitorHistoryDetails, VisitorMovementLog, Location, Employee

from ...extensions import db, socketio



bp = Blueprint('Visitors', __name__, url_prefix='/api/v2/organizations')





@bp.before_request

def _visitor_routes_same_org():

    """Every visitor route names an organization in its URL. They checked only

    for a login, so any user could read or change another organization's

    visitors. Callers must belong to that organization (super admins: any)."""

    from ...utils.helpers import get_current_user, assert_org_access

    org_id = (request.view_args or {}).get('org_id')

    if org_id and get_current_user():

        assert_org_access(org_id)





@bp.route('/<org_id>/visitors/check-in', methods=['POST'])

@jwt_required()

def check_in_visitor(org_id):

    """

    Check in a visitor

    ---

    tags:

      - Visitors

    security:

      - Bearer: []

    parameters:

      - name: org_id

        in: path

        type: string

        required: true

        description: Organization ID

      - name: body

        in: body

        required: true

        schema:

          type: object

          required:

            - name

            - phone

            - purpose_of_visit

          properties:

            name:

              type: string

              example: "John Doe"

            phone:

              type: string

              example: "6301424989"

            email:

              type: string

              example: "john@example.com"

            gender:

              type: string

              example: "Male"

            visitor_type:

              type: string

              example: "guest"

            host_name:

              type: string

              example: "Jane Smith"

            host_number:

              type: string

              example: "6301424990"

            purpose_of_visit:

              type: string

              example: "Meeting"

            allowed_location_id:

              type: string

              example: "location-123"

              description: "Location ID (new system, preferred)"

            allowed_floor:

              type: string

              example: "1st Floor"

              description: "Legacy field - use allowed_location_id instead"

            allowed_tower:

              type: string  

              example: "Tower A"

              description: "Legacy field - use allowed_location_id instead"

            from_date:

              type: string

              example: "2024-03-30"

            to_date:

              type: string

              example: "2024-03-30"

            image_base64:

              type: string

              example: "data:image/jpeg;base64,..."

    responses:

      200:

        description: Visitor checked in successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            message:

              type: string

              example: "Visitor checked in successfully"

      400:

        description: Invalid request data

      401:

        description: Unauthorized

      404:

        description: Visitor not found

    """

    try:

        data = request.get_json()

        

        if not data:

            return error_response("Request body is required", 400)

        

        # Validate required fields - Updated for new location system

        required_fields = ['name', 'phone', 'purpose_of_visit']

        

        missing = [f for f in required_fields if not data.get(f)]

        if missing:

            return error_response(f"Missing required fields: {', '.join(missing)}", 400)

        

        # Check for location field (new system) or legacy floor/tower

        has_location = data.get('allowed_location_id')

        has_legacy = data.get('allowed_floor') and data.get('allowed_tower')

        

        # If allowed_location_id is provided, validate it exists in the database

        if has_location:

            location = Location.query.filter_by(

                id=has_location,

                organization_id=org_id,

                is_active=True,

                deleted_at=None

            ).first()

            

            if not location:

                # If location doesn't exist, fall back to legacy fields

                if not has_legacy:

                    return error_response("Location not found and no legacy floor/tower provided. Please provide valid 'allowed_location_id' or 'allowed_floor' + 'allowed_tower'", 400)

                # Clear the invalid location_id so it uses legacy fields

                data['allowed_location_id'] = None

        elif not has_legacy:

            # Neither location_id nor legacy fields provided

            return error_response("Either 'allowed_location_id' (new system) or 'allowed_floor' + 'allowed_tower' (legacy) must be provided", 400)

        

        # Convert date strings to date objects if provided

        if data.get('from_date') and isinstance(data['from_date'], str):

            data['from_date'] = datetime.strptime(data['from_date'], '%Y-%m-%d').date()

        if data.get('to_date') and isinstance(data['to_date'], str):

            data['to_date'] = datetime.strptime(data['to_date'], '%Y-%m-%d').date()

        

        # Check-in the visitor

        visitor, history = VisitorService.check_in_visitor(org_id, data)

        

        return success_response({

            'visitor_id': visitor.id,

            'history_id': history.id,

            'name': visitor.name,

            'phone': visitor.phone,

            'floor': history.current_floor or history.allowed_floor,

            'check_in_time': history.check_in_time.isoformat(),

            'message': 'Visitor checked in successfully'

        }, 201)

        

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/visitors/<history_id>/check-out', methods=['POST'])

@jwt_required()

def check_out_visitor(org_id, history_id):

    """

    Check out a visitor

    ---

    tags:

      - Visitors

    security:

      - Bearer: []

    parameters:

      - name: org_id

        in: path

        type: string

        required: true

        description: Organization ID

      - name: history_id

        in: path

        type: string

        required: true

        description: Visit history ID

    responses:

      200:

        description: Visitor checked out successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            message:

              type: string

              example: "Visitor checked out successfully"

      401:

        description: Unauthorized

      404:

        description: History not found

    """

    try:

        history = VisitorService.check_out_visitor(org_id, history_id)

        

        visitor = history.visitor

        

        return success_response({

            'visitor_id': visitor.id,

            'history_id': history.id,

            'name': visitor.name,

            'phone': visitor.phone,

            'check_in_time': history.check_in_time.isoformat() if history.check_in_time else None,

            'check_out_time': history.check_out_time.isoformat() if history.check_out_time else None,

            'message': 'Visitor checked out successfully'

        }, 200)

        

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/visitors/active', methods=['GET'])

@jwt_required()

def get_active_visitors(org_id):

    """

    Get all currently active (checked-in) visitors for the organization

    ---

    tags:

      - Visitors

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

        description: Active visitors retrieved successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            data:

              type: array

              items:

                type: object

                properties:

                  history_id:

                    type: string

                  visitor_id:

                    type: string

                  name:

                    type: string

                  phone:

                    type: string

                  check_in_time:

                    type: string

                    format: date-time

      401:

        description: Unauthorized

    """

    try:

        active_records = VisitorService.get_active_visitors(org_id)

        

        active_data = []

        for history in active_records:

            visitor = history.visitor

            active_data.append({

                'history_id': history.id,

                'visitor_id': history.visitor_id,

                'name': visitor.name if visitor else None,

                'visitor_name': visitor.name if visitor else None,

                'phone': visitor.phone if visitor else None,

                'visitor_type': history.visitor_type,

                'purpose_of_visit': history.purpose_of_visit,

                'host_name': history.host_name,

                'allowed_floor': history.allowed_floor,

                'check_in_time': history.check_in_time.isoformat() if history.check_in_time else None,

                'is_checked_in': history.is_checked_in

            })

            

        return success_response(active_data, 200)

        

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/visitors/alerts/cleanup', methods=['POST'])
@jwt_required()
def clear_reviewed_photos(org_id):
    """Only remove explicitly selected, reviewed alert photos. Keep the audit trail."""
    from ...models import Alert
    from ...models.audit_log import AuditLog
    from ...utils.helpers import current_role_name

    assert_org_access(org_id)
    if current_role_name() not in ('org_admin', 'super_admin'):
        return error_response('Administrator access required', 403)
    body = request.get_json(silent=True)
    ids = body.get('ids') if isinstance(body, dict) else None
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 50
            or not all(isinstance(i, str) and 0 < len(i) <= 36 for i in ids)):
        return error_response('Select up to 50 reviewed photos', 400)
    eligible = Alert.query.filter(
        Alert.organization_id == org_id, Alert.id.in_(ids),
        Alert.alert_status == 'handled', Alert.annotated_image_base64.isnot(None))
    removed = eligible.update({Alert.annotated_image_base64: None}, synchronize_session=False)
    if removed != len(set(ids)):
        db.session.rollback()
        return error_response('Selection changed. Refresh and select reviewed photos again.', 409)
    db.session.add(AuditLog(user_id=get_jwt_identity(), organization_id=org_id,
                            action='delete_alert_photos', entity_type='organizations', entity_id=org_id,
                            new_values={'alert_ids': sorted(set(ids)), 'removed': removed}))
    db.session.commit()
    return success_response({'removed': removed}, 200)


@bp.route('/<org_id>/visitors/alerts', methods=['GET'])

@jwt_required()

def get_alerts(org_id):

    """

    Get all visitor alerts for the organization

    ---

    tags:

      - Visitors

    security:

      - Bearer: []

    parameters:

      - name: org_id

        in: path

        type: string

        required: true

        description: Organization ID

      - name: unacknowledged_only

        in: query

        type: boolean

        description: Only show unacknowledged alerts

      - name: alert_type

        in: query

        type: string

        description: Filter by alert type (floor_violation, overstay, etc.)

      - name: date_from

        in: query

        type: string

        format: date

        description: Filter by start date (YYYY-MM-DD)

      - name: date_to

        in: query

        type: string

        format: date

        description: Filter by end date (YYYY-MM-DD)

      - name: limit

        in: query

        type: integer

        default: 50

        description: Number of results per page

      - name: offset

        in: query

        type: integer

        default: 0

        description: Pagination offset

    responses:

      200:

        description: Alerts retrieved successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            data:

              type: object

              properties:

                alerts:

                  type: array

                total:

                  type: integer

      401:

        description: Unauthorized

    """

    try:

        # Build filters from query parameters

        filters = {}

        

        if request.args.get('unacknowledged_only') == 'true':

            filters['unacknowledged_only'] = True

        

        if request.args.get('alert_type'):

            filters['alert_type'] = request.args.get('alert_type')
        if request.args.get('alert_types'):
            filters['alert_types'] = request.args['alert_types'].split(',')
        filters['q'] = request.args.get('q', '').strip()
        if len(filters['q']) > 120:
            return error_response('Search is limited to 120 characters', 400)
        if request.args.get('org_from') or request.args.get('org_to'):
            from ...services.floor_log_service import FloorLogService
            try:
                first, last = [datetime.strptime(request.args[k], '%Y-%m-%d').date()
                               if request.args.get(k) else None for k in ('org_from', 'org_to')]
                if first and last and first > last:
                    return error_response('Start date must precede or equal end date', 400)
                filters['start_utc'], filters['end_utc'] = FloorLogService._local_day_bounds_utc(
                    org_id, first, last)
            except (ValueError, OverflowError):
                return error_response('Invalid organization date range', 400)

        

        if request.args.get('date_from'):

            try:

                filters['date_from'] = datetime.strptime(

                    request.args.get('date_from'), '%Y-%m-%d'

                )

            except ValueError:

                return error_response("Invalid date format for date_from. Use YYYY-MM-DD", 400)

        

        if request.args.get('date_to'):

            try:

                filters['date_to'] = datetime.strptime(

                    request.args.get('date_to'), '%Y-%m-%d'

                )

            except ValueError:

                return error_response("Invalid date format for date_to. Use YYYY-MM-DD", 400)

        

        filters['limit'] = max(1, min(int(request.args.get('limit', 50)), 200))
        filters['offset'] = max(0, int(request.args.get('offset', 0)))
        # status=open | reviewed | all (the Alerts panel's toggle); unacknowledged_only=true still means open
        status = (request.args.get('status') or '').lower()
        if status == 'open':
            filters['unacknowledged_only'] = True
        elif status == 'reviewed':
            filters['reviewed_only'] = True
        if request.args.get('camera_id'):
            filters['camera_id'] = request.args.get('camera_id')
        if request.args.get('person_type') in ('unknown', 'visitor', 'employee'):
            filters['person_type'] = request.args.get('person_type')
        if request.args.get('severity') in ('critical', 'warning', 'info'):
            filters['severity'] = request.args.get('severity')
        # Sightings of authorized visitors that older code stored as alert rows are not alerts
        if request.args.get('include_sightings') == 'true':
            filters['exclude_types'] = ()

        # Badge counters only need the number, not 100 rows with photos
        if request.args.get('count_only') == 'true':
            return success_response({'count': VisitorService.count_visitor_alerts(org_id, filters)}, 200)

        include_images = request.args.get('include_images', 'true') != 'false'
        filters['include_images'] = include_images
        alerts = VisitorService.get_visitor_alerts(org_id, filters)
        total = VisitorService.count_visitor_alerts(org_id, filters)

        # Names for the whole page in one query each (no per-row lazy loads)
        from ...models import Camera, Alert
        from ...services.floor_log_service import REASON_LABELS
        camera_ids = {a.camera_id for a in alerts if a.camera_id}
        camera_names = dict(
            Camera.query.with_entities(Camera.id, Camera.name)
            .filter(Camera.id.in_(camera_ids), Camera.organization_id == org_id).all()
        ) if camera_ids else {}
        location_ids = {a.location_id for a in alerts if getattr(a, 'location_id', None)}
        location_names = dict(
            Location.query.with_entities(Location.id, Location.name)
            .filter(Location.id.in_(location_ids)).all()
        ) if location_ids else {}
        visitor_ids = {a.visitor_id for a in alerts if a.visitor_id}
        visitors = {
            v.id: v for v in OrganizationVisitor.query
            .with_entities(
                OrganizationVisitor.id,
                OrganizationVisitor.name,
                OrganizationVisitor.phone,
                OrganizationVisitor.face_enrollment_status,
            )
            .filter(OrganizationVisitor.organization_id == org_id, OrganizationVisitor.id.in_(visitor_ids)).all()
        } if visitor_ids else {}
        employee_ids = {a.employee_id for a in alerts if getattr(a, 'employee_id', None)}
        employees = {
            e.id: e for e in Employee.query
            .with_entities(Employee.id, Employee.full_name, Employee.face_enrollment_status)
            .filter(Employee.organization_id == org_id, Employee.id.in_(employee_ids)).all()
        } if employee_ids else {}
        if include_images:
            with_image = {a.id for a in alerts if a.annotated_image_base64}
        else:
            ids = [a.id for a in alerts]
            with_image = {r[0] for r in db.session.query(Alert.id).filter(
                Alert.id.in_(ids), Alert.annotated_image_base64.isnot(None)).all()} if ids else set()

        def iso_utc(value):
            # Alert times are UTC; the "Z" makes browsers show them in local time
            return value.isoformat() + 'Z' if value else None

        # Who reviewed each alert, for the "Reviewed by" line
        reviewer_ids = {a.handled_by for a in alerts if a.handled_by}
        reviewer_names = {}
        if reviewer_ids:
            from ...models import User
            for u in User.query.filter(User.id.in_(reviewer_ids)).all():
                reviewer_names[u.id] = (getattr(u, 'full_name', None) or u.username or u.email)

        alert_data = []
        for alert in alerts:
            visitor = visitors.get(alert.visitor_id)
            employee = employees.get(alert.employee_id)
            if visitor:
                name = visitor.name
                enrollment_status = visitor.face_enrollment_status
            elif alert.employee_id:
                name = employee.full_name if employee else 'Employee'
                enrollment_status = employee.face_enrollment_status if employee else None
            else:
                name = 'Spoof attempt' if alert.alert_type == 'spoof' else 'Unknown person'
                enrollment_status = None
            item = {
                'id': alert.id,
                'organization_id': alert.organization_id,
                'visitor_id': alert.visitor_id,
                'employee_id': alert.employee_id,
                'person_type': 'visitor' if alert.visitor_id else 'employee' if alert.employee_id else 'unknown',
                'person_enrollment_status': enrollment_status,
                'severity': alert.severity,
                'name': name,
                'visitor_name': name,
                'visitor_phone': visitor.phone if visitor else None,
                'camera_id': alert.camera_id,
                'camera_name': camera_names.get(alert.camera_id),
                'location_id': alert.location_id,
                'location_name': location_names.get(alert.location_id),
                'floor': alert.floor,
                'current_floor': alert.floor,
                'reason': alert.reason,
                'reason_label': REASON_LABELS.get(alert.reason),
                'sighting_count': alert.sighting_count or 1,
                'last_seen_at': iso_utc(alert.last_seen_at),
                'alert_type': alert.alert_type,
                'alert_time': iso_utc(alert.alert_time),
                'has_annotated_image': alert.id in with_image,
                'alert_status': alert.alert_status,
                'handled_by': alert.handled_by,
                'handled_by_name': reviewer_names.get(alert.handled_by),
                'handled_at': iso_utc(alert.handled_at),
            }
            if include_images:
                item['annotated_image_base64'] = alert.annotated_image_base64
            alert_data.append(item)

        from ...utils.org_time import org_zone
        return success_response({
            'timezone': str(org_zone(org_id)),
            'alerts': alert_data,
            'total': total,
            'limit': filters['limit'],
            'offset': filters['offset']
        }, 200)

        

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/visitors/logs', methods=['GET'])

@jwt_required()

def get_logs(org_id):

    """

    Get visitor movement logs

    ---

    tags:

      - Visitors

    security:

      - Bearer: []

    parameters:

      - name: org_id

        in: path

        type: string

        required: true

        description: Organization ID

      - name: visitor_id

        in: query

        type: string

        description: Filter by visitor ID

      - name: floor

        in: query

        type: string

        description: Filter by floor

      - name: date_from

        in: query

        type: string

        format: date

        description: Filter by start date (YYYY-MM-DD)

      - name: date_to

        in: query

        type: string

        format: date

        description: Filter by end date (YYYY-MM-DD)

      - name: limit

        in: query

        type: integer

        default: 50

        description: Number of results per page

      - name: offset

        in: query

        type: integer

        default: 0

        description: Pagination offset

    responses:

      200:

        description: Movement logs retrieved successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            data:

              type: object

              properties:

                logs:

                  type: array

                total:

                  type: integer

      401:

        description: Unauthorized

    """

    try:
        from ...services.floor_log_service import FloorLogService
        filters = {
            'visitor_id': request.args.get('visitor_id'),
            'floor': request.args.get('floor'),
            'person_types': [t.strip() for t in (request.args.get('person_type') or '').split(',') if t.strip()],
            'access_status': request.args.get('access_status') or request.args.get('status'),
            'limit': max(1, min(int(request.args.get('limit', 50)), 200)),
            'offset': max(0, int(request.args.get('offset', 0))),
        }
        for key in ('date_from', 'date_to'):
            if request.args.get(key):
                try:
                    filters[key] = datetime.strptime(request.args.get(key), '%Y-%m-%d').date()
                except ValueError:
                    return error_response(f"Invalid date format for {key}. Use YYYY-MM-DD", 400)
        if filters['access_status']:
            filters['access_status'] = {'authorised': 'authorized', 'unauthorised': 'unauthorized'}.get(
                filters['access_status'].lower(), filters['access_status'].lower())

        logs, total, summary = FloorLogService.list_logs(org_id, filters)
        return success_response({
            'logs': FloorLogService.serialize_many(logs),
            'total': total,
            'limit': filters['limit'],
            'offset': filters['offset'],
            'summary': summary,
        }, 200)

    except Exception as e:
        return error_response(str(e), 400)


@bp.route('/<org_id>/visitors/<visitor_id>/history', methods=['GET'])

@jwt_required()

def get_visitor_history(org_id, visitor_id):

    """

    Get complete visit history for a specific visitor

    ---

    tags:

      - Visitors

    security:

      - Bearer: []

    parameters:

      - name: org_id

        in: path

        type: string

        required: true

        description: Organization ID

      - name: visitor_id

        in: path

        type: string

        required: true

        description: Visitor ID

    responses:

      200:

        description: Visitor history retrieved successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            data:

              type: object

              properties:

                visitor:

                  type: object

                history:

                  type: array

                total_visits:

                  type: integer

      401:

        description: Unauthorized

      404:

        description: Visitor not found

    """

    try:

        # Get visitor

        visitor = OrganizationVisitor.query.filter_by(

            id=visitor_id,

            organization_id=org_id

        ).first()

        

        if not visitor:

            return error_response("Visitor not found", 404)

        

        # Get history records

        history_records = VisitorService.get_visitor_history(org_id, visitor_id)

        

        history_data = []

        for history in history_records:

            # Get floor from Location relationship, fall back to legacy allowed_floor

            allowed_floor = None

            allowed_tower = None

            if history.allowed_location:

                allowed_floor = history.allowed_location.floor

                allowed_tower = history.allowed_location.building

            else:

                # Fallback to legacy fields

                allowed_floor = history.allowed_floor

                allowed_tower = history.allowed_tower

            

            history_data.append({

                'id': history.id,

                'visitor_id': history.visitor_id,

                'visitor_type': history.visitor_type,

                'purpose_of_visit': history.purpose_of_visit,

                'host_name': history.host_name,

                'host_number': history.host_number,

                'allowed_floor': allowed_floor,

                'allowed_tower': allowed_tower,

                'from_date': history.from_date.isoformat() if history.from_date else None,

                'to_date': history.to_date.isoformat() if history.to_date else None,

                'check_in_time': history.check_in_time.isoformat() if history.check_in_time else None,

                'check_out_time': history.check_out_time.isoformat() if history.check_out_time else None,

                'is_checked_in': history.is_checked_in,

                'current_floor': history.current_floor,

                'created_at': history.created_at.isoformat()

            })

        

        return success_response({

            'visitor': {

                'id': visitor.id,

                'name': visitor.name,

                'phone': visitor.phone,

                'email': visitor.email,

                'gender': visitor.gender

            },

            'history': history_data,

            'total_visits': len(history_data)

        }, 200)

        

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/alerts/<alert_id>/acknowledge', methods=['POST'])

@jwt_required()

def acknowledge_alert(org_id, alert_id):

    """

    Acknowledge/mark as read a specific alert

    ---

    tags:

      - Visitors

    security:

      - Bearer: []

    parameters:

      - name: org_id

        in: path

        type: string

        required: true

        description: Organization ID

      - name: alert_id

        in: path

        type: string

        required: true

        description: Alert ID

    responses:

      200:

        description: Alert acknowledged successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            message:

              type: string

              example: "Alert acknowledged successfully"

      401:

        description: Unauthorized

      404:

        description: Alert not found

    """

    try:

        user_id = get_jwt_identity()

        alert = VisitorService.acknowledge_alert(org_id, alert_id, user_id)

        

        return success_response({

            'message': 'Alert acknowledged successfully'

        }, 200)

        

    except ValueError as e:

        return error_response(str(e), 404)

    except Exception as e:

        return error_response(str(e), 400)


@bp.route('/<org_id>/alerts/bulk-acknowledge', methods=['POST'])
@jwt_required()
def bulk_acknowledge_alerts(org_id):
    """Mark multiple alerts as reviewed in one atomic request."""
    from ...services.alert_actions_service import bulk_acknowledge_alerts as _bulk_ack

    try:
        user_id = get_jwt_identity()
        body = request.get_json(silent=True) or {}
        result = _bulk_ack(org_id, body.get('ids'), user_id=user_id)
        return success_response(result, message='Alerts marked as reviewed', status_code=200)
    except ValueError as e:
        db.session.rollback()
        return error_response(str(e), 400)
    except Exception as e:
        db.session.rollback()
        return error_response(f'Could not mark alerts as reviewed: {str(e)}', 500)


@bp.route('/<org_id>/alerts/assign', methods=['POST'])
@jwt_required()
def assign_alerts(org_id):
    """Assign one or more alerts to a new/existing employee or visitor and enroll face photo(s)."""
    from ...services.alert_actions_service import assign_alerts_to_person
    from ...utils.helpers import current_role_name

    body = request.get_json(silent=True) or {}
    action = (body.get('action') or '').strip().lower()
    role_name = current_role_name()
    if role_name not in ('org_admin', 'super_admin'):
        from ...models import User
        user = User.query.filter_by(id=get_jwt_identity(), is_active=True).first()
        if action in ('new_employee', 'existing_employee'):
            perm_ok = bool(user and (
                user.has_permission('employees', 'create') or user.has_permission('employees', 'update')
            ))
            if not perm_ok:
                return error_response('Permission required to manage employees', 403)
        elif action in ('new_visitor', 'existing_visitor'):
            perm_ok = bool(user and (
                user.has_permission('visitors', 'create') or user.has_permission('visitors', 'update')
            ))
            if not perm_ok:
                return error_response('Permission required to manage visitors', 403)
        else:
            return error_response('Invalid assignment action', 400)

    try:
        result = assign_alerts_to_person(org_id, body, user_id=get_jwt_identity())
        return success_response(result, message=f"Assigned to {result['person_name']}", status_code=200)
    except ValueError as e:
        db.session.rollback()
        return error_response(str(e), 400)
    except Exception as e:
        db.session.rollback()
        return error_response(f'Could not assign alerts: {str(e)}', 500)





@bp.route('/<org_id>/visitors', methods=['GET'])

@jwt_required()

def list_visitors(org_id):

    """

    Get paginated list of all visitors in the organization

    ---

    tags:

      - Visitors

    security:

      - Bearer: []

    parameters:

      - name: org_id

        in: path

        type: string

        required: true

        description: Organization ID

      - name: page

        in: query

        type: integer

        default: 1

        description: Page number

      - name: per_page

        in: query

        type: integer

        default: 20

        description: Number of items per page

    responses:

      200:

        description: Visitors list retrieved successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            data:

              type: object

              properties:

                items:

                  type: array

                total:

                  type: integer

                pages:

                  type: integer

      401:

        description: Unauthorized

    """

    try:

        page = request.args.get('page', 1, type=int)

        per_page = request.args.get('per_page', 20, type=int)

        search = request.args.get('search') or request.args.get('q')

        

        total, visitors = VisitorService.get_visitors_by_organization(org_id, page, per_page, search=search)

        

        # Format response with pagination

        schema = VisitorListItemSchema(many=True)

        result = {

            'items': schema.dump(visitors),

            'pagination': {

                'page': page,

                'per_page': per_page,

                'total': total,

                'pages': (total + per_page - 1) // per_page if per_page else 1

            }

        }

        

        return success_response(result, 200)

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/visitors/search', methods=['GET'])

@jwt_required()

def search_visitors(org_id):

    """

    Search visitors by name, phone, or email

    ---

    tags:

      - Visitors

    security:

      - Bearer: []

    parameters:

      - name: org_id

        in: path

        type: string

        required: true

        description: Organization ID

      - name: query

        in: query

        type: string

        required: true

        description: Search query (name, phone, or email)

      - name: limit

        in: query

        type: integer

        default: 10

        description: Maximum number of results

      - name: offset

        in: query

        type: integer

        default: 0

        description: Number of results to skip

    responses:

      200:

        description: Search results retrieved successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            data:

              type: array

      401:

        description: Unauthorized

    """

    try:

        query = request.args.get('query', '')

        limit = request.args.get('limit', 10, type=int)

        offset = request.args.get('offset', 0, type=int)

        

        visitors = VisitorService.search_visitors(org_id, query, limit, offset)

        

        schema = VisitorResponseSchema(many=True)

        return success_response(schema.dump(visitors), 200)

    except Exception as e:

        return error_response(str(e), 400)



@bp.route('/<org_id>/visitors/overview', methods=['GET'])

@jwt_required()

@require_permission('visitors:read')

def get_visitors_overview(org_id):

    """

    Visitors Overview for Dashboard Statistics



    ---

    tags:

        - Visitors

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

        description: Visitors overview retrieved successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            message:

              type: string

              example: "Visitors overview retrieved successfully"

            data:

              type: object

              properties:

                total_visitors:

                  type: integer

                  example: 100

                today_visitors:

                  type: integer

                  example: 10

      401:

        description: Unauthorized - Invalid or missing token

        schema:

          $ref: "#/definitions/Error"

      403:

        description: Forbidden - Insufficient permissions

        schema:

          $ref: "#/definitions/Error"

      404:

        description: Organization not found

        schema:

          $ref: "#/definitions/Error"

      500:

        description: Internal server error

        schema:

          $ref: "#/definitions/Error"

    """

    try:

        overview = VisitorService.get_visitors_overview(org_id)

        

        return success_response(

            data=overview,

            message='Visitors overview retrieved successfully',

            status_code=200

        )

    except ValueError as e:

        return error_response(str(e), 404)

    except Exception as e:

        return error_response(f'Failed to retrieve visitors overview: {str(e)}', 500) 



@bp.route('/<org_id>/visitors/<visitor_id>', methods=['GET'])

@jwt_required()

def get_visitor(org_id, visitor_id):

    """

    Get a specific visitor profile

    ---

    tags:

      - Visitors

    security:

      - Bearer: []

    parameters:

      - name: org_id

        in: path

        type: string

        required: true

        description: Organization ID

      - name: visitor_id

        in: path

        type: string

        required: true

        description: Visitor ID

    responses:

      200:

        description: Visitor profile retrieved successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            data:

              type: object

      401:

        description: Unauthorized

      404:

        description: Visitor not found

    """

    try:

        visitor = OrganizationVisitor.query.filter_by(

            id=visitor_id, 

            organization_id=org_id

        ).first()

        

        if not visitor:

            return error_response("Visitor not found", 404)

        

        schema = VisitorResponseSchema()

        return success_response(schema.dump(visitor), 200)

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/visitors/<visitor_id>', methods=['PUT'])

@jwt_required()

def update_visitor(org_id, visitor_id):

    """

    Update visitor profile data

    ---

    tags:

      - Visitors

    security:

      - Bearer: []

    parameters:

      - name: org_id

        in: path

        type: string

        required: true

        description: Organization ID

      - name: visitor_id

        in: path

        type: string

        required: true

        description: Visitor ID

      - name: body

        in: body

        required: true

        schema:

          type: object

          properties:

            name:

              type: string

            phone:

              type: string

            email:

              type: string

            gender:

              type: string

    responses:

      200:

        description: Visitor updated successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            data:

              type: object

      401:

        description: Unauthorized

      404:

        description: Visitor not found

    """

    try:

        data = request.get_json(silent=True) or {}

        visitor = VisitorService.update_visitor(org_id, visitor_id, data)

        

        schema = VisitorResponseSchema()

        return success_response(schema.dump(visitor), 200)

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/visitors/<visitor_id>', methods=['DELETE'])

@jwt_required()

def delete_visitor(org_id, visitor_id):

    """

    Delete a visitor record

    ---

    tags:

      - Visitors

    security:

      - Bearer: []

    parameters:

      - name: org_id

        in: path

        type: string

        required: true

        description: Organization ID

      - name: visitor_id

        in: path

        type: string

        required: true

        description: Visitor ID

    responses:

      200:

        description: Visitor deleted successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            message:

              type: string

              example: "Visitor deleted successfully"

      401:

        description: Unauthorized

      404:

        description: Visitor not found

    """

    try:

        VisitorService.delete_visitor(org_id, visitor_id)

        return success_response(None, "Visitor deleted successfully", 200)

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/visitors/analytics', methods=['GET'])

@jwt_required()

def get_visitor_analytics(org_id):

    """

    Get visitor analytics for dashboard charts

    ---

    tags:

      - Visitors

    security:

      - Bearer: []

    parameters:

      - name: org_id

        in: path

        type: string

        required: true

        description: Organization ID

      - name: period

        in: query

        type: string

        enum: ['monthly', 'weekly', 'hourly']

        default: monthly

        description: Analytics period

    responses:

      200:

        description: Analytics data retrieved successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            data:

              type: object

              description: Analytics data based on period parameter

      400:

        description: Invalid period parameter

      401:

        description: Unauthorized

      404:

        description: Organization not found

    """

    try:

        period = request.args.get('period', 'monthly')

        

        if period not in ['monthly', 'weekly', 'hourly']:

            return error_response("Invalid period. Must be 'monthly', 'weekly', or 'hourly'", 400)

        

        analytics = VisitorService.get_visitor_analytics(org_id, period)

        

        return success_response(analytics, 200)

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/visitors/locations', methods=['GET'])

@jwt_required()

def get_visitor_locations(org_id):

    """

    Get locations organized by tower and floor for visitor registration

    ---

    tags:

      - Visitors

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

        description: Locations retrieved successfully

        schema:

          type: object

          properties:

            success:

              type: boolean

              example: true

            data:

              type: object

              properties:

                towers:

                  type: array

                  items:

                    type: object

                    properties:

                      name:

                        type: string

                        description: Tower/Building name

                      floors:

                        type: array

                        items:

                          type: object

                          properties:

                            name:

                              type: string

                              description: Floor name

                            locations:

                              type: array

                              items:

                                type: object

                                properties:

                                  id:

                                    type: string

                                  name:

                                    type: string

                                  description:

                                    type: string

      401:

        description: Unauthorized

      404:

        description: Organization not found

    """

    try:

        # Get all active locations for the organization

        locations = Location.query.filter_by(

            organization_id=org_id,

            is_active=True,

            deleted_at=None

        ).all()

        

        if not locations:

            return success_response({

                "towers": [],

                "locations": []

            }, 200)

        

        # Organize locations by tower and floor

        towers_dict = {}

        all_locations = []

        

        for location in locations:

            location_data = {

                "id": location.id,

                "name": location.name,

                "description": location.description,

                "building": location.building,

                "floor": location.floor,

                "area": location.area,

                "location_type": location.location_type

            }

            all_locations.append(location_data)

            

            # Organize by tower/building

            building_name = location.building or "Default Building"

            floor_name = location.floor or "Ground Floor"

            

            if building_name not in towers_dict:

                towers_dict[building_name] = {}

            

            if floor_name not in towers_dict[building_name]:

                towers_dict[building_name][floor_name] = []

            

            towers_dict[building_name][floor_name].append(location_data)

        

        # Convert to structured format for frontend

        towers = []

        for building_name, floors_dict in towers_dict.items():

            floors = []

            for floor_name, floor_locations in floors_dict.items():

                floors.append({

                    "name": floor_name,

                    "locations": floor_locations

                })

            towers.append({

                "name": building_name,

                "floors": floors

            })

        

        return success_response({

            "items": all_locations,

            "pagination": {

                "page": 1,

                "per_page": 100,

                "total_items": len(all_locations),

                "total_pages": 1,

                "has_next": False,

                "has_prev": False

            }

        }, 200)

        

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/visitors/pre-register', methods=['POST'])

@jwt_required()

def pre_register_visitor(org_id):

    """Pre-register a visitor and generate a QR pass."""

    assert_org_access(org_id)

    data = request.get_json(silent=True) or {}

    

    if not data.get('name') or not data.get('phone'):

        return error_response('Visitor name and phone are required', 400)

        

    try:

        record = VisitorService.pre_register_visitor(org_id, data)

        return success_response(

            data=record,

            message='Visitor pre-registered successfully',

            status_code=201

        )

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/visitors/pre-registered', methods=['GET'])

@jwt_required()

def list_pre_registered_visitors(org_id):

    """List pre-registered visitors for an organization."""

    assert_org_access(org_id)

    page = request.args.get('page', 1, type=int)

    limit = request.args.get('limit', 20, type=int)

    status = request.args.get('status', 'all')

    

    try:

        result = VisitorService.get_pre_registered_visitors(org_id, page=page, limit=limit, status=status)

        return success_response(data=result)

    except Exception as e:

        return error_response(str(e), 400)





@bp.route('/<org_id>/visitors/verify-pass/<pass_code>', methods=['GET'])

@jwt_required()

def verify_visitor_pass(org_id, pass_code):

    """Verify and preview a pre-registered visitor pass by pass code."""

    assert_org_access(org_id)

    try:

        record = VisitorService.verify_visitor_pass(org_id, pass_code)

        return success_response(data=record)

    except Exception as e:

        return error_response(str(e), 404)





@bp.route('/<org_id>/visitors/pre-registered/<identifier>/check-in', methods=['POST'])

@jwt_required()

def check_in_pre_registered_visitor(org_id, identifier):

    """Check in a pre-registered visitor by history ID or pass code and notify host."""

    assert_org_access(org_id)

    try:

        record = VisitorService.check_in_pre_registered(org_id, identifier)

        return success_response(

            data=record,

            message=f"Visitor {record.get('visitor', {}).get('name', '')} checked in successfully. Host notified."

        )

    except Exception as e:

        return error_response(str(e), 400)

