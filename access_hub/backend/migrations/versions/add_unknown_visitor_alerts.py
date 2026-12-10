"""Make visitor_id nullable in alerts and visitor_alerts for unknown visitor alerts

Revision ID: add_unknown_visitor_alerts
Revises: add_visitor_preregistration
Create Date: 2026-11-09
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_unknown_visitor_alerts'
down_revision = 'add_visitor_preregistration'
branch_labels = None
depends_on = None


def upgrade():
    # Make visitor_id and camera_id nullable in alerts table
    with op.batch_alter_table('alerts', schema=None) as batch_op:
        batch_op.alter_column('visitor_id', existing_type=sa.String(36), nullable=True)
        batch_op.alter_column('camera_id', existing_type=sa.String(36), nullable=True)

    # Make visitor_id nullable in visitor_alerts table
    with op.batch_alter_table('visitor_alerts', schema=None) as batch_op:
        batch_op.alter_column('visitor_id', existing_type=sa.String(36), nullable=True)


def downgrade():
    with op.batch_alter_table('visitor_alerts', schema=None) as batch_op:
        batch_op.alter_column('visitor_id', existing_type=sa.String(36), nullable=False)

    with op.batch_alter_table('alerts', schema=None) as batch_op:
        batch_op.alter_column('camera_id', existing_type=sa.String(36), nullable=False)
        batch_op.alter_column('visitor_id', existing_type=sa.String(36), nullable=False)
