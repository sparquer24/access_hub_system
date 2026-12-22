"""
Event Management admin and check-in API: /api/v2/organizations/<organization_id>/...

events:manage  - org admins (and super admins): events, registrations, reports
events:checkin - org admins and security staff: the check-in screen
Every route also checks the caller may act on this organization, and the
blueprint is refused (403 MODULE_DISABLED) when the module is off.
"""
from io import BytesIO

from flask import Blueprint, jsonify, make_response, request
from flask_jwt_extended import jwt_required

from ...middlewares.rbac_middleware import require_permission
from ...models.event import ACTIVE_STATUSES, CONFIRMED, PENDING, EventRegistration
from ...services import event_branding_service as branding_svc
from ...services import event_checkin_service as checkin_svc
from ...services import event_payment_service as pay_svc
from ...services import event_registration_service as reg_svc
from ...services import event_service as svc
from ...services.event_pass import render_passes, sample_pass_view, views_for_registrations
from ...utils.event_helpers import slugify
from ...utils.exceptions import APIException
from .pass_files import MAX_PASSES_PER_FILE, flag, pass_format, pdf_name, pdf_response
from ...utils.helpers import assert_org_access, get_current_user

bp = Blueprint('event_management', __name__)


def _ok(data=None, status=200, **extra):
    body = {'success': True, 'data': data}
    body.update(extra)
    return jsonify(body), status


def _body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _user_id():
    return (get_current_user() or {}).get('id')


def _event(organization_id, event_id):
    assert_org_access(organization_id)
    return svc.get_event(organization_id, event_id)


def _int_arg(name, default):
    try:
        return int(request.args.get(name, default))
    except (TypeError, ValueError):
        return default


# --- Events ------------------------------------------------------------------

@bp.route('/<organization_id>/events', methods=['GET'])
@jwt_required()
@require_permission('events:manage')
def list_events(organization_id):
    assert_org_access(organization_id)
    return _ok(svc.list_events(organization_id, status=request.args.get('status'), search=request.args.get('search')))


@bp.route('/<organization_id>/events', methods=['POST'])
@jwt_required()
@require_permission('events:manage')
def create_event(organization_id):
    assert_org_access(organization_id)
    event = svc.create_event(organization_id, _body(), _user_id())
    return _ok(svc.event_to_dict(event), 201, message='Event created')


@bp.route('/<organization_id>/events/<event_id>', methods=['GET'])
@jwt_required()
@require_permission('events:manage')
def get_event(organization_id, event_id):
    event = _event(organization_id, event_id)
    pay_svc.expire_unpaid(event.id)
    return _ok(svc.event_to_dict(event, counts=svc.event_counts([event.id])))


@bp.route('/<organization_id>/events/<event_id>', methods=['PUT'])
@jwt_required()
@require_permission('events:manage')
def update_event(organization_id, event_id):
    event = svc.update_event(_event(organization_id, event_id), _body())
    return _ok(svc.event_to_dict(event), message='Event saved')


@bp.route('/<organization_id>/events/<event_id>', methods=['DELETE'])
@jwt_required()
@require_permission('events:manage')
def delete_event(organization_id, event_id):
    svc.delete_event(_event(organization_id, event_id))
    return _ok(None, message='Event deleted')


@bp.route('/<organization_id>/events/<event_id>/<any(publish, unpublish, cancel):action>', methods=['POST'])
@jwt_required()
@require_permission('events:manage')
def change_event_status(organization_id, event_id, action):
    event = _event(organization_id, event_id)
    event = {'publish': svc.publish_event, 'unpublish': svc.unpublish_event, 'cancel': svc.cancel_event}[action](event)
    return _ok(svc.event_to_dict(event), message={'publish': 'Event published', 'unpublish': 'Event moved back to draft',
                                                  'cancel': 'Event cancelled'}[action])


# --- Categories --------------------------------------------------------------

@bp.route('/<organization_id>/event-categories', methods=['GET'])
@jwt_required()
@require_permission('events:manage')
def list_categories(organization_id):
    assert_org_access(organization_id)
    return _ok([svc.category_to_dict(c) for c in svc.list_categories(organization_id)])


@bp.route('/<organization_id>/event-categories', methods=['POST'])
@jwt_required()
@require_permission('events:manage')
def create_category(organization_id):
    assert_org_access(organization_id)
    return _ok(svc.category_to_dict(svc.create_category(organization_id, _body())), 201)


@bp.route('/<organization_id>/event-categories/<category_id>', methods=['PUT'])
@jwt_required()
@require_permission('events:manage')
def update_category(organization_id, category_id):
    assert_org_access(organization_id)
    return _ok(svc.category_to_dict(svc.update_category(organization_id, category_id, _body())))


@bp.route('/<organization_id>/event-categories/<category_id>', methods=['DELETE'])
@jwt_required()
@require_permission('events:manage')
def delete_category(organization_id, category_id):
    assert_org_access(organization_id)
    svc.delete_category(organization_id, category_id)
    return _ok(None)


# --- Registrations -----------------------------------------------------------

@bp.route('/<organization_id>/events/<event_id>/registrations', methods=['GET'])
@jwt_required()
@require_permission('events:manage')
def list_registrations(organization_id, event_id):
    event = _event(organization_id, event_id)
    pay_svc.expire_unpaid(event.id)
    page, per_page = _int_arg('page', 1), _int_arg('per_page', 25)
    items, total = reg_svc.list_registrations(
        event,
        status=(request.args.get('status') or '').upper() or None,
        type_id=request.args.get('type_id') or None,
        search=request.args.get('search') or None,
        duplicate=request.args.get('duplicate') in ('1', 'true'),
        checkin=request.args.get('checkin') or None,
        payment=request.args.get('payment') or None,
        page=page, per_page=per_page,
    )
    return _ok(items, pagination={'page': page, 'per_page': per_page, 'total': total})


@bp.route('/<organization_id>/events/<event_id>/registrations', methods=['POST'])
@jwt_required()
@require_permission('events:manage')
def create_registration(organization_id, event_id):
    event = _event(organization_id, event_id)
    body = _body()
    registration, token = reg_svc.create_registration(
        event, body, reg_svc.SOURCE_ORGANIZER, user_id=_user_id(),
        allow_over_capacity=bool(body.get('allow_over_capacity')),
        confirm_duplicates=bool(body.get('confirm_duplicates')),
    )
    data = reg_svc.registration_detail(registration)
    data['pass_token'] = token
    return _ok(data, 201, message='Registration saved')


@bp.route('/<organization_id>/events/<event_id>/registrations/<registration_id>', methods=['GET'])
@jwt_required()
@require_permission('events:manage')
def get_registration(organization_id, event_id, registration_id):
    event = _event(organization_id, event_id)
    return _ok(reg_svc.registration_detail(reg_svc.get_registration(event, registration_id)))


@bp.route('/<organization_id>/events/<event_id>/registrations/<registration_id>', methods=['PUT'])
@jwt_required()
@require_permission('events:manage')
def update_registration(organization_id, event_id, registration_id):
    event = _event(organization_id, event_id)
    body = _body()
    registration = reg_svc.update_registration(
        event, reg_svc.get_registration(event, registration_id), body, user_id=_user_id(),
        allow_over_capacity=bool(body.get('allow_over_capacity')),
        confirm_duplicates=bool(body.get('confirm_duplicates')),
    )
    return _ok(reg_svc.registration_detail(registration), message='Registration saved')


@bp.route(
    '/<organization_id>/events/<event_id>/registrations/<registration_id>/'
    '<any(approve, reject, cancel, "new-pass-link", "reissue-qr", "verify-payment", "reject-payment", '
    '"sync-payment"):action>',
    methods=['POST'],
)
@jwt_required()
@require_permission('events:manage')
def registration_action(organization_id, event_id, registration_id, action):
    event = _event(organization_id, event_id)
    registration = reg_svc.get_registration(event, registration_id)
    body = _body()
    reason = body.get('reason')
    token = None
    if action == 'verify-payment':
        pay_svc.verify(registration, _user_id(), body.get('reference'))
    elif action == 'reject-payment':
        pay_svc.reject(registration, _user_id(), reason)
    elif action == 'sync-payment':
        # Backup: ask Razorpay now about every payment on this registration
        if not (registration.gateway_order_id or registration.gateway_qr_id):
            raise APIException('This registration has no online payment to check.', 409)
        pay_svc.sync_gateway_order(registration, force=True)
    elif action == 'approve':
        reg_svc.approve(registration, _user_id())
    elif action == 'reject':
        reg_svc.reject(registration, _user_id(), reason)
    elif action == 'cancel':
        reg_svc.cancel(registration, _user_id(), reason)
    elif action == 'new-pass-link':
        token = reg_svc.new_pass_link(registration)
    else:
        reg_svc.reissue_qr(registration)
    data = reg_svc.registration_detail(registration)
    if token:
        data['pass_token'] = token
    return _ok(data)


@bp.route('/<organization_id>/events/<event_id>/payments/sync', methods=['POST'])
@jwt_required()
@require_permission('events:manage')
def sync_event_payments(organization_id, event_id):
    """Backup: check every open (or just released) online payment of this event with Razorpay now."""
    event = _event(organization_id, event_id)
    result = pay_svc.sync_event_gateway_payments(event)
    pay_svc.expire_unpaid(event.id)
    return _ok(result, message=f"Checked {result['checked']} online payment(s), {result['settled']} newly confirmed")


# --- UPI payments ---------------------------------------------------------------

@bp.route('/<organization_id>/event-payment-settings', methods=['GET'])
@jwt_required()
@require_permission('events:manage')
def get_payment_settings(organization_id):
    assert_org_access(organization_id)
    return _ok(pay_svc.settings_to_dict(organization_id))


@bp.route('/<organization_id>/event-payment-settings', methods=['PUT'])
@jwt_required()
@require_permission('events:manage')
def update_payment_settings(organization_id):
    assert_org_access(organization_id)
    settings = pay_svc.update_settings(organization_id, _body())
    return _ok(pay_svc.settings_to_dict(organization_id, settings), message='Payment settings saved')


# --- Pass branding and PDFs ---------------------------------------------------

@bp.route('/<organization_id>/event-branding', methods=['GET'])
@jwt_required()
@require_permission('events:manage')
def get_event_branding(organization_id):
    assert_org_access(organization_id)
    return _ok(branding_svc.branding_to_dict(organization_id, include_logo=False))


@bp.route('/<organization_id>/event-branding', methods=['PUT'])
@jwt_required()
@require_permission('events:manage')
def update_event_branding(organization_id):
    assert_org_access(organization_id)
    branding = branding_svc.update_branding(organization_id, _body())
    return _ok(branding_svc.branding_to_dict(organization_id, branding), message='Pass branding saved')


@bp.route('/<organization_id>/events/<event_id>/registrations/<registration_id>/pass.pdf', methods=['GET'])
@jwt_required()
@require_permission('events:manage')
def registration_pass_pdf(organization_id, event_id, registration_id):
    """?format=a4|ticket, ?inline=1, ?per_attendee=1 (one personal pass per person)."""
    event = _event(organization_id, event_id)
    registration = reg_svc.get_registration(event, registration_id)
    fmt = pass_format()
    data = render_passes(views_for_registrations([registration], per_attendee=flag('per_attendee')), fmt=fmt)
    return pdf_response(data, pdf_name(f'pass-{registration.registration_number}', fmt))


@bp.route('/<organization_id>/events/<event_id>/passes.pdf', methods=['GET'])
@jwt_required()
@require_permission('events:manage')
def event_passes_pdf(organization_id, event_id):
    """Every pass of an event in one PDF, for printing at the desk.
    ?status=CONFIRMED (default) | PENDING | ACTIVE, ?type_id=, ?per_attendee=1, ?format=."""
    event = _event(organization_id, event_id)
    status = (request.args.get('status') or CONFIRMED).upper()
    statuses = {'CONFIRMED': (CONFIRMED,), 'PENDING': (PENDING,), 'ACTIVE': ACTIVE_STATUSES}.get(status, (CONFIRMED,))
    query = EventRegistration.query.filter(EventRegistration.event_id == event.id,
                                           EventRegistration.status.in_(statuses))
    if request.args.get('type_id'):
        query = query.filter(EventRegistration.registration_type_id == request.args['type_id'])
    registrations = query.order_by(EventRegistration.created_at.asc()).all()
    if not registrations:
        raise APIException('There are no passes to print for this selection yet.', 404)
    per_attendee = flag('per_attendee')
    count = sum((r.participant_count if per_attendee and r.participant_count > 1 else 1) for r in registrations)
    if count > MAX_PASSES_PER_FILE:
        raise APIException(f'That is {count} passes; one file holds up to {MAX_PASSES_PER_FILE}. '
                           'Filter by registration type to split them.', 400)
    fmt = pass_format()
    data = render_passes(views_for_registrations(registrations, per_attendee=per_attendee), fmt=fmt,
                         title=f'Event passes · {event.title}')
    return pdf_response(data, pdf_name(f'{slugify(event.title, 50)}-passes', fmt))


@bp.route('/<organization_id>/events/<event_id>/pass-preview.pdf', methods=['GET'])
@jwt_required()
@require_permission('events:manage')
def event_pass_preview(organization_id, event_id):
    """A sample pass with this event's design: ?category=GENERAL|VIP|SPEAKER|STAFF|GROUP, ?group=1."""
    event = _event(organization_id, event_id)
    fmt = pass_format()
    view = sample_pass_view(event, category=request.args.get('category'), group=flag('group'))
    data = render_passes([view], fmt=fmt, title=f'Sample pass · {event.title}')
    return pdf_response(data, pdf_name(f'{slugify(event.title, 50)}-sample-pass', fmt))


# --- Reports -----------------------------------------------------------------

@bp.route('/<organization_id>/events/<event_id>/summary', methods=['GET'])
@jwt_required()
@require_permission('events:manage')
def event_summary(organization_id, event_id):
    event = _event(organization_id, event_id)
    pay_svc.expire_unpaid(event.id)
    return _ok(checkin_svc.summary(event))


@bp.route('/<organization_id>/events/<event_id>/export', methods=['GET'])
@jwt_required()
@require_permission('events:manage')
def export_event(organization_id, event_id):
    event = _event(organization_id, event_id)
    level = 'registrations' if request.args.get('level') == 'registrations' else 'participants'
    rows = checkin_svc.export_rows(event, level)
    if not rows:
        raise APIException('There are no registrations to export yet.', 404)
    filename = f'{slugify(event.title, 50)}-{level}.xlsx'
    return _xlsx_response(rows, filename, level.title())


def _xlsx_response(rows, filename, sheet_name):
    """Rows (list of dicts, same keys) -> .xlsx download: bold frozen header, sized columns."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]
    headers = list(rows[0].keys())
    ws.append(headers)
    for row in rows:
        ws.append([row.get(h, '') for h in headers])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = 'A2'
    for index, header in enumerate(headers, start=1):
        width = max([len(str(header))] + [len(str(r.get(header, ''))) for r in rows[:500]])
        ws.column_dimensions[ws.cell(row=1, column=index).column_letter].width = min(max(width + 2, 8), 50)

    buffer = BytesIO()
    wb.save(buffer)
    response = make_response(buffer.getvalue())
    response.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    response.headers['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


# --- Check-in (security staff too) -------------------------------------------

@bp.route('/<organization_id>/event-check-in/events', methods=['GET'])
@jwt_required()
@require_permission('events:checkin')
def checkin_events(organization_id):
    assert_org_access(organization_id)
    return _ok(checkin_svc.events_for_checkin(organization_id))


@bp.route('/<organization_id>/events/<event_id>/check-in', methods=['GET'])
@jwt_required()
@require_permission('events:checkin')
def checkin_overview(organization_id, event_id):
    return _ok(checkin_svc.checkin_overview(_event(organization_id, event_id)))


@bp.route('/<organization_id>/events/<event_id>/check-in/lookup', methods=['POST'])
@jwt_required()
@require_permission('events:checkin')
def checkin_lookup(organization_id, event_id):
    event = _event(organization_id, event_id)
    return _ok(checkin_svc.lookup(event, _body().get('code')))


@bp.route('/<organization_id>/events/<event_id>/check-in', methods=['POST'])
@jwt_required()
@require_permission('events:checkin')
def checkin(organization_id, event_id):
    event = _event(organization_id, event_id)
    body = _body()
    ids = body.get('participant_ids')
    return _ok(checkin_svc.check_in(event, body.get('registration_id'), ids if isinstance(ids, list) else [], _user_id()))
