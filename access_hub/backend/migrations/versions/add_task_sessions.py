"""Employee task timers with one active session per employee."""
from alembic import op
import sqlalchemy as sa

revision = 'add_task_sessions'
down_revision = 'add_event_gateway_payments'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'task_sessions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id'), nullable=False),
        sa.Column('task', sa.String(160), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('stopped_at', sa.DateTime()),
        sa.CheckConstraint('stopped_at >= started_at', name='ck_task_session_order'),
    )
    op.create_index('ix_task_org_start', 'task_sessions', ['organization_id', 'started_at'])
    running = sa.text('stopped_at IS NULL')
    op.create_index('uq_running_task', 'task_sessions', ['employee_id'], unique=True,
                    postgresql_where=running, sqlite_where=running)


def downgrade():
    op.drop_table('task_sessions')
