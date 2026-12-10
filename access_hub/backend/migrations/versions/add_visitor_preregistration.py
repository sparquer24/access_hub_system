"""Add visitor pre-registration columns to visitor_history_details

Revision ID: add_visitor_preregistration
Revises: add_notifications_table
Create Date: 2026-11-09
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_visitor_preregistration'
down_revision = 'add_notifications_table'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('visitor_history_details', schema=None) as batch_op:
        batch_op.add_column(sa.Column('pass_code', sa.String(32), nullable=True))
        batch_op.add_column(sa.Column('qr_code_data', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('host_employee_id', sa.String(36), sa.ForeignKey('employees.id'), nullable=True))
        batch_op.add_column(sa.Column('is_pre_registered', sa.Boolean(), nullable=False, server_default='false'))
        batch_op.add_column(sa.Column('expected_arrival_time', sa.Time(), nullable=True))
        batch_op.create_index('ix_visitor_history_pass_code', ['organization_id', 'pass_code'])
        batch_op.create_index('ix_visitor_history_host_emp', ['host_employee_id'])


def downgrade():
    with op.batch_alter_table('visitor_history_details', schema=None) as batch_op:
        batch_op.drop_index('ix_visitor_history_host_emp')
        batch_op.drop_index('ix_visitor_history_pass_code')
        batch_op.drop_column('expected_arrival_time')
        batch_op.drop_column('is_pre_registered')
        batch_op.drop_column('host_employee_id')
        batch_op.drop_column('qr_code_data')
        batch_op.drop_column('pass_code')
