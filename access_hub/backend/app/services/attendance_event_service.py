"""
Camera events behind an attendance log: every time the face recognizer records a
check-in or check-out, the sighting is kept as a presence event with a snapshot of
the person, so the log can show who the camera saw and when.

Snapshots live in the images table (entity_type 'presence_event'), like other photos.
"""

import base64
import binascii

from ..extensions import db
from ..models import Image, PresenceEvent
from ..utils.snapshot_codec import compact_snapshot

SNAPSHOT_ENTITY = 'presence_event'
# The recognizer sends ~30-60 KB crops; anything far bigger is not a snapshot
MAX_SNAPSHOT_BYTES = 2 * 1024 * 1024


def _valid_jpeg(snapshot_b64):
    """The snapshot's size in bytes if it is a base64 JPEG within limits, else None."""
    if not isinstance(snapshot_b64, str) or len(snapshot_b64) > MAX_SNAPSHOT_BYTES * 4 // 3 + 4:
        return None
    try:
        raw = base64.b64decode(snapshot_b64, validate=True)
    except (binascii.Error, ValueError):
        return None
    return len(raw) if raw[:2] == b'\xff\xd8' else None


class AttendanceEventService:

    @staticmethod
    def apply_camera_event(employee, camera, event_type, event_time_local, confidence=None,
                           bbox=None, snapshot=None):
        """
        Apply a camera CHECK_IN / CHECK_OUT to the employee's attendance for the day
        (organization-local time). One record per employee per day: the earliest
        check-in wins, the latest check-out wins, and work hours are recomputed
        whichever arrives second, so a backlog processed out of order gives the
        same result (ATT-04). Each
        sighting is also kept as a presence event with its snapshot. The caller
        commits. Returns (record, presence_event or None).
        """
        import uuid
        from datetime import datetime
        from ..models import AttendanceRecord

        today = event_time_local.date()
        record = AttendanceRecord.query.filter_by(employee_id=employee.id, date=today).first()

        if event_type == 'CHECK_IN':
            if record is None:
                record = AttendanceRecord(
                    id=str(uuid.uuid4()), employee_id=employee.id, organization_id=employee.organization_id,
                    date=today, check_in_time=event_time_local, status='present',
                    review_status='auto_approved', face_match_confidence=confidence,
                )
                db.session.add(record)
            elif record.check_in_time is None or event_time_local < record.check_in_time:
                record.check_in_time = event_time_local
                if confidence:
                    record.face_match_confidence = confidence
        else:  # CHECK_OUT
            if record is None:
                record = AttendanceRecord(
                    id=str(uuid.uuid4()), employee_id=employee.id, organization_id=employee.organization_id,
                    date=today, check_out_time=event_time_local, status='present',
                    review_status='auto_approved',
                )
                db.session.add(record)
            elif record.check_out_time is None or event_time_local > record.check_out_time:
                record.check_out_time = event_time_local

        if record.check_in_time and record.check_out_time and record.check_out_time > record.check_in_time:
            diff = record.check_out_time - record.check_in_time
            record.work_hours = round(diff.total_seconds() / 3600, 2)

        presence_event = None
        if camera is not None:
            if not record.camera_id:
                record.camera_id = camera.id
            # Each sighting stays in the log with a snapshot of the person
            presence_event = AttendanceEventService.record_camera_event(
                record, camera, event_type, event_time_local,
                confidence=confidence, bbox=bbox, snapshot=snapshot,
            )
            camera.last_activity_at = datetime.utcnow()
        return record, presence_event

    @staticmethod
    def record_camera_event(record, camera, event_type, event_time, confidence=None, bbox=None, snapshot=None):
        """Add the event (and its snapshot) for `record` to the session; the caller commits."""
        event = PresenceEvent(
            organization_id=record.organization_id,
            employee_id=record.employee_id,
            camera_id=camera.id,
            location_id=camera.location_id,
            event_type=event_type,
            timestamp=event_time,
            confidence_score=confidence,
            face_bbox=bbox if isinstance(bbox, list) else None,
            review_status='auto_approved',
            attendance_record_id=record.id,
        )
        db.session.add(event)
        db.session.flush()

        size = _valid_jpeg(snapshot) if snapshot else None
        if size:
            snapshot, mime_type, size = compact_snapshot(snapshot, size)
            db.session.add(Image(
                entity_type=SNAPSHOT_ENTITY,
                entity_id=event.id,
                organization_id=record.organization_id,
                image_base64=snapshot,
                image_type='snapshot',
                file_size=size,
                mime_type=mime_type,
                capture_device='camera',
                capture_location=camera.name,
            ))
        return event

    @staticmethod
    def _snapshots(event_ids):
        if not event_ids:
            return {}
        images = Image.query.filter(
            Image.entity_type == SNAPSHOT_ENTITY,
            Image.entity_id.in_(event_ids),
            Image.deleted == False,  # noqa: E712
        ).all()
        return {img.entity_id: img for img in images}

    @staticmethod
    def list_for_record(record):
        """The record's camera events, oldest first, each with its snapshot as a data URL."""
        events = (PresenceEvent.query
                  .filter_by(attendance_record_id=record.id)
                  .order_by(PresenceEvent.timestamp.asc())
                  .all())
        snapshots = AttendanceEventService._snapshots([e.id for e in events])
        items = []
        for e in events:
            img = snapshots.get(e.id)
            items.append({
                'id': e.id,
                'event_type': e.event_type,
                'timestamp': e.timestamp.isoformat() if e.timestamp else None,
                'confidence': e.confidence_score,
                'camera': {'id': e.camera_id, 'name': e.camera.name if e.camera else None},
                'location': e.location.name if e.location else None,
                'image': f"data:{img.mime_type or 'image/jpeg'};base64,{img.image_base64}" if img else None,
            })
        return items

    @staticmethod
    def get_event(event_id):
        return PresenceEvent.query.filter_by(id=event_id).first()

    @staticmethod
    def delete_events(events):
        """Delete events and their snapshots; the caller commits."""
        ids = [e.id for e in events]
        if not ids:
            return
        Image.query.filter(
            Image.entity_type == SNAPSHOT_ENTITY, Image.entity_id.in_(ids)
        ).delete(synchronize_session=False)
        PresenceEvent.query.filter(PresenceEvent.id.in_(ids)).delete(synchronize_session=False)

    @staticmethod
    def delete_for_record(record):
        AttendanceEventService.delete_events(
            PresenceEvent.query.filter_by(attendance_record_id=record.id).all()
        )
