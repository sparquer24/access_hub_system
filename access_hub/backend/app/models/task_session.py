"""Task timers use UTC instants, independent of attendance wall-clock times."""
import uuid
from ..extensions import db


class TaskSession(db.Model):
    __tablename__ = 'task_sessions'

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id'), nullable=False)
    employee_id = db.Column(db.String(36), db.ForeignKey('employees.id'), nullable=False)
    task = db.Column(db.String(160), nullable=False)
    started_at = db.Column(db.DateTime, nullable=False)
    stopped_at = db.Column(db.DateTime)

    __table_args__ = (
        db.CheckConstraint('stopped_at >= started_at', name='ck_task_session_order'),
        db.Index('ix_task_org_start', 'organization_id', 'started_at'),
        db.Index('uq_running_task', 'employee_id', unique=True,
                 postgresql_where=stopped_at.is_(None), sqlite_where=stopped_at.is_(None)),
    )
