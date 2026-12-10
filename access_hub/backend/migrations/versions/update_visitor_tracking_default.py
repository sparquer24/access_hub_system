"""Update visitor_tracking_enabled default to True

Revision ID: update_visitor_tracking_default
Revises: add_unknown_visitor_alerts
Create Date: 2026-11-13
"""

from alembic import op
import sqlalchemy as sa

revision = 'update_visitor_tracking_default'
down_revision = 'add_unknown_visitor_alerts'
branch_labels = None
depends_on = None


def upgrade():
    # Set server default to True for new records
    op.alter_column('cameras', 'visitor_tracking_enabled',
                    existing_type=sa.Boolean(),
                    server_default=sa.true(),
                    existing_nullable=True)
    # Update existing records where visitor_tracking_enabled is False or NULL to True
    op.execute(
        "UPDATE cameras SET visitor_tracking_enabled = True "
        "WHERE visitor_tracking_enabled IS FALSE OR visitor_tracking_enabled IS NULL"
    )


def downgrade():
    # Revert server default and set back to False
    op.alter_column('cameras', 'visitor_tracking_enabled',
                    existing_type=sa.Boolean(),
                    server_default=sa.false(),
                    existing_nullable=True)
    op.execute(
        "UPDATE cameras SET visitor_tracking_enabled = False "
        "WHERE visitor_tracking_enabled IS TRUE"
    )
