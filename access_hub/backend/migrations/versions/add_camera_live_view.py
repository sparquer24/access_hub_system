"""Add live view settings to cameras

Revision ID: add_camera_live_view
Revises: add_alerts_table
Create Date: 2026-11-03 12:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'add_camera_live_view'
down_revision = 'add_alerts_table'
branch_labels = None
depends_on = None


def upgrade():
    """Add live view / face overlay switches to cameras (existing cameras get the defaults)"""
    op.add_column('cameras', sa.Column('live_view_enabled', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('cameras', sa.Column('face_overlay_enabled', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('cameras', sa.Column('overlay_show_names', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('cameras', sa.Column('overlay_show_confidence', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    """Remove live view settings from cameras"""
    op.drop_column('cameras', 'overlay_show_confidence')
    op.drop_column('cameras', 'overlay_show_names')
    op.drop_column('cameras', 'face_overlay_enabled')
    op.drop_column('cameras', 'live_view_enabled')
