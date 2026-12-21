"""
Notifications API routes (v2).
Provides endpoints for retrieving, marking as read, and scanning alerts
for late arrivals, absent staff, and leave/correction decisions.
"""
from flask import Blueprint, request
from flask_jwt_extended import jwt_required
from ...utils.helpers import (
    assert_org_access,
    success_response,
    error_response,
    paginate,
    get_current_user,
)
from ...services.notification_service import NotificationService
from ...services import push_service
from ...models import Notification, Organization, Role, User
from ...extensions import db
from marshmallow import Schema, fields, validate

bp = Blueprint('notifications_api', __name__, url_prefix='/api/v2/notifications')


def _role_name(current_user):
    role = db.session.get(Role, current_user.get('role_id')) if current_user.get('role_id') else None
    return role.name.lower() if role else ''


def _target_org_id(current_user):
    """
    The organization whose notifications to show. Everyone sees their own; a super
    admin (who belongs to no organization) passes the one they have open as
    ?organization_id=, or "organization_id" in a JSON body.
    """
    if _role_name(current_user) == 'super_admin':
        body = request.get_json(silent=True) if request.is_json else None
        requested = request.args.get('organization_id') or ((body or {}).get('organization_id'))
        if requested:
            return str(requested) if db.session.get(Organization, str(requested)) else None
    return current_user.get('organization_id')


class NotificationSchema(Schema):
    id = fields.String(dump_only=True)
    organization_id = fields.String(dump_only=True)
    user_id = fields.String(dump_only=True)
    employee_id = fields.String(dump_only=True)
    employee_name = fields.String(dump_only=True)
    type = fields.String(dump_only=True)
    title = fields.String(dump_only=True)
    message = fields.String(dump_only=True)
    data = fields.Dict(dump_only=True)
    is_read = fields.Boolean(dump_only=True)
    read_at = fields.DateTime(dump_only=True)
    created_at = fields.DateTime(dump_only=True)
    updated_at = fields.DateTime(dump_only=True)


@bp.route('', methods=['GET'])
@jwt_required()
def list_notifications():
    """List notifications for current user/organization."""
    current_user = get_current_user()
    if not current_user:
        return error_response('Unauthorized', status_code=401)

    user_id = current_user.get('id')
    org_id = _target_org_id(current_user)

    # Query params
    page = request.args.get('page', 1, type=int)
    per_page = min(request.args.get('per_page', 20, type=int), 100)
    is_read_param = request.args.get('is_read')
    is_read = None
    if is_read_param is not None:
        is_read = is_read_param.lower() in ('true', '1')

    query = NotificationService.list_notifications(
        user_id=user_id,
        organization_id=org_id,
        is_read=is_read,
        page=page,
        per_page=per_page
    )

    result = paginate(query, page, per_page, NotificationSchema)
    # Alert notifications say whether the alert has been reviewed yet
    items = result.get('items') or []
    statuses = NotificationService.alert_statuses((i.get('data') or {}).get('alert_id') for i in items)
    for item in items:
        alert_id = (item.get('data') or {}).get('alert_id')
        if alert_id:
            item['alert_status'] = statuses.get(str(alert_id))
    unread_count = NotificationService.get_unread_count(user_id, org_id)
    result['unread_count'] = unread_count
    return success_response(data=result)


@bp.route('/unread-count', methods=['GET'])
@jwt_required()
def get_unread_count():
    """Get count of unread notifications for current user/organization."""
    current_user = get_current_user()
    if not current_user:
        return error_response('Unauthorized', status_code=401)

    user_id = current_user.get('id')
    org_id = _target_org_id(current_user)

    count = NotificationService.get_unread_count(user_id, org_id)
    return success_response(data={'unread_count': count})


@bp.route('/<string:notification_id>/read', methods=['PUT'])
@jwt_required()
def mark_as_read(notification_id):
    """Mark a notification as read."""
    current_user = get_current_user()
    if not current_user:
        return error_response('Unauthorized', status_code=401)
    notif = NotificationService.mark_as_read(notification_id, current_user['id'], _target_org_id(current_user))
    if not notif:
        return error_response('Notification not found', status_code=404)

    return success_response(
        data=NotificationSchema().dump(notif),
        message='Notification marked as read'
    )


@bp.route('/mark-all-read', methods=['PUT'])
@jwt_required()
def mark_all_read():
    """Mark all notifications for the current user/org as read."""
    current_user = get_current_user()
    if not current_user:
        return error_response('Unauthorized', status_code=401)

    user_id = current_user.get('id')
    org_id = _target_org_id(current_user)

    count = NotificationService.mark_all_as_read(user_id, org_id)
    return success_response(
        data={'marked_count': count},
        message=f'Marked {count} notifications as read'
    )


@bp.route('/scan-absent', methods=['POST'])
@jwt_required()
def scan_absent():
    """
    Trigger daily/on-demand absence scan for the organization.
    Detects scheduled employees with no attendance and no approved leave.
    """
    current_user = get_current_user()
    if not current_user:
        return error_response('Unauthorized', status_code=401)

    org_id = _target_org_id(current_user)
    if not org_id:
        return error_response('Open an organization first', status_code=400)
    body = request.get_json(silent=True) or {}
    target_date = body.get('date')

    summary = NotificationService.notify_absent_employees(org_id, target_date=target_date)
    return success_response(
        data=summary,
        message=f"Absence scan complete: {summary['absent_count']} absent employees flagged."
    )


# ── browser push (desktop alerts) ───────────────────────────────────────────

@bp.route('/push/config', methods=['GET'])
@jwt_required()
def push_config():
    """Whether desktop alerts are available, and the VAPID key browsers subscribe with."""
    current_user = get_current_user()
    if not current_user:
        return error_response('Unauthorized', status_code=401)
    allowed = _role_name(current_user) in push_service.PUSH_ROLES
    return success_response(data={
        'enabled': push_service.enabled() and allowed,
        'public_key': push_service.public_key() if allowed else None,
    })


@bp.route('/push/subscribe', methods=['POST'])
@jwt_required()
def push_subscribe():
    """
    Save this browser's push subscription for the current admin. Body:
    { subscription: <PushSubscription.toJSON()>, organization_id?: <org a super admin has open> }
    """
    current_user = get_current_user()
    if not current_user:
        return error_response('Unauthorized', status_code=401)
    if not push_service.enabled():
        return error_response('Desktop alerts are not set up on this server', status_code=503)
    user = db.session.get(User, current_user['id'])
    body = request.get_json(silent=True) or {}
    try:
        row = push_service.save_subscription(
            user, body.get('subscription'), body.get('organization_id'),
            user_agent=request.headers.get('User-Agent'),
        )
    except push_service.PushError as exc:
        return error_response(str(exc), status_code=400)
    return success_response(data={'organization_id': row.organization_id}, message='Desktop alerts on')


@bp.route('/push/unsubscribe', methods=['POST'])
@jwt_required()
def push_unsubscribe():
    """Forget this browser's subscription (body: { endpoint })."""
    current_user = get_current_user()
    if not current_user:
        return error_response('Unauthorized', status_code=401)
    body = request.get_json(silent=True) or {}
    count = push_service.remove_subscription(body.get('endpoint'), current_user['id'])
    return success_response(data={'removed': count}, message='Desktop alerts off')
