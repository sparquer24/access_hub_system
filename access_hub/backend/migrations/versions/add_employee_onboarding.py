"""Private employee applications and encrypted supporting files."""
from alembic import op
import sqlalchemy as sa

revision = 'add_employee_onboarding'
down_revision = 'add_task_sessions'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'employee_onboarding',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('department_id', sa.String(36), sa.ForeignKey('departments.id'), nullable=False),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('email', sa.String(120), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('job', sa.JSON(), nullable=False),
        sa.Column('state', sa.String(20), nullable=False),
        sa.Column('step', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('draft', sa.LargeBinary()),
        sa.Column('checks', sa.JSON(), nullable=False),
        sa.Column('correction', sa.JSON()),
        sa.Column('history', sa.JSON(), nullable=False),
        sa.Column('token_hash', sa.String(64), unique=True),
        sa.Column('code_hash', sa.String(64)),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('session_hash', sa.String(64), unique=True),
        sa.Column('session_until', sa.DateTime()),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id'), unique=True),
    )
    op.create_index('ix_onboard_queue', 'employee_onboarding', ['organization_id', 'department_id', 'updated_at'])
    active = sa.text("state != 'revoked'")
    op.create_index('uq_onboard_email', 'employee_onboarding', ['organization_id', 'email'],
                    unique=True, postgresql_where=active, sqlite_where=active)
    op.create_table(
        'onboarding_files',
        sa.Column('application_id', sa.String(36), sa.ForeignKey('employee_onboarding.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('kind', sa.String(32), primary_key=True),
        sa.Column('content', sa.LargeBinary(), nullable=False),
    )


def downgrade():
    op.drop_table('onboarding_files')
    op.drop_table('employee_onboarding')
