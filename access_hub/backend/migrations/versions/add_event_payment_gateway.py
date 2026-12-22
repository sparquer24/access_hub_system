"""Add Razorpay gateway provider columns to event payment settings and registrations

Revision ID: add_event_payment_gateway
Revises: add_event_payments
Create Date: 2026-12-11

Additive only. Existing organisations default to 'UPI' so existing Direct UPI
settings and open/paid registrations continue working unchanged.
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_event_payment_gateway'
down_revision = 'add_event_payments'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('event_payment_settings',
                  sa.Column('payment_provider', sa.String(20), nullable=False, server_default='UPI'))
    op.add_column('event_payment_settings', sa.Column('gateway_key_id', sa.String(120), nullable=True))
    op.add_column('event_payment_settings', sa.Column('gateway_key_secret', sa.String(255), nullable=True))
    op.add_column('event_payment_settings', sa.Column('gateway_webhook_secret', sa.String(255), nullable=True))

    op.add_column('event_registrations', sa.Column('gateway_order_id', sa.String(64), nullable=True))
    op.add_column('event_registrations', sa.Column('gateway_payment_id', sa.String(64), nullable=True))
    op.add_column('event_registrations', sa.Column('gateway_qr_id', sa.String(64), nullable=True))
    op.add_column('event_registrations', sa.Column('gateway_qr_url', sa.Text(), nullable=True))
    op.create_index('ix_event_registrations_gateway_order_id', 'event_registrations', ['gateway_order_id'])
    op.create_index('ix_event_registrations_gateway_payment_id', 'event_registrations', ['gateway_payment_id'])


def downgrade():
    op.drop_index('ix_event_registrations_gateway_payment_id', table_name='event_registrations')
    op.drop_index('ix_event_registrations_gateway_order_id', table_name='event_registrations')
    for column in ('gateway_qr_url', 'gateway_qr_id', 'gateway_payment_id', 'gateway_order_id'):
        op.drop_column('event_registrations', column)
    for column in ('gateway_webhook_secret', 'gateway_key_secret', 'gateway_key_id', 'payment_provider'):
        op.drop_column('event_payment_settings', column)
