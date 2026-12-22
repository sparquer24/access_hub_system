"""
Camera logs: what happened to a camera, from configuration changes in the app to stream
and processing events reported by the pipeline.
"""
import os
import time
from datetime import datetime, timedelta

from flask import current_app

from ..extensions import db
from ..models import Camera, CameraLog, Organization
from ..utils.url_safety import redact

STATUSES = ("success", "warning", "error")
SOURCES = ("api", "manager", "extractor", "recognizer", "backend")

# Known event types (others are accepted, so a newer pipeline can't be rejected by an older backend)
EVENT_TYPES = {
    # configuration (api)
    "camera_created", "camera_updated", "camera_deleted", "camera_enabled", "camera_disabled",
    "detection_enabled", "detection_disabled", "recognition_enabled", "recognition_disabled",
    "restart_requested",
    # stream / extraction (manager + extractor)
    "extraction_started", "extraction_stopped", "stream_connected", "stream_lost", "stream_error",
    "reconnect_attempt", "process_crashed", "status_changed", "detection_started", "detection_stopped",
    # processing (recognizer + backend)
    "recognition_result", "recognition_error", "event_rejected", "processing_error",
    # entrance crossings (backend, entrance_service) and their configuration (api)
    "entrance_crossing", "entrance_config_changed",
    # health (backend sweep, camera_health_service)
    "camera_down_alert", "camera_recovered",
}

RETENTION_DAYS = int(os.getenv("CAMERA_LOG_RETENTION_DAYS", 30))
MAX_BATCH = 200
_MESSAGE_MAX = 2000
_last_purge = 0.0


def _clean_details(details):
    if not isinstance(details, dict):
        return None
    out = {}
    for key, value in list(details.items())[:30]:
        if isinstance(value, str):
            value = redact(value)[:1000]
        elif not isinstance(value, (int, float, bool, type(None), list, dict)):
            value = str(value)
        out[str(key)[:64]] = value
    return out


class CameraLogService:

    @staticmethod
    def build(camera, event_type, status, message, details=None, source="backend", created_at=None):
        return CameraLog(
            organization_id=camera.organization_id,
            camera_id=camera.id,
            event_type=str(event_type)[:50],
            status=status if status in STATUSES else "warning",
            message=redact(message or event_type)[:_MESSAGE_MAX],
            details=_clean_details(details),
            source=source if source in SOURCES else "backend",
            created_at=created_at or datetime.utcnow(),
        )

    @classmethod
    def log(cls, camera, event_type, status, message, details=None, source="backend", commit=False):
        """Add a log entry to the session (the caller's commit saves it) or commit it now."""
        entry = cls.build(camera, event_type, status, message, details, source)
        db.session.add(entry)
        if commit:
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
                current_app.logger.exception("Could not save camera log")
        return entry

    @classmethod
    def ingest(cls, events, source):
        """
        Batch from the pipeline: [{camera_id, event_type, status, message, details?, ts?}].
        The organization always comes from the camera row. Returns (saved, skipped).
        """
        events = [e for e in (events or [])[:MAX_BATCH] if isinstance(e, dict) and e.get("camera_id")]
        ids = {e["camera_id"] for e in events}
        cameras = {c.id: c for c in Camera.query.join(Camera.organization).filter(
            Camera.id.in_(ids), Organization.is_active.is_(True), Organization.deleted_at.is_(None)
        ).all()} if ids else {}
        saved = 0
        for e in events:
            camera = cameras.get(e["camera_id"])
            if camera is None or not e.get("event_type"):
                continue
            created_at = None
            try:
                ts = float(e["ts"]) if e.get("ts") is not None else None
                # Accept the pipeline's clock unless it's clearly wrong
                if ts and abs(time.time() - ts) < 86400:
                    created_at = datetime.utcfromtimestamp(ts)
            except (TypeError, ValueError):
                pass
            db.session.add(cls.build(camera, e["event_type"], e.get("status"), e.get("message"),
                                     e.get("details"), e.get("source") or source, created_at))
            saved += 1
        db.session.commit()
        cls.purge_old()
        # Camera status reports arrive all day, which makes them a convenient hourly timer
        from .snapshot_retention_service import SnapshotRetentionService
        SnapshotRetentionService.purge_old()
        return saved, len(events) - saved

    @staticmethod
    def query(camera_id, status=None, event_type=None, since=None):
        q = CameraLog.query.filter(CameraLog.camera_id == camera_id)
        if status:
            q = q.filter(CameraLog.status.in_([s for s in status.split(",") if s in STATUSES]))
        if event_type:
            q = q.filter(CameraLog.event_type.in_(event_type.split(",")))
        if since:
            q = q.filter(CameraLog.created_at >= since)
        return q.order_by(CameraLog.created_at.desc(), CameraLog.id)

    @staticmethod
    def purge_old(force=False):
        """Delete logs past the retention period; runs at most once an hour per process."""
        global _last_purge
        if RETENTION_DAYS <= 0 or (not force and time.time() - _last_purge < 3600):
            return 0
        _last_purge = time.time()
        cutoff = datetime.utcnow() - timedelta(days=RETENTION_DAYS)
        try:
            deleted = CameraLog.query.filter(CameraLog.created_at < cutoff).delete(synchronize_session=False)
            db.session.commit()
            return deleted
        except Exception:
            db.session.rollback()
            return 0
