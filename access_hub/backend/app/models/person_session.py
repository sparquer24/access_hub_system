from datetime import datetime
import uuid

from ..extensions import db


def _iso(value):
    # stored as UTC; the "Z" makes browsers show local time
    return (value.isoformat() + "Z") if value else None


class PersonTrackingSession(db.Model):
    """
    One person's visit in front of one camera, from entry to confirmed exit, as the face
    recognizer followed it (face-recognizer core/person_sessions.py). Written once, when the
    visit ends; session_id is unique, so a resent report never adds a second row.

    outcome: recognized | unknown | spoof | no_face | uncertain
      no_face    a confirmed, moving person whose face was never usable in the whole visit,
                 exit confirmed: raises a 'person_no_face' alert (where unknown-person alerts
                 are on)
      uncertain  the recognizer could not stand behind any outcome (reason says why:
                 face_undecided, recognition_unavailable, not_moving, camera_lost,
                 clothing_match); never alerted
    """
    __tablename__ = "person_tracking_sessions"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = db.Column(db.String(64), nullable=False, unique=True)
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id", ondelete="CASCADE"),
                                nullable=False, index=True)
    camera_id = db.Column(db.String(36), db.ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True,
                          index=True)
    entry_at = db.Column(db.DateTime, nullable=False, index=True)
    exit_at = db.Column(db.DateTime, nullable=True)
    duration_seconds = db.Column(db.Float, nullable=True)
    outcome = db.Column(db.String(20), nullable=False)
    reason = db.Column(db.String(40), nullable=True)
    # Who their face matched (outcome recognized)
    person_type = db.Column(db.String(20), nullable=True)
    person_id = db.Column(db.String(36), nullable=True)
    confidence = db.Column(db.Float, nullable=True)
    # Face detection history: frames seen (each one a face-detection attempt), faces found,
    # usable ones, poor ones, usable ones the lookup failed for
    frames = db.Column(db.Integer, nullable=False, default=0)
    person_frames = db.Column(db.Integer, nullable=False, default=0)
    faces_detected = db.Column(db.Integer, nullable=False, default=0)
    usable_faces = db.Column(db.Integer, nullable=False, default=0)
    poor_quality_faces = db.Column(db.Integer, nullable=False, default=0)
    recognition_errors = db.Column(db.Integer, nullable=False, default=0)
    # never_detected | poor_quality_only | usable | recognition_unavailable
    face_status = db.Column(db.String(30), nullable=True)
    # confirmed (frames kept coming without them) | camera_lost
    exit_status = db.Column(db.String(20), nullable=True)
    track_ids = db.Column(db.JSON, nullable=True)
    rejoins = db.Column(db.Integer, nullable=False, default=0)
    # e.g. "hair=black, shirt=blue, pants=black"
    appearance = db.Column(db.String(160), nullable=True)
    alert_id = db.Column(db.String(36), db.ForeignKey("alerts.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    camera = db.relationship("Camera", foreign_keys=[camera_id])

    def summary(self):
        """What an alert shows about the visit: tracking id, entry, exit, time in view, face detection."""
        return {
            "session_id": self.session_id,
            "entry_at": _iso(self.entry_at),
            "exit_at": _iso(self.exit_at),
            "duration_seconds": self.duration_seconds,
            "outcome": self.outcome,
            "face_attempts": self.frames,
            "faces_detected": self.faces_detected,
            "usable_faces": self.usable_faces,
            "face_status": self.face_status,
            "exit_status": self.exit_status,
            "appearance": self.appearance,
        }

    def to_dict(self):
        iso = _iso

        return {
            "id": self.id,
            "session_id": self.session_id,
            "organization_id": self.organization_id,
            "camera_id": self.camera_id,
            "camera_name": self.camera.name if self.camera else None,
            "entry_at": iso(self.entry_at),
            "exit_at": iso(self.exit_at),
            "duration_seconds": self.duration_seconds,
            "outcome": self.outcome,
            "reason": self.reason,
            "person_type": self.person_type,
            "person_id": self.person_id,
            "confidence": self.confidence,
            "frames": self.frames,
            "person_frames": self.person_frames,
            "faces_detected": self.faces_detected,
            "usable_faces": self.usable_faces,
            "poor_quality_faces": self.poor_quality_faces,
            "recognition_errors": self.recognition_errors,
            "face_status": self.face_status,
            "exit_status": self.exit_status,
            "track_ids": self.track_ids or [],
            "rejoins": self.rejoins,
            "appearance": self.appearance,
            "alert_id": self.alert_id,
        }
