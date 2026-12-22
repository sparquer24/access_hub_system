"""Entrances, per-camera direction configuration (with history) and entrance crossings

Revision ID: add_entrance_crossings
Revises: add_employee_onboarding
Create Date: 2026-12-22

Additive only: four new tables, nothing existing changes. Cameras without an entrance
configuration keep recording attendance from their CHECK_IN / CHECK_OUT type as before.

NOTE: chained after add_employee_onboarding (both live uncommitted in the same worktree).
add_person_tracking_sessions (branch feature/person-tracking-sessions) revises
add_push_subscriptions too: re-parent it onto this one when that branch is merged.
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_entrance_crossings'
down_revision = 'add_employee_onboarding'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'entrances',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('location_id', sa.String(36), sa.ForeignKey('locations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('correlation_window_seconds', sa.Float(), nullable=False, server_default='10'),
        sa.Column('hold_seconds', sa.Float(), nullable=False, server_default='4'),
        sa.Column('realtime_delay_seconds', sa.Float(), nullable=False, server_default='15'),
        sa.Column('max_delay_seconds', sa.Float(), nullable=False, server_default='300'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_entrances_organization_id', 'entrances', ['organization_id'])
    op.create_index('uq_org_entrance_name_active', 'entrances', ['organization_id', 'name'], unique=True,
                    postgresql_where=sa.text('deleted_at IS NULL'))

    op.create_table(
        'camera_entrance_configs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('camera_id', sa.String(36), sa.ForeignKey('cameras.id', ondelete='CASCADE'), nullable=False),
        sa.Column('entrance_id', sa.String(36), sa.ForeignKey('entrances.id', ondelete='CASCADE'), nullable=False),
        sa.Column('config', sa.JSON(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('status', sa.String(30), nullable=False, server_default='validation_required'),
        sa.Column('validated_version', sa.Integer(), nullable=True),
        sa.Column('validation_result', sa.JSON(), nullable=True),
        sa.Column('validated_at', sa.DateTime(), nullable=True),
        sa.Column('validated_by', sa.String(120), nullable=True),
        sa.Column('active_config', sa.JSON(), nullable=True),
        sa.Column('active_version', sa.Integer(), nullable=True),
        sa.Column('activated_at', sa.DateTime(), nullable=True),
        sa.Column('activated_by', sa.String(120), nullable=True),
        sa.Column('updated_by', sa.String(120), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('camera_id', name='uq_camera_entrance_configs_camera_id'),
    )
    op.create_index('ix_camera_entrance_configs_organization_id', 'camera_entrance_configs', ['organization_id'])
    op.create_index('ix_camera_entrance_configs_entrance_id', 'camera_entrance_configs', ['entrance_id'])

    op.create_table(
        'camera_entrance_config_history',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('camera_id', sa.String(36), sa.ForeignKey('cameras.id', ondelete='CASCADE'), nullable=False),
        sa.Column('entrance_id', sa.String(36), sa.ForeignKey('entrances.id', ondelete='CASCADE'), nullable=True),
        sa.Column('version', sa.Integer(), nullable=True),
        sa.Column('action', sa.String(30), nullable=False),
        sa.Column('snapshot', sa.JSON(), nullable=True),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('actor', sa.String(120), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_camera_entrance_config_history_organization_id', 'camera_entrance_config_history',
                    ['organization_id'])
    op.create_index('ix_camera_entrance_config_history_camera_id', 'camera_entrance_config_history', ['camera_id'])
    op.create_index('ix_camera_entrance_config_history_created_at', 'camera_entrance_config_history', ['created_at'])

    op.create_table(
        'entrance_crossings',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('entrance_id', sa.String(36), sa.ForeignKey('entrances.id', ondelete='CASCADE'), nullable=False),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('direction', sa.String(10), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('capture_time', sa.DateTime(), nullable=False),
        sa.Column('first_received_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('finalize_after', sa.DateTime(), nullable=True),
        sa.Column('finalized_at', sa.DateTime(), nullable=True),
        sa.Column('delay_seconds', sa.Float(), nullable=True),
        sa.Column('delayed', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('confidence', sa.Float(), nullable=True),
        sa.Column('camera_id', sa.String(36), sa.ForeignKey('cameras.id', ondelete='SET NULL'), nullable=True),
        sa.Column('config_version', sa.Integer(), nullable=True),
        sa.Column('observations', sa.JSON(), nullable=False),
        sa.Column('uncertain_reason', sa.String(60), nullable=True),
        sa.Column('review_note', sa.Text(), nullable=True),
        sa.Column('reviewed_by', sa.String(120), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(), nullable=True),
        sa.Column('attendance_record_id', sa.String(36),
                  sa.ForeignKey('attendance_records.id', ondelete='SET NULL'), nullable=True),
        sa.Column('presence_event_id', sa.String(36), nullable=True),
        sa.Column('snapshot_b64', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_entrance_crossings_organization_id', 'entrance_crossings', ['organization_id'])
    op.create_index('ix_entrance_crossings_entrance_id', 'entrance_crossings', ['entrance_id'])
    op.create_index('ix_entrance_crossings_employee_id', 'entrance_crossings', ['employee_id'])
    op.create_index('ix_entrance_crossings_status', 'entrance_crossings', ['status'])
    op.create_index('ix_entrance_crossings_capture_time', 'entrance_crossings', ['capture_time'])
    op.create_index('ix_entrance_crossings_finalize_after', 'entrance_crossings', ['finalize_after'])
    op.create_index('ix_entrance_crossings_lookup', 'entrance_crossings', ['entrance_id', 'employee_id', 'capture_time'])


def downgrade():
    op.drop_table('entrance_crossings')
    op.drop_table('camera_entrance_config_history')
    op.drop_table('camera_entrance_configs')
    op.drop_table('entrances')
