"""Person tracking sessions, and one alert per person session (dedup key)

Revision ID: add_person_tracking_sessions
Revises: add_push_subscriptions
Create Date: 2026-12-21

Additive only: two nullable columns on alerts (existing rows keep NULL, and NULLs never clash in
a unique index), a unique index on alerts.dedup_key, and the new person_tracking_sessions table.

If the employee onboarding migration (add_employee_onboarding, also after add_push_subscriptions)
lands first, set down_revision to it so there is one head.
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_person_tracking_sessions'
down_revision = 'add_push_subscriptions'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('alerts', sa.Column('session_id', sa.String(64), nullable=True))
    op.add_column('alerts', sa.Column('dedup_key', sa.String(160), nullable=True))
    op.create_index('ix_alerts_session_id', 'alerts', ['session_id'])
    op.create_index('uq_alerts_dedup_key', 'alerts', ['dedup_key'], unique=True)

    op.create_table(
        'person_tracking_sessions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('session_id', sa.String(64), nullable=False, unique=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('camera_id', sa.String(36), sa.ForeignKey('cameras.id', ondelete='SET NULL'), nullable=True),
        sa.Column('entry_at', sa.DateTime(), nullable=False),
        sa.Column('exit_at', sa.DateTime(), nullable=True),
        sa.Column('duration_seconds', sa.Float(), nullable=True),
        sa.Column('outcome', sa.String(20), nullable=False),
        sa.Column('reason', sa.String(40), nullable=True),
        sa.Column('person_type', sa.String(20), nullable=True),
        sa.Column('person_id', sa.String(36), nullable=True),
        sa.Column('confidence', sa.Float(), nullable=True),
        sa.Column('frames', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('person_frames', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('faces_detected', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('usable_faces', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('poor_quality_faces', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('recognition_errors', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('face_status', sa.String(30), nullable=True),
        sa.Column('exit_status', sa.String(20), nullable=True),
        sa.Column('track_ids', sa.JSON(), nullable=True),
        sa.Column('rejoins', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('appearance', sa.String(160), nullable=True),
        sa.Column('alert_id', sa.String(36), sa.ForeignKey('alerts.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_person_tracking_sessions_organization_id', 'person_tracking_sessions', ['organization_id'])
    op.create_index('ix_person_tracking_sessions_camera_id', 'person_tracking_sessions', ['camera_id'])
    op.create_index('ix_person_tracking_sessions_entry_at', 'person_tracking_sessions', ['entry_at'])


def downgrade():
    op.drop_index('ix_person_tracking_sessions_entry_at', table_name='person_tracking_sessions')
    op.drop_index('ix_person_tracking_sessions_camera_id', table_name='person_tracking_sessions')
    op.drop_index('ix_person_tracking_sessions_organization_id', table_name='person_tracking_sessions')
    op.drop_table('person_tracking_sessions')
    op.drop_index('uq_alerts_dedup_key', table_name='alerts')
    op.drop_index('ix_alerts_session_id', table_name='alerts')
    op.drop_column('alerts', 'dedup_key')
    op.drop_column('alerts', 'session_id')
