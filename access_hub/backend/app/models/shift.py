from ..extensions import db
from datetime import datetime
import uuid


class Shift(db.Model):
    """
    Work shift definition for employees.
    Defines working hours, grace period, overtime threshold,
    break duration, and night-shift flag.
    """
    __tablename__ = "shifts"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))

    # Organization relationship
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    organization = db.relationship("Organization", back_populates="shifts")

    name = db.Column(db.String(128), nullable=False, index=True)
    description = db.Column(db.String(255), nullable=True)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)

    # Grace period in minutes for late check-in
    grace_period_minutes = db.Column(db.Integer, default=15)

    # Overtime: hours worked beyond this threshold count as overtime
    overtime_threshold_hours = db.Column(db.Float, default=8.0)

    # Break duration excluded from worked hours calculation
    break_duration_minutes = db.Column(db.Integer, default=0)

    # Night shift flag (affects payroll multipliers and reports)
    is_night_shift = db.Column(db.Boolean, default=False)

    # Working days (array of integers: 0=Sunday, 1=Monday, ..., 6=Saturday)
    # Example: [1,2,3,4,5] for Monday to Friday
    working_days = db.Column(db.JSON, default=[1, 2, 3, 4, 5])

    # Status
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)

    # Audit timestamps
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    employees = db.relationship("Employee", back_populates="shift")

    __table_args__ = (
        db.Index('ix_shifts_org_active', 'organization_id', 'is_active'),
    )

    @property
    def duration_hours(self):
        """Total nominal shift duration in hours (ignoring break)."""
        if not self.start_time or not self.end_time:
            return 0.0
        from datetime import timedelta
        start_dt = datetime.combine(datetime.today(), self.start_time)
        end_dt = datetime.combine(datetime.today(), self.end_time)
        if end_dt <= start_dt:
            end_dt += timedelta(days=1)  # overnight shift
        return (end_dt - start_dt).total_seconds() / 3600

    def to_dict(self):
        """Convert shift to dictionary"""
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "name": self.name,
            "description": self.description,
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "grace_period_minutes": self.grace_period_minutes,
            "overtime_threshold_hours": self.overtime_threshold_hours if self.overtime_threshold_hours is not None else 8.0,
            "break_duration_minutes": self.break_duration_minutes if self.break_duration_minutes is not None else 0,
            "is_night_shift": self.is_night_shift if self.is_night_shift is not None else False,
            "working_days": self.working_days,
            "is_active": self.is_active,
            "duration_hours": round(self.duration_hours, 2),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    def __repr__(self):
        return f"<Shift {self.name}>"
