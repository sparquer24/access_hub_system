"""Add Event Management tables and event permissions

Revision ID: add_event_management
Revises: add_visitor_enroll_status
Create Date: 2026-12-01
"""
import json

from alembic import op
import sqlalchemy as sa

revision = 'add_event_management'
down_revision = 'add_visitor_enroll_status'
branch_labels = None
depends_on = None

# Role permissions added by this migration (seed_master_data.py has the same)
ROLE_EVENT_PERMISSIONS = {
    'org_admin': ['manage', 'checkin'],
    'security': ['checkin'],
}


def _set_role_permissions(add):
    """Add (or remove) the 'events' entry on existing roles."""
    bind = op.get_bind()
    roles = sa.table('roles', sa.column('id', sa.String), sa.column('name', sa.String), sa.column('permissions', sa.JSON))
    for row in bind.execute(sa.select(roles.c.id, roles.c.permissions).where(roles.c.name.in_(list(ROLE_EVENT_PERMISSIONS)))).fetchall():
        name = bind.execute(sa.select(roles.c.name).where(roles.c.id == row.id)).scalar()
        perms = row.permissions
        if isinstance(perms, str):
            perms = json.loads(perms or '{}')
        perms = dict(perms or {})
        if add:
            perms['events'] = ROLE_EVENT_PERMISSIONS[name]
        else:
            perms.pop('events', None)
        bind.execute(roles.update().where(roles.c.id == row.id).values(permissions=perms))


def upgrade():
    op.create_table(
        'event_categories',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('organization_id', 'name', name='uq_event_categories_org_name'),
    )
    op.create_index('ix_event_categories_organization_id', 'event_categories', ['organization_id'])

    op.create_table(
        'events',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('category_id', sa.String(36), sa.ForeignKey('event_categories.id', ondelete='SET NULL'), nullable=True),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('slug', sa.String(120), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('venue', sa.String(255), nullable=True),
        sa.Column('timezone', sa.String(64), nullable=False, server_default='UTC'),
        sa.Column('start_at', sa.DateTime(), nullable=False),
        sa.Column('end_at', sa.DateTime(), nullable=False),
        sa.Column('registration_start', sa.DateTime(), nullable=True),
        sa.Column('registration_end', sa.DateTime(), nullable=True),
        sa.Column('visibility', sa.String(16), nullable=False, server_default='PUBLIC'),
        sa.Column('status', sa.String(16), nullable=False, server_default='DRAFT'),
        sa.Column('form_fields', sa.JSON(), nullable=True),
        sa.Column('allow_attendee_cancellation', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('published_at', sa.DateTime(), nullable=True),
        sa.Column('cancelled_at', sa.DateTime(), nullable=True),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_events_organization_id', 'events', ['organization_id'])
    op.create_index('ix_events_slug', 'events', ['slug'], unique=True)
    op.create_index('ix_events_status', 'events', ['status'])

    op.create_table(
        'event_registration_types',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('event_id', sa.String(36), sa.ForeignKey('events.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('kind', sa.String(16), nullable=False, server_default='INDIVIDUAL'),
        sa.Column('capacity', sa.Integer(), nullable=True),
        sa.Column('min_participants', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('max_participants_per_registration', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('requires_approval', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_event_registration_types_event_id', 'event_registration_types', ['event_id'])

    op.create_table(
        'event_registrations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('event_id', sa.String(36), sa.ForeignKey('events.id', ondelete='CASCADE'), nullable=False),
        sa.Column('registration_type_id', sa.String(36), sa.ForeignKey('event_registration_types.id'), nullable=False),
        sa.Column('registration_number', sa.String(16), nullable=False),
        sa.Column('contact_name', sa.String(150), nullable=False),
        sa.Column('contact_email', sa.String(255), nullable=True),
        sa.Column('contact_phone', sa.String(32), nullable=True),
        sa.Column('company_name', sa.String(200), nullable=True),
        sa.Column('participant_count', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('status', sa.String(16), nullable=False, server_default='PENDING'),
        sa.Column('registration_source', sa.String(16), nullable=False, server_default='PUBLIC'),
        sa.Column('access_token_hash', sa.String(64), nullable=False),
        sa.Column('qr_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('over_capacity', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('possible_duplicate', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('approved_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('approved_at', sa.DateTime(), nullable=True),
        sa.Column('rejected_reason', sa.Text(), nullable=True),
        sa.Column('cancelled_at', sa.DateTime(), nullable=True),
        sa.Column('cancelled_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('cancel_reason', sa.Text(), nullable=True),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('event_id', 'registration_number', name='uq_event_registrations_number'),
    )
    op.create_index('ix_event_registrations_event_id', 'event_registrations', ['event_id'])
    op.create_index('ix_event_registrations_registration_type_id', 'event_registrations', ['registration_type_id'])
    op.create_index('ix_event_registrations_status', 'event_registrations', ['status'])
    op.create_index('ix_event_registrations_access_token_hash', 'event_registrations', ['access_token_hash'], unique=True)

    op.create_table(
        'event_participants',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('registration_id', sa.String(36), sa.ForeignKey('event_registrations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('event_id', sa.String(36), sa.ForeignKey('events.id', ondelete='CASCADE'), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('full_name', sa.String(150), nullable=False),
        sa.Column('email', sa.String(255), nullable=True),
        sa.Column('phone', sa.String(32), nullable=True),
        sa.Column('designation', sa.String(150), nullable=True),
        sa.Column('email_normalized', sa.String(255), nullable=True),
        sa.Column('phone_normalized', sa.String(20), nullable=True),
        sa.Column('extra', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_event_participants_registration_id', 'event_participants', ['registration_id'])
    op.create_index('ix_event_participants_event_email', 'event_participants', ['event_id', 'email_normalized'])
    op.create_index('ix_event_participants_event_phone', 'event_participants', ['event_id', 'phone_normalized'])

    op.create_table(
        'event_checkins',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('event_id', sa.String(36), sa.ForeignKey('events.id', ondelete='CASCADE'), nullable=False),
        sa.Column('registration_id', sa.String(36), sa.ForeignKey('event_registrations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('participant_id', sa.String(36), sa.ForeignKey('event_participants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('check_in_date', sa.Date(), nullable=False),
        sa.Column('checked_in_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('checked_in_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.UniqueConstraint('participant_id', 'check_in_date', name='uq_event_checkins_participant_day'),
    )
    op.create_index('ix_event_checkins_event_id', 'event_checkins', ['event_id'])
    op.create_index('ix_event_checkins_registration_id', 'event_checkins', ['registration_id'])

    _set_role_permissions(add=True)


def downgrade():
    _set_role_permissions(add=False)
    op.drop_table('event_checkins')
    op.drop_table('event_participants')
    op.drop_table('event_registrations')
    op.drop_table('event_registration_types')
    op.drop_table('events')
    op.drop_table('event_categories')
