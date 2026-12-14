"""
Registrations: ONE service for public self-registration and organiser-assisted
registration, so validation, duplicate checks and capacity behave the same.

Capacity: places are counted in participants. PENDING and CONFIRMED
registrations hold places; REJECTED and CANCELLED free them. Creating or
growing a registration locks its registration-type row (SELECT ... FOR UPDATE)
so two requests can never both take the last places.
"""
import re

from sqlalchemy import func, or_

from ..extensions import db
from ..models.event import (
    ACTIVE_STATUSES, CANCELLED, COMPANY, CONFIRMED, EVENT_CANCELLED, GROUP, INDIVIDUAL, PAY_DUE, PAY_NONE, PAY_PAID,
    PAY_SUBMITTED, PAY_WAIVED, PAYMENT_OPEN, PENDING, PUBLISHED, REJECTED, EventCheckin, EventParticipant,
    EventRegistration, EventRegistrationType,
)
from ..utils.event_helpers import (
    EMAIL_RE, PHONE_CHARS_RE, fmt_local, fmt_utc, hash_token, new_access_token, new_registration_number,
    normalize_email, normalize_phone, qr_payload, to_local, utc_now,
)
from ..utils.exceptions import APIException, NotFoundError, ValidationError
from . import event_payment_service as pay_svc
from .event_service import merged_form_fields, registration_window

SOURCE_PUBLIC = 'PUBLIC'
SOURCE_ORGANIZER = 'ORGANIZER'
ID_TYPES = ('Aadhaar', 'PAN', 'Driving licence', 'Passport', 'Voter ID', 'Employee ID', 'Other')


def _invalid(errors, message='Please fix the highlighted fields'):
    return ValidationError(message, payload={'errors': errors})


def _text(value, limit):
    v = (value or '').strip() if isinstance(value, str) else ('' if value is None else str(value).strip())
    return v[:limit] if v else ''


def _check_email(value, key, errors, required):
    if not value:
        if required:
            errors[key] = 'Required'
        return None
    if len(value) > 255 or not EMAIL_RE.match(value):
        errors[key] = 'Enter a valid email address'
    return value


def _check_phone(value, key, errors, required):
    if not value:
        if required:
            errors[key] = 'Required'
        return None
    digits = re.sub(r'\D', '', value)
    if not PHONE_CHARS_RE.match(value) or not 7 <= len(digits) <= 15:
        errors[key] = 'Enter a valid phone number'
    return value


# --- Payload validation ------------------------------------------------------

def _validate_participant(raw, index, fields, errors):
    raw = raw if isinstance(raw, dict) else {}
    key = f'participants.{index}'
    p = {'id': raw.get('id')}

    name = _text(raw.get('full_name'), 150)
    if len(name) < 2:
        errors[f'{key}.full_name'] = 'Enter the full name'
    p['full_name'] = name

    p['email'] = _check_email(_text(raw.get('email'), 255), f'{key}.email', errors,
                              fields['email']['required']) if fields['email']['enabled'] else None
    p['phone'] = _check_phone(_text(raw.get('phone'), 32), f'{key}.phone', errors,
                              fields['phone']['required']) if fields['phone']['enabled'] else None

    p['designation'] = None
    if fields['designation']['enabled']:
        p['designation'] = _text(raw.get('designation'), 150) or None
        if fields['designation']['required'] and not p['designation']:
            errors[f'{key}.designation'] = 'Required'

    extra = {}
    for field, limit in (('organization', 200), ('city', 100)):
        if fields[field]['enabled']:
            value = _text(raw.get(field), limit)
            if fields[field]['required'] and not value:
                errors[f'{key}.{field}'] = 'Required'
            if value:
                extra[field] = value
    if fields['id_number']['enabled']:
        id_type = _text(raw.get('id_type'), 40)
        # Only ever keep the last 4 characters of an ID number
        last4 = re.sub(r'[^A-Za-z0-9]', '', str(raw.get('id_last4') or ''))[-4:].upper()
        if fields['id_number']['required'] and (not id_type or len(last4) != 4):
            errors[f'{key}.id_number'] = 'Choose the ID type and enter its last 4 characters'
        elif id_type and id_type not in ID_TYPES:
            errors[f'{key}.id_number'] = 'Choose an ID type from the list'
        elif last4 and len(last4) != 4:
            errors[f'{key}.id_number'] = 'Enter exactly the last 4 characters'
        if id_type:
            extra['id_type'] = id_type
        if last4:
            extra['id_last4'] = last4
    p['extra'] = extra or None
    p['email_normalized'] = normalize_email(p['email'])
    p['phone_normalized'] = normalize_phone(p['phone'])
    return p


def validate_payload(event, rtype, payload):
    """Cleaned contact + participants for this registration type, or ValidationError."""
    payload = payload if isinstance(payload, dict) else {}
    fields = merged_form_fields(event.form_fields)
    errors = {}
    raw_people = payload.get('participants')
    if not isinstance(raw_people, list) or not raw_people:
        raise _invalid({'participants': 'Add at least one participant'})

    if rtype.kind == INDIVIDUAL:
        raw_people = raw_people[:1]
    elif not rtype.min_participants <= len(raw_people) <= rtype.max_participants_per_registration:
        if rtype.min_participants == rtype.max_participants_per_registration:
            errors['participants'] = f'{rtype.name} needs exactly {rtype.min_participants} participants'
        else:
            errors['participants'] = (
                f'{rtype.name} needs {rtype.min_participants} to {rtype.max_participants_per_registration} participants'
            )

    people = [_validate_participant(raw, i, fields, errors) for i, raw in enumerate(raw_people)]

    if rtype.kind == INDIVIDUAL:
        first = people[0]
        contact = {
            'contact_name': first['full_name'], 'contact_email': first['email'], 'contact_phone': first['phone'],
            'company_name': None,
        }
        if not first['email'] and not first['phone']:
            errors['participants.0.phone'] = 'Enter a phone number or email so the organiser can reach you'
    else:
        label = 'company' if rtype.kind == COMPANY else 'group'
        company = _text(payload.get('company_name'), 200)
        if len(company) < 2:
            errors['company_name'] = f'Enter the {label} name'
        contact_name = _text(payload.get('contact_name'), 150)
        if len(contact_name) < 2:
            errors['contact_name'] = 'Enter the coordinator’s name'
        contact = {
            'contact_name': contact_name,
            'contact_email': _check_email(_text(payload.get('contact_email'), 255), 'contact_email', errors, False),
            'contact_phone': _check_phone(_text(payload.get('contact_phone'), 32), 'contact_phone', errors, True),
            'company_name': company,
        }
    if errors:
        raise _invalid(errors)
    return contact, people


# --- Duplicates and capacity -------------------------------------------------

def find_duplicates(event_id, people, exclude_registration_id=None):
    emails = {p['email_normalized'] for p in people if p.get('email_normalized')}
    phones = {p['phone_normalized'] for p in people if p.get('phone_normalized')}
    if not emails and not phones:
        return []
    conditions = []
    if emails:
        conditions.append(EventParticipant.email_normalized.in_(emails))
    if phones:
        conditions.append(EventParticipant.phone_normalized.in_(phones))
    query = (
        db.session.query(EventParticipant, EventRegistration)
        .join(EventRegistration, EventRegistration.id == EventParticipant.registration_id)
        .filter(EventParticipant.event_id == event_id, EventRegistration.status.in_(ACTIVE_STATUSES), or_(*conditions))
    )
    if exclude_registration_id:
        query = query.filter(EventRegistration.id != exclude_registration_id)
    out = []
    for participant, registration in query.limit(20).all():
        matched = 'email' if participant.email_normalized in emails else 'phone'
        out.append({
            'registration_id': registration.id,
            'registration_number': registration.registration_number,
            'status': registration.status,
            'participant_name': participant.full_name,
            'company_name': registration.company_name,
            'matched_on': matched,
            'value': participant.email if matched == 'email' else participant.phone,
        })
    return out


def _lock_type(event, type_id):
    rtype = (
        EventRegistrationType.query.filter_by(id=type_id, event_id=event.id)
        .with_for_update()
        .first()
    )
    if not rtype:
        raise _invalid({'registration_type_id': 'Choose a registration type'})
    return rtype


def _reserved(rtype_id, exclude_registration_id=None):
    query = db.session.query(func.coalesce(func.sum(EventRegistration.participant_count), 0)).filter(
        EventRegistration.registration_type_id == rtype_id, EventRegistration.status.in_(ACTIVE_STATUSES),
    )
    if exclude_registration_id:
        query = query.filter(EventRegistration.id != exclude_registration_id)
    return int(query.scalar() or 0)


def _check_capacity(rtype, needed, allow_over_capacity, exclude_registration_id=None):
    """Returns True when the registration goes over capacity by organiser override."""
    if rtype.capacity is None:
        return False
    reserved = _reserved(rtype.id, exclude_registration_id)
    if reserved + needed <= rtype.capacity:
        return False
    if allow_over_capacity:
        return True
    left = max(rtype.capacity - reserved, 0)
    message = (
        f'{rtype.name} is full.' if left == 0
        else f'Only {left} place{"s" if left != 1 else ""} left for {rtype.name}.'
    )
    raise APIException(message, 409, payload={'error_code': 'CAPACITY_FULL', 'available': left})


def _set_participants(registration, people):
    """Update participants in place (check-ins stay linked to the same people)."""
    current = {p.id: p for p in registration.participants}
    keep = set()
    for position, data in enumerate(people):
        row = current.get(data.get('id')) if data.get('id') else None
        if row is None:
            row = EventParticipant(event_id=registration.event_id)
            registration.participants.append(row)
        else:
            keep.add(row.id)
        row.position = position
        for field in ('full_name', 'email', 'phone', 'designation', 'email_normalized', 'phone_normalized', 'extra'):
            setattr(row, field, data.get(field))
    for pid, row in current.items():
        if pid not in keep:
            if EventCheckin.query.filter_by(participant_id=pid).first():
                raise _invalid({'participants': f'{row.full_name} has already checked in and can’t be removed'})
            registration.participants.remove(row)
    registration.participant_count = len(people)


def _new_number(event_id):
    for _ in range(20):
        number = new_registration_number()
        if not EventRegistration.query.filter_by(event_id=event_id, registration_number=number).first():
            return number
    raise APIException('Could not create a registration number, please try again', 500)


# --- Create ------------------------------------------------------------------

def create_registration(event, payload, source, user_id=None, allow_over_capacity=False, confirm_duplicates=False):
    """
    Returns (registration, access_token). The token is only ever shown once:
    only its hash is stored.
    """
    payload = payload if isinstance(payload, dict) else {}
    if event.status == EVENT_CANCELLED:
        raise APIException('This event has been cancelled.', 409)
    if source == SOURCE_PUBLIC:
        state, message = registration_window(event)
        if state != 'open':
            raise APIException(message or 'Registration is closed.', 409, payload={'error_code': 'REGISTRATION_CLOSED'})
    elif event.end_at <= utc_now():
        raise APIException('This event has ended.', 409)

    pay_svc.expire_unpaid(event.id)  # unpaid places that ran out of time are free again
    rtype = _lock_type(event, payload.get('registration_type_id'))
    if not rtype.is_active:
        raise _invalid({'registration_type_id': 'This registration type is closed'})
    contact, people = validate_payload(event, rtype, payload)
    # Paid types: amounts, and whether payment is already settled (organiser: paid offline / free)
    payment, settled = pay_svc.prepare(event, rtype, len(people), source, payload, user_id)

    duplicates = find_duplicates(event.id, people)
    if duplicates and source == SOURCE_ORGANIZER and not confirm_duplicates:
        db.session.rollback()  # release the type lock while the organiser decides
        raise APIException(
            'Some of these people may already be registered.', 409,
            payload={'error_code': 'DUPLICATE_WARNING', 'duplicates': duplicates},
        )

    over = _check_capacity(rtype, len(people), allow_over_capacity and source == SOURCE_ORGANIZER)

    token, token_hash = new_access_token()
    now = utc_now()
    # Organiser-added: confirmed unless the attendee still has to pay by UPI.
    # Public: a paid type waits for the payment, a free one for approval if the type needs it.
    if source == SOURCE_ORGANIZER:
        confirmed = settled
    else:
        confirmed = settled and payment['payment_status'] == PAY_NONE and not rtype.requires_approval
    registration = EventRegistration(
        event_id=event.id,
        registration_type_id=rtype.id,
        registration_number=_new_number(event.id),
        status=CONFIRMED if confirmed else PENDING,
        registration_source=source,
        access_token_hash=token_hash,
        over_capacity=over,
        possible_duplicate=bool(duplicates),
        created_by=user_id,
        approved_by=user_id if confirmed and source == SOURCE_ORGANIZER else None,
        approved_at=now if confirmed else None,
        **contact,
        **payment,
    )
    db.session.add(registration)
    _set_participants(registration, people)
    db.session.commit()

    if over:
        _audit(user_id, 'event_registration_over_capacity', registration, {'type': rtype.name, 'participants': len(people)})
    return registration, token


def update_registration(event, registration, payload, user_id=None, allow_over_capacity=False, confirm_duplicates=False):
    """Organiser edits contact details and participants (type stays the same)."""
    if registration.status not in ACTIVE_STATUSES:
        raise APIException('Only pending or confirmed registrations can be edited.', 409)
    rtype = _lock_type(event, registration.registration_type_id)
    contact, people = validate_payload(event, rtype, payload)

    duplicates = find_duplicates(event.id, people, exclude_registration_id=registration.id)
    if duplicates and not confirm_duplicates:
        db.session.rollback()
        raise APIException(
            'Some of these people may already be registered.', 409,
            payload={'error_code': 'DUPLICATE_WARNING', 'duplicates': duplicates},
        )
    if len(people) != registration.participant_count and registration.payment_status in (PAY_SUBMITTED, PAY_PAID):
        db.session.rollback()
        raise _invalid({'participants': 'The number of people can’t change after payment. '
                                        'Cancel this registration and add a new one instead.'})
    over = False
    if len(people) > registration.participant_count:
        over = _check_capacity(rtype, len(people), allow_over_capacity, exclude_registration_id=registration.id)
    if registration.payment_status in (PAY_DUE, PAY_WAIVED) and len(people) != registration.participant_count:
        # Same per-person price and GST rate as when they registered
        pay_svc.set_amounts(registration, pay_svc.unit_price(registration), len(people), registration.tax_rate_bp)

    for field, value in contact.items():
        setattr(registration, field, value)
    _set_participants(registration, people)
    registration.over_capacity = registration.over_capacity or over
    registration.possible_duplicate = bool(duplicates)
    db.session.commit()
    if over:
        _audit(user_id, 'event_registration_over_capacity', registration, {'type': rtype.name, 'participants': len(people)})
    return registration


# --- Status changes ----------------------------------------------------------

def approve(registration, user_id):
    if registration.status != PENDING:
        raise APIException('Only pending registrations can be approved.', 409)
    if registration.payment_status in PAYMENT_OPEN:
        raise APIException('This registration hasn’t been paid for yet. Confirm the payment instead.', 409)
    registration.status = CONFIRMED
    registration.approved_by = user_id
    registration.approved_at = utc_now()
    db.session.commit()
    return registration


def reject(registration, user_id, reason=None):
    if registration.status != PENDING:
        raise APIException('Only pending registrations can be rejected.', 409)
    registration.status = REJECTED
    registration.rejected_reason = (reason or '').strip()[:1000] or None
    registration.approved_by = user_id
    registration.approved_at = utc_now()
    db.session.commit()
    pay_svc.gateway_registration_closed(registration)  # its payment QR stops taking money
    return registration


def cancel(registration, user_id=None, reason=None):
    if registration.status not in ACTIVE_STATUSES:
        raise APIException('This registration is already closed.', 409)
    registration.status = CANCELLED
    registration.cancelled_at = utc_now()
    registration.cancelled_by = user_id
    registration.cancel_reason = (reason or '').strip()[:1000] or None
    db.session.commit()
    pay_svc.gateway_registration_closed(registration)  # its payment QR stops taking money
    return registration


def new_pass_link(registration):
    token, token_hash = new_access_token()
    registration.access_token_hash = token_hash
    db.session.commit()
    return token


def reissue_qr(registration):
    registration.qr_version = (registration.qr_version or 1) + 1
    db.session.commit()
    return registration


# --- Pass (public, by token) -------------------------------------------------

def registration_by_token(token):
    registration = EventRegistration.query.filter_by(access_token_hash=hash_token(token)).first() if token else None
    if not registration:
        raise NotFoundError('Pass')
    return registration


def attendee_can_cancel(registration):
    event = registration.event
    if registration.status not in ACTIVE_STATUSES or event.status == EVENT_CANCELLED:
        return False
    if registration.payment_status in (PAY_SUBMITTED, PAY_PAID):
        return False  # money has moved: refunds go through the organiser
    if not event.allow_attendee_cancellation or utc_now() >= event.start_at:
        return False
    return not EventCheckin.query.filter_by(registration_id=registration.id).first()


def attendee_cancel(registration):
    if not attendee_can_cancel(registration):
        if registration.payment_status in (PAY_SUBMITTED, PAY_PAID):
            raise APIException('A paid registration can’t be cancelled online. Please contact the organiser.', 409)
        raise APIException('This registration can no longer be cancelled online. Please contact the organiser.', 409)
    return cancel(registration, user_id=None, reason='Cancelled by attendee')


def awaiting_payment(registration):
    return registration.status == PENDING and registration.payment_status in PAYMENT_OPEN


def qr_for(registration):
    """The QR text, only while the pass is usable."""
    if registration.status == CONFIRMED and registration.event.status == PUBLISHED:
        return qr_payload(registration)
    return None


def pass_to_dict(registration):
    from . import event_branding_service as branding_svc
    from .event_pass.view import PassView, person_detail, build_instructions, resolve_category

    event = registration.event
    tz = event.timezone
    rtype = registration.registration_type
    category = resolve_category(rtype)
    local_start, local_end = to_local(event.start_at, tz), to_local(event.end_at, tz)
    awaiting_pay = awaiting_payment(registration)
    # Same entry instructions as the PDF, from the same rules
    instructions = build_instructions(
        PassView(event_title=event.title, registration_number=registration.registration_number,
                 status=registration.status, participant_count=registration.participant_count or 1,
                 payment_pending=awaiting_pay),
        branding_svc.pass_settings_to_dict(event)['entry_instructions'],
        bool(local_start and local_end and local_start.date() != local_end.date()),
    )
    return {
        'registration_number': registration.registration_number,
        'status': registration.status,
        'awaiting_payment': awaiting_pay,
        'awaiting_approval': registration.status == PENDING and not awaiting_pay,
        'requires_approval': bool(rtype.requires_approval),
        'qr': qr_for(registration),
        'can_cancel': attendee_can_cancel(registration),
        'registration_type': rtype.name,
        'kind': rtype.kind,
        'pass_category': category,
        'access_areas': list(rtype.access_areas or []),
        'instructions': instructions,
        'support': branding_svc.support_contacts(event),
        'branding': branding_svc.public_branding(event),
        'company_name': registration.company_name,
        'contact_name': registration.contact_name,
        'participant_count': registration.participant_count,
        'participants': [p.full_name for p in registration.participants],
        # 'Designation · Organisation' of a one-person registration, as printed on the PDF
        'attendee_detail': (person_detail(registration.participants[0])
                            if registration.participant_count == 1 and registration.participants else None),
        'rejected_reason': registration.rejected_reason if registration.status == REJECTED else None,
        'cancel_reason': registration.cancel_reason if registration.status == CANCELLED else None,
        'payment': pay_svc.payment_to_dict(registration),
        # The PDF has no QR until the payment is confirmed, so it isn't offered before
        'pdf_available': not awaiting_pay,
        'created_at': fmt_utc(registration.created_at),
        'event': {
            'title': event.title,
            'slug': event.slug,
            'venue': event.venue,
            'timezone': tz,
            'start_at': fmt_local(event.start_at, tz),
            'end_at': fmt_local(event.end_at, tz),
            'status': event.status,
            'organization_name': event.organization.name if event.organization else None,
            'category_name': event.category.name if event.category else None,
            'banner_url': branding_svc.banner_url(event),
        },
    }


# --- Organiser views ---------------------------------------------------------

def _checkin_counts(registration_ids):
    if not registration_ids:
        return {}
    rows = (
        db.session.query(EventCheckin.registration_id, func.count(func.distinct(EventCheckin.participant_id)))
        .filter(EventCheckin.registration_id.in_(registration_ids))
        .group_by(EventCheckin.registration_id)
        .all()
    )
    return {rid: int(n) for rid, n in rows}


def registration_summary(registration, checked_in=0):
    return {
        'id': registration.id,
        'registration_number': registration.registration_number,
        'status': registration.status,
        'registration_type_id': registration.registration_type_id,
        'registration_type': registration.registration_type.name if registration.registration_type else None,
        'kind': registration.registration_type.kind if registration.registration_type else None,
        'contact_name': registration.contact_name,
        'contact_email': registration.contact_email,
        'contact_phone': registration.contact_phone,
        'company_name': registration.company_name,
        'participant_count': registration.participant_count,
        'checked_in_count': checked_in,
        'registration_source': registration.registration_source,
        'over_capacity': registration.over_capacity,
        'possible_duplicate': registration.possible_duplicate,
        'payment_status': registration.payment_status or PAY_NONE,
        'amount_total': pay_svc.rupees((registration.fee_amount or 0) + (registration.tax_amount or 0)),
        'payment_reference': registration.payment_reference,
        'created_at': fmt_utc(registration.created_at),
    }


def registration_detail(registration):
    event = registration.event
    tz = event.timezone
    participants = []
    checked = 0
    for p in registration.participants:
        checkins = [
            {
                'date': c.check_in_date.isoformat(),
                'time': fmt_local(c.checked_in_at, tz),
                'by': c.checked_in_by_user.username if c.checked_in_by_user else None,
            }
            for c in p.checkins
        ]
        checked += 1 if checkins else 0
        participants.append({
            'id': p.id,
            'full_name': p.full_name,
            'email': p.email,
            'phone': p.phone,
            'designation': p.designation,
            **(p.extra or {}),
            'checkins': checkins,
        })
    data = registration_summary(registration, checked)
    data.update({
        'participants': participants,
        'pass': pass_to_dict(registration),  # the pass exactly as the attendee sees it
        'qr': qr_for(registration),
        'qr_version': registration.qr_version,
        'rejected_reason': registration.rejected_reason,
        'cancel_reason': registration.cancel_reason,
        'cancelled_at': fmt_utc(registration.cancelled_at),
        'approved_at': fmt_utc(registration.approved_at),
        'payment': pay_svc.payment_to_dict(registration, admin=True),
        'duplicates': find_duplicates(
            event.id,
            [{'email_normalized': p.email_normalized, 'phone_normalized': p.phone_normalized} for p in registration.participants],
            exclude_registration_id=registration.id,
        ) if registration.possible_duplicate else [],
    })
    return data


PAYMENT_FILTERS = {
    'to_verify': (PAY_SUBMITTED,),
    'due': (PAY_DUE,),
    'paid': (PAY_PAID,),
    'waived': (PAY_WAIVED,),
}


def list_registrations(event, status=None, type_id=None, search=None, duplicate=False, checkin=None, page=1,
                       per_page=25, payment=None):
    checked_sub = (
        db.session.query(
            EventCheckin.registration_id.label('rid'),
            func.count(func.distinct(EventCheckin.participant_id)).label('n'),
        )
        .filter(EventCheckin.event_id == event.id)
        .group_by(EventCheckin.registration_id)
        .subquery()
    )
    checked = func.coalesce(checked_sub.c.n, 0)
    query = (
        db.session.query(EventRegistration, checked)
        .outerjoin(checked_sub, checked_sub.c.rid == EventRegistration.id)
        .filter(EventRegistration.event_id == event.id)
    )
    if status in (PENDING, CONFIRMED, REJECTED, CANCELLED):
        query = query.filter(EventRegistration.status == status)
    elif status == 'ACTIVE':
        query = query.filter(EventRegistration.status.in_(ACTIVE_STATUSES))
    if type_id:
        query = query.filter(EventRegistration.registration_type_id == type_id)
    if payment in PAYMENT_FILTERS:
        query = query.filter(EventRegistration.payment_status.in_(PAYMENT_FILTERS[payment]))
    if duplicate:
        query = query.filter(EventRegistration.possible_duplicate.is_(True), EventRegistration.status.in_(ACTIVE_STATUSES))
    if checkin == 'none':
        query = query.filter(checked == 0)
    elif checkin == 'partial':
        query = query.filter(checked > 0, checked < EventRegistration.participant_count)
    elif checkin == 'all':
        query = query.filter(checked >= EventRegistration.participant_count)
    if search:
        like = f'%{search.strip()}%'
        people = db.session.query(EventParticipant.registration_id).filter(
            EventParticipant.event_id == event.id,
            or_(EventParticipant.full_name.ilike(like), EventParticipant.email.ilike(like), EventParticipant.phone.ilike(like)),
        )
        conditions = [
            EventRegistration.registration_number.ilike(like),
            EventRegistration.contact_name.ilike(like),
            EventRegistration.company_name.ilike(like),
            EventRegistration.contact_phone.ilike(like),
            EventRegistration.contact_email.ilike(like),
            EventRegistration.payment_reference.ilike(like),
            EventRegistration.id.in_(people),
        ]
        normalized_utr = pay_svc.normalize_utr(search)
        if pay_svc.UTR_RE.match(normalized_utr):
            conditions.append(EventRegistration.payment_reference == normalized_utr)
        query = query.filter(or_(*conditions))
    total = query.count()
    per_page = min(max(per_page, 1), 100)
    page = max(page, 1)
    rows = query.order_by(EventRegistration.created_at.desc()).offset((page - 1) * per_page).limit(per_page).all()
    return [registration_summary(r, int(n)) for r, n in rows], total


def get_registration(event, registration_id):
    registration = EventRegistration.query.filter_by(id=registration_id, event_id=event.id).first()
    if not registration:
        raise NotFoundError('Registration')
    return registration


def _audit(user_id, action, registration, details):
    try:
        from .audit_service import AuditService
        AuditService.create_audit_log(
            user_id=user_id, action=action, entity_type='EventRegistration', entity_id=registration.id,
            new_values={'registration_number': registration.registration_number, **details},
            organization_id=registration.event.organization_id,
        )
    except Exception:  # auditing must never break registration
        db.session.rollback()
