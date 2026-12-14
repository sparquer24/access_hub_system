"""
Paying for an event by UPI, straight to the organisation's own UPI ID. There is
no payment gateway: no fees, but also no automatic confirmation, so the
organiser confirms each payment against their bank or UPI app.

1. A paid registration type has a price per person (paise, before GST). On
   registering, the amounts are frozen on the registration (fee, plus GST at
   the organisation's rate) and it stays PENDING with payment DUE, without a
   QR code. Its places are held for PAYMENT_HOLD; an unpaid registration is
   released (cancelled) after that.
2. The attendee pays with any UPI app (a QR code, or a upi:// link carrying
   the amount and the registration number) and enters the 12-digit UPI
   reference (UTR) from their app: payment SUBMITTED. Its places are then held
   until the organiser decides.
3. The organiser finds the money and confirms it: payment PAID, registration
   CONFIRMED, QR pass issued. If they can't find it, the payment goes back to
   DUE with their note, and the attendee can send the reference again.

Organisers adding a registration themselves record it as paid offline (cash,
bank transfer), free of charge, or to be paid by UPI from the pass link.

An organisation can use the Razorpay gateway instead: payments are then
confirmed automatically (see the "Razorpay Gateway" section below).
"""
import calendar
import json
import logging
import re
import time
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.parse import quote

from sqlalchemy import and_, func, or_, select

from ..config import settings as app_settings
from ..extensions import db
from ..models.event import (
    ACTIVE_STATUSES, CANCELLED, CONFIRMED, EVENT_CANCELLED, GW_FAILED, GW_PENDING, GW_REFUND_FAILED,
    GW_REFUND_PENDING, GW_REFUNDED, GW_SETTLED, PAY_DUE, PAY_NONE, PAY_OFFLINE, PAY_PAID, PAY_RAZORPAY,
    PAY_SUBMITTED, PAY_UPI, PAY_WAIVED, PAYMENT_OPEN, PENDING, PUBLISHED, REJECTED, Event, EventGatewayPayment,
    EventPaymentSettings, EventRegistration, EventRegistrationType,
)
from ..utils.event_helpers import fmt_utc, utc_now
from ..utils.exceptions import APIException, ValidationError
from . import razorpay_service as rzp

logger = logging.getLogger(__name__)

CURRENCY = 'INR'
PAYMENT_HOLD = timedelta(hours=24)       # how long an unpaid registration keeps its places
DEFAULT_GST_BP = 1800                    # 18%
MAX_GST_BP = 2800                        # highest GST slab
MAX_PRICE = 10_00_000 * 100              # ₹10 lakh per person, in paise
UPI_SINGLE_PAYMENT_LIMIT = 1_00_000 * 100  # what most UPI apps allow in one payment, in paise
EXPIRED_REASON = 'Payment not received in time'

UPI_ID_RE = re.compile(r'^[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9.-]{1,63}$')
GSTIN_RE = re.compile(r'^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$')
UTR_RE = re.compile(r'^\d{12}$')
RAZORPAY_KEY_ID_RE = re.compile(r'^rzp_(test|live)_[A-Za-z0-9]+$')

PROVIDER_UPI = 'UPI'
PROVIDER_RAZORPAY = 'RAZORPAY'
PAYMENT_PROVIDERS = (PROVIDER_UPI, PROVIDER_RAZORPAY)

# How an organiser-added registration of a paid type is paid
MODE_PAID = 'paid'        # already paid offline: cash, bank transfer, cheque
MODE_WAIVED = 'waived'    # free of charge for this person
MODE_UPI = 'upi'          # the attendee pays online from their pass link
ORGANIZER_MODES = (MODE_PAID, MODE_WAIVED, MODE_UPI, 'razorpay')


def _invalid(errors):
    return ValidationError('Please fix the highlighted fields', payload={'errors': errors})


# --- Money -------------------------------------------------------------------

def rupees(paise):
    """Paise -> rupees for the API (1000 or 1180.5)."""
    paise = int(paise or 0)
    return paise // 100 if paise % 100 == 0 else paise / 100


def parse_rupees(value, field, errors, maximum=MAX_PRICE):
    """A rupee amount from a form (number or text, up to 2 decimals) -> paise. Empty = 0."""
    if value in (None, ''):
        return 0
    try:
        amount = Decimal(str(value).replace(',', '').strip())
    except (InvalidOperation, ValueError):
        errors[field] = 'Enter an amount in rupees, like 1000'
        return 0
    if not amount.is_finite() or amount < 0 or amount != amount.quantize(Decimal('0.01')):
        errors[field] = 'Enter an amount in rupees, with at most 2 decimals'
        return 0
    paise = int(amount * 100)
    if paise > maximum:
        errors[field] = f'At most ₹{rupees(maximum):,}'
        return 0
    return paise


def tax_on(fee, rate_bp):
    """GST in paise on a fee in paise, rounded to the nearest paisa."""
    return int((Decimal(fee) * rate_bp / Decimal(10000)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def percent(rate_bp):
    """1800 -> 18, 1250 -> 12.5"""
    return rate_bp // 100 if rate_bp % 100 == 0 else rate_bp / 100


# --- Organisation settings ---------------------------------------------------

def get_settings(organization_id):
    return db.session.get(EventPaymentSettings, organization_id)


def gst_rate_bp(settings):
    return settings.gst_rate_bp if settings is not None else DEFAULT_GST_BP


def _clean(value):
    text = str(value).strip() if value is not None else ''
    return text or None


def active_provider(settings):
    if settings and settings.payment_provider in PAYMENT_PROVIDERS:
        return settings.payment_provider
    return PROVIDER_UPI


def _resolve_key_pair(key_id, key_secret):
    """Pair org (key_id, key_secret) when org key_id is set; otherwise use .env pair."""
    org_id = _clean(key_id)
    if org_id:
        return org_id, _clean(key_secret)
    return _clean(app_settings.razorpay_key_id), _clean(app_settings.razorpay_key_secret)


def resolve_gateway_credentials(settings):
    """Org gateway credentials with .env fallback (never mixing .env key_id with org secret)."""
    key_id, key_secret = _resolve_key_pair(
        settings.gateway_key_id if settings else None,
        settings.gateway_key_secret if settings else None,
    )
    webhook_secret = (
        _clean(settings.gateway_webhook_secret if settings else None)
        or _clean(app_settings.razorpay_webhook_secret)
    )
    return key_id, key_secret, webhook_secret


def env_gateway_ready():
    return bool(_clean(app_settings.razorpay_key_id) and _clean(app_settings.razorpay_key_secret))


def _mask_secret(secret):
    secret = _clean(secret)
    if not secret:
        return None
    return '••••' if len(secret) <= 4 else f'••••{secret[-4:]}'


def is_ready(settings):
    """Can attendees pay this organisation through its active payment provider?"""
    if active_provider(settings) == PROVIDER_RAZORPAY:
        key_id, key_secret, _ = resolve_gateway_credentials(settings)
        return bool(key_id and key_secret)
    return bool(settings and settings.upi_id and settings.payee_name)


def settings_to_dict(organization_id, settings=None):
    settings = settings if settings is not None else get_settings(organization_id)
    return {
        'payment_provider': active_provider(settings),
        'upi_id': settings.upi_id if settings else None,
        'payee_name': settings.payee_name if settings else None,
        'gateway_key_id': settings.gateway_key_id if settings else None,
        'gateway_key_secret_set': bool(settings and settings.gateway_key_secret),
        'gateway_key_secret_mask': _mask_secret(settings.gateway_key_secret if settings else None),
        'gateway_webhook_secret_set': bool(settings and settings.gateway_webhook_secret),
        'gateway_webhook_secret_mask': _mask_secret(settings.gateway_webhook_secret if settings else None),
        'env_gateway_ready': env_gateway_ready(),
        'gst_rate': percent(gst_rate_bp(settings)),
        'gstin': settings.gstin if settings else None,
        'instructions': settings.instructions if settings else None,
        'ready': is_ready(settings),
        'currency': CURRENCY,
    }


def _has_published_paid_types(organization_id):
    """True when any published event in this org still has an active paid registration type."""
    return bool(
        EventRegistrationType.query.join(Event, Event.id == EventRegistrationType.event_id)
        .filter(
            Event.organization_id == organization_id,
            Event.status == PUBLISHED,
            EventRegistrationType.is_active.is_(True),
            EventRegistrationType.price > 0,
        )
        .first()
    )


def update_settings(organization_id, payload):
    """Update Direct UPI or Razorpay Gateway settings and GST configuration."""
    payload = payload if isinstance(payload, dict) else {}
    settings = get_settings(organization_id) or EventPaymentSettings(organization_id=organization_id)
    errors = {}

    provider = str(payload.get('payment_provider', active_provider(settings)) or PROVIDER_UPI).strip().upper()
    if provider not in PAYMENT_PROVIDERS:
        errors['payment_provider'] = 'Choose UPI or Razorpay'

    upi_id = str(payload.get('upi_id', settings.upi_id) or '').strip()
    if upi_id and not UPI_ID_RE.match(upi_id):
        errors['upi_id'] = 'Enter a UPI ID like yourname@okaxis'
    payee = ' '.join(str(payload.get('payee_name', settings.payee_name) or '').split())
    if upi_id and not 2 <= len(payee) <= 100:
        errors['payee_name'] = 'Enter the name on this UPI account (2 to 100 characters)'

    key_id = str(payload.get('gateway_key_id', settings.gateway_key_id) or '').strip()
    if key_id and not RAZORPAY_KEY_ID_RE.match(key_id):
        errors['gateway_key_id'] = 'Enter a valid Razorpay Key ID (rzp_test_... or rzp_live_...)'

    clear_secret = bool(payload.get('clear_gateway_secret'))
    if clear_secret or not key_id:
        key_secret = None
    elif 'gateway_key_secret' in payload:
        key_secret = _clean(payload.get('gateway_key_secret')) or settings.gateway_key_secret
    else:
        key_secret = settings.gateway_key_secret

    clear_webhook_secret = bool(payload.get('clear_gateway_webhook_secret'))
    if clear_webhook_secret:
        webhook_secret = None
    elif 'gateway_webhook_secret' in payload:
        webhook_secret = _clean(payload.get('gateway_webhook_secret')) or settings.gateway_webhook_secret
    else:
        webhook_secret = settings.gateway_webhook_secret

    if provider == PROVIDER_RAZORPAY:
        resolved_key_id, resolved_key_secret = _resolve_key_pair(key_id, key_secret)
        gateway_ready = bool(resolved_key_id and resolved_key_secret)
        if not gateway_ready:
            if _has_published_paid_types(organization_id):
                err_field = 'gateway_key_secret' if resolved_key_id else 'gateway_key_id'
                errors[err_field] = (
                    'Close active paid registration types or unpublish those events before disabling Razorpay payments'
                )
            elif not clear_secret:
                if not resolved_key_id:
                    errors['gateway_key_id'] = 'Enter your Razorpay Key ID (or configure RAZORPAY_KEY_ID in .env)'
                if not resolved_key_secret:
                    errors['gateway_key_secret'] = (
                        'Enter your Razorpay Key Secret (or configure RAZORPAY_KEY_SECRET in .env)'
                    )
        payments_active_for_gst = gateway_ready
    else:
        if not upi_id and _has_published_paid_types(organization_id):
            errors['upi_id'] = (
                'Close active paid registration types or unpublish those events before disabling UPI payments'
            )
        payments_active_for_gst = bool(upi_id)

    rate_bp = gst_rate_bp(settings)
    if 'gst_rate' in payload:
        rate_bp = parse_rupees(payload.get('gst_rate'), 'gst_rate', errors, maximum=MAX_GST_BP)
        if 'gst_rate' in errors:
            errors['gst_rate'] = f'Enter a GST rate from 0 to {percent(MAX_GST_BP)} percent'
    gstin = str(payload.get('gstin', settings.gstin) or '').strip().upper()
    if gstin and not GSTIN_RE.match(gstin):
        errors['gstin'] = 'Enter a valid 15-character GSTIN, like 36AABCS1429B1ZB'
    elif payments_active_for_gst and rate_bp > 0 and not gstin:
        errors['gstin'] = 'Enter your GSTIN to charge GST, or set GST to 0'

    instructions = str(payload.get('instructions', settings.instructions) or '').strip()
    if len(instructions) > 1000:
        errors['instructions'] = 'Use at most 1000 characters'

    if errors:
        raise _invalid(errors)
    settings.payment_provider = provider if provider in PAYMENT_PROVIDERS else PROVIDER_UPI
    settings.upi_id = upi_id or None
    settings.payee_name = payee or None
    settings.gateway_key_id = key_id or None
    settings.gateway_key_secret = key_secret or None
    settings.gateway_webhook_secret = webhook_secret or None
    settings.gst_rate_bp = rate_bp
    settings.gstin = gstin or None
    settings.instructions = instructions or None
    db.session.add(settings)
    db.session.commit()
    return settings


def event_payment_info(event):
    """What the event page needs to show prices: currency, GST rate, provider, payments on?"""
    settings = get_settings(event.organization_id)
    return {
        'currency': CURRENCY,
        'gst_rate': percent(gst_rate_bp(settings)),
        'ready': is_ready(settings),
        'provider': active_provider(settings),
    }


# --- New registrations -------------------------------------------------------

def set_amounts(registration, unit_price, participants, rate_bp):
    new_fee = unit_price * participants
    new_tax = tax_on(new_fee, rate_bp)
    if new_fee != registration.fee_amount or new_tax != registration.tax_amount:
        # Invalidate any previously created Razorpay order/QR for the old amount
        registration.gateway_order_id = None
        registration.gateway_qr_id = None
        registration.gateway_qr_url = None
    registration.fee_amount = new_fee
    registration.tax_rate_bp = rate_bp
    registration.tax_amount = new_tax


def unit_price(registration):
    """The per-person price this registration was made at."""
    count = max(registration.participant_count or 1, 1)
    return (registration.fee_amount or 0) // count


def organizer_mode(payload, errors):
    mode = str(payload.get('payment_mode') or '').strip().lower()
    if mode not in ORGANIZER_MODES:
        errors['payment_mode'] = 'Choose how this registration is paid'
        return None, None
    reference = ' '.join(str(payload.get('payment_reference') or '').split())[:64] or None
    return mode, reference


def prepare(event, rtype, participants, source, payload, user_id=None):
    """
    Payment fields for a new registration of this type, and whether it starts
    confirmed as far as payment goes. Raises when payments are needed but off.
    Returns (fields, payment_settled): fields to set on the registration.
    """
    if not rtype.price:
        return {'payment_status': PAY_NONE}, True

    settings = get_settings(event.organization_id)
    rate_bp = gst_rate_bp(settings)
    fee = rtype.price * participants
    fields = {
        'fee_amount': fee, 'tax_rate_bp': rate_bp, 'tax_amount': tax_on(fee, rate_bp),
    }
    if source == 'ORGANIZER':
        errors = {}
        mode, reference = organizer_mode(payload, errors)
        if errors:
            raise _invalid(errors)
        if mode == MODE_PAID:
            fields.update(payment_status=PAY_PAID, payment_method=PAY_OFFLINE, payment_reference=reference,
                          payment_verified_at=utc_now(), payment_verified_by=user_id)
            return fields, True
        if mode == MODE_WAIVED:
            fields.update(payment_status=PAY_WAIVED, payment_reference=reference)
            return fields, True
    if not is_ready(settings):
        raise APIException('Payment for this registration type isn’t set up yet. Please contact the organiser.', 409,
                           payload={'error_code': 'PAYMENTS_NOT_SET_UP'})
    fields.update(payment_status=PAY_DUE, payment_due_at=min(utc_now() + PAYMENT_HOLD, event.end_at))
    return fields, False


def expire_unpaid(event_id):
    """Release registrations whose payment window ran out (no UPI reference sent).
    Cheap and idempotent: called before anything counts places.

    A registration that started an online (Razorpay) payment gets
    GATEWAY_EXPIRY_GRACE longer, so the backup check can still find a payment
    made at the last minute; one whose payment is being confirmed (authorized,
    not yet captured) is never released. A payment that still arrives after the
    release gives the place back when there is room, or is refunded."""
    now = utc_now()
    has_gateway = or_(EventRegistration.gateway_order_id.isnot(None), EventRegistration.gateway_qr_id.isnot(None))
    processing = select(EventGatewayPayment.registration_id).where(
        EventGatewayPayment.outcome == GW_PENDING, EventGatewayPayment.status == 'authorized',
    )
    count = (
        EventRegistration.query.filter(
            EventRegistration.event_id == event_id,
            EventRegistration.status == PENDING,
            EventRegistration.payment_status == PAY_DUE,
            EventRegistration.payment_due_at.isnot(None),
            or_(
                and_(~has_gateway, EventRegistration.payment_due_at <= now),
                and_(has_gateway, EventRegistration.payment_due_at <= now - GATEWAY_EXPIRY_GRACE,
                     EventRegistration.id.notin_(processing)),
            ),
        )
        .update({'status': CANCELLED, 'cancelled_at': now, 'cancel_reason': EXPIRED_REASON}, synchronize_session=False)
    )
    if count:
        db.session.commit()
        db.session.expire_all()
    return count


# --- Attendee sends the UPI reference ----------------------------------------

def normalize_utr(value):
    return re.sub(r'[\s-]', '', str(value or ''))


def _check_unique_utr(registration, utr):
    """Ensure a 12-digit UTR is unused across active registrations in this organisation."""
    clash = (
        EventRegistration.query.join(Event, Event.id == EventRegistration.event_id)
        .filter(
            Event.organization_id == registration.event.organization_id,
            EventRegistration.payment_reference == utr,
            EventRegistration.id != registration.id,
            EventRegistration.status.notin_((CANCELLED, REJECTED)),
        )
        .first()
    )
    if clash:
        raise _invalid({'reference': 'This UPI reference is already used for another registration. '
                                     'Check the number in your UPI app.'})


def submit_reference(registration, value):
    """The attendee says they paid: their UPI reference (UTR) goes to the organiser."""
    event = registration.event
    if registration.status != PENDING or registration.payment_status not in PAYMENT_OPEN:
        raise APIException('This registration isn’t waiting for a payment.', 409)
    if event.status == EVENT_CANCELLED:
        raise APIException('This event has been cancelled.', 409)
    if event.end_at <= utc_now():
        raise APIException('This event has ended.', 409)
    utr = normalize_utr(value)
    if not UTR_RE.match(utr):
        raise _invalid({'reference': 'Enter the 12-digit UPI reference number (UTR) from your UPI app'})
    _check_unique_utr(registration, utr)
    registration.payment_reference = utr
    registration.payment_method = PAY_UPI
    registration.payment_status = PAY_SUBMITTED
    registration.payment_submitted_at = utc_now()
    registration.payment_note = None
    db.session.commit()
    return registration


# --- Organiser checks the payment --------------------------------------------

def verify(registration, user_id, reference=None):
    """The money arrived: confirm the registration and issue the pass. Works for a
    sent UPI reference, or straight from DUE when they paid another way."""
    if registration.status != PENDING or registration.payment_status not in PAYMENT_OPEN:
        raise APIException('There is no payment waiting to be confirmed on this registration.', 409)
    reference = ' '.join(str(reference or '').split())[:64]
    utr = normalize_utr(reference) if reference else ''
    is_utr = bool(utr and UTR_RE.match(utr))
    if is_utr:
        _check_unique_utr(registration, utr)
        stored_ref = utr
    else:
        stored_ref = reference
        if not reference and registration.payment_reference:
            existing_utr = normalize_utr(registration.payment_reference)
            if UTR_RE.match(existing_utr):
                _check_unique_utr(registration, existing_utr)

    if registration.payment_status == PAY_DUE:
        # Paid without sending the reference online: a UTR typed here was still UPI
        registration.payment_method = PAY_UPI if is_utr else PAY_OFFLINE
        registration.payment_reference = stored_ref or None
    elif stored_ref:
        registration.payment_reference = stored_ref
        if is_utr:
            registration.payment_method = PAY_UPI
    now = utc_now()
    registration.payment_status = PAY_PAID
    registration.payment_verified_at = now
    registration.payment_verified_by = user_id
    registration.payment_note = None
    registration.payment_due_at = None
    needs_approval = bool(
        registration.registration_type
        and registration.registration_type.requires_approval
        and registration.registration_source != 'ORGANIZER'
    )
    if not needs_approval:
        registration.status = CONFIRMED
        registration.approved_by = user_id
        registration.approved_at = now
    db.session.commit()
    _audit(user_id, 'event_payment_confirmed', registration)
    return registration


def reject(registration, user_id, note=None):
    """The organiser couldn't find the payment: back to DUE, with a fresh window."""
    if registration.status != PENDING or registration.payment_status != PAY_SUBMITTED:
        raise APIException('Only a payment the attendee has sent can be marked as not found.', 409)
    old = registration.payment_reference
    registration.payment_status = PAY_DUE
    registration.payment_note = (note or '').strip()[:500] or 'We couldn’t find this payment.'
    registration.payment_reference = None
    registration.payment_method = None
    registration.payment_submitted_at = None
    registration.payment_due_at = min(utc_now() + PAYMENT_HOLD, registration.event.end_at)
    db.session.commit()
    _audit(user_id, 'event_payment_not_found', registration, {'reference': old})
    return registration


# --- Razorpay Gateway (automated confirmation) -------------------------------
#
# Every way Razorpay tells us about money ends in _apply_payment(), so the same
# rules hold however the news arrives:
#   1. the attendee's browser (Checkout callback -> verify_gateway_payment),
#   2. Razorpay's webhook (handle_razorpay_webhook),
#   3. a backup check that asks Razorpay directly (sync_gateway_order): run by
#      the pass page while it waits, by the "Check status" buttons, and by a
#      background sweep (event_payment_reconciler) when no page is open.
# So a payment is never lost when the browser closes, the network drops, or a
# webhook doesn't come. Payments that can't be used are refunded, not kept:
# paid twice, wrong amount, or for a registration that is already closed.

GATEWAY_GRACE = timedelta(minutes=15)       # a payment in progress keeps the place at least this long
GATEWAY_GRACE_CAP = timedelta(hours=1)      # ... but never more than this past the normal hold
GATEWAY_EXPIRY_GRACE = timedelta(minutes=10)  # time after the hold for a last payment check before release
LATE_PAYMENT_WINDOW = timedelta(days=2)     # closed registrations are still checked for late payments this long
SYNC_MIN_INTERVAL = 8                       # seconds between two automatic checks of one registration
QR_CLOSE_MIN_LEAD = timedelta(minutes=5)    # don't ask Razorpay to close a QR sooner than this

GW_PAID_STATUSES = ('captured',)
GW_OPEN_STATUSES = ('created', 'authorized')

_last_sync = {}   # registration id -> time.monotonic() of the last automatic check (one backend process)
_last_sweep = {}  # registration id -> time.monotonic() of the last background check


def _total(registration):
    return (registration.fee_amount or 0) + (registration.tax_amount or 0)


def _gateway_keys(registration):
    key_id, key_secret, _ = resolve_gateway_credentials(get_settings(registration.event.organization_id))
    return key_id, key_secret


def _locked(registration):
    """Re-read the registration under a row lock (Postgres) so the checkout callback,
    a webhook and a status check arriving together settle it exactly once."""
    return (
        EventRegistration.query.filter_by(id=registration.id)
        .with_for_update().populate_existing().one()
    )


def _unix(dt):
    return calendar.timegm(dt.utctimetuple())


def _gateway_rows(registration):
    return (
        EventGatewayPayment.query.filter_by(registration_id=registration.id)
        .order_by(EventGatewayPayment.created_at.asc())
        .all()
    )


def _fill_row(row, entity, qr_id=None):
    """Copy what Razorpay says about a payment onto our record of it."""
    row.order_id = _clean(entity.get('order_id')) or row.order_id
    row.qr_id = _clean(qr_id) or row.qr_id
    if entity.get('amount') is not None:
        row.amount = int(entity['amount'])
    row.currency = (_clean(entity.get('currency')) or row.currency or CURRENCY)[:3]
    row.status = (_clean(entity.get('status')) or row.status or 'created')[:20]
    row.method = (_clean(entity.get('method')) or row.method or '')[:20] or None
    acquirer = entity.get('acquirer_data') if isinstance(entity.get('acquirer_data'), dict) else {}
    reference = (acquirer.get('rrn') or acquirer.get('upi_transaction_id')
                 or acquirer.get('bank_transaction_id') or acquirer.get('auth_code'))
    if _clean(reference):
        row.bank_reference = _clean(reference)[:64]
    if row.status == 'failed':
        row.error_code = (_clean(entity.get('error_code')) or row.error_code or '')[:64] or None
        row.error_description = _clean(entity.get('error_description')) or row.error_description
        row.error_reason = (_clean(entity.get('error_reason')) or row.error_reason or '')[:100] or None
        row.error_source = (_clean(entity.get('error_source')) or row.error_source or '')[:50] or None
        row.error_step = (_clean(entity.get('error_step')) or row.error_step or '')[:50] or None
    return row


def _record(registration, entity, source, qr_id=None):
    """Our row for this Razorpay payment, created the first time we hear of it.
    None if the payment id is missing or already belongs to another registration."""
    payment_id = (_clean(entity.get('id')) or '')[:64]
    if not payment_id:
        return None
    row = EventGatewayPayment.query.filter_by(payment_id=payment_id).first()
    if row is None:
        row = EventGatewayPayment(
            registration_id=registration.id,
            organization_id=registration.event.organization_id,
            provider=PAY_RAZORPAY,
            payment_id=payment_id,
            amount=0,
            currency=CURRENCY,
            status='created',
            outcome=GW_PENDING,
            source=source,
        )
        db.session.add(row)
    elif row.registration_id != registration.id:
        logger.warning('Razorpay payment %s already belongs to registration %s, not %s',
                       payment_id, row.registration_id, registration.id)
        return None
    return _fill_row(row, entity, qr_id)


def _capture(registration, row):
    """Capture an authorized payment. Until captured it isn't money in the account:
    Razorpay refunds uncaptured payments by itself after a few days."""
    key_id, key_secret = _gateway_keys(registration)
    try:
        entity = rzp.capture_payment(key_id, key_secret, row.payment_id, row.amount, row.currency or CURRENCY)
    except rzp.RazorpayError as exc:
        logger.info('Razorpay capture of %s failed (%s); checking its status', row.payment_id, exc.message)
        try:  # e.g. "already captured" (auto-capture got there first): ask what it is now
            entity = rzp.fetch_payment(key_id, key_secret, row.payment_id)
        except rzp.RazorpayError:
            return False
    if isinstance(entity, dict):
        _fill_row(row, entity)
    return row.status in GW_PAID_STATUSES


def _refund(registration, row, reason):
    """Give back a captured payment we can't use, and record what happened."""
    key_id, key_secret = _gateway_keys(registration)
    row.outcome_note = reason[:255]
    try:
        refund = rzp.refund_payment(key_id, key_secret, row.payment_id, row.amount, notes={
            'registration_number': registration.registration_number,
            'reason': reason[:200],
        })
    except rzp.RazorpayError as exc:
        text = (exc.message or '').lower()
        if 'fully refunded' in text or 'already been refunded' in text or 'total refund amount' in text:
            row.outcome = GW_REFUNDED
            row.refund_error = None
        else:
            row.outcome = GW_REFUND_FAILED
            row.refund_error = exc.message[:1000] if exc.message else 'Refund failed'
            logger.warning('Razorpay refund of %s failed: %s', row.payment_id, exc.message)
    else:
        refund = refund if isinstance(refund, dict) else {}
        row.refund_id = (_clean(refund.get('id')) or '')[:64] or None
        row.refund_status = (_clean(refund.get('status')) or 'pending')[:20]
        row.refund_error = None
        row.outcome = GW_REFUNDED if row.refund_status == 'processed' else GW_REFUND_PENDING
    db.session.commit()
    _audit(None, 'event_payment_gateway_refund', registration, {
        'payment_id': row.payment_id, 'outcome': row.outcome, 'reason': reason,
        'refund_id': row.refund_id, 'error': row.refund_error,
    })
    return row


def _places_free(registration):
    rtype = registration.registration_type
    if rtype is None or rtype.capacity is None:
        return True
    reserved = (
        db.session.query(func.coalesce(func.sum(EventRegistration.participant_count), 0))
        .filter(EventRegistration.registration_type_id == rtype.id,
                EventRegistration.status.in_(ACTIVE_STATUSES),
                EventRegistration.id != registration.id)
        .scalar()
    )
    return int(reserved or 0) + (registration.participant_count or 1) <= rtype.capacity


def _can_reinstate(registration):
    """A payment that arrived after its hold ran out: give the place back if we still can."""
    event = registration.event
    return (
        registration.status == CANCELLED
        and registration.cancel_reason == EXPIRED_REASON
        and registration.payment_status in PAYMENT_OPEN
        and event.status == PUBLISHED
        and event.end_at > utc_now()
        and _places_free(registration)
    )


def _settle(registration, row, late=False):
    """The registration is paid by this gateway payment: confirm it (or leave it for approval)."""
    now = utc_now()
    if late:
        registration.status = PENDING
        registration.cancelled_at = None
        registration.cancelled_by = None
        registration.cancel_reason = None
    registration.payment_status = PAY_PAID
    registration.payment_method = PAY_RAZORPAY
    registration.payment_reference = row.payment_id
    registration.gateway_payment_id = row.payment_id
    registration.payment_verified_at = now
    registration.payment_verified_by = None
    registration.payment_note = None
    registration.payment_due_at = None
    needs_approval = bool(
        registration.registration_type
        and registration.registration_type.requires_approval
        and registration.registration_source != 'ORGANIZER'
    )
    if not needs_approval and registration.status == PENDING:
        registration.status = CONFIRMED
        registration.approved_at = now
    row.outcome = GW_SETTLED
    row.outcome_note = 'Paid after the hold ran out: place given back' if late else None
    db.session.commit()
    _audit(None, 'event_payment_gateway_confirmed', registration, {
        'method': PAY_RAZORPAY, 'order_id': row.order_id, 'payment_id': row.payment_id,
        'source': row.source, 'late': late,
    })
    if registration.gateway_qr_id and row.qr_id != registration.gateway_qr_id:
        close_gateway_qr(registration)  # paid by checkout: the QR mustn't take a second payment
    return row


def _closed_reason(registration):
    if registration.status == CANCELLED:
        if registration.cancel_reason == EXPIRED_REASON:
            return 'Paid after the registration was released and no place was left'
        return 'Paid for a cancelled registration'
    if registration.status == REJECTED:
        return 'Paid for a registration that was not approved'
    if registration.payment_status == PAY_WAIVED:
        return 'This registration was made free of charge'
    return 'This registration was not waiting for a payment'


def _apply_payment(registration, entity, source, qr_id=None):
    """Decide what one Razorpay payment means for its registration. The single place
    where a registration becomes paid by the gateway. Returns our row, or None."""
    row = _record(registration, entity, source, qr_id)
    if row is None:
        return None

    if row.outcome == GW_SETTLED:
        db.session.commit()
        return row
    if row.outcome in (GW_REFUNDED, GW_REFUND_PENDING):
        if row.status == 'refunded':
            row.outcome = GW_REFUNDED
        db.session.commit()
        return row
    if row.outcome == GW_REFUND_FAILED and row.status in GW_PAID_STATUSES:
        return _refund(registration, row, row.outcome_note or _closed_reason(registration))  # try again

    if row.status == 'failed':
        row.outcome = GW_FAILED
        db.session.commit()
        _audit(None, 'event_payment_gateway_failed', registration, {
            'payment_id': row.payment_id, 'code': row.error_code, 'reason': row.error_reason,
            'description': row.error_description, 'source': row.error_source, 'step': row.error_step,
        })
        return row
    refunded = entity.get('amount_refunded')
    if row.status == 'refunded' or (refunded and row.amount and int(refunded) >= row.amount):
        row.outcome = GW_REFUNDED
        row.outcome_note = row.outcome_note or 'Refunded on Razorpay'
        db.session.commit()
        return row
    if row.status not in ('authorized', 'captured'):
        db.session.commit()  # created: the attendee is still paying
        return row

    total = _total(registration)
    if (row.currency or CURRENCY) != CURRENCY or row.amount != total:
        reason = f'Paid ₹{rupees(row.amount):,} but ₹{rupees(total):,} was due'
        if row.status == 'captured':
            return _refund(registration, row, reason)
        # Authorized only: we don't capture it, so Razorpay releases it to the attendee
        row.outcome = GW_REFUNDED
        row.outcome_note = f'{reason}: not captured, released by Razorpay'
        db.session.commit()
        return row

    if row.status == 'authorized' and not _capture(registration, row):
        db.session.commit()  # still only authorized: checked again later, the place stays held
        return row

    # Captured money of the right amount
    if registration.payment_status == PAY_PAID:
        if registration.gateway_payment_id == row.payment_id:
            row.outcome = GW_SETTLED
            db.session.commit()
            return row
        return _refund(registration, row, 'Paid twice: this registration was already paid')
    if registration.status == PENDING and registration.payment_status in PAYMENT_OPEN:
        return _settle(registration, row)
    if _can_reinstate(registration):
        return _settle(registration, row, late=True)
    return _refund(registration, row, _closed_reason(registration))


def _extend_hold_for_checkout(registration):
    """Paying online takes a few minutes: don't release the place mid-payment."""
    if registration.payment_due_at is None:
        return
    now = utc_now()
    wanted = now + GATEWAY_GRACE
    if registration.payment_due_at >= wanted:
        return
    base = max(registration.payment_due_at, (registration.created_at or now) + PAYMENT_HOLD)
    registration.payment_due_at = max(registration.payment_due_at,
                                      min(wanted, base + GATEWAY_GRACE_CAP, registration.event.end_at))


def close_gateway_qr(registration):
    """Close the registration's dynamic UPI QR (best effort) so it can't be paid again."""
    if not registration.gateway_qr_id:
        return False
    key_id, key_secret = _gateway_keys(registration)
    closed = bool(key_id and key_secret) and rzp.close_qr(key_id, key_secret, registration.gateway_qr_id)
    if registration.gateway_qr_url:
        registration.gateway_qr_url = None  # stop showing it either way
        db.session.commit()
    return closed


def gateway_registration_closed(registration):
    """Called when an unpaid registration is cancelled or rejected: its QR must not take
    money any more. A payment that still gets through is refunded by _apply_payment."""
    if registration.payment_status in PAYMENT_OPEN and registration.gateway_qr_id:
        try:
            close_gateway_qr(registration)
        except Exception:  # never block the cancellation itself
            db.session.rollback()
            logger.exception('Closing Razorpay QR failed for %s', registration.id)


def create_gateway_order(registration):
    """Create (or reuse) a Razorpay Order and optional dynamic UPI QR for an open registration."""
    registration = _locked(registration)
    event = registration.event
    if registration.payment_status == PAY_PAID:
        return payment_to_dict(registration)
    if registration.status != PENDING or registration.payment_status != PAY_DUE:
        raise APIException('This registration isn’t waiting for an online payment.', 409)
    if event.status == EVENT_CANCELLED:
        raise APIException('This event has been cancelled.', 409)
    if event.end_at <= utc_now():
        raise APIException('This event has ended.', 409)
    if _processing_row(registration):
        raise APIException('Your last payment is still being confirmed. Please wait a moment before paying again.',
                           409, payload={'error_code': 'PAYMENT_PROCESSING'})

    settings = get_settings(event.organization_id)
    if active_provider(settings) != PROVIDER_RAZORPAY or not is_ready(settings):
        raise APIException(
            'Online gateway payment isn’t set up for this event.', 409,
            payload={'error_code': 'PAYMENTS_NOT_SET_UP'},
        )
    key_id, key_secret, _ = resolve_gateway_credentials(settings)
    total = _total(registration)
    if total <= 0:
        raise APIException('Nothing to pay for this registration.', 409)

    if registration.gateway_order_id:
        reuse = True
        try:
            order = rzp.fetch_order(key_id, key_secret, registration.gateway_order_id)
        except rzp.RazorpayError as exc:
            # Unknown to these keys (keys changed, test -> live): start a new order.
            # Razorpay unreachable: keep the order we have, Checkout will tell.
            reuse = not exc.not_found
        else:
            order = order if isinstance(order, dict) else {}
            if order.get('status') == 'paid' or int(order.get('amount_paid') or 0) > 0:
                db.session.commit()
                sync_gateway_order(registration, force=True)  # backup: it was paid, settle it now
                if registration.payment_status == PAY_PAID:
                    return payment_to_dict(registration)
                registration = _locked(registration)
                reuse = False
            elif order.get('amount') is not None and int(order['amount']) != total:
                reuse = False
        if reuse:
            _extend_hold_for_checkout(registration)
            db.session.commit()
            return payment_to_dict(registration)
        if registration.gateway_qr_id:
            close_gateway_qr(registration)
        registration.gateway_order_id = None
        registration.gateway_qr_id = None
        registration.gateway_qr_url = None

    notes = {
        'registration_id': registration.id,
        'registration_number': registration.registration_number,
        'event_id': event.id,
        'organization_id': event.organization_id,
    }
    try:
        order = rzp.create_order(key_id, key_secret, total, registration.registration_number, notes=notes)
    except rzp.RazorpayError as exc:
        db.session.rollback()
        if exc.retryable:
            raise APIException('Razorpay is not responding right now. Please try again in a minute.', 503,
                               payload={'error_code': 'GATEWAY_UNAVAILABLE'})
        raise APIException(f'Unable to initiate Razorpay payment: {exc.message}', 502,
                           payload={'error_code': 'GATEWAY_ERROR'})

    order_id = _clean((order or {}).get('id'))
    if not order_id:
        db.session.rollback()
        raise APIException('Razorpay did not return an order ID.', 502, payload={'error_code': 'GATEWAY_ERROR'})
    registration.gateway_order_id = order_id[:64]
    _extend_hold_for_checkout(registration)

    due = registration.payment_due_at
    close_by = _unix(due) if due and due - utc_now() >= QR_CLOSE_MIN_LEAD else None
    qr = rzp.create_upi_qr(
        key_id,
        key_secret,
        total,
        name=event.title or 'Event Pass',
        description=f'Registration {registration.registration_number}',
        notes={**notes, 'order_id': order_id},
        close_by=close_by,
    )
    if isinstance(qr, dict) and qr.get('id'):
        registration.gateway_qr_id = str(qr['id'])[:64]
        registration.gateway_qr_url = _clean(qr.get('image_url'))

    db.session.commit()
    return payment_to_dict(registration)


def _order_belongs(registration, order_id, key_id, key_secret):
    """An order id that isn't the registration's current one: Razorpay's notes say whose it is."""
    if EventGatewayPayment.query.filter_by(registration_id=registration.id, order_id=order_id).first():
        return True
    try:
        order = rzp.fetch_order(key_id, key_secret, order_id)
    except rzp.RazorpayError:
        return False
    notes = (order or {}).get('notes') if isinstance(order, dict) else None
    return isinstance(notes, dict) and str(notes.get('registration_id') or '') == registration.id


def failure_message(row):
    """What to tell the attendee about a failed attempt, from Razorpay's error details."""
    text = row.error_description or 'The payment didn’t go through.'
    if (row.error_source or '').lower() in ('customer', 'customer_user'):
        return text
    return f'{text} If money was taken from your account, your bank returns it automatically within 5–7 working days.'


def verify_gateway_payment(registration, order_id, payment_id, signature):
    """Checkout says the attendee paid: check the signature, then ask Razorpay about the
    payment itself (the backup check) before settling. Returns our row for it."""
    order_id = _clean(order_id)
    payment_id = _clean(payment_id)
    signature = _clean(signature)
    if not (order_id and payment_id and signature):
        raise _invalid({'payment': 'Incomplete payment confirmation details'})

    registration = _locked(registration)
    key_id, key_secret = _gateway_keys(registration)
    if not key_secret:
        raise APIException('Razorpay credentials are not configured.', 409)
    if not rzp.verify_checkout_signature(order_id, payment_id, signature, key_secret):
        _audit(None, 'event_payment_gateway_bad_signature', registration, {'order_id': order_id, 'payment_id': payment_id})
        raise APIException('Payment signature verification failed.', 400, payload={'error_code': 'BAD_SIGNATURE'})
    if order_id != registration.gateway_order_id and not _order_belongs(registration, order_id, key_id, key_secret):
        raise APIException('Payment order does not match this registration.', 400)

    total = _total(registration)
    try:
        entity = rzp.fetch_payment(key_id, key_secret, payment_id)
    except rzp.RazorpayError as exc:
        # Razorpay can't be asked right now. The signature proves the attendee
        # authorized this order: hold it as "being confirmed"; the webhook or the
        # next check settles it, and the place stays held meanwhile.
        logger.info('Razorpay fetch_payment for %s failed (%s): marked as processing', payment_id, exc.message)
        entity = {'id': payment_id, 'order_id': order_id, 'amount': total, 'currency': CURRENCY,
                  'status': 'authorized'}
        row = _record(registration, entity, 'CHECKOUT')
        if row is not None and row.outcome == GW_PENDING:
            _extend_hold_for_checkout(registration)
        db.session.commit()
        return row
    entity = entity if isinstance(entity, dict) else {}
    if entity.get('order_id') and entity['order_id'] != order_id:
        raise APIException('Payment does not belong to this order.', 400)
    row = _apply_payment(registration, entity, 'CHECKOUT')
    if row is None:
        raise APIException('This payment belongs to another registration.', 409)
    if row.outcome == GW_FAILED:
        raise APIException(f'Payment failed: {failure_message(row)}', 402,
                           payload={'error_code': 'PAYMENT_FAILED', 'reason': row.error_reason})
    if row.outcome == GW_PENDING and row.status == 'authorized':
        _extend_hold_for_checkout(registration)
        db.session.commit()
    return row


def _processing_row(registration):
    """An authorized payment we couldn't capture (yet): the money is on its way."""
    return (
        EventGatewayPayment.query
        .filter_by(registration_id=registration.id, outcome=GW_PENDING, status='authorized')
        .first()
    )


def _needs_gateway_check(registration):
    if not (registration.gateway_order_id or registration.gateway_qr_id):
        return False
    if registration.status == PENDING and registration.payment_status in PAYMENT_OPEN:
        return True
    since = utc_now() - LATE_PAYMENT_WINDOW
    if (registration.status in (CANCELLED, REJECTED) and registration.payment_status in PAYMENT_OPEN
            and (registration.cancelled_at or registration.updated_at or utc_now()) >= since):
        return True  # a late payment for a released place: reinstate or refund it
    return bool(
        EventGatewayPayment.query.filter(
            EventGatewayPayment.registration_id == registration.id,
            EventGatewayPayment.updated_at >= since,
            or_(
                and_(EventGatewayPayment.outcome == GW_PENDING, EventGatewayPayment.status.in_(GW_OPEN_STATUSES)),
                EventGatewayPayment.outcome.in_((GW_REFUND_PENDING, GW_REFUND_FAILED)),
            ),
        ).first()
    )


def _throttled(registration_id):
    now = time.monotonic()
    last = _last_sync.get(registration_id)
    if last is not None and now - last < SYNC_MIN_INTERVAL:
        return True
    if len(_last_sync) > 5000:
        cutoff = now - 3600
        for key in [k for k, v in _last_sync.items() if v < cutoff]:
            _last_sync.pop(key, None)
    _last_sync[registration_id] = now
    return False


def sync_gateway_order(registration, force=False):
    """The backup check: ask Razorpay for every payment on this registration's order
    and QR code and apply each one. Fails softly (returns False) when Razorpay
    can't be reached. force=True skips the rate limit and the "still open?" test
    (an organiser's or attendee's explicit "Check status")."""
    if not (registration.gateway_order_id or registration.gateway_qr_id):
        return False
    if not force and (not _needs_gateway_check(registration) or _throttled(registration.id)):
        return False
    key_id, key_secret = _gateway_keys(registration)
    if not (key_id and key_secret):
        return False

    order_ids = [registration.gateway_order_id] if registration.gateway_order_id else []
    for (order_id,) in (db.session.query(EventGatewayPayment.order_id)
                        .filter(EventGatewayPayment.registration_id == registration.id,
                                EventGatewayPayment.order_id.isnot(None))
                        .distinct()):
        if order_id not in order_ids:
            order_ids.append(order_id)

    found = []  # (payment entity, qr id)
    reachable = False
    for order_id in order_ids:
        try:
            found.extend((p, None) for p in rzp.fetch_order_payments(key_id, key_secret, order_id))
            reachable = True
        except Exception as exc:
            logger.info('Razorpay order %s sync skipped (%s)', order_id, getattr(exc, 'message', exc))
    if registration.gateway_qr_id:
        try:
            found.extend((p, registration.gateway_qr_id)
                         for p in rzp.fetch_qr_payments(key_id, key_secret, registration.gateway_qr_id))
            reachable = True
        except Exception as exc:
            logger.info('Razorpay QR %s sync skipped (%s)', registration.gateway_qr_id, getattr(exc, 'message', exc))
    # A payment we hold as "processing" that neither list shows yet: ask for it by id
    known = {(p or {}).get('id') for p, _ in found if isinstance(p, dict)}
    for row in EventGatewayPayment.query.filter(
            EventGatewayPayment.registration_id == registration.id,
            or_(EventGatewayPayment.outcome == GW_PENDING,
                EventGatewayPayment.outcome.in_((GW_REFUND_PENDING, GW_REFUND_FAILED)))).all():
        if row.payment_id in known:
            continue
        try:
            found.append((rzp.fetch_payment(key_id, key_secret, row.payment_id), row.qr_id))
            reachable = True
        except Exception as exc:
            logger.info('Razorpay payment %s sync skipped (%s)', row.payment_id, getattr(exc, 'message', exc))
    if not reachable:
        return False

    was_paid = registration.payment_status == PAY_PAID
    found = [(p, qr) for p, qr in found if isinstance(p, dict) and p.get('id')]
    for entity, qr_id in sorted(found, key=lambda item: int(item[0].get('created_at') or 0)):
        registration = _locked(registration)  # each payment decided under the lock
        try:
            _apply_payment(registration, entity, 'SYNC', qr_id=qr_id)
        except Exception:
            db.session.rollback()
            logger.exception('Applying Razorpay payment %s failed', entity.get('id'))
    db.session.commit()
    return registration.payment_status == PAY_PAID and not was_paid


def _find_webhook_registration(order_id, qr_id, payment_id, notes_sources):
    registration = None
    if order_id:
        registration = EventRegistration.query.filter_by(gateway_order_id=order_id).first()
        if registration is None:
            row = EventGatewayPayment.query.filter_by(order_id=order_id).first()
            registration = row.registration if row else None
    if registration is None and payment_id:
        row = EventGatewayPayment.query.filter_by(payment_id=payment_id).first()
        registration = row.registration if row else None
    if registration is None and qr_id:
        registration = EventRegistration.query.filter_by(gateway_qr_id=qr_id).first()
    if registration is None:
        for notes in notes_sources:
            if isinstance(notes, dict) and notes.get('registration_id'):
                registration = db.session.get(EventRegistration, str(notes['registration_id']))
                if registration is not None:
                    break
    return registration


WEBHOOK_PAYMENT_EVENTS = ('payment.authorized', 'payment.captured', 'payment.failed', 'order.paid', 'qr_code.credited')
WEBHOOK_REFUND_EVENTS = ('refund.created', 'refund.processed', 'refund.failed')


def handle_razorpay_webhook(raw_body, signature):
    """Razorpay webhooks: payment authorized / captured / failed, order paid, QR credited,
    refunds. Idempotent. Answers 400 only for a bad signature or body (Razorpay
    retries those); anything we understood is acknowledged even if it was refunded."""
    try:
        body_text = raw_body.decode('utf-8') if isinstance(raw_body, (bytes, bytearray)) else str(raw_body or '')
        payload_json = json.loads(body_text or '{}')
    except (UnicodeDecodeError, ValueError):
        raise ValidationError('Invalid webhook JSON payload')
    if not isinstance(payload_json, dict):
        raise ValidationError('Invalid webhook payload')

    event_name = payload_json.get('event')
    entities = payload_json.get('payload') or {}
    if not isinstance(entities, dict):
        raise ValidationError('Invalid webhook payload')

    def entity_of(name):
        value = (entities.get(name) or {}).get('entity') if isinstance(entities.get(name), dict) else None
        return value if isinstance(value, dict) else {}

    payment_entity = entity_of('payment')
    order_entity = entity_of('order')
    qr_entity = entity_of('qr_code')
    refund_entity = entity_of('refund')

    order_id = _clean(order_entity.get('id') or payment_entity.get('order_id'))
    qr_id = _clean(qr_entity.get('id'))
    payment_id = _clean(payment_entity.get('id') or refund_entity.get('payment_id'))

    registration = _find_webhook_registration(
        order_id, qr_id, payment_id,
        (payment_entity.get('notes'), order_entity.get('notes'), qr_entity.get('notes')),
    )
    if registration is None:
        env_wh_secret = _clean(app_settings.razorpay_webhook_secret)
        if env_wh_secret and not rzp.verify_webhook_signature(raw_body, signature, env_wh_secret):
            raise APIException('Invalid webhook signature.', 400)
        return {'handled': False, 'reason': 'registration_not_found'}

    settings = get_settings(registration.event.organization_id)
    _, _, webhook_secret = resolve_gateway_credentials(settings)
    if not webhook_secret:
        raise APIException('Webhook secret is not configured.', 400)
    if not rzp.verify_webhook_signature(raw_body, signature, webhook_secret):
        raise APIException('Invalid webhook signature.', 400)

    result = {'handled': True, 'event': event_name, 'registration_number': registration.registration_number}

    if event_name in WEBHOOK_REFUND_EVENTS:
        row = EventGatewayPayment.query.filter_by(payment_id=payment_id).first() if payment_id else None
        if row is not None and row.registration_id == registration.id:
            status = (_clean(refund_entity.get('status')) or '')[:20] or row.refund_status
            row.refund_id = row.refund_id or (_clean(refund_entity.get('id')) or '')[:64] or None
            row.refund_status = status
            if event_name == 'refund.processed' or status == 'processed':
                row.outcome = GW_REFUNDED
                row.refund_error = None
            elif event_name == 'refund.failed' or status == 'failed':
                row.outcome = GW_REFUND_FAILED
                row.refund_error = 'Razorpay could not complete the refund'
            db.session.commit()
            result['outcome'] = row.outcome
        else:
            result['handled'] = False
        return result

    if event_name not in WEBHOOK_PAYMENT_EVENTS or not payment_entity.get('id'):
        result['handled'] = False
        return result

    registration = _locked(registration)
    was_paid = registration.payment_status == PAY_PAID
    if not payment_entity.get('order_id') and order_id:
        payment_entity = {**payment_entity, 'order_id': order_id}
    row = _apply_payment(registration, payment_entity, 'WEBHOOK', qr_id=qr_id)
    result['outcome'] = row.outcome if row is not None else None
    result['settled'] = bool(not was_paid and registration.payment_status == PAY_PAID)
    return result


def sync_event_gateway_payments(event, limit=500):
    """The organiser's "check online payments" for one event: every registration with an
    open, recently released or still-refunding online payment, asked about now."""
    since = utc_now() - LATE_PAYMENT_WINDOW
    registrations = (
        EventRegistration.query
        .filter(EventRegistration.event_id == event.id,
                or_(EventRegistration.gateway_order_id.isnot(None), EventRegistration.gateway_qr_id.isnot(None)),
                or_(EventRegistration.payment_status.in_(PAYMENT_OPEN),
                    EventRegistration.updated_at >= since))
        .order_by(EventRegistration.updated_at.desc())
        .limit(limit)
        .all()
    )
    checked = settled = 0
    for registration in registrations:
        if not _needs_gateway_check(registration):
            continue
        checked += 1
        try:
            if sync_gateway_order(registration, force=True):
                settled += 1
        except Exception:
            db.session.rollback()
            logger.exception('Payment check failed for registration %s', registration.id)
    return {'checked': checked, 'settled': settled}


def reconcile_pending_payments(limit=200):
    """One pass of the background backup check (see event_payment_reconciler): every
    registration with an open or recently closed online payment is asked about,
    least recently checked first, more often while a payment is fresh."""
    now = utc_now()
    since = now - LATE_PAYMENT_WINDOW
    has_gateway = or_(EventRegistration.gateway_order_id.isnot(None), EventRegistration.gateway_qr_id.isnot(None))
    open_or_recent = or_(
        and_(EventRegistration.status == PENDING, EventRegistration.payment_status.in_(PAYMENT_OPEN)),
        and_(EventRegistration.status.in_((CANCELLED, REJECTED)), EventRegistration.payment_status.in_(PAYMENT_OPEN),
             EventRegistration.updated_at >= since),
    )
    pending_rows = (
        select(EventGatewayPayment.registration_id)
        .where(EventGatewayPayment.updated_at >= since,
               or_(and_(EventGatewayPayment.outcome == GW_PENDING,
                        EventGatewayPayment.status.in_(GW_OPEN_STATUSES)),
                   EventGatewayPayment.outcome.in_((GW_REFUND_PENDING, GW_REFUND_FAILED))))
    )
    candidates = (
        EventRegistration.query
        .filter(has_gateway, or_(open_or_recent, EventRegistration.id.in_(pending_rows)))
        .order_by(EventRegistration.updated_at.desc())
        .limit(limit)
        .all()
    )
    checked = settled = 0
    for registration in candidates:
        age = now - (registration.updated_at or now)
        due_soon = (registration.payment_due_at is not None
                    and registration.payment_due_at <= now + timedelta(minutes=5))
        interval = 0 if due_soon or age < timedelta(minutes=30) else (900 if age < timedelta(hours=6) else 3600)
        last = _last_sweep.get(registration.id)
        if last is not None and time.monotonic() - last < interval:
            continue
        _last_sweep[registration.id] = time.monotonic()
        try:
            checked += 1
            if sync_gateway_order(registration, force=True):
                settled += 1
        except Exception:
            db.session.rollback()
            logger.exception('Background payment check failed for registration %s', registration.id)
    for (event_id,) in (db.session.query(EventRegistration.event_id)
                        .filter(EventRegistration.status == PENDING, EventRegistration.payment_status == PAY_DUE,
                                EventRegistration.payment_due_at <= now)
                        .distinct()):
        expire_unpaid(event_id)
    if len(_last_sweep) > 10000:
        _last_sweep.clear()
    return {'checked': checked, 'settled': settled}


# --- Views -------------------------------------------------------------------

UPI_NOTE_MAX = 50  # UPI apps cut longer notes


def upi_link(settings, amount, note):
    """upi://pay link with payee, amount and a note the payee sees with the money."""
    params = [
        ('pa', settings.upi_id), ('pn', settings.payee_name), ('am', f'{amount / 100:.2f}'), ('cu', CURRENCY),
        ('tn', note[:UPI_NOTE_MAX]),
    ]
    return 'upi://pay?' + '&'.join(f'{k}={quote(str(v), safe="@.")}' for k, v in params)


def payment_note_text(registration):
    """The note on the UPI payment, so the organiser can match it: 'AH7K2M9 Tech Conference'."""
    note = registration.registration_number
    for word in re.sub(r'[^A-Za-z0-9 ]+', ' ', registration.event.title or '').split():
        if len(note) + 1 + len(word) > UPI_NOTE_MAX:
            break
        note = f'{note} {word}'
    return note


REFUND_OUTCOMES = (GW_REFUNDED, GW_REFUND_PENDING, GW_REFUND_FAILED)


def gateway_payment_to_dict(row, admin=False):
    """One gateway payment for the pass page (attendee) or the organiser (admin=True)."""
    data = {
        'payment_id': row.payment_id,
        'amount': rupees(row.amount),
        'status': row.status,
        'outcome': row.outcome,
        'method': row.method,
        'note': row.outcome_note,
        'refund_status': row.refund_status,
        'created_at': fmt_utc(row.created_at),
    }
    if row.outcome == GW_FAILED:
        data['error'] = failure_message(row)
    if admin:
        data.update({
            'order_id': row.order_id,
            'qr_id': row.qr_id,
            'bank_reference': row.bank_reference,
            'error_code': row.error_code,
            'error_description': row.error_description,
            'error_reason': row.error_reason,
            'error_source': row.error_source,
            'error_step': row.error_step,
            'refund_id': row.refund_id,
            'refund_error': row.refund_error,
            'source': row.source,
            'updated_at': fmt_utc(row.updated_at),
        })
    return data


def payment_to_dict(registration, admin=False):
    """The registration's payment for the pass page (and the organiser). None when free."""
    if registration.payment_status in (None, PAY_NONE):
        return None
    total = _total(registration)
    settings = get_settings(registration.event.organization_id)
    provider = active_provider(settings)
    if registration.payment_status == PAY_PAID and registration.payment_method in PAYMENT_PROVIDERS:
        provider = registration.payment_method
    elif registration.payment_status == PAY_SUBMITTED:
        provider = PROVIDER_UPI  # they sent a UPI reference: that is what the organiser checks
    rows = (_gateway_rows(registration)
            if registration.gateway_order_id or registration.gateway_qr_id or registration.gateway_payment_id
            else [])
    data = {
        'provider': provider,
        'status': registration.payment_status,
        'currency': CURRENCY,
        'unit_price': rupees(unit_price(registration)),
        'participant_count': registration.participant_count,
        'fee': rupees(registration.fee_amount),
        'tax': rupees(registration.tax_amount),
        'tax_rate': percent(registration.tax_rate_bp or 0),
        'total': rupees(total),
        'method': registration.payment_method,
        'reference': registration.payment_reference,
        'note': registration.payment_note,
        'due_at': fmt_utc(registration.payment_due_at) if registration.payment_status == PAY_DUE else None,
        'submitted_at': fmt_utc(registration.payment_submitted_at),
        'verified_at': fmt_utc(registration.payment_verified_at),
        'gstin': settings.gstin if settings and registration.tax_amount else None,
        'payee_name': settings.payee_name if settings else None,
        'over_upi_limit': total > UPI_SINGLE_PAYMENT_LIMIT,
        # Money the gateway took that couldn't be used: paid twice, wrong amount, too late
        'refunds': [gateway_payment_to_dict(r) for r in rows if r.outcome in REFUND_OUTCOMES],
    }
    if registration.payment_status in PAYMENT_OPEN and registration.status == PENDING and is_ready(settings):
        if provider == PROVIDER_RAZORPAY:
            key_id, _, _ = resolve_gateway_credentials(settings)
            last = rows[-1] if rows else None
            data['gateway'] = {
                'provider': PROVIDER_RAZORPAY,
                'key_id': key_id,
                'order_id': registration.gateway_order_id,
                'qr_image_url': registration.gateway_qr_url,
                'amount_paise': total,
                'currency': CURRENCY,
                'test_mode': bool(key_id and key_id.startswith('rzp_test_')),
                # An authorized payment being confirmed: don't pay again
                'processing': any(r.outcome == GW_PENDING and r.status == 'authorized' for r in rows),
                # Why the latest attempt failed, straight from Razorpay
                'last_failure': (gateway_payment_to_dict(last)
                                 if last is not None and last.outcome == GW_FAILED else None),
            }
            data['instructions'] = settings.instructions if settings else None
        else:
            note = payment_note_text(registration)
            data['upi'] = {
                'upi_id': settings.upi_id,
                'payee_name': settings.payee_name,
                'note': note,
                'link': upi_link(settings, total, note),
            }
            data['instructions'] = settings.instructions
    if admin:
        data['gateway_payments'] = [gateway_payment_to_dict(r, admin=True) for r in rows]
        data['gateway_order_id'] = registration.gateway_order_id
        data['gateway_qr_id'] = registration.gateway_qr_id
        if registration.payment_verified_by:
            from ..models import User
            user = db.session.get(User, registration.payment_verified_by)
            data['verified_by'] = user.username if user else None
    return data


def _audit(user_id, action, registration, extra=None):
    try:
        from .audit_service import AuditService
        AuditService.create_audit_log(
            user_id=user_id, action=action, entity_type='EventRegistration', entity_id=registration.id,
            new_values={
                'registration_number': registration.registration_number,
                'amount': rupees((registration.fee_amount or 0) + (registration.tax_amount or 0)),
                'reference': registration.payment_reference, **(extra or {}),
            },
            organization_id=registration.event.organization_id,
        )
    except Exception:  # auditing must never break the payment flow
        db.session.rollback()
