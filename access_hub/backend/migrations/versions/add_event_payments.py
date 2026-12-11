"""Event payments by UPI: a price per registration type, payment details on each
registration, and each organisation's UPI ID and GST settings

Revision ID: add_event_payments
Revises: add_push_subscriptions
Create Date: 2026-12-11

Additive only. Existing registration types become free (price 0) and existing
registrations have nothing to pay (payment_status NONE), so passes already
issued keep working unchanged.
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_event_payments'
down_revision = 'add_push_subscriptions'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('event_registration_types',
                  sa.Column('price', sa.Integer(), nullable=False, server_default='0'))

    op.add_column('event_registrations',
                  sa.Column('payment_status', sa.String(16), nullable=False, server_default='NONE'))
    op.add_column('event_registrations', sa.Column('fee_amount', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('event_registrations', sa.Column('tax_amount', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('event_registrations', sa.Column('tax_rate_bp', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('event_registrations', sa.Column('payment_method', sa.String(16), nullable=True))
    op.add_column('event_registrations', sa.Column('payment_reference', sa.String(64), nullable=True))
    op.add_column('event_registrations', sa.Column('payment_due_at', sa.DateTime(), nullable=True))
    op.add_column('event_registrations', sa.Column('payment_submitted_at', sa.DateTime(), nullable=True))
    op.add_column('event_registrations', sa.Column('payment_verified_at', sa.DateTime(), nullable=True))
    op.add_column('event_registrations', sa.Column(
        'payment_verified_by', sa.String(36),
        sa.ForeignKey('users.id', name='fk_event_registrations_payment_verified_by', ondelete='SET NULL'),
        nullable=True))
    op.add_column('event_registrations', sa.Column('payment_note', sa.Text(), nullable=True))
    op.create_index('ix_event_registrations_payment_status', 'event_registrations', ['payment_status'])
    op.create_index('ix_event_registrations_payment_reference', 'event_registrations', ['payment_reference'])

    op.create_table(
        'event_payment_settings',
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                  primary_key=True),
        sa.Column('upi_id', sa.String(100), nullable=True),
        sa.Column('payee_name', sa.String(100), nullable=True),
        sa.Column('gst_rate_bp', sa.Integer(), nullable=False, server_default='1800'),
        sa.Column('gstin', sa.String(15), nullable=True),
        sa.Column('instructions', sa.Text(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table('event_payment_settings')
    op.drop_index('ix_event_registrations_payment_reference', table_name='event_registrations')
    op.drop_index('ix_event_registrations_payment_status', table_name='event_registrations')
    op.drop_constraint('fk_event_registrations_payment_verified_by', 'event_registrations', type_='foreignkey')
    for column in ('payment_note', 'payment_verified_by', 'payment_verified_at', 'payment_submitted_at',
                   'payment_due_at', 'payment_reference', 'payment_method', 'tax_rate_bp', 'tax_amount',
                   'fee_amount', 'payment_status'):
        op.drop_column('event_registrations', column)
    op.drop_column('event_registration_types', 'price')
