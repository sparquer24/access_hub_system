"""Face enrollment status per employee

Revision ID: add_employee_enroll_status
Revises: add_camera_live_view
Create Date: 2026-11-09 12:00:00

Enrollment runs in a background thread and used to report failures only in
the backend log. These columns let the app show and retry it.
"""
from alembic import op
import sqlalchemy as sa


revision = 'add_employee_enroll_status'  # alembic ids: max 32 chars
down_revision = 'add_camera_live_view'
branch_labels = None
depends_on = None


def upgrade():
    # none | processing | enrolled | failed (NULL = never checked)
    op.add_column('employees', sa.Column('face_enrollment_status', sa.String(20), nullable=True))
    op.add_column('employees', sa.Column('face_enrollment_error', sa.String(255), nullable=True))
    op.add_column('employees', sa.Column('face_enrollment_updated_at', sa.DateTime(), nullable=True))
    op.add_column('employees', sa.Column('face_photos_enrolled', sa.Integer(), nullable=True))


def downgrade():
    op.drop_column('employees', 'face_photos_enrolled')
    op.drop_column('employees', 'face_enrollment_updated_at')
    op.drop_column('employees', 'face_enrollment_error')
    op.drop_column('employees', 'face_enrollment_status')
