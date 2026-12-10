"""Create alerts table (platform alerts: VMS / AMS / ANPR / analytics)

The Alert model (app/models/alerts.py) shipped without a migration, so
`flask db upgrade` never created the table and the visitor alerts endpoint
failed with `relation "alerts" does not exist`.

Revision ID: add_alerts_table
Revises: add_stream_url
Create Date: 2026-11-02 12:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'add_alerts_table'
down_revision = 'add_stream_url'
branch_labels = None
depends_on = None

INDEXED_COLUMNS = ['organization_id', 'visitor_id', 'camera_id', 'alert_time', 'alert_status', 'handled_by']


def upgrade():
    """Create alerts table (skipped if a db.create_all() already made it)"""
    if 'alerts' in sa.inspect(op.get_bind()).get_table_names():
        return

    op.create_table(
        'alerts',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('visitor_id', sa.String(36), sa.ForeignKey('visitors.id'), nullable=False),
        sa.Column('camera_id', sa.String(36), sa.ForeignKey('cameras.id'), nullable=False),
        sa.Column('alert_type', sa.String(50), nullable=False),
        sa.Column('alert_time', sa.DateTime(), nullable=False),
        sa.Column('annotated_image_base64', sa.Text(), nullable=True),
        sa.Column('alert_status', sa.String(50), nullable=False, server_default='yet_to_handle'),
        sa.Column('handled_by', sa.String(36), nullable=True),
        sa.Column('handled_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for column in INDEXED_COLUMNS:
        op.create_index(f'ix_alerts_{column}', 'alerts', [column])


def downgrade():
    """Drop alerts table"""
    for column in INDEXED_COLUMNS:
        op.drop_index(f'ix_alerts_{column}', table_name='alerts')
    op.drop_table('alerts')
