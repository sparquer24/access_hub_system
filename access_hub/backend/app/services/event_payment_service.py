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
"""
import re
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.parse import quote

from ..extensions import db
from ..models.event import (
    CANCELLED, CONFIRMED, EVENT_CANCELLED, PAY_DUE, PAY_NONE, PAY_OFFLINE, PAY_PAID, PAY_SUBMITTED, PAY_UPI,
    PAY_WAIVED, PAYMENT_OPEN, PENDING, REJECTED, Event, EventPaymentSettings, EventRegistration,
)
from ..utils.event_helpers import fmt_utc, utc_now
from ..utils.exceptions import APIException, ValidationError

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

# How an organiser-added registration of a paid type is paid
MODE_PAID = 'paid'        # already paid offline: cash, bank transfer, cheque
MODE_WAIVED = 'waived'    # free of charge for this person
MODE_UPI = 'upi'          # the attendee pays by UPI from their pass link
ORGANIZER_MODES = (MODE_PAID, MODE_WAIVED, MODE_UPI)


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


def is_ready(settings):
    """Can attendees pay this organisation by UPI?"""
    return bool(settings and settings.upi_id and settings.payee_name)


def settings_to_dict(organization_id, settings=None):
    settings = settings if settings is not None else get_settings(organization_id)
    return {
        'upi_id': settings.upi_id if settings else None,
        'payee_name': settings.payee_name if settings else None,
        'gst_rate': percent(gst_rate_bp(settings)),
        'gstin': settings.gstin if settings else None,
        'instructions': settings.instructions if settings else None,
        'ready': is_ready(settings),
        'currency': CURRENCY,
    }


def update_settings(organization_id, payload):
    """payload: upi_id, payee_name, gst_rate (percent), gstin, instructions. An empty
    UPI ID switches payments off (paid types then can't take registrations)."""
    payload = payload if isinstance(payload, dict) else {}
    settings = get_settings(organization_id) or EventPaymentSettings(organization_id=organization_id)
    errors = {}

    upi_id = str(payload.get('upi_id', settings.upi_id) or '').strip()
    if upi_id and not UPI_ID_RE.match(upi_id):
        errors['upi_id'] = 'Enter a UPI ID like yourname@okaxis'
    payee = ' '.join(str(payload.get('payee_name', settings.payee_name) or '').split())
    if upi_id and not 2 <= len(payee) <= 100:
        errors['payee_name'] = 'Enter the name on this UPI account (2 to 100 characters)'

    rate_bp = gst_rate_bp(settings)
    if 'gst_rate' in payload:
        rate_bp = parse_rupees(payload.get('gst_rate'), 'gst_rate', errors, maximum=MAX_GST_BP)
        if 'gst_rate' in errors:
            errors['gst_rate'] = f'Enter a GST rate from 0 to {percent(MAX_GST_BP)} percent'
    gstin = str(payload.get('gstin', settings.gstin) or '').strip().upper()
    if gstin and not GSTIN_RE.match(gstin):
        errors['gstin'] = 'Enter a valid 15-character GSTIN, like 36AABCS1429B1ZB'
    elif upi_id and rate_bp > 0 and not gstin:
        errors['gstin'] = 'Enter your GSTIN to charge GST, or set GST to 0'

    instructions = str(payload.get('instructions', settings.instructions) or '').strip()
    if len(instructions) > 1000:
        errors['instructions'] = 'Use at most 1000 characters'

    if errors:
        raise _invalid(errors)
    settings.upi_id = upi_id or None
    settings.payee_name = payee or None
    settings.gst_rate_bp = rate_bp
    settings.gstin = gstin or None
    settings.instructions = instructions or None
    db.session.add(settings)
    db.session.commit()
    return settings


def event_payment_info(event):
    """What the event page needs to show prices: currency, GST rate, payments on?"""
    settings = get_settings(event.organization_id)
    return {'currency': CURRENCY, 'gst_rate': percent(gst_rate_bp(settings)), 'ready': is_ready(settings)}


# --- New registrations -------------------------------------------------------

def set_amounts(registration, unit_price, participants, rate_bp):
    registration.fee_amount = unit_price * participants
    registration.tax_rate_bp = rate_bp
    registration.tax_amount = tax_on(registration.fee_amount, rate_bp)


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
    Cheap and idempotent: called before anything counts places."""
    now = utc_now()
    count = (
        EventRegistration.query.filter(
            EventRegistration.event_id == event_id,
            EventRegistration.status == PENDING,
            EventRegistration.payment_status == PAY_DUE,
            EventRegistration.payment_due_at.isnot(None),
            EventRegistration.payment_due_at <= now,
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
    clash = (
        EventRegistration.query.join(Event, Event.id == EventRegistration.event_id)
        .filter(
            Event.organization_id == event.organization_id,
            EventRegistration.payment_reference == utr,
            EventRegistration.id != registration.id,
            EventRegistration.status.notin_((CANCELLED, REJECTED)),
        )
        .first()
    )
    if clash:
        raise _invalid({'reference': 'This UPI reference is already used for another registration. '
                                     'Check the number in your UPI app.'})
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
    if registration.payment_status == PAY_DUE:
        # Paid without sending the reference online: a UTR typed here was still UPI
        registration.payment_method = PAY_UPI if UTR_RE.match(normalize_utr(reference)) else PAY_OFFLINE
        registration.payment_reference = reference or None
    elif reference:
        registration.payment_reference = reference
    now = utc_now()
    registration.payment_status = PAY_PAID
    registration.payment_verified_at = now
    registration.payment_verified_by = user_id
    registration.payment_note = None
    registration.payment_due_at = None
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


def payment_to_dict(registration, admin=False):
    """The registration's payment for the pass page (and the organiser). None when free."""
    if registration.payment_status in (None, PAY_NONE):
        return None
    total = (registration.fee_amount or 0) + (registration.tax_amount or 0)
    settings = get_settings(registration.event.organization_id)
    data = {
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
    }
    if registration.payment_status in PAYMENT_OPEN and registration.status == PENDING and is_ready(settings):
        note = payment_note_text(registration)
        data['upi'] = {
            'upi_id': settings.upi_id,
            'payee_name': settings.payee_name,
            'note': note,
            'link': upi_link(settings, total, note),
        }
        data['instructions'] = settings.instructions
    if admin and registration.payment_verified_by:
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
