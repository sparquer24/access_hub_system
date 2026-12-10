from datetime import datetime
import uuid

from ..extensions import db


class FloorLog(db.Model):
    """
    Unified floor log: one row per movement of anyone on an organization's
    premises — employees, visitors and unrecognised people — whether a camera
    saw them or reception / the kiosk recorded it.

    Repeated sightings of the same known person at the same camera, in the same
    direction, within a short window update one row (last_seen_at,
    sighting_count) instead of adding duplicates. Unrecognised people are never
    merged, since two strangers can't be told apart.
    """
    __tablename__ = "floor_logs"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False)

    # Who: employee | visitor | unknown
    person_type = db.Column(db.String(20), nullable=False)
    employee_id = db.Column(db.String(36), db.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    visitor_id = db.Column(db.String(36), db.ForeignKey("visitors.id", ondelete="SET NULL"), nullable=True, index=True)
    # The visit that authorized (or should have authorized) a visitor
    visit_id = db.Column(db.String(36), db.ForeignKey("visitor_history_details.id", ondelete="SET NULL"), nullable=True)
    # Name at the time of the event, so the log reads correctly after renames/deletes
    person_name = db.Column(db.String(255), nullable=True)

    # Decision: authorized | unauthorized
    access_status = db.Column(db.String(20), nullable=False, default="authorized")
    # Why: employee, active_visit, pre_registered, no_active_visit, visit_expired,
    # floor_not_allowed, unregistered_person, reception_check_in, ...
    reason = db.Column(db.String(50), nullable=True)

    # ENTRY (check-in gate / reception check-in), EXIT, SEEN (floor camera)
    direction = db.Column(db.String(10), nullable=False, default="SEEN")
    # camera | reception | kiosk | pre_registration
    source = db.Column(db.String(20), nullable=False, default="camera")

    # Where
    camera_id = db.Column(db.String(36), db.ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True, index=True)
    location_id = db.Column(db.String(36), db.ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)
    floor = db.Column(db.String(100), nullable=True)
    building = db.Column(db.String(128), nullable=True)

    # When (organization local time, like attendance records)
    first_seen_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    last_seen_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    sighting_count = db.Column(db.Integer, nullable=False, default=1)
    confidence = db.Column(db.Float, nullable=True)

    # Links to the records this movement also produced
    alert_id = db.Column(db.String(36), db.ForeignKey("alerts.id", ondelete="SET NULL"), nullable=True)
    presence_event_id = db.Column(db.String(36), db.ForeignKey("presence_events.id", ondelete="SET NULL"), nullable=True)
    attendance_record_id = db.Column(db.String(36), db.ForeignKey("attendance_records.id", ondelete="SET NULL"), nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    camera = db.relationship("Camera", foreign_keys=[camera_id])
    location = db.relationship("Location", foreign_keys=[location_id])
    employee = db.relationship("Employee", foreign_keys=[employee_id])
    visitor = db.relationship("OrganizationVisitor", foreign_keys=[visitor_id])
    visit = db.relationship("VisitorHistoryDetails", foreign_keys=[visit_id])
    alert = db.relationship("Alert", foreign_keys=[alert_id])

    __table_args__ = (
        db.Index("idx_floor_logs_org_time", "organization_id", "first_seen_at"),
        db.Index("idx_floor_logs_org_type_time", "organization_id", "person_type", "first_seen_at"),
        db.Index("idx_floor_logs_org_status_time", "organization_id", "access_status", "first_seen_at"),
        # The merge lookup: latest row of one person at one camera
        db.Index("idx_floor_logs_merge", "organization_id", "camera_id", "person_type", "last_seen_at"),
    )

    def __repr__(self):
        return f"<FloorLog {self.person_type} {self.person_name} {self.direction} {self.access_status}>"
