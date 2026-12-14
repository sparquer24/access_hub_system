"""
Public Event Management API (no login): /api/v2/public/...

Event discovery, the event page, self-registration and the attendee's pass.
Every route is rate-limited per IP; registration also has a honeypot field.
"""
from flask import Blueprint, jsonify, request

from ...extensions import db
from ...models import Organization
from ...models.event import GW_PENDING, GW_REFUND_FAILED, GW_REFUND_PENDING, GW_REFUNDED, PAY_PAID, Event
from ...services import event_branding_service as branding_svc
from ...services import event_payment_service as pay_svc
from ...services import event_registration_service as reg_svc
from ...services import event_service as svc
from ...services.event_pass import render_passes, views_for_registrations
from ...utils.event_helpers import rate_limit
from ...utils.exceptions import APIException, NotFoundError, ValidationError
from .pass_files import flag, image_response, pass_format, pdf_name, pdf_response

bp = Blueprint('event_management_public', __name__)


def _ok(data=None, status=200, **extra):
    body = {'success': True, 'data': data}
    body.update(extra)
    return jsonify(body), status


def _body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _int_arg(name, default):
    try:
        return int(request.args.get(name, default))
    except (TypeError, ValueError):
        return default


@bp.route('/events', methods=['GET'])
@rate_limit('public_events_read', 120, 60)
def discover_events():
    page, per_page = _int_arg('page', 1), _int_arg('per_page', 12)
    items, total = svc.public_events(request.args.get('search'), page, per_page, when=request.args.get('when'))
    return _ok(items, pagination={'page': page, 'per_page': per_page, 'total': total})


@bp.route('/events/<slug>', methods=['GET'])
@rate_limit('public_events_read', 120, 60)
def event_page(slug):
    event = svc.public_event_by_slug(slug)
    pay_svc.expire_unpaid(event.id)  # places left must not count unpaid holds that ran out
    return _ok(svc.public_event_to_dict(event))


@bp.route('/events/<slug>/registrations', methods=['POST'])
@rate_limit('public_event_register', 10, 600)
def register(slug):
    body = _body()
    # Honeypot: a hidden field people never fill in, bots usually do
    if (body.get('website') or '').strip():
        raise ValidationError('Your registration could not be submitted.')
    event = svc.public_event_by_slug(slug)
    registration, token = reg_svc.create_registration(event, body, reg_svc.SOURCE_PUBLIC)
    data = reg_svc.pass_to_dict(registration)
    data['pass_token'] = token
    return _ok(data, 201, message='Registration received')


def _pass_registration(token):
    registration = reg_svc.registration_by_token(token)
    if not svc.org_has_events_module(registration.event.organization):
        raise NotFoundError('Pass')
    if pay_svc.expire_unpaid(registration.event_id):
        registration = reg_svc.registration_by_token(token)  # its own hold may just have run out
    return registration


@bp.route('/event-passes/<token>', methods=['GET'])
@rate_limit('public_event_pass', 120, 60)
def view_pass(token):
    registration = _pass_registration(token)
    # Backup check with Razorpay while an online payment is open (rate-limited per registration)
    pay_svc.sync_gateway_order(registration)
    return _ok(reg_svc.pass_to_dict(registration))


@bp.route('/event-passes/<token>/payment', methods=['POST'])
@rate_limit('public_event_pass_payment', 10, 600)
def submit_payment(token):
    """The attendee paid by UPI: their 12-digit UPI reference (UTR) goes to the organiser to check."""
    registration = _pass_registration(token)
    pay_svc.submit_reference(registration, _body().get('reference'))
    return _ok(reg_svc.pass_to_dict(registration), message='Payment details sent to the organiser')


@bp.route('/event-passes/<token>/gateway/order', methods=['POST'])
@rate_limit('public_event_pass_gateway_order', 20, 600)
def create_gateway_order(token):
    """Create or return an open Razorpay order + optional dynamic UPI QR for this pass."""
    registration = _pass_registration(token)
    pay_svc.create_gateway_order(registration)
    return _ok(reg_svc.pass_to_dict(registration))


@bp.route('/event-passes/<token>/gateway/verify', methods=['POST'])
@rate_limit('public_event_pass_gateway_verify', 20, 600)
def verify_gateway_payment(token):
    """Verify Razorpay Checkout callback signature and settle the registration."""
    registration = _pass_registration(token)
    body = _body()
    row = pay_svc.verify_gateway_payment(
        registration,
        body.get('razorpay_order_id') or body.get('order_id'),
        body.get('razorpay_payment_id') or body.get('payment_id'),
        body.get('razorpay_signature') or body.get('signature'),
    )
    data = reg_svc.pass_to_dict(registration)
    outcome = row.outcome if row is not None else None
    data['gateway_outcome'] = outcome
    if registration.payment_status == PAY_PAID:
        message = 'Payment confirmed'
    elif outcome == GW_PENDING:
        message = 'Payment received. Confirming it with Razorpay: please don’t pay again.'
    elif outcome in (GW_REFUNDED, GW_REFUND_PENDING, GW_REFUND_FAILED):
        message = f'This payment can’t be used and is being refunded: {row.outcome_note}'
    else:
        message = 'Payment not confirmed yet'
    return _ok(data, message=message)


@bp.route('/event-passes/<token>/gateway/sync', methods=['POST'])
@rate_limit('public_event_pass_gateway_sync', 60, 60)
def sync_gateway_payment(token):
    """Poll Razorpay order payments and settle immediately if already captured."""
    registration = _pass_registration(token)
    pay_svc.sync_gateway_order(registration, force=True)
    return _ok(reg_svc.pass_to_dict(registration))


@bp.route('/webhooks/razorpay', methods=['POST'])
def razorpay_webhook():
    """Razorpay server-to-server webhook verified via X-Razorpay-Signature."""
    result = pay_svc.handle_razorpay_webhook(
        request.get_data(),
        request.headers.get('X-Razorpay-Signature', ''),
    )
    return _ok(result)


@bp.route('/event-passes/<token>/cancel', methods=['POST'])
@rate_limit('public_event_pass_cancel', 10, 600)
def cancel_pass(token):
    registration = _pass_registration(token)
    reg_svc.attendee_cancel(registration)
    return _ok(reg_svc.pass_to_dict(registration), message='Your registration has been cancelled')


@bp.route('/event-passes/<token>/pdf', methods=['GET'])
@rate_limit('public_event_pass_pdf', 30, 60)
def pass_pdf(token):
    """The attendee's pass as a PDF. ?format=a4|ticket, ?inline=1 to preview,
    ?per_attendee=1 for one personal pass per person on a group registration."""
    registration = _pass_registration(token)
    if reg_svc.awaiting_payment(registration):
        raise APIException('Your pass can be downloaded once your payment is confirmed.', 409)
    fmt = pass_format()
    data = render_passes(views_for_registrations([registration], per_attendee=flag('per_attendee')), fmt=fmt)
    return pdf_response(data, pdf_name(f'pass-{registration.registration_number}', fmt))


# --- Branding images (logo and banner are public, like the event page) -------

@bp.route('/event-assets/org/<organization_id>/logo', methods=['GET'])
@rate_limit('public_event_assets', 240, 60)
def organization_logo(organization_id):
    organization = db.session.get(Organization, organization_id)
    branding = branding_svc.get_branding(organization_id) if svc.org_has_events_module(organization) else None
    response = image_response(branding.logo, branding.logo_version) if branding and branding.logo_version else None
    if response is None:
        raise NotFoundError('Logo')
    return response


@bp.route('/event-assets/event/<event_id>/banner', methods=['GET'])
@rate_limit('public_event_assets', 240, 60)
def event_banner(event_id):
    event = db.session.get(Event, event_id)
    ok = event is not None and event.banner_version and svc.org_has_events_module(event.organization)
    response = image_response(event.banner_image, event.banner_version) if ok else None
    if response is None:
        raise NotFoundError('Banner')
    return response
