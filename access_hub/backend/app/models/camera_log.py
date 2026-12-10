"""
Camera log: lifecycle, stream and processing events of one camera
(created/updated/enabled, RTSP connected/lost, extraction stopped, recognition failures, ...).
"""
from datetime import datetime
import uuid

from ..extensions import db


class CameraLog(db.Model):
    __tablename__ = "camera_logs"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    # Always taken from the camera row, never from the caller, so a log can't land in another org
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    camera_id = db.Column(db.String(36), db.ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False)
    event_type = db.Column(db.String(50), nullable=False)
    status = db.Column(db.String(10), nullable=False)  # success | warning | error
    message = db.Column(db.Text, nullable=False)
    details = db.Column(db.JSON)
    source = db.Column(db.String(20), nullable=False, default="backend")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        db.Index("ix_camera_logs_camera_created", "camera_id", "created_at"),
        db.Index("ix_camera_logs_org_created", "organization_id", "created_at"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "camera_id": self.camera_id,
            "event_type": self.event_type,
            "status": self.status,
            "message": self.message,
            "details": self.details or {},
            "source": self.source,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
