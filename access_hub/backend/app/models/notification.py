"""
Notification model for system, attendance, absence, and leave alerts.
"""
from ..extensions import db
from datetime import datetime
import uuid


class Notification(db.Model):
    """
    In-app and realtime notifications for users (late arrivals, absences, leave decisions, etc.)
    """
    __tablename__ = "notifications"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))

    # Tenant isolation
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    organization = db.relationship("Organization", backref="notifications")

    # Target recipient (nullable if org-wide or role-broadcast)
    user_id = db.Column(db.String(36), db.ForeignKey("users.id"), nullable=True, index=True)
    user = db.relationship("User", backref="notifications")

    # Associated employee (if applicable)
    employee_id = db.Column(db.String(36), db.ForeignKey("employees.id"), nullable=True, index=True)
    employee = db.relationship("Employee", backref="notifications")

    # Notification classification
    # Types: late_arrival, absent, leave_decision, leave_request, correction_decision, system
    type = db.Column(db.String(50), nullable=False)

    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)
    data = db.Column(db.JSON, nullable=True)  # Context payload (e.g. { "leave_id": "...", "minutes_late": 25 })

    # Read state
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    read_at = db.Column(db.DateTime, nullable=True)

    # Timestamps
    # Indexed by ix_notifications_created_at below (index=True here declared it twice)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.Index('ix_notifications_org_user_read', 'organization_id', 'user_id', 'is_read'),
        db.Index('ix_notifications_created_at', 'created_at'),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "user_id": self.user_id,
            "employee_id": self.employee_id,
            "employee_name": self.employee.full_name if self.employee else None,
            "type": self.type,
            "title": self.title,
            "message": self.message,
            "data": self.data or {},
            "is_read": self.is_read,
            "read_at": self.read_at.isoformat() if self.read_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    def __repr__(self):
        return f"<Notification {self.id} type={self.type} is_read={self.is_read}>"
