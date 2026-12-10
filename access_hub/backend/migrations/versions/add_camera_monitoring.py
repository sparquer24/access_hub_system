"""Per-camera processing controls, health timestamps and camera logs

Revision ID: add_camera_monitoring
Revises: update_visitor_tracking_default
Create Date: 2026-11-17 12:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'add_camera_monitoring'
down_revision = 'update_visitor_tracking_default'
branch_labels = None
depends_on = None


def upgrade():
    # Independent processing switches. is_active stays the master switch (stream + everything);
    # these only matter while the camera is enabled. Existing cameras keep processing.
    op.add_column('cameras', sa.Column('detection_enabled', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('cameras', sa.Column('recognition_enabled', sa.Boolean(), nullable=False, server_default=sa.true()))
    # Health, persisted by the camera manager's heartbeat (live values are in Redis)
    op.add_column('cameras', sa.Column('last_frame_at', sa.DateTime(), nullable=True))
    op.add_column('cameras', sa.Column('last_activity_at', sa.DateTime(), nullable=True))
    op.add_column('cameras', sa.Column('status_changed_at', sa.DateTime(), nullable=True))

    op.create_table(
        'camera_logs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('camera_id', sa.String(36), sa.ForeignKey('cameras.id', ondelete='CASCADE'), nullable=False),
        sa.Column('event_type', sa.String(50), nullable=False),
        sa.Column('status', sa.String(10), nullable=False),  # success | warning | error
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('details', sa.JSON(), nullable=True),
        sa.Column('source', sa.String(20), nullable=False, server_default='backend'),  # api | manager | extractor | recognizer | backend
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_camera_logs_camera_created', 'camera_logs', ['camera_id', 'created_at'])
    op.create_index('ix_camera_logs_org_created', 'camera_logs', ['organization_id', 'created_at'])


def downgrade():
    op.drop_index('ix_camera_logs_org_created', table_name='camera_logs')
    op.drop_index('ix_camera_logs_camera_created', table_name='camera_logs')
    op.drop_table('camera_logs')
    op.drop_column('cameras', 'status_changed_at')
    op.drop_column('cameras', 'last_activity_at')
    op.drop_column('cameras', 'last_frame_at')
    op.drop_column('cameras', 'recognition_enabled')
    op.drop_column('cameras', 'detection_enabled')
