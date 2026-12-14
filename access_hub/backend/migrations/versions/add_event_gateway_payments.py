"""Log every Razorpay payment of an event registration (failures, duplicates, late payments, refunds)

Revision ID: add_event_gateway_payments
Revises: add_event_payment_gateway
Create Date: 2026-12-14

Additive only: a new table. Registrations keep their own payment columns; this
is the trail behind them.
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_event_gateway_payments'
down_revision = 'add_event_payment_gateway'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'event_gateway_payments',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('registration_id', sa.String(36),
                  sa.ForeignKey('event_registrations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('organization_id', sa.String(36),
                  sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('provider', sa.String(20), nullable=False, server_default='RAZORPAY'),
        sa.Column('payment_id', sa.String(64), nullable=False),
        sa.Column('order_id', sa.String(64), nullable=True),
        sa.Column('qr_id', sa.String(64), nullable=True),
        sa.Column('amount', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('currency', sa.String(3), nullable=False, server_default='INR'),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('method', sa.String(20), nullable=True),
        sa.Column('bank_reference', sa.String(64), nullable=True),
        sa.Column('error_code', sa.String(64), nullable=True),
        sa.Column('error_description', sa.Text(), nullable=True),
        sa.Column('error_reason', sa.String(100), nullable=True),
        sa.Column('error_source', sa.String(50), nullable=True),
        sa.Column('error_step', sa.String(50), nullable=True),
        sa.Column('outcome', sa.String(20), nullable=False, server_default='PENDING'),
        sa.Column('outcome_note', sa.String(255), nullable=True),
        sa.Column('refund_id', sa.String(64), nullable=True),
        sa.Column('refund_status', sa.String(20), nullable=True),
        sa.Column('refund_error', sa.Text(), nullable=True),
        sa.Column('source', sa.String(16), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('payment_id', name='uq_event_gateway_payments_payment_id'),
    )
    op.create_index('ix_event_gateway_payments_registration_id', 'event_gateway_payments', ['registration_id'])
    op.create_index('ix_event_gateway_payments_organization_id', 'event_gateway_payments', ['organization_id'])
    op.create_index('ix_event_gateway_payments_order_id', 'event_gateway_payments', ['order_id'])


def downgrade():
    op.drop_index('ix_event_gateway_payments_order_id', table_name='event_gateway_payments')
    op.drop_index('ix_event_gateway_payments_organization_id', table_name='event_gateway_payments')
    op.drop_index('ix_event_gateway_payments_registration_id', table_name='event_gateway_payments')
    op.drop_table('event_gateway_payments')
