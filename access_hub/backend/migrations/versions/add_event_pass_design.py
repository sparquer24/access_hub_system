"""Event pass design: pass category and access areas per registration type, event
banner and pass settings, organisation branding for passes

Revision ID: add_event_pass_design
Revises: add_access_rules
Create Date: 2026-12-08

Additive only. Existing registration types get a pass category from their kind
(group and company types print as Group passes, the rest as General), so passes
already issued keep working and simply gain the new design.
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_event_pass_design'
down_revision = 'add_access_rules'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('event_registration_types',
                  sa.Column('pass_category', sa.String(16), nullable=False, server_default='GENERAL'))
    op.add_column('event_registration_types', sa.Column('access_areas', sa.JSON(), nullable=True))
    op.execute("UPDATE event_registration_types SET pass_category = 'GROUP' WHERE kind IN ('GROUP', 'COMPANY')")

    op.add_column('events', sa.Column('pass_settings', sa.JSON(), nullable=True))
    op.add_column('events', sa.Column('banner_image', sa.Text(), nullable=True))
    op.add_column('events', sa.Column('banner_version', sa.String(16), nullable=True))

    op.create_table(
        'event_branding',
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                  primary_key=True),
        sa.Column('logo', sa.Text(), nullable=True),
        sa.Column('logo_version', sa.String(16), nullable=True),
        sa.Column('primary_color', sa.String(7), nullable=True),
        sa.Column('accent_color', sa.String(7), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table('event_branding')
    op.drop_column('events', 'banner_version')
    op.drop_column('events', 'banner_image')
    op.drop_column('events', 'pass_settings')
    op.drop_column('event_registration_types', 'access_areas')
    op.drop_column('event_registration_types', 'pass_category')
