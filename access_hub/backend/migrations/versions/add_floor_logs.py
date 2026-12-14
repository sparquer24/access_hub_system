"""Unified floor logs for employees, visitors and unrecognised people; alert location/reason

Revision ID: add_floor_logs
Revises: camera_name_unique_active
Create Date: 2026-11-17 18:30:00

visitor_movement_logs could only hold registered visitors (visitor_id NOT NULL, no
organization, camera or person type) and nothing ever wrote to it, so the Floor
Logs screen was always empty. floor_logs records every movement the cameras,
reception and the kiosk see. Rows already in visitor_movement_logs are copied over;
the old table is left in place (read by nothing new).

Alerts gain where/why columns so each alert links to its location and floor and
says why the person was not allowed, plus a sighting counter so one lingering
person doesn't raise a new alert every 30 seconds.
"""
from alembic import op
import sqlalchemy as sa


revision = 'add_floor_logs'
down_revision = 'camera_name_unique_active'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'floor_logs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('person_type', sa.String(20), nullable=False),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('visitor_id', sa.String(36), sa.ForeignKey('visitors.id', ondelete='SET NULL'), nullable=True),
        sa.Column('visit_id', sa.String(36), sa.ForeignKey('visitor_history_details.id', ondelete='SET NULL'), nullable=True),
        sa.Column('person_name', sa.String(255), nullable=True),
        sa.Column('access_status', sa.String(20), nullable=False, server_default='authorized'),
        sa.Column('reason', sa.String(50), nullable=True),
        sa.Column('direction', sa.String(10), nullable=False, server_default='SEEN'),
        sa.Column('source', sa.String(20), nullable=False, server_default='camera'),
        sa.Column('camera_id', sa.String(36), sa.ForeignKey('cameras.id', ondelete='SET NULL'), nullable=True),
        sa.Column('location_id', sa.String(36), sa.ForeignKey('locations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('floor', sa.String(100), nullable=True),
        sa.Column('building', sa.String(128), nullable=True),
        sa.Column('first_seen_at', sa.DateTime(), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(), nullable=False),
        sa.Column('sighting_count', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('confidence', sa.Float(), nullable=True),
        sa.Column('alert_id', sa.String(36), sa.ForeignKey('alerts.id', ondelete='SET NULL'), nullable=True),
        sa.Column('presence_event_id', sa.String(36), sa.ForeignKey('presence_events.id', ondelete='SET NULL'), nullable=True),
        sa.Column('attendance_record_id', sa.String(36), sa.ForeignKey('attendance_records.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('idx_floor_logs_org_time', 'floor_logs', ['organization_id', 'first_seen_at'])
    op.create_index('idx_floor_logs_org_type_time', 'floor_logs', ['organization_id', 'person_type', 'first_seen_at'])
    op.create_index('idx_floor_logs_org_status_time', 'floor_logs', ['organization_id', 'access_status', 'first_seen_at'])
    op.create_index('idx_floor_logs_merge', 'floor_logs', ['organization_id', 'camera_id', 'person_type', 'last_seen_at'])
    op.create_index('ix_floor_logs_employee_id', 'floor_logs', ['employee_id'])
    op.create_index('ix_floor_logs_visitor_id', 'floor_logs', ['visitor_id'])
    op.create_index('ix_floor_logs_camera_id', 'floor_logs', ['camera_id'])

    # Legacy visitor movements (none were ever written by the app, but keep any
    # that came from elsewhere). The initial schema created visitor_movement_logs
    # without status/tower; on older databases the app added them at runtime
    # (VisitorService._ensure_visitor_movement_status_column), but a fresh database
    # reaches this point without them, so add them here before reading them.
    op.execute("ALTER TABLE visitor_movement_logs ADD COLUMN IF NOT EXISTS status VARCHAR(20)")
    op.execute("ALTER TABLE visitor_movement_logs ADD COLUMN IF NOT EXISTS tower VARCHAR(100)")
    op.execute("""
        INSERT INTO floor_logs (id, organization_id, person_type, visitor_id, person_name,
                                access_status, reason, direction, source, floor, building,
                                first_seen_at, last_seen_at, sighting_count, created_at, updated_at)
        SELECT m.id, v.organization_id, 'visitor', m.visitor_id, v.name,
               CASE WHEN lower(coalesce(m.status, '')) IN ('unauthorised', 'unauthorized')
                    THEN 'unauthorized' ELSE 'authorized' END,
               'legacy_movement_log', 'SEEN', 'camera', m.floor, m.tower,
               m.entry_time, coalesce(m.exit_time, m.entry_time), 1, m.created_at, m.created_at
        FROM visitor_movement_logs m
        JOIN visitors v ON v.id = m.visitor_id
    """)

    with op.batch_alter_table('alerts') as batch_op:
        batch_op.add_column(sa.Column('location_id', sa.String(36), nullable=True))
        batch_op.add_column(sa.Column('floor', sa.String(100), nullable=True))
        batch_op.add_column(sa.Column('reason', sa.String(50), nullable=True))
        batch_op.add_column(sa.Column('sighting_count', sa.Integer(), nullable=False, server_default='1'))
        batch_op.add_column(sa.Column('last_seen_at', sa.DateTime(), nullable=True))
        batch_op.create_foreign_key('fk_alerts_location_id', 'locations', ['location_id'], ['id'], ondelete='SET NULL')
    # Alert lists filter by organization + status and sort by time
    op.create_index('idx_alerts_org_status_time', 'alerts', ['organization_id', 'alert_status', 'alert_time'])

    # Fill in where past alerts happened, from their camera
    op.execute("""
        UPDATE alerts a
        SET location_id = c.location_id, floor = l.floor
        FROM cameras c LEFT JOIN locations l ON l.id = c.location_id
        WHERE a.camera_id = c.id AND a.location_id IS NULL
    """)
    op.execute("UPDATE alerts SET reason = 'unregistered_person' WHERE reason IS NULL AND visitor_id IS NULL")


def downgrade():
    op.drop_index('idx_alerts_org_status_time', table_name='alerts')
    with op.batch_alter_table('alerts') as batch_op:
        batch_op.drop_constraint('fk_alerts_location_id', type_='foreignkey')
        batch_op.drop_column('last_seen_at')
        batch_op.drop_column('sighting_count')
        batch_op.drop_column('reason')
        batch_op.drop_column('floor')
        batch_op.drop_column('location_id')
    op.drop_table('floor_logs')
