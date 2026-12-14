"""
Events, their registration types and the organisation's event categories.

Times go in and out of the API as event-local wall clock ('YYYY-MM-DDTHH:MM')
together with the event's time zone; they are stored as naive UTC.
"""
from datetime import timedelta

from sqlalchemy import func, or_

from ..extensions import db
from ..models import Organization
from ..models.event import (
    ACTIVE_STATUSES, COMPANY, CONFIRMED, DRAFT, EVENT_CANCELLED, GROUP, INDIVIDUAL, PASS_CATEGORIES, PASS_GENERAL,
    PASS_GROUP, PENDING, PUBLIC, PUBLISHED, UNLISTED, Event, EventCategory, EventCheckin, EventRegistration,
    EventRegistrationType,
)
from ..utils.event_helpers import (
    SLUG_ALPHABET, fmt_local, fmt_utc, is_valid_timezone, parse_local, random_string, slugify, to_local,
    to_utc, utc_now,
)
from ..utils.exceptions import APIException, NotFoundError, ValidationError
from ..utils.modules import EVENT_MANAGEMENT, org_modules
from . import event_branding_service as branding_svc
from . import event_payment_service as pay_svc

KINDS = (INDIVIDUAL, GROUP, COMPANY)
MAX_ACCESS_AREAS = 8
ACCESS_AREA_MAX_LEN = 40
CHECKIN_OPENS_BEFORE = timedelta(hours=2)
MAX_PARTICIPANTS_LIMIT = 500

FORM_FIELD_KEYS = ('email', 'phone', 'designation', 'organization', 'city', 'id_number')
DEFAULT_FORM_FIELDS = {
    'email': {'enabled': True, 'required': False},
    'phone': {'enabled': True, 'required': True},
    'designation': {'enabled': False, 'required': False},
    'organization': {'enabled': False, 'required': False},
    'city': {'enabled': False, 'required': False},
    'id_number': {'enabled': False, 'required': False},
}

DEFAULT_CATEGORIES = (
    'Conference', 'Workshop', 'Exhibition', 'Corporate meeting', 'College event', 'Government event', 'Private event',
)


def _invalid(errors):
    return ValidationError('Please fix the highlighted fields', payload={'errors': errors})


def merged_form_fields(raw):
    """Defaults overlaid with the event's settings (unknown keys dropped)."""
    out = {}
    raw = raw if isinstance(raw, dict) else {}
    for key in FORM_FIELD_KEYS:
        cfg = raw.get(key) if isinstance(raw.get(key), dict) else {}
        enabled = bool(cfg.get('enabled', DEFAULT_FORM_FIELDS[key]['enabled']))
        out[key] = {'enabled': enabled, 'required': enabled and bool(cfg.get('required', DEFAULT_FORM_FIELDS[key]['required']))}
    return out


# --- State -------------------------------------------------------------------

def event_state(event, now=None):
    """draft | cancelled | upcoming | ongoing | ended"""
    now = now or utc_now()
    if event.status == EVENT_CANCELLED:
        return 'cancelled'
    if event.status == DRAFT:
        return 'draft'
    if now >= event.end_at:
        return 'ended'
    if now >= event.start_at:
        return 'ongoing'
    return 'upcoming'


def registration_window(event, now=None):
    """(state, message): state is open | not_published | not_started | closed | ended | cancelled."""
    now = now or utc_now()
    if event.status == EVENT_CANCELLED:
        return 'cancelled', 'This event has been cancelled.'
    if event.status != PUBLISHED:
        return 'not_published', 'Registration is not open yet.'
    if now >= event.end_at:
        return 'ended', 'This event has ended.'
    if event.registration_start and now < event.registration_start:
        return 'not_started', f'Registration opens on {fmt_local(event.registration_start, event.timezone).replace("T", " at ")}.'
    closes = event.registration_end or event.end_at
    if now >= closes:
        return 'closed', 'Registration has closed.'
    return 'open', None


def checkin_window(event, now=None):
    """(open?, message)"""
    now = now or utc_now()
    if event.status == EVENT_CANCELLED:
        return False, 'This event has been cancelled.'
    if event.status != PUBLISHED:
        return False, 'This event is not published.'
    if now < event.start_at - CHECKIN_OPENS_BEFORE:
        opens = fmt_local(event.start_at - CHECKIN_OPENS_BEFORE, event.timezone).replace('T', ' at ')
        return False, f'Check-in opens on {opens}.'
    if now >= event.end_at:
        return False, 'This event has ended.'
    return True, None


# --- Usage counts ------------------------------------------------------------

def type_usage(event_ids):
    """{type_id: {'reserved', 'confirmed', 'pending', 'registrations'}} for these events."""
    if not event_ids:
        return {}
    rows = (
        db.session.query(
            EventRegistration.registration_type_id, EventRegistration.status,
            func.count(EventRegistration.id), func.coalesce(func.sum(EventRegistration.participant_count), 0),
        )
        .filter(EventRegistration.event_id.in_(list(event_ids)))
        .group_by(EventRegistration.registration_type_id, EventRegistration.status)
        .all()
    )
    usage = {}
    for type_id, status, count, people in rows:
        u = usage.setdefault(type_id, {'reserved': 0, 'confirmed': 0, 'pending': 0, 'registrations': 0, 'all_registrations': 0})
        u['all_registrations'] += count
        if status in ACTIVE_STATUSES:
            u['reserved'] += int(people)
            u['registrations'] += count
        if status == CONFIRMED:
            u['confirmed'] += int(people)
        if status == PENDING:
            u['pending'] += int(people)
    return usage


def event_counts(event_ids):
    """{event_id: {'registrations', 'participants', 'checked_in'}} (active registrations)."""
    if not event_ids:
        return {}
    out = {eid: {'registrations': 0, 'participants': 0, 'checked_in': 0, 'pending': 0} for eid in event_ids}
    for eid, status, count, people in (
        db.session.query(
            EventRegistration.event_id, EventRegistration.status, func.count(EventRegistration.id),
            func.coalesce(func.sum(EventRegistration.participant_count), 0),
        )
        .filter(EventRegistration.event_id.in_(list(event_ids)), EventRegistration.status.in_(ACTIVE_STATUSES))
        .group_by(EventRegistration.event_id, EventRegistration.status)
    ):
        out[eid]['registrations'] += count
        out[eid]['participants'] += int(people)
        if status == PENDING:
            out[eid]['pending'] += count
    for eid, checked in (
        db.session.query(EventCheckin.event_id, func.count(func.distinct(EventCheckin.participant_id)))
        .filter(EventCheckin.event_id.in_(list(event_ids)))
        .group_by(EventCheckin.event_id)
    ):
        out[eid]['checked_in'] = int(checked)
    return out


# --- Serialisation -----------------------------------------------------------

def type_pass_category(t):
    """The type's pass category; types saved before categories existed go by kind."""
    if t.pass_category in PASS_CATEGORIES:
        return t.pass_category
    return PASS_GROUP if t.kind in (GROUP, COMPANY) else PASS_GENERAL


def type_to_dict(t, usage=None, public=False):
    u = (usage or {}).get(t.id, {})
    reserved = u.get('reserved', 0)
    available = None if t.capacity is None else max(t.capacity - reserved, 0)
    data = {
        'id': t.id,
        'name': t.name,
        'description': t.description,
        'kind': t.kind,
        'min_participants': t.min_participants,
        'max_participants_per_registration': t.max_participants_per_registration,
        'requires_approval': t.requires_approval,
        'pass_category': type_pass_category(t),
        'access_areas': list(t.access_areas or []),
        'price': pay_svc.rupees(t.price),  # per person, before GST; 0 = free
        'available': available,
        'is_full': available == 0,
    }
    if not public:
        data.update({
            'capacity': t.capacity,
            'is_active': t.is_active,
            'sort_order': t.sort_order,
            'reserved': reserved,
            'confirmed': u.get('confirmed', 0),
            'pending': u.get('pending', 0),
            'registrations': u.get('registrations', 0),
            'has_registrations': u.get('all_registrations', 0) > 0,
        })
    return data


def event_to_dict(event, usage=None, counts=None, include_types=True):
    tz = event.timezone
    reg_state, reg_message = registration_window(event)
    data = {
        'id': event.id,
        'organization_id': event.organization_id,
        'title': event.title,
        'slug': event.slug,
        'description': event.description,
        'venue': event.venue,
        'timezone': tz,
        'category_id': event.category_id,
        'category_name': event.category.name if event.category else None,
        'start_at': fmt_local(event.start_at, tz),
        'end_at': fmt_local(event.end_at, tz),
        'registration_start': fmt_local(event.registration_start, tz),
        'registration_end': fmt_local(event.registration_end, tz),
        'visibility': event.visibility,
        'status': event.status,
        'state': event_state(event),
        'registration_state': reg_state,
        'registration_message': reg_message,
        'form_fields': merged_form_fields(event.form_fields),
        'allow_attendee_cancellation': event.allow_attendee_cancellation,
        'pass_settings': branding_svc.pass_settings_to_dict(event),
        'banner_url': branding_svc.banner_url(event),
        'payment': pay_svc.event_payment_info(event),
        'published_at': fmt_utc(event.published_at),
        'cancelled_at': fmt_utc(event.cancelled_at),
        'created_at': fmt_utc(event.created_at),
        'updated_at': fmt_utc(event.updated_at),
    }
    if include_types:
        usage = usage if usage is not None else type_usage([event.id])
        data['registration_types'] = [type_to_dict(t, usage) for t in event.registration_types]
        data['capacity_total'] = (
            None if any(t.capacity is None for t in event.registration_types if t.is_active)
            else sum(t.capacity or 0 for t in event.registration_types if t.is_active)
        )
    if counts is not None:
        data['stats'] = counts.get(event.id, {'registrations': 0, 'participants': 0, 'checked_in': 0, 'pending': 0})
    return data


def public_event_to_dict(event, include_types=True):
    tz = event.timezone
    reg_state, reg_message = registration_window(event)
    data = {
        'title': event.title,
        'slug': event.slug,
        'description': event.description,
        'venue': event.venue,
        'timezone': tz,
        'category_name': event.category.name if event.category else None,
        'organization_name': event.organization.name if event.organization else None,
        'banner_url': branding_svc.banner_url(event),
        'start_at': fmt_local(event.start_at, tz),
        'end_at': fmt_local(event.end_at, tz),
        'registration_end': fmt_local(event.registration_end, tz),
        'status': event.status,
        'state': event_state(event),
        'registration_state': reg_state,
        'registration_message': reg_message,
    }
    if include_types:
        usage = type_usage([event.id])
        types = [type_to_dict(t, usage, public=True) for t in event.registration_types if t.is_active]
        data['registration_types'] = types
        data['form_fields'] = merged_form_fields(event.form_fields)
        if any(t['price'] for t in types):
            data['payment'] = pay_svc.event_payment_info(event)
        if reg_state == 'open' and types and all(t['is_full'] for t in types):
            data['registration_state'], data['registration_message'] = 'full', 'All places have been taken.'
    return data


# --- Lookups -----------------------------------------------------------------

def get_event(organization_id, event_id):
    event = Event.query.filter_by(id=event_id, organization_id=organization_id).first()
    if not event:
        raise NotFoundError('Event')
    return event


def org_has_events_module(organization):
    return bool(organization) and organization.is_active and org_modules(organization).get(EVENT_MANAGEMENT, False)


# --- Categories --------------------------------------------------------------

def list_categories(organization_id, include_inactive=True):
    query = EventCategory.query.filter_by(organization_id=organization_id)
    if not query.first():
        for i, name in enumerate(DEFAULT_CATEGORIES):
            db.session.add(EventCategory(organization_id=organization_id, name=name, sort_order=i))
        db.session.commit()
    if not include_inactive:
        query = query.filter_by(is_active=True)
    return query.order_by(EventCategory.sort_order, EventCategory.name).all()


def category_to_dict(c):
    return {'id': c.id, 'name': c.name, 'is_active': c.is_active, 'sort_order': c.sort_order}


def _category_name(payload):
    name = (payload.get('name') or '').strip()
    if not 2 <= len(name) <= 80:
        raise _invalid({'name': 'Use 2 to 80 characters'})
    return name


def _ensure_unique_category(organization_id, name, exclude_id=None):
    query = EventCategory.query.filter(
        EventCategory.organization_id == organization_id, func.lower(EventCategory.name) == name.lower(),
    )
    if exclude_id:
        query = query.filter(EventCategory.id != exclude_id)
    if query.first():
        raise _invalid({'name': 'A category with this name already exists'})


def create_category(organization_id, payload):
    list_categories(organization_id)  # seed defaults first so ordering is stable
    name = _category_name(payload)
    _ensure_unique_category(organization_id, name)
    last = db.session.query(func.max(EventCategory.sort_order)).filter_by(organization_id=organization_id).scalar() or 0
    category = EventCategory(organization_id=organization_id, name=name, sort_order=last + 1)
    db.session.add(category)
    db.session.commit()
    return category


def update_category(organization_id, category_id, payload):
    category = EventCategory.query.filter_by(id=category_id, organization_id=organization_id).first()
    if not category:
        raise NotFoundError('Category')
    if 'name' in payload:
        name = _category_name(payload)
        _ensure_unique_category(organization_id, name, exclude_id=category.id)
        category.name = name
    if 'is_active' in payload:
        category.is_active = bool(payload['is_active'])
    db.session.commit()
    return category


def delete_category(organization_id, category_id):
    category = EventCategory.query.filter_by(id=category_id, organization_id=organization_id).first()
    if not category:
        raise NotFoundError('Category')
    # Events keep working with no category
    Event.query.filter_by(category_id=category.id).update({'category_id': None})
    db.session.delete(category)
    db.session.commit()


# --- Events ------------------------------------------------------------------

def list_events(organization_id, status=None, search=None):
    query = Event.query.filter_by(organization_id=organization_id)
    if status in (DRAFT, PUBLISHED, EVENT_CANCELLED):
        query = query.filter(Event.status == status)
    if search:
        like = f'%{search.strip()}%'
        query = query.filter(or_(Event.title.ilike(like), Event.venue.ilike(like)))
    events = query.order_by(Event.start_at.desc()).all()
    ids = [e.id for e in events]
    usage, counts = type_usage(ids), event_counts(ids)
    return [event_to_dict(e, usage=usage, counts=counts) for e in events]


def _unique_slug(base, unlisted, exclude_id=None):
    for attempt in range(20):
        if unlisted:
            slug = f'{base[:70]}-{random_string(8, SLUG_ALPHABET)}'
        else:
            slug = base if attempt == 0 else f'{base[:74]}-{random_string(4, SLUG_ALPHABET)}'
        query = Event.query.filter_by(slug=slug)
        if exclude_id:
            query = query.filter(Event.id != exclude_id)
        if not query.first():
            return slug
    raise APIException('Could not create a link for this event, please try again', 500)


def _apply_event_fields(event, payload, organization, creating):
    errors = {}

    if creating or 'title' in payload:
        title = (payload.get('title') or '').strip()
        if not 2 <= len(title) <= 200:
            errors['title'] = 'Use 2 to 200 characters'
        else:
            event.title = title
    for field, limit in (('description', 5000), ('venue', 255)):
        if field in payload:
            value = (payload.get(field) or '').strip() or None
            if value and len(value) > limit:
                errors[field] = f'Use at most {limit} characters'
            else:
                setattr(event, field, value)

    if creating or 'timezone' in payload:
        tz = (payload.get('timezone') or '').strip() or (organization.timezone if organization else None) or 'UTC'
        if not is_valid_timezone(tz):
            errors['timezone'] = 'Unknown time zone'
        else:
            event.timezone = tz

    if 'category_id' in payload:
        category_id = payload.get('category_id') or None
        if category_id and not EventCategory.query.filter_by(id=category_id, organization_id=event.organization_id).first():
            errors['category_id'] = 'Unknown category'
        else:
            event.category_id = category_id

    if 'visibility' in payload or creating:
        visibility = (payload.get('visibility') or PUBLIC).upper()
        if visibility not in (PUBLIC, UNLISTED):
            errors['visibility'] = 'Choose public or unlisted'
        else:
            event.visibility = visibility

    if 'form_fields' in payload or creating:
        event.form_fields = merged_form_fields(payload.get('form_fields'))
    if 'allow_attendee_cancellation' in payload:
        event.allow_attendee_cancellation = bool(payload.get('allow_attendee_cancellation'))
    if 'pass_settings' in payload:
        event.pass_settings = branding_svc.normalize_pass_settings(payload.get('pass_settings'), errors) or None
    branding_svc.apply_banner(event, payload, errors)

    # Times: always re-read all four so a time-zone change moves them consistently
    tz = event.timezone or 'UTC'
    times = {}
    for field in ('start_at', 'end_at', 'registration_start', 'registration_end'):
        if field in payload or creating:
            try:
                times[field] = to_utc(parse_local(payload.get(field), field, required=field in ('start_at', 'end_at')), tz)
            except ValidationError as exc:
                errors.update(exc.payload['errors'])
        else:
            current = getattr(event, field)
            # A time-zone change keeps the wall-clock times the organiser sees
            times[field] = to_utc(to_local(current, event._original_tz), tz) if current and getattr(event, '_original_tz', None) else current
    if not errors:
        start, end = times.get('start_at'), times.get('end_at')
        reg_start, reg_end = times.get('registration_start'), times.get('registration_end')
        if start and end and end <= start:
            errors['end_at'] = 'End must be after the start'
        if reg_start and reg_end and reg_end <= reg_start:
            errors['registration_end'] = 'Registration must close after it opens'
        if reg_end and end and reg_end > end:
            errors['registration_end'] = 'Registration must close before the event ends'
        if reg_start and end and reg_start >= end:
            errors['registration_start'] = 'Registration must open before the event ends'
    if errors:
        raise _invalid(errors)
    for field, value in times.items():
        setattr(event, field, value)


def _access_areas(raw, field, errors):
    """List of short area names ('Main hall', 'VIP lounge'), or a comma-separated string."""
    if raw in (None, ''):
        return []
    if isinstance(raw, str):
        raw = raw.split(',')
    if not isinstance(raw, list):
        errors[field] = 'Send a list of areas'
        return []
    areas, seen = [], set()
    for value in raw:
        text = ' '.join(str(value or '').split())
        if not text or text.lower() in seen:
            continue
        if len(text) > ACCESS_AREA_MAX_LEN:
            errors[field] = f'Keep each area under {ACCESS_AREA_MAX_LEN} characters'
            return []
        seen.add(text.lower())
        areas.append(text)
    if len(areas) > MAX_ACCESS_AREAS:
        errors[field] = f'At most {MAX_ACCESS_AREAS} areas'
        return []
    return areas


def _apply_types(event, types_payload, usage):
    """Create, update and remove registration types from the editor's list."""
    if not isinstance(types_payload, list):
        raise _invalid({'registration_types': 'Send a list of registration types'})
    errors = {}
    existing = {t.id: t for t in event.registration_types}
    keep_ids, seen_names = set(), set()

    for index, item in enumerate(types_payload):
        item = item if isinstance(item, dict) else {}
        prefix = f'registration_types.{index}'
        t = existing.get(item.get('id')) if item.get('id') else None
        if item.get('id') and not t:
            errors[f'{prefix}.id'] = 'Unknown registration type'
            continue
        u = usage.get(t.id, {}) if t else {}

        name = (item.get('name') or '').strip()
        if not 1 <= len(name) <= 80:
            errors[f'{prefix}.name'] = 'Use 1 to 80 characters'
        elif name.lower() in seen_names:
            errors[f'{prefix}.name'] = 'Each type needs a different name'
        seen_names.add(name.lower())

        kind = (item.get('kind') or INDIVIDUAL).upper()
        if kind not in KINDS:
            errors[f'{prefix}.kind'] = 'Choose individual, group or company'
        elif t and kind != t.kind and u.get('all_registrations'):
            errors[f'{prefix}.kind'] = 'Can’t change the kind once people have registered'

        capacity = item.get('capacity')
        if capacity in ('', None):
            capacity = None
        else:
            try:
                capacity = int(capacity)
                if capacity < 1:
                    raise ValueError
            except (TypeError, ValueError):
                errors[f'{prefix}.capacity'] = 'Enter a whole number of places, or leave empty for no limit'
                capacity = None
            else:
                if capacity < u.get('reserved', 0):
                    errors[f'{prefix}.capacity'] = f'{u["reserved"]} places are already taken'

        if kind == INDIVIDUAL:
            min_p = max_p = 1
        else:
            try:
                min_p = int(item.get('min_participants') or (2 if kind == GROUP else 1))
                max_p = int(item.get('max_participants_per_registration') or (20 if kind == GROUP else 50))
            except (TypeError, ValueError):
                errors[f'{prefix}.max_participants_per_registration'] = 'Enter whole numbers'
                min_p = max_p = 1
            if min_p < 1:
                errors[f'{prefix}.min_participants'] = 'At least 1'
            if max_p < min_p:
                errors[f'{prefix}.max_participants_per_registration'] = 'Must be at least the minimum'
            if max_p > MAX_PARTICIPANTS_LIMIT:
                errors[f'{prefix}.max_participants_per_registration'] = f'At most {MAX_PARTICIPANTS_LIMIT}'

        # Left out of the payload: an existing type keeps what it has
        if 'pass_category' in item or not t:
            category = (item.get('pass_category') or '').upper() or (PASS_GROUP if kind in (GROUP, COMPANY) else PASS_GENERAL)
        else:
            category = type_pass_category(t)
        if category not in PASS_CATEGORIES:
            errors[f'{prefix}.pass_category'] = 'Choose General, VIP, Speaker, Staff or Group'
        if 'access_areas' in item or not t:
            areas = _access_areas(item.get('access_areas'), f'{prefix}.access_areas', errors)
        else:
            areas = list(t.access_areas or [])
        # Rupees per person before GST. Changing it later doesn't touch existing registrations.
        price = pay_svc.parse_rupees(item.get('price'), f'{prefix}.price', errors) if 'price' in item or not t else t.price

        if errors:
            continue
        if not t:
            t = EventRegistrationType()
            event.registration_types.append(t)
        t.name = name
        t.description = (item.get('description') or '').strip() or None
        t.kind = kind
        t.capacity = capacity
        t.min_participants = min_p
        t.max_participants_per_registration = max_p
        t.requires_approval = bool(item.get('requires_approval'))
        t.is_active = bool(item.get('is_active', True))
        t.pass_category = category
        t.access_areas = areas or None
        t.price = price
        t.sort_order = index
        if t.id:
            keep_ids.add(t.id)

    for type_id, t in existing.items():
        if type_id in keep_ids:
            continue
        if usage.get(type_id, {}).get('all_registrations'):
            errors[f'registration_types.removed.{type_id}'] = f'“{t.name}” has registrations. Turn it off instead of removing it.'
        else:
            event.registration_types.remove(t)
    if errors:
        raise _invalid(errors)


def _check_payments_ready(event):
    """An open paid type needs an active payment setup (UPI or Razorpay), or nobody could pay."""
    if any(t.is_active and t.price for t in event.registration_types) and \
            not pay_svc.is_ready(pay_svc.get_settings(event.organization_id)):
        raise _invalid({'registration_types': 'Some registration types have a price. Set up UPI or Razorpay payments '
                                              '(Events → Payments) before people can register for them.'})


def create_event(organization_id, payload, user_id):
    organization = db.session.get(Organization, organization_id)
    if not organization:
        raise NotFoundError('Organization')
    event = Event(organization_id=organization_id, created_by=user_id, status=DRAFT)
    _apply_event_fields(event, payload, organization, creating=True)
    _apply_types(event, payload.get('registration_types') or [], {})
    _check_payments_ready(event)
    event.slug = _unique_slug(slugify(event.title), event.visibility == UNLISTED)
    db.session.add(event)
    db.session.commit()
    return event


def update_event(event, payload):
    if event.status == EVENT_CANCELLED:
        raise APIException('A cancelled event can’t be edited', 409)
    organization = event.organization
    old_visibility = event.visibility
    event._original_tz = event.timezone
    with db.session.no_autoflush:
        _apply_event_fields(event, payload, organization, creating=False)
        if 'registration_types' in payload:
            _apply_types(event, payload.get('registration_types') or [], type_usage([event.id]))
    if event.status == PUBLISHED and not any(t.is_active for t in event.registration_types):
        db.session.rollback()
        raise _invalid({'registration_types': 'A published event needs at least one active registration type'})
    try:
        _check_payments_ready(event)
    except ValidationError:
        db.session.rollback()
        raise
    if old_visibility == PUBLIC and event.visibility == UNLISTED:
        # The old, guessable link must stop working
        event.slug = _unique_slug(slugify(event.title), True, exclude_id=event.id)
    db.session.commit()
    return event


def publish_event(event):
    if event.status == EVENT_CANCELLED:
        raise APIException('A cancelled event can’t be published', 409)
    if not any(t.is_active for t in event.registration_types):
        raise _invalid({'registration_types': 'Add at least one registration type before publishing'})
    _check_payments_ready(event)
    if event.end_at <= utc_now():
        raise _invalid({'end_at': 'This event has already ended'})
    event.status = PUBLISHED
    event.published_at = event.published_at or utc_now()
    db.session.commit()
    return event


def unpublish_event(event):
    if event.status != PUBLISHED:
        raise APIException('Only a published event can be unpublished', 409)
    if EventRegistration.query.filter_by(event_id=event.id).first():
        raise APIException('People have registered already. Close registration or cancel the event instead.', 409)
    event.status = DRAFT
    db.session.commit()
    return event


def cancel_event(event):
    if event.status == EVENT_CANCELLED:
        return event
    event.status = EVENT_CANCELLED
    event.cancelled_at = utc_now()
    db.session.commit()
    return event


def delete_event(event):
    if EventRegistration.query.filter_by(event_id=event.id).first():
        raise APIException('This event has registrations. Cancel it instead of deleting it.', 409)
    db.session.delete(event)
    db.session.commit()


# --- Public discovery --------------------------------------------------------

def public_events(search=None, page=1, per_page=12, when=None):
    """when: 'now' (happening now), 'week' (starts within 7 days or ongoing), 'month' (within 30 days)."""
    now = utc_now()
    query = (
        Event.query.join(Organization, Organization.id == Event.organization_id)
        .filter(
            Event.status == PUBLISHED, Event.visibility == PUBLIC, Event.end_at > now,
            Organization.is_active.is_(True),
        )
    )
    if search:
        like = f'%{search.strip()}%'
        query = query.filter(or_(Event.title.ilike(like), Event.venue.ilike(like), Organization.name.ilike(like)))
    if when == 'now':
        query = query.filter(Event.start_at <= now)
    elif when in ('week', 'month'):
        query = query.filter(Event.start_at <= now + timedelta(days=7 if when == 'week' else 30))
    # Module check is per organisation (enabled_features JSON), done in Python
    events = [e for e in query.order_by(Event.start_at.asc()).all() if org_has_events_module(e.organization)]
    total = len(events)
    page = max(page, 1)
    per_page = min(max(per_page, 1), 50)
    items = events[(page - 1) * per_page: page * per_page]
    usage = type_usage([e.id for e in items])
    out = []
    for e in items:
        data = public_event_to_dict(e, include_types=False)
        active = [t for t in e.registration_types if t.is_active]
        left = [None if t.capacity is None else max(t.capacity - usage.get(t.id, {}).get('reserved', 0), 0) for t in active]
        data['places_left'] = None if any(v is None for v in left) else sum(left)
        if data['registration_state'] == 'open' and active and data['places_left'] == 0:
            data['registration_state'], data['registration_message'] = 'full', 'All places have been taken.'
        out.append(data)
    return out, total


def public_event_by_slug(slug):
    event = Event.query.filter_by(slug=slug).first()
    if not event or event.status == DRAFT or not org_has_events_module(event.organization):
        raise NotFoundError('Event')
    return event
