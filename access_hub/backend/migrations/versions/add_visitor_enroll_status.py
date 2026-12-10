"""Face enrollment status per visitor

Revision ID: add_visitor_enroll_status
Revises: add_website_to_organization
Create Date: 2026-11-26 16:40:00

Adds face_enrollment_status, face_enrollment_error, face_enrollment_updated_at,
and face_photos_enrolled to the visitors table (matching employees) so visitor
face registration status and multi-angle photo counts are tracked in Postgres.
"""
from alembic import op
import sqlalchemy as sa


revision = 'add_visitor_enroll_status'
down_revision = 'add_website_to_organization'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('visitors', sa.Column('face_enrollment_status', sa.String(20), nullable=True))
    op.add_column('visitors', sa.Column('face_enrollment_error', sa.String(255), nullable=True))
    op.add_column('visitors', sa.Column('face_enrollment_updated_at', sa.DateTime(), nullable=True))
    op.add_column('visitors', sa.Column('face_photos_enrolled', sa.Integer(), nullable=True))


def downgrade():
    op.drop_column('visitors', 'face_photos_enrolled')
    op.drop_column('visitors', 'face_enrollment_updated_at')
    op.drop_column('visitors', 'face_enrollment_error')
    op.drop_column('visitors', 'face_enrollment_status')
