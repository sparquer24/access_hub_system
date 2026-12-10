"""Camera names unique per organization among non-deleted cameras only

Revision ID: camera_name_unique_active
Revises: add_camera_monitoring
Create Date: 2026-11-17 15:00:00

The old constraint also covered soft-deleted cameras, so deleting a camera and adding
one with the same name failed with a database error.
"""
from alembic import op
import sqlalchemy as sa


revision = 'camera_name_unique_active'
down_revision = 'add_camera_monitoring'
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint('uq_org_camera_name', 'cameras', type_='unique')
    op.create_index('uq_org_camera_name_active', 'cameras', ['organization_id', 'name'], unique=True,
                    postgresql_where=sa.text('deleted_at IS NULL'))


def downgrade():
    op.drop_index('uq_org_camera_name_active', table_name='cameras')
    # Fails if a deleted and an active camera share a name; rename one first
    op.create_unique_constraint('uq_org_camera_name', 'cameras', ['organization_id', 'name'])
