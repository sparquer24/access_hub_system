"""Access rules engine: zones, grants, visit zones and hours, watchlist; alert employee + severity

Revision ID: add_access_rules
Revises: add_event_management
Create Date: 2026-12-07

Nothing changes for an organization until it creates
zones: cameras without a zone keep the old visitor floor rules.
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_access_rules'
down_revision = 'add_event_management'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'access_zones',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('description', sa.String(500)),
        sa.Column('policy', sa.String(20), nullable=False, server_default='staff_only'),
        sa.Column('schedule', sa.String(20), nullable=False, server_default='always'),
        sa.Column('custom_start', sa.Time()),
        sa.Column('custom_end', sa.Time()),
        sa.Column('custom_days', sa.JSON()),
        sa.Column('alert_unknown', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('severity', sa.String(20)),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_by', sa.String(36)),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('organization_id', 'name', name='uq_access_zones_org_name'),
    )
    op.create_index('ix_access_zones_organization_id', 'access_zones', ['organization_id'])

    op.create_table(
        'access_grants',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('zone_id', sa.String(36), sa.ForeignKey('access_zones.id', ondelete='CASCADE'), nullable=False),
        sa.Column('subject_type', sa.String(30), nullable=False),
        sa.Column('subject_id', sa.String(36)),
        sa.Column('subject_value', sa.String(128)),
        sa.Column('any_time', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('valid_from', sa.DateTime()),
        sa.Column('valid_until', sa.DateTime()),
        sa.Column('note', sa.String(255)),
        sa.Column('created_by', sa.String(36)),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_access_grants_organization_id', 'access_grants', ['organization_id'])
    op.create_index('ix_access_grants_zone_id', 'access_grants', ['zone_id'])

    op.create_table(
        'visit_allowed_zones',
        sa.Column('visit_id', sa.String(36), sa.ForeignKey('visitor_history_details.id', ondelete='CASCADE'),
                  primary_key=True),
        sa.Column('zone_id', sa.String(36), sa.ForeignKey('access_zones.id', ondelete='CASCADE'), primary_key=True),
    )

    op.create_table(
        'access_watchlist',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('person_type', sa.String(20), nullable=False),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id', ondelete='CASCADE')),
        sa.Column('visitor_id', sa.String(36), sa.ForeignKey('visitors.id', ondelete='CASCADE')),
        sa.Column('level', sa.String(20), nullable=False, server_default='blocked'),
        sa.Column('reason', sa.String(500)),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('expires_at', sa.DateTime()),
        sa.Column('created_by', sa.String(36)),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_access_watchlist_organization_id', 'access_watchlist', ['organization_id'])
    op.create_index('ix_access_watchlist_employee_id', 'access_watchlist', ['employee_id'])
    op.create_index('ix_access_watchlist_visitor_id', 'access_watchlist', ['visitor_id'])

    op.add_column('cameras', sa.Column('zone_id', sa.String(36), nullable=True))
    op.create_foreign_key('fk_cameras_zone_id', 'cameras', 'access_zones', ['zone_id'], ['id'], ondelete='SET NULL')
    op.create_index('ix_cameras_zone_id', 'cameras', ['zone_id'])

    op.add_column('visitor_history_details', sa.Column('access_start_time', sa.Time(), nullable=True))
    op.add_column('visitor_history_details', sa.Column('access_end_time', sa.Time(), nullable=True))

    op.add_column('alerts', sa.Column('employee_id', sa.String(36), nullable=True))
    op.create_foreign_key('fk_alerts_employee_id', 'alerts', 'employees', ['employee_id'], ['id'], ondelete='SET NULL')
    op.create_index('ix_alerts_employee_id', 'alerts', ['employee_id'])
    op.add_column('alerts', sa.Column('severity', sa.String(20), nullable=True))


def downgrade():
    op.drop_column('alerts', 'severity')
    op.drop_index('ix_alerts_employee_id', table_name='alerts')
    op.drop_constraint('fk_alerts_employee_id', 'alerts', type_='foreignkey')
    op.drop_column('alerts', 'employee_id')

    op.drop_column('visitor_history_details', 'access_end_time')
    op.drop_column('visitor_history_details', 'access_start_time')

    op.drop_index('ix_cameras_zone_id', table_name='cameras')
    op.drop_constraint('fk_cameras_zone_id', 'cameras', type_='foreignkey')
    op.drop_column('cameras', 'zone_id')

    op.drop_table('access_watchlist')
    op.drop_table('visit_allowed_zones')
    op.drop_table('access_grants')
    op.drop_table('access_zones')
