"""Add website column to organizations table

Revision ID: add_website_to_organization
Revises: add_floor_logs
Create Date: 2026-11-26

"""
from alembic import op
import sqlalchemy as sa


revision = 'add_website_to_organization'
down_revision = 'add_floor_logs'
branch_labels = None
depends_on = None


def upgrade():
    """Add website column to organizations table"""
    op.add_column('organizations', sa.Column('website', sa.String(255), nullable=True))


def downgrade():
    """Remove website column from organizations table"""
    op.drop_column('organizations', 'website')