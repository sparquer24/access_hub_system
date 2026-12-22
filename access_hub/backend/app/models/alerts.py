from ..extensions import db
from datetime import datetime
import uuid

# A confirmed person left a camera's view without their face ever being usable
NO_FACE_ALERT = "person_no_face"
NO_FACE_NAME = "Person (face not seen)"


class Alert(db.Model):
    """
    Unified platform alert table (VMS/AMS/ANPR/analytics).
    DS inserts alerts here. Backend/frontend later updates handling fields.
    """
    __tablename__ = "alerts"
    __table_args__ = (db.Index("uq_alerts_dedup_key", "dedup_key", unique=True),)

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))

    # Relationships (FKs)
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id"), nullable=False, index=True)
    visitor_id = db.Column(db.String(36), db.ForeignKey("visitors.id"), nullable=True, index=True)
    # Employee alerts (access rules: restricted zone, after hours, blocklist, former employee)
    employee_id = db.Column(db.String(36), db.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True,
                            index=True)
    # critical | warning | info (None on alerts from before access rules)
    severity = db.Column(db.String(20), nullable=True)
    camera_id = db.Column(db.String(36), db.ForeignKey("cameras.id"), nullable=True, index=True)
    # Where it happened (the camera's location and floor at the time)
    location_id = db.Column(db.String(36), db.ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)
    floor = db.Column(db.String(100), nullable=True)
    # Why the person was not allowed: unregistered_person, no_active_visit,
    # visit_expired, floor_not_allowed, ...
    reason = db.Column(db.String(50), nullable=True)
    # Further sightings of the same person at the same camera while unhandled
    sighting_count = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    last_seen_at = db.Column(db.DateTime, nullable=True)
    # The person's tracking session (face recognizer), for camera alerts about one person's visit:
    # unknown person, spoof, person left without face. dedup_key = "<camera>:<session>:<type>" is
    # unique, so one visit raises each kind of alert at most once, whatever retries or replays.
    session_id = db.Column(db.String(64), nullable=True, index=True)
    dedup_key = db.Column(db.String(160), nullable=True)

    # Alert payload
    alert_type = db.Column(db.String(50), nullable=False)   # e.g., unauthorized, blacklist_hit, overstay, etc.
    alert_time = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    annotated_image_base64 = db.Column(db.Text, nullable=True)

    # Handling fields (filled AFTER alert is handled)
    alert_status = db.Column(
        db.String(50),
        nullable=False,
        default="yet_to_handle",  # values: yet_to_handle, handled
        index=True,
    )
    handled_by = db.Column(db.String(36), nullable=True, index=True)  # user id
    handled_at = db.Column(db.DateTime, nullable=True)

    # Audit
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    organization = db.relationship("Organization", backref="alerts")

    # IMPORTANT: avoid clashing with OrganizationVisitor.alerts (already used for visitor_alerts).
    visitor = db.relationship("OrganizationVisitor", backref="platform_alerts")

    employee = db.relationship("Employee", foreign_keys=[employee_id])
    camera = db.relationship("Camera", backref="alerts")
    location = db.relationship("Location", foreign_keys=[location_id])
    tracking_session = db.relationship(
        "PersonTrackingSession",
        primaryjoin="foreign(Alert.session_id) == PersonTrackingSession.session_id",
        viewonly=True, uselist=False,
    )

    def to_dict(self):
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "visitor_id": self.visitor_id,
            "visitor_name": (self.visitor.name if self.visitor
                             else self.employee.full_name if self.employee
                             else NO_FACE_NAME if self.alert_type == NO_FACE_ALERT else "Unknown Visitor"),
            "employee_id": self.employee_id,
            "severity": self.severity,
            "camera_id": self.camera_id,
            "camera_name": self.camera.name if self.camera else None,
            "location_id": self.location_id,
            "location_name": self.location.name if self.location else None,
            "floor": self.floor,
            "reason": self.reason,
            "sighting_count": self.sighting_count or 1,
            "last_seen_at": self.last_seen_at.isoformat() if self.last_seen_at else None,
            "alert_type": self.alert_type,
            "alert_time": self.alert_time.isoformat() if self.alert_time else None,
            "alert_status": self.alert_status,
            "handled_by": self.handled_by,
            "handled_at": self.handled_at.isoformat() if self.handled_at else None,
            "annotated_image_base64": self.annotated_image_base64,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "session_id": self.session_id,
            "tracking": self.tracking_summary(),
        }

    def tracking_summary(self):
        """The tracking session behind the alert (entry, exit, time in view, face detection), or None."""
        s = self.tracking_session if self.session_id else None
        return s.summary() if s is not None else None

    def __repr__(self):
        return f"<Alert {self.id} type={self.alert_type} status={self.alert_status}>"
