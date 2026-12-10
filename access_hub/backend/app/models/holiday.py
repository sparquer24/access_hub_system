"""
Holiday model — org-scoped public, restricted and optional holidays.
"""
import uuid
from datetime import datetime
from ..extensions import db


class Holiday(db.Model):
    """
    Holiday definition for an organization.
    Holidays are excluded from payable-day calculations and
    can optionally recur every year (e.g. Republic Day, Diwali fixed date).
    """
    __tablename__ = "holidays"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))

    # Tenant isolation
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    organization = db.relationship("Organization", back_populates="holidays")

    # Holiday details
    name = db.Column(db.String(128), nullable=False)
    date = db.Column(db.Date, nullable=False)
    holiday_type = db.Column(
        db.String(32),
        nullable=False,
        default="public"
    )  # public, restricted, optional

    description = db.Column(db.String(255), nullable=True)
    is_recurring = db.Column(db.Boolean, nullable=False, default=False)

    # Timestamps
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.Index('ix_holidays_org_date', 'organization_id', 'date'),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "name": self.name,
            "date": self.date.isoformat() if self.date else None,
            "holiday_type": self.holiday_type,
            "description": self.description,
            "is_recurring": self.is_recurring,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    def __repr__(self):
        return f"<Holiday {self.name} on {self.date}>"
