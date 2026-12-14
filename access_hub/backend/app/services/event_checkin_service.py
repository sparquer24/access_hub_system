"""
QR check-in and event reports.

One scan opens the registration's participant list; the operator ticks who has
arrived. A person checks in once per event day (unique participant + date), so
repeat scans show who is already in and when.
"""
from datetime import timedelta

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models.event import (
    ACTIVE_STATUSES, CANCELLED, CONFIRMED, EVENT_CANCELLED, PAY_DUE, PAY_PAID, PAY_SUBMITTED, PAYMENT_OPEN, PENDING,
    PUBLISHED, REJECTED, Event, EventCheckin, EventParticipant, EventRegistration,
)
from ..utils.event_helpers import (
    PERSON_QR_PREFIX, fmt_local, fmt_utc, is_qr_text, normalize_registration_number, parse_person_qr, parse_qr,
    to_local, utc_now,
)
from ..utils.exceptions import APIException, NotFoundError
from . import event_payment_service as pay_svc
from .event_service import CHECKIN_OPENS_BEFORE, checkin_window, event_state, type_usage

STATUS_MESSAGES = {
    PENDING: 'This registration is waiting for approval. It can’t be checked in yet.',
    REJECTED: 'This registration was rejected.',
    CANCELLED: 'This registration was cancelled.',
}
UNPAID_MESSAGE = 'The payment for this registration hasn’t been confirmed yet. It can’t be checked in.'
PAYMENT_LABELS = {'NONE': 'Free', 'DUE': 'Unpaid', 'SUBMITTED': 'To verify', 'PAID': 'Paid', 'WAIVED': 'Free of charge'}


def status_message(registration):
    if registration.status == PENDING and registration.payment_status in PAYMENT_OPEN:
        return UNPAID_MESSAGE
    return STATUS_MESSAGES.get(registration.status)


def event_today(event):
    return to_local(utc_now(), event.timezone).date()


def events_for_checkin(organization_id):
    """Published events that haven't ended, soonest first, with whether check-in is open now."""
    now = utc_now()
    events = (
        Event.query.filter(Event.organization_id == organization_id, Event.status == PUBLISHED, Event.end_at > now)
        .order_by(Event.start_at.asc())
        .all()
    )
    out = []
    for e in events:
        is_open, message = checkin_window(e, now)
        out.append({
            'id': e.id,
            'title': e.title,
            'venue': e.venue,
            'timezone': e.timezone,
            'start_at': fmt_local(e.start_at, e.timezone),
            'end_at': fmt_local(e.end_at, e.timezone),
            'checkin_open': is_open,
            'checkin_message': message,
        })
    return out


def checkin_overview(event):
    is_open, message = checkin_window(event)
    today = event_today(event)
    confirmed_people = int(
        db.session.query(func.coalesce(func.sum(EventRegistration.participant_count), 0))
        .filter(EventRegistration.event_id == event.id, EventRegistration.status == CONFIRMED)
        .scalar() or 0
    )
    today_count = EventCheckin.query.filter_by(event_id=event.id, check_in_date=today).count()
    return {
        'id': event.id,
        'title': event.title,
        'venue': event.venue,
        'timezone': event.timezone,
        'start_at': fmt_local(event.start_at, event.timezone),
        'end_at': fmt_local(event.end_at, event.timezone),
        'state': event_state(event),
        'checkin_open': is_open,
        'checkin_message': message,
        'today': today.isoformat(),
        'confirmed_participants': confirmed_people,
        'checked_in_today': today_count,
    }


def _participants_state(registration, today, tz):
    out = []
    for p in registration.participants:
        today_row = next((c for c in p.checkins if c.check_in_date == today), None)
        out.append({
            'id': p.id,
            'full_name': p.full_name,
            'designation': p.designation,
            'phone': p.phone,
            'checked_in_today': today_row is not None,
            'checked_in_at': fmt_local(today_row.checked_in_at, tz) if today_row else None,
            'checked_in_by': (today_row.checked_in_by_user.username if today_row and today_row.checked_in_by_user else None),
            'days_checked_in': len(p.checkins),
        })
    return out


def _result(event, registration, valid, reason=None, message=None):
    tz = event.timezone
    today = event_today(event)
    data = {'valid': valid, 'reason': reason, 'message': message, 'registration': None}
    if registration is not None and registration.event_id == event.id:
        participants = _participants_state(registration, today, tz)
        data['registration'] = {
            'id': registration.id,
            'registration_number': registration.registration_number,
            'status': registration.status,
            'registration_type': registration.registration_type.name,
            'kind': registration.registration_type.kind,
            'company_name': registration.company_name,
            'contact_name': registration.contact_name,
            'contact_phone': registration.contact_phone,
            'participant_count': registration.participant_count,
            'checked_in_today': sum(1 for p in participants if p['checked_in_today']),
            'participants': participants,
        }
    return data


def lookup(event, code):
    """Find a registration by QR text or registration number, and say whether it can check in."""
    code = (code or '').strip()
    if not code:
        return _result(event, None, False, 'EMPTY', 'Scan a QR code or type a registration number.')

    registration = None
    person = None
    if is_qr_text(code) and code.upper().startswith(PERSON_QR_PREFIX + '.'):
        # A personal QR from a group pass: same checks, then point at that person
        parsed = parse_person_qr(code)
        if not parsed:
            return _result(event, None, False, 'INVALID_QR', 'This QR code is not a valid AccessHub event pass.')
        participant_id, version = parsed
        person = db.session.get(EventParticipant, participant_id)
        registration = person.registration if person else None
        if registration is None:
            return _result(event, None, False, 'NOT_FOUND', 'No registration found for this pass.')
        if registration.event_id != event.id:
            other = registration.event
            return _result(event, None, False, 'WRONG_EVENT',
                           f'This pass is for a different event: {other.title if other else "unknown"}.')
        if version != registration.qr_version:
            return _result(event, registration, False, 'QR_REPLACED',
                           'This QR code has been replaced by a newer one. Ask for the latest pass.')
    elif is_qr_text(code):
        parsed = parse_qr(code)
        if not parsed:
            return _result(event, None, False, 'INVALID_QR', 'This QR code is not a valid AccessHub event pass.')
        registration_id, version = parsed
        registration = db.session.get(EventRegistration, registration_id)
        if registration is None:
            return _result(event, None, False, 'NOT_FOUND', 'No registration found for this pass.')
        if registration.event_id != event.id:
            other = registration.event
            return _result(event, None, False, 'WRONG_EVENT',
                           f'This pass is for a different event: {other.title if other else "unknown"}.')
        if version != registration.qr_version:
            return _result(event, registration, False, 'QR_REPLACED',
                           'This QR code has been replaced by a newer one. Ask for the latest pass.')
    else:
        number = normalize_registration_number(code)
        registration = EventRegistration.query.filter_by(event_id=event.id, registration_number=number).first()
        if registration is None:
            return _result(event, None, False, 'NOT_FOUND', f'No registration {number} for this event.')

    if registration.status != CONFIRMED:
        return _result(event, registration, False, registration.status, status_message(registration))
    is_open, message = checkin_window(event)
    if not is_open:
        return _result(event, registration, False, 'WINDOW_CLOSED', message)
    result = _result(event, registration, True)
    reg = result['registration']
    if person is not None:
        result['scanned_participant_id'] = person.id
        mine = next((p for p in reg['participants'] if p['id'] == person.id), None)
        if mine and mine['checked_in_today']:
            result['message'] = f'{person.full_name} has already checked in today.'
            result['reason'] = 'ALREADY_CHECKED_IN'
        return result
    if reg['checked_in_today'] == reg['participant_count']:
        result['message'] = 'Everyone on this registration has already checked in today.'
        result['reason'] = 'ALREADY_CHECKED_IN'
    return result


def check_in(event, registration_id, participant_ids, user_id):
    registration = EventRegistration.query.filter_by(id=registration_id, event_id=event.id).first()
    if registration is None:
        raise NotFoundError('Registration')
    if registration.status != CONFIRMED:
        raise APIException(status_message(registration) or 'This registration can’t be checked in.', 409)
    is_open, message = checkin_window(event)
    if not is_open:
        raise APIException(message, 409)

    wanted = set(participant_ids or [])
    if not wanted:
        raise APIException('Tick at least one person to check in.', 400)
    known = {p.id for p in registration.participants}
    if not wanted <= known:
        raise APIException('Some of these people are not on this registration.', 400)

    today = event_today(event)
    already_ids = {
        c.participant_id for c in EventCheckin.query.filter(
            EventCheckin.participant_id.in_(wanted), EventCheckin.check_in_date == today,
        )
    }
    newly = []
    now = utc_now()
    for pid in wanted - already_ids:
        try:
            with db.session.begin_nested():
                db.session.add(EventCheckin(
                    event_id=event.id, registration_id=registration.id, participant_id=pid,
                    check_in_date=today, checked_in_at=now, checked_in_by=user_id,
                ))
            newly.append(pid)
        except IntegrityError:
            # Another operator checked this person in a moment ago
            already_ids.add(pid)
    db.session.commit()
    db.session.refresh(registration)
    for p in registration.participants:
        db.session.refresh(p)

    result = _result(event, registration, True)
    names = {p.id: p.full_name for p in registration.participants}
    result['checked_in_now'] = [names[pid] for pid in newly]
    result['already_checked_in'] = [names[pid] for pid in already_ids]
    if newly:
        result['message'] = f'Checked in {len(newly)} {"person" if len(newly) == 1 else "people"}.'
    else:
        result['message'] = 'Already checked in today.'
    return result


# --- Reports -----------------------------------------------------------------

def summary(event):
    tz = event.timezone
    today = event_today(event)
    usage = type_usage([event.id])

    by_status = {s: {'registrations': 0, 'participants': 0} for s in (PENDING, CONFIRMED, REJECTED, CANCELLED)}
    by_kind = {}
    for status, count, people in (
        db.session.query(
            EventRegistration.status,
            func.count(EventRegistration.id), func.coalesce(func.sum(EventRegistration.participant_count), 0),
        )
        .filter(EventRegistration.event_id == event.id)
        .group_by(EventRegistration.status)
    ):
        by_status[status] = {'registrations': count, 'participants': int(people)}

    types = []
    checked_by_type = dict(
        db.session.query(EventRegistration.registration_type_id, func.count(func.distinct(EventCheckin.participant_id)))
        .join(EventCheckin, EventCheckin.registration_id == EventRegistration.id)
        .filter(EventRegistration.event_id == event.id)
        .group_by(EventRegistration.registration_type_id)
        .all()
    )
    for t in event.registration_types:
        u = usage.get(t.id, {})
        types.append({
            'id': t.id, 'name': t.name, 'kind': t.kind, 'capacity': t.capacity, 'is_active': t.is_active,
            'reserved': u.get('reserved', 0),
            'available': None if t.capacity is None else max(t.capacity - u.get('reserved', 0), 0),
            'registrations': u.get('registrations', 0),
            'confirmed': u.get('confirmed', 0),
            'pending': u.get('pending', 0),
            'checked_in': int(checked_by_type.get(t.id, 0)),
        })
        k = by_kind.setdefault(t.kind, {'registrations': 0, 'participants': 0})
        k['registrations'] += u.get('registrations', 0)
        k['participants'] += u.get('reserved', 0)

    payments = {'due': 0, 'to_verify': 0, 'paid': 0, 'collected': 0, 'gst_collected': 0}
    for pay_status, count, fee, tax in (
        db.session.query(
            EventRegistration.payment_status, func.count(EventRegistration.id),
            func.coalesce(func.sum(EventRegistration.fee_amount), 0), func.coalesce(func.sum(EventRegistration.tax_amount), 0),
        )
        .filter(EventRegistration.event_id == event.id, EventRegistration.status.in_(ACTIVE_STATUSES))
        .group_by(EventRegistration.payment_status)
    ):
        if pay_status == PAY_DUE:
            payments['due'] = count
        elif pay_status == PAY_SUBMITTED:
            payments['to_verify'] = count
        elif pay_status == PAY_PAID:
            payments['paid'] = count
            payments['collected'] = int(fee) + int(tax)
            payments['gst_collected'] = int(tax)
    payments['collected'] = pay_svc.rupees(payments['collected'])
    payments['gst_collected'] = pay_svc.rupees(payments['gst_collected'])

    checked_ever = int(
        db.session.query(func.count(func.distinct(EventCheckin.participant_id))).filter(EventCheckin.event_id == event.id).scalar() or 0
    )
    confirmed_people = by_status[CONFIRMED]['participants']
    days = [
        {'date': d.isoformat(), 'checked_in': int(n)}
        for d, n in db.session.query(EventCheckin.check_in_date, func.count(EventCheckin.id))
        .filter(EventCheckin.event_id == event.id).group_by(EventCheckin.check_in_date).order_by(EventCheckin.check_in_date)
    ]
    return {
        'totals': {
            'registrations': sum(v['registrations'] for v in by_status.values()),
            'active_registrations': by_status[PENDING]['registrations'] + by_status[CONFIRMED]['registrations'],
            'participants': by_status[PENDING]['participants'] + by_status[CONFIRMED]['participants'],
            'confirmed_participants': confirmed_people,
            'pending_participants': by_status[PENDING]['participants'],
            'checked_in': checked_ever,
            'checked_in_today': EventCheckin.query.filter_by(event_id=event.id, check_in_date=today).count(),
            'not_arrived': max(confirmed_people - checked_ever, 0),
        },
        'by_status': by_status,
        'payments': payments,
        'by_kind': by_kind,
        'types': types,
        'days': days,
        'today': today.isoformat(),
    }


def _payment_export_columns(registration, tz):
    """Payment columns shared across registration and participant exports."""
    return {
        'Fee (INR)': pay_svc.rupees(registration.fee_amount),
        'GST (INR)': pay_svc.rupees(registration.tax_amount),
        'GST rate %': pay_svc.percent(registration.tax_rate_bp or 0) if registration.tax_amount else '',
        'Total (INR)': pay_svc.rupees((registration.fee_amount or 0) + (registration.tax_amount or 0)),
        'Payment method': {'UPI': 'UPI', 'OFFLINE': 'Offline', 'RAZORPAY': 'Razorpay'}.get(registration.payment_method, ''),
        'Payment reference': registration.payment_reference or '',
        'Payment confirmed at': (
            fmt_local(registration.payment_verified_at, tz).replace('T', ' ')
            if registration.payment_verified_at and registration.payment_status == PAY_PAID else ''
        ),
    }


def export_rows(event, level='participants'):
    tz = event.timezone
    registrations = (
        EventRegistration.query.filter_by(event_id=event.id)
        .order_by(EventRegistration.created_at.asc())
        .all()
    )
    rows = []
    for r in registrations:
        rtype = r.registration_type
        base = {
            'Registration no.': r.registration_number,
            'Status': r.status.title(),
            'Type': rtype.name if rtype else '',
            'Kind': rtype.kind.title() if rtype else '',
            'Company / group': r.company_name or '',
            'Contact name': r.contact_name,
            'Contact phone': r.contact_phone or '',
            'Contact email': r.contact_email or '',
            'Payment': PAYMENT_LABELS.get(r.payment_status or 'NONE', r.payment_status),
        }
        payment_cols = _payment_export_columns(r, tz)
        if level == 'registrations':
            checked = len({c.participant_id for p in r.participants for c in p.checkins})
            rows.append({
                **base,
                'Participants': r.participant_count,
                'Checked in': checked,
                'Registered at': fmt_local(r.created_at, tz).replace('T', ' '),
                'Source': 'Organiser' if r.registration_source == 'ORGANIZER' else 'Public',
                'Possible duplicate': 'Yes' if r.possible_duplicate else '',
                'Over capacity': 'Yes' if r.over_capacity else '',
                **payment_cols,
            })
            continue
        for index, p in enumerate(r.participants, start=1):
            extra = p.extra or {}
            first = p.checkins[0] if p.checkins else None
            rows.append({
                **base,
                'Participant #': index,
                'Full name': p.full_name,
                'Email': p.email or '',
                'Phone': p.phone or '',
                'Designation': p.designation or '',
                'Organisation': extra.get('organization', ''),
                'City': extra.get('city', ''),
                'ID type': extra.get('id_type', ''),
                'ID last 4': extra.get('id_last4', ''),
                'Days checked in': len(p.checkins),
                'First check-in': fmt_local(first.checked_in_at, tz).replace('T', ' ') if first else '',
                'Registered at': fmt_local(r.created_at, tz).replace('T', ' '),
                'Source': 'Organiser' if r.registration_source == 'ORGANIZER' else 'Public',
                'Possible duplicate': 'Yes' if r.possible_duplicate else '',
                **payment_cols,
            })
    return rows
