"""
PassView: everything a pass template draws, as plain values.

Templates only ever see a PassView, never the database models, so the same
templates draw a real registration, one attendee of a group, or a sample pass
for the organiser's preview, and any optional value can simply be missing.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from ...models.event import CONFIRMED, EVENT_CANCELLED, PASS_CATEGORIES, PASS_GENERAL, PASS_GROUP, PAYMENT_OPEN, PUBLISHED
from ...utils.event_helpers import person_qr_payload, to_local, utc_now, zone
from .. import event_branding_service as branding_svc

CHECKIN_OPENS_BEFORE = timedelta(hours=2)  # mirrors event_service.CHECKIN_OPENS_BEFORE
MAX_INSTRUCTIONS = 6


@dataclass
class PassView:
    event_title: str
    registration_number: str
    status: str = CONFIRMED
    event_status: str = PUBLISHED
    event_category: Optional[str] = None
    venue: Optional[str] = None
    timezone: str = 'UTC'
    start: Optional[datetime] = None  # event-local wall clock
    end: Optional[datetime] = None

    org_name: Optional[str] = None
    org_logo: Optional[bytes] = None
    primary_color: str = branding_svc.DEFAULT_PRIMARY
    accent_color: str = branding_svc.DEFAULT_ACCENT
    banner: Optional[bytes] = None

    type_name: Optional[str] = None
    pass_category: str = PASS_GENERAL
    access_areas: List[str] = field(default_factory=list)

    holder_name: str = ''
    holder_detail: Optional[str] = None
    group_name: Optional[str] = None
    contact_name: Optional[str] = None
    participant_count: int = 1
    participants: List[Tuple[str, Optional[str]]] = field(default_factory=list)
    attendee_position: Optional[int] = None  # set on one attendee's personal pass

    qr: Optional[str] = None
    qr_scope: str = 'registration'  # registration | person

    instructions: List[str] = field(default_factory=list)
    support_email: Optional[str] = None
    support_phone: Optional[str] = None
    support_website: Optional[str] = None

    issued_at: Optional[datetime] = None
    sample: bool = False
    payment_pending: bool = False  # PENDING because the payment isn't confirmed yet (not approval)

    # --- Derived, for templates ------------------------------------------------

    @property
    def is_group(self):
        return self.participant_count > 1

    @property
    def is_personal(self):
        return self.attendee_position is not None

    @property
    def display_status(self):
        if self.sample:
            return 'SAMPLE'
        if self.event_status == EVENT_CANCELLED:
            return 'EVENT_CANCELLED'
        if self.status == 'PENDING' and self.payment_pending:
            return 'PAYMENT_DUE'
        return self.status

    @property
    def pending_qr_message(self):
        """Why there is no QR code yet, for a PENDING pass."""
        if self.payment_pending:
            return 'Your QR code appears here once your payment is confirmed.'
        return 'Your QR code appears here once the organiser approves this registration.'

    @property
    def tz_abbr(self):
        if not self.start:
            return ''
        try:
            abbr = self.start.replace(tzinfo=zone(self.timezone)).tzname() or ''
        except (ValueError, OverflowError):
            abbr = ''
        # Zones without a letter abbreviation give '+0530'-style names: show the zone instead
        return abbr if abbr and abbr[0].isalpha() else (self.timezone or '')

    @property
    def same_day(self):
        return bool(self.start and self.end and self.start.date() == self.end.date())

    @property
    def date_lines(self):
        """('Mon, 7 Dec 2026', 'to Fri, 11 Dec 2026' or None)."""
        if not self.start:
            return ('Date to be announced', None)
        first = fmt_day(self.start)
        if not self.end or self.same_day:
            return (first, None)
        return (first, f'to {fmt_day(self.end)}')

    @property
    def time_line(self):
        if not self.start:
            return None
        start = fmt_clock(self.start)
        end = fmt_clock(self.end) if self.end else None
        tz = f' {self.tz_abbr}' if self.tz_abbr else ''
        if end and self.same_day:
            return f'{start} – {end}{tz}'
        if end:
            return f'Starts {start} · Ends {end}{tz}'
        return f'{start}{tz}'

    @property
    def support_lines(self):
        """[(icon, text)] for the contacts that exist."""
        out = []
        if self.support_email:
            out.append(('mail', self.support_email))
        if self.support_phone:
            out.append(('phone', self.support_phone))
        if self.support_website:
            out.append(('globe', self.support_website.replace('https://', '').replace('http://', '').rstrip('/')))
        return out


def fmt_day(dt):
    return f'{dt.strftime("%a")}, {dt.day} {dt.strftime("%b %Y")}'


def fmt_clock(dt):
    hour = dt.hour % 12 or 12
    return f'{hour}:{dt.minute:02d} {"AM" if dt.hour < 12 else "PM"}'


def resolve_category(rtype):
    """The type's pass category; types saved before categories existed print by kind."""
    category = (getattr(rtype, 'pass_category', None) or '').upper()
    if category in PASS_CATEGORIES:
        return category
    return PASS_GROUP if getattr(rtype, 'kind', None) in ('GROUP', 'COMPANY') else PASS_GENERAL


def clean_areas(areas):
    if not isinstance(areas, list):
        return []
    return [str(a).strip() for a in areas if str(a or '').strip()][:8]


def person_detail(participant):
    extra = participant.extra if isinstance(participant.extra, dict) else {}
    parts = [participant.designation, extra.get('organization')]
    text = ' · '.join(p.strip() for p in parts if p and str(p).strip())
    return text or None


def build_instructions(view, custom_text=None, multi_day=False):
    lines = []
    for line in (custom_text or '').splitlines():
        line = line.strip().lstrip('-•*').strip()
        if line:
            lines.append(line)
    if view.sample or view.status == CONFIRMED:
        if view.is_personal:
            lines.append('This QR code admits only the attendee named on this pass.')
        elif view.is_group:
            lines.append('One QR code admits everyone listed on this pass; staff tick each person on arrival.')
        else:
            lines.append('Show this QR code at the entrance, on your phone or printed.')
        lines.append('Check-in opens 2 hours before the event starts.')
        if multi_day:
            lines.append('Check in once on each day you attend.')
        lines.append('Keep this pass private: the QR code is your entry.')
    elif view.status == 'PENDING' and view.payment_pending:
        lines.append('Payment for this registration has not been confirmed yet.')
        lines.append('Your QR code appears on your pass link once the organiser confirms your payment.')
    elif view.status == 'PENDING':
        lines.append('This registration is awaiting the organiser’s approval.')
        lines.append('Your QR code appears on your pass link once it is approved.')
    else:
        lines.append('This pass can’t be used for entry.')
    return lines[:MAX_INSTRUCTIONS]


def _base_kwargs(event, now=None):
    tz = event.timezone or 'UTC'
    org = event.organization
    branding = branding_svc.get_branding(event.organization_id)
    logo = None
    if branding and branding.logo_version:
        logo = branding_svc.image_bytes(branding.logo)[0]
    banner = branding_svc.image_bytes(event.banner_image)[0] if event.banner_version else None
    support = branding_svc.support_contacts(event)
    return {
        'event_title': event.title or 'Event',
        'event_status': event.status,
        'event_category': event.category.name if event.category else None,
        'venue': event.venue,
        'timezone': tz,
        'start': to_local(event.start_at, tz),
        'end': to_local(event.end_at, tz),
        'org_name': org.name if org else None,
        'org_logo': logo,
        'primary_color': (branding.primary_color if branding else None) or branding_svc.DEFAULT_PRIMARY,
        'accent_color': (branding.accent_color if branding else None) or branding_svc.DEFAULT_ACCENT,
        'banner': banner,
        'support_email': support['email'],
        'support_phone': support['phone'],
        'support_website': support['website'],
        'issued_at': to_local(now or utc_now(), tz),
    }


def _custom_instructions(event):
    return branding_svc.pass_settings_to_dict(event)['entry_instructions']


def _multi_day(event):
    tz = event.timezone or 'UTC'
    start, end = to_local(event.start_at, tz), to_local(event.end_at, tz)
    return bool(start and end and start.date() != end.date())


def build_pass_view(registration, participant=None, now=None):
    """The pass for a registration, or for one participant of it (a personal pass)."""
    from ..event_registration_service import qr_for  # late import: that module imports branding too

    event = registration.event
    rtype = registration.registration_type
    people = list(registration.participants)
    registration_qr = qr_for(registration)

    view = PassView(
        registration_number=registration.registration_number,
        status=registration.status,
        payment_pending=registration.status == 'PENDING' and registration.payment_status in PAYMENT_OPEN,
        type_name=rtype.name if rtype else None,
        pass_category=resolve_category(rtype),
        access_areas=clean_areas(getattr(rtype, 'access_areas', None)),
        contact_name=registration.contact_name,
        participant_count=registration.participant_count or max(len(people), 1),
        participants=[(p.full_name, person_detail(p)) for p in people],
        **_base_kwargs(event, now),
    )
    group_label = registration.company_name or (
        f'{registration.contact_name}’s group' if registration.contact_name else 'Group')

    if participant is not None:
        view.attendee_position = next((i for i, p in enumerate(people, 1) if p.id == participant.id), 1)
        view.holder_name = participant.full_name
        view.holder_detail = person_detail(participant)
        view.group_name = group_label if view.is_group else registration.company_name
        view.qr = person_qr_payload(participant, registration) if registration_qr else None
        view.qr_scope = 'person'
    elif view.is_group:
        view.holder_name = group_label
        lead = f'Lead contact: {registration.contact_name}' if registration.contact_name else None
        view.holder_detail = ' · '.join(x for x in (f'{view.participant_count} attendees', lead) if x)
        view.group_name = registration.company_name
        view.qr = registration_qr
    else:
        first = people[0] if people else None
        view.holder_name = (first.full_name if first else None) or registration.contact_name or 'Attendee'
        view.holder_detail = person_detail(first) if first else None
        view.group_name = registration.company_name
        view.qr = registration_qr

    view.instructions = build_instructions(view, _custom_instructions(event), _multi_day(event))
    return view


def views_for_registrations(registrations, per_attendee=False, now=None):
    """One pass per registration; with per_attendee, a group registration gives
    one personal pass per person instead (each with its own QR)."""
    views = []
    for registration in registrations:
        people = list(registration.participants)
        if per_attendee and len(people) > 1:
            views.extend(build_pass_view(registration, participant=p, now=now) for p in people)
        else:
            views.append(build_pass_view(registration, now=now))
    return views


SAMPLE_PEOPLE = [
    ('Alex Morgan', 'Product Lead · Northwind'), ('Priya Raman', 'Engineer · Northwind'),
    ('Daniel Okafor', 'Designer · Northwind'), ('Mei Chen', 'Analyst · Northwind'),
]


def sample_pass_view(event, category=None, group=False, now=None):
    """A pass with made-up attendee details, for previewing an event's design.
    Its QR is not a valid pass and it is marked SAMPLE."""
    category = (category or '').upper()
    rtype = next((t for t in event.registration_types if resolve_category(t) == category), None) \
        or next((t for t in event.registration_types if t.is_active), None)
    if category not in PASS_CATEGORIES:
        category = resolve_category(rtype) if rtype else PASS_GENERAL
    people = SAMPLE_PEOPLE if (group or category == PASS_GROUP) else SAMPLE_PEOPLE[:1]
    view = PassView(
        registration_number='SMP-L000',
        status=CONFIRMED,
        type_name=(rtype.name if rtype and resolve_category(rtype) == category else None)
        or {'GENERAL': 'General Admission'}.get(category, category.title()),
        pass_category=category,
        access_areas=clean_areas(getattr(rtype, 'access_areas', None)) if rtype and resolve_category(rtype) == category else [],
        contact_name=people[0][0],
        participant_count=len(people),
        participants=list(people),
        qr='AHEV1.SAMPLE.0.not-a-valid-pass',
        sample=True,
        **_base_kwargs(event, now),
    )
    if view.is_group:
        view.holder_name = 'Northwind Ltd'
        view.holder_detail = f'{len(people)} attendees · Lead contact: {people[0][0]}'
        view.group_name = 'Northwind Ltd'
    else:
        view.holder_name, view.holder_detail = people[0]
    view.instructions = build_instructions(view, _custom_instructions(event), _multi_day(event))
    return view
