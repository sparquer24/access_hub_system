"""Add shift rules columns and holidays table

Revision ID: add_shift_rules_holidays
Revises: add_employee_enroll_status
Create Date: 2026-11-09
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_shift_rules_holidays'
down_revision = 'add_employee_enroll_status'
branch_labels = None
depends_on = None


def upgrade():
    # Add extra rule columns to shifts
    with op.batch_alter_table('shifts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('overtime_threshold_hours', sa.Float(), nullable=True, server_default='8.0'))
        batch_op.add_column(sa.Column('break_duration_minutes', sa.Integer(), nullable=True, server_default='0'))
        batch_op.add_column(sa.Column('is_night_shift', sa.Boolean(), nullable=True, server_default='false'))
        batch_op.add_column(sa.Column('description', sa.String(length=255), nullable=True))

    # Create holidays table
    op.create_table(
        'holidays',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('name', sa.String(128), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('holiday_type', sa.String(32), nullable=False, server_default='public'),
        sa.Column('description', sa.String(255), nullable=True),
        sa.Column('is_recurring', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_holidays_org_date', 'holidays', ['organization_id', 'date'])


def downgrade():
    op.drop_index('ix_holidays_org_date', table_name='holidays')
    op.drop_table('holidays')
    with op.batch_alter_table('shifts', schema=None) as batch_op:
        batch_op.drop_column('description')
        batch_op.drop_column('is_night_shift')
        batch_op.drop_column('break_duration_minutes')
        batch_op.drop_column('overtime_threshold_hours')
