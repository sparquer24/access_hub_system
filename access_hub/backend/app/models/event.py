"""
Event Management: events, their registration types, registrations (one QR
each), the people on each registration, and per-person check-ins.

Independent of Visitor Management: nothing here touches visitor tables or
visitor quotas. All datetimes are naive UTC; the API converts to and from the
event's own time zone.
"""
import uuid
from datetime import datetime

from ..extensions import db


def _uuid():
    return str(uuid.uuid4())


# Registration statuses
PENDING = 'PENDING'
CONFIRMED = 'CONFIRMED'
REJECTED = 'REJECTED'
CANCELLED = 'CANCELLED'
ACTIVE_STATUSES = (PENDING, CONFIRMED)  # these hold capacity

# Event statuses / visibility
DRAFT = 'DRAFT'
PUBLISHED = 'PUBLISHED'
EVENT_CANCELLED = 'CANCELLED'
PUBLIC = 'PUBLIC'
UNLISTED = 'UNLISTED'

# Registration type kinds
INDIVIDUAL = 'INDIVIDUAL'
GROUP = 'GROUP'
COMPANY = 'COMPANY'

# Pass categories (printed on the pass; independent of kind, which drives capacity)
PASS_GENERAL = 'GENERAL'
PASS_VIP = 'VIP'
PASS_SPEAKER = 'SPEAKER'
PASS_STAFF = 'STAFF'
PASS_GROUP = 'GROUP'
PASS_CATEGORIES = (PASS_GENERAL, PASS_VIP, PASS_SPEAKER, PASS_STAFF, PASS_GROUP)

# Payment of a registration (paid types only). The registration stays PENDING,
# with no QR, until the organiser confirms the money arrived.
PAY_NONE = 'NONE'            # free type, nothing to pay
PAY_DUE = 'DUE'              # waiting for the attendee to pay by UPI
PAY_SUBMITTED = 'SUBMITTED'  # attendee sent their UPI reference; organiser to check it
PAY_PAID = 'PAID'            # organiser confirmed the payment (UPI, or offline)
PAY_WAIVED = 'WAIVED'        # organiser let them in free of charge
PAYMENT_OPEN = (PAY_DUE, PAY_SUBMITTED)
PAY_UPI = 'UPI'
PAY_OFFLINE = 'OFFLINE'      # cash, bank transfer, cheque: recorded by the organiser
PAY_RAZORPAY = 'RAZORPAY'

# What became of one gateway payment (EventGatewayPayment.outcome)
GW_PENDING = 'PENDING'          # authorized or still processing: not money in the account yet
GW_SETTLED = 'SETTLED'          # paid for the registration
GW_FAILED = 'FAILED'            # the attempt failed at the bank / app / gateway
GW_REFUNDED = 'REFUNDED'        # refunded: paid twice, wrong amount, or for a closed registration
GW_REFUND_PENDING = 'REFUND_PENDING'  # refund asked for, Razorpay hasn't finished it yet
GW_REFUND_FAILED = 'REFUND_FAILED'    # refund could not be made: the organiser refunds it by hand
GW_OUTCOMES = (GW_PENDING, GW_SETTLED, GW_FAILED, GW_REFUNDED, GW_REFUND_PENDING, GW_REFUND_FAILED)


class EventCategory(db.Model):
    """Organisation-defined event types (Conference, Workshop, ...)."""
    __tablename__ = 'event_categories'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (db.UniqueConstraint('organization_id', 'name', name='uq_event_categories_org_name'),)


class Event(db.Model):
    __tablename__ = 'events'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False, index=True)
    category_id = db.Column(db.String(36), db.ForeignKey('event_categories.id', ondelete='SET NULL'), nullable=True)

    title = db.Column(db.String(200), nullable=False)
    slug = db.Column(db.String(120), nullable=False, unique=True, index=True)
    description = db.Column(db.Text, nullable=True)
    venue = db.Column(db.String(255), nullable=True)
    timezone = db.Column(db.String(64), nullable=False, default='UTC')

    start_at = db.Column(db.DateTime, nullable=False)
    end_at = db.Column(db.DateTime, nullable=False)
    registration_start = db.Column(db.DateTime, nullable=True)
    registration_end = db.Column(db.DateTime, nullable=True)

    visibility = db.Column(db.String(16), nullable=False, default=PUBLIC)
    status = db.Column(db.String(16), nullable=False, default=DRAFT, index=True)
    form_fields = db.Column(db.JSON, nullable=True)
    allow_attendee_cancellation = db.Column(db.Boolean, nullable=False, default=True)
    # Pass design: entry instructions and support contacts (JSON), and an optional
    # banner (normalised image as a data URL, loaded only when asked for)
    pass_settings = db.Column(db.JSON, nullable=True)
    banner_image = db.deferred(db.Column(db.Text, nullable=True))
    banner_version = db.Column(db.String(16), nullable=True)

    published_at = db.Column(db.DateTime, nullable=True)
    cancelled_at = db.Column(db.DateTime, nullable=True)
    created_by = db.Column(db.String(36), db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    organization = db.relationship('Organization')
    category = db.relationship('EventCategory')
    registration_types = db.relationship(
        'EventRegistrationType', back_populates='event', cascade='all, delete-orphan',
        order_by='EventRegistrationType.sort_order',
    )


class EventBranding(db.Model):
    """The organisation's look on event passes: logo and up to two colours.
    Kept apart from Organization so loading an organisation never pulls the logo."""
    __tablename__ = 'event_branding'

    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='CASCADE'), primary_key=True)
    logo = db.deferred(db.Column(db.Text, nullable=True))  # normalised PNG as a data URL
    logo_version = db.Column(db.String(16), nullable=True)
    primary_color = db.Column(db.String(7), nullable=True)  # '#RRGGBB'
    accent_color = db.Column(db.String(7), nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class EventPaymentSettings(db.Model):
    """Where the organisation's attendees pay: Direct UPI (no gateway) or
    Razorpay Gateway, plus the GST added on top of ticket prices."""
    __tablename__ = 'event_payment_settings'

    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='CASCADE'), primary_key=True)
    payment_provider = db.Column(db.String(20), nullable=False, default='UPI', server_default='UPI')
    upi_id = db.Column(db.String(100), nullable=True)       # e.g. conference@okaxis; empty = UPI payments off
    payee_name = db.Column(db.String(100), nullable=True)   # name shown in the attendee's UPI app
    gateway_key_id = db.Column(db.String(120), nullable=True)
    gateway_key_secret = db.Column(db.String(255), nullable=True)
    gateway_webhook_secret = db.Column(db.String(255), nullable=True)
    gst_rate_bp = db.Column(db.Integer, nullable=False, default=1800, server_default='1800')  # basis points: 1800 = 18%
    gstin = db.Column(db.String(15), nullable=True)
    instructions = db.Column(db.Text, nullable=True)        # shown on the payment step (refund policy etc.)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class EventRegistrationType(db.Model):
    __tablename__ = 'event_registration_types'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    event_id = db.Column(db.String(36), db.ForeignKey('events.id', ondelete='CASCADE'), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    description = db.Column(db.Text, nullable=True)
    kind = db.Column(db.String(16), nullable=False, default=INDIVIDUAL)
    capacity = db.Column(db.Integer, nullable=True)  # participants; NULL = unlimited
    min_participants = db.Column(db.Integer, nullable=False, default=1)
    max_participants_per_registration = db.Column(db.Integer, nullable=False, default=1)
    requires_approval = db.Column(db.Boolean, nullable=False, default=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    pass_category = db.Column(db.String(16), nullable=False, default=PASS_GENERAL, server_default=PASS_GENERAL)
    access_areas = db.Column(db.JSON, nullable=True)  # ['Main hall', 'VIP lounge', ...]
    price = db.Column(db.Integer, nullable=False, default=0, server_default='0')  # per person, paise, before GST; 0 = free
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    event = db.relationship('Event', back_populates='registration_types')


class EventRegistration(db.Model):
    """One registration = one QR pass, for one or many participants."""
    __tablename__ = 'event_registrations'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    event_id = db.Column(db.String(36), db.ForeignKey('events.id', ondelete='CASCADE'), nullable=False, index=True)
    registration_type_id = db.Column(db.String(36), db.ForeignKey('event_registration_types.id'), nullable=False, index=True)
    registration_number = db.Column(db.String(16), nullable=False)

    contact_name = db.Column(db.String(150), nullable=False)
    contact_email = db.Column(db.String(255), nullable=True)
    contact_phone = db.Column(db.String(32), nullable=True)
    company_name = db.Column(db.String(200), nullable=True)
    participant_count = db.Column(db.Integer, nullable=False, default=1)

    status = db.Column(db.String(16), nullable=False, default=PENDING, index=True)
    registration_source = db.Column(db.String(16), nullable=False, default='PUBLIC')
    access_token_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    qr_version = db.Column(db.Integer, nullable=False, default=1)
    over_capacity = db.Column(db.Boolean, nullable=False, default=False)
    possible_duplicate = db.Column(db.Boolean, nullable=False, default=False)

    approved_by = db.Column(db.String(36), db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    approved_at = db.Column(db.DateTime, nullable=True)
    rejected_reason = db.Column(db.Text, nullable=True)
    cancelled_at = db.Column(db.DateTime, nullable=True)
    cancelled_by = db.Column(db.String(36), db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    cancel_reason = db.Column(db.Text, nullable=True)

    # Payment (paid types). Amounts are in paise and frozen when registering.
    payment_status = db.Column(db.String(16), nullable=False, default=PAY_NONE, server_default=PAY_NONE, index=True)
    fee_amount = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    tax_amount = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    tax_rate_bp = db.Column(db.Integer, nullable=False, default=0, server_default='0')  # 1800 = 18%
    payment_method = db.Column(db.String(16), nullable=True)      # UPI | OFFLINE | RAZORPAY
    payment_reference = db.Column(db.String(64), nullable=True, index=True)  # UPI UTR, gateway payment id, or receipt no.
    gateway_order_id = db.Column(db.String(64), nullable=True, index=True)
    gateway_payment_id = db.Column(db.String(64), nullable=True, index=True)
    gateway_qr_id = db.Column(db.String(64), nullable=True)
    gateway_qr_url = db.Column(db.Text, nullable=True)
    payment_due_at = db.Column(db.DateTime, nullable=True)        # unpaid places are held until then
    payment_submitted_at = db.Column(db.DateTime, nullable=True)
    payment_verified_at = db.Column(db.DateTime, nullable=True)
    payment_verified_by = db.Column(db.String(36), db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    payment_note = db.Column(db.Text, nullable=True)              # why the organiser couldn't find the payment

    created_by = db.Column(db.String(36), db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    event = db.relationship('Event')
    registration_type = db.relationship('EventRegistrationType')
    participants = db.relationship(
        'EventParticipant', back_populates='registration', cascade='all, delete-orphan',
        order_by='EventParticipant.position',
    )

    __table_args__ = (db.UniqueConstraint('event_id', 'registration_number', name='uq_event_registrations_number'),)


class EventParticipant(db.Model):
    __tablename__ = 'event_participants'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    registration_id = db.Column(db.String(36), db.ForeignKey('event_registrations.id', ondelete='CASCADE'), nullable=False, index=True)
    event_id = db.Column(db.String(36), db.ForeignKey('events.id', ondelete='CASCADE'), nullable=False)
    position = db.Column(db.Integer, nullable=False, default=0)

    full_name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(255), nullable=True)
    phone = db.Column(db.String(32), nullable=True)
    designation = db.Column(db.String(150), nullable=True)
    email_normalized = db.Column(db.String(255), nullable=True)
    phone_normalized = db.Column(db.String(20), nullable=True)
    extra = db.Column(db.JSON, nullable=True)  # organization, city, id_type, id_last4
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    registration = db.relationship('EventRegistration', back_populates='participants')
    checkins = db.relationship('EventCheckin', cascade='all, delete-orphan', order_by='EventCheckin.checked_in_at')

    __table_args__ = (
        db.Index('ix_event_participants_event_email', 'event_id', 'email_normalized'),
        db.Index('ix_event_participants_event_phone', 'event_id', 'phone_normalized'),
    )


class EventGatewayPayment(db.Model):
    """
    Every payment the gateway (Razorpay) reports for a registration: successful,
    failed, paid twice, paid late or for the wrong amount, and any refund. The
    registration itself only records the one payment that settled it; this is
    the full trail the organiser and support look at.
    """
    __tablename__ = 'event_gateway_payments'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    registration_id = db.Column(db.String(36), db.ForeignKey('event_registrations.id', ondelete='CASCADE'),
                                nullable=False, index=True)
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='CASCADE'),
                                nullable=False, index=True)
    provider = db.Column(db.String(20), nullable=False, default=PAY_RAZORPAY)
    payment_id = db.Column(db.String(64), nullable=False, unique=True)
    order_id = db.Column(db.String(64), nullable=True, index=True)
    qr_id = db.Column(db.String(64), nullable=True)
    amount = db.Column(db.Integer, nullable=False, default=0)           # paise
    currency = db.Column(db.String(3), nullable=False, default='INR')
    status = db.Column(db.String(20), nullable=False)                    # gateway status: created/authorized/captured/failed/refunded
    method = db.Column(db.String(20), nullable=True)                     # upi / card / netbanking / wallet
    bank_reference = db.Column(db.String(64), nullable=True)             # UPI RRN / bank reference, for the attendee's bank
    error_code = db.Column(db.String(64), nullable=True)
    error_description = db.Column(db.Text, nullable=True)
    error_reason = db.Column(db.String(100), nullable=True)
    error_source = db.Column(db.String(50), nullable=True)
    error_step = db.Column(db.String(50), nullable=True)
    outcome = db.Column(db.String(20), nullable=False, default=GW_PENDING)
    outcome_note = db.Column(db.String(255), nullable=True)              # why it was refunded, etc.
    refund_id = db.Column(db.String(64), nullable=True)
    refund_status = db.Column(db.String(20), nullable=True)
    refund_error = db.Column(db.Text, nullable=True)
    source = db.Column(db.String(16), nullable=True)                     # CHECKOUT / WEBHOOK / SYNC: who told us first
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    registration = db.relationship('EventRegistration')


class EventCheckin(db.Model):
    """A participant arriving on one event day. Unique per person per day."""
    __tablename__ = 'event_checkins'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    event_id = db.Column(db.String(36), db.ForeignKey('events.id', ondelete='CASCADE'), nullable=False, index=True)
    registration_id = db.Column(db.String(36), db.ForeignKey('event_registrations.id', ondelete='CASCADE'), nullable=False, index=True)
    participant_id = db.Column(db.String(36), db.ForeignKey('event_participants.id', ondelete='CASCADE'), nullable=False)
    check_in_date = db.Column(db.Date, nullable=False)
    checked_in_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    checked_in_by = db.Column(db.String(36), db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)

    checked_in_by_user = db.relationship('User')

    __table_args__ = (db.UniqueConstraint('participant_id', 'check_in_date', name='uq_event_checkins_participant_day'),)
