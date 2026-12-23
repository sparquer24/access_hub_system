import os
import requests  # type: ignore
from datetime import datetime
from utils.logger import setup_logger  # type: ignore

logger = setup_logger("DBClient")

ACCESS_HUB_URL      = os.getenv("ACCESS_HUB_URL", "http://fullstack-backend:5001")
INTERNAL_SERVICE_KEY = os.getenv("INTERNAL_SERVICE_KEY", "")
if not INTERNAL_SERVICE_KEY:
    logger.warning("INTERNAL_SERVICE_KEY is not set; backend calls will be rejected")

_HEADERS = {"X-Service-Key": INTERNAL_SERVICE_KEY, "Content-Type": "application/json"}


def _add_scope(payload, camera_id, organization_id):
    """The backend checks the person belongs to the camera's organization."""
    if camera_id:
        payload["camera_id"] = camera_id
    if organization_id:
        payload["organization_id"] = organization_id
    return payload


def record_attendance_event(employee_id: str, event_type: str, ts: datetime, confidence: float = None,
                            camera_id: str = None, organization_id: str = None,
                            bbox=None, snapshot: str = None):
    """
    POST to access_hub /api/internal/attendance/event.
    event_type: 'CHECK_IN' or 'CHECK_OUT'
    snapshot: base64 JPEG of the person, stored with the event for the attendance log
    """
    payload = {
        "employee_id": employee_id,
        "event_type":  event_type,
        "timestamp":   ts.isoformat() if isinstance(ts, datetime) else str(ts),
    }
    if confidence is not None:
        payload["confidence"] = confidence
    if bbox is not None:
        payload["bbox"] = [float(v) for v in bbox]
    if snapshot:
        payload["snapshot"] = snapshot
    _add_scope(payload, camera_id, organization_id)

    try:
        resp = requests.post(
            f"{ACCESS_HUB_URL}/api/internal/attendance/event",
            json=payload,
            headers=_HEADERS,
            timeout=5,
        )
        resp.raise_for_status()
        logger.info(f"[DBClient] {event_type} recorded for employee {employee_id}")
    except Exception as e:
        logger.error(f"[DBClient] Failed to record {event_type} for {employee_id}: {e}")
        return False


def record_presence_event(person_type: str, person_id: str, ts: datetime, confidence: float = None,
                          camera_id: str = None, organization_id: str = None,
                          bbox=None, snapshot: str = None):
    """
    POST to access_hub /api/internal/presence/event: a recognized person at a camera
    that doesn't record attendance (e.g. a floor camera), for the floor log.
    person_type: 'employee' | 'visitor' | 'unknown'
    """
    payload = {
        "person_type": person_type,
        "timestamp":   ts.isoformat() if isinstance(ts, datetime) else str(ts),
    }
    if person_type == "employee":
        payload["employee_id"] = person_id
    elif person_type == "visitor":
        payload["visitor_id"] = person_id
    if confidence is not None:
        payload["confidence"] = confidence
    if bbox is not None:
        payload["bbox"] = [float(v) for v in bbox]
    if snapshot:
        payload["snapshot"] = snapshot
    _add_scope(payload, camera_id, organization_id)

    try:
        resp = requests.post(
            f"{ACCESS_HUB_URL}/api/internal/presence/event",
            json=payload,
            headers=_HEADERS,
            timeout=5,
        )
        resp.raise_for_status()
        logger.info(f"[DBClient] {person_type} sighting recorded for {person_id}")
    except Exception as e:
        logger.error(f"[DBClient] Failed to record {person_type} sighting for {person_id}: {e}")
        return False


def record_crossing_event(camera_id: str, direction: str, capture_ts: float, organization_id: str = None,
                          employee_id: str = None, frame_age_seconds: float = None, track_id: str = None,
                          confidence: float = None, config_version: int = None, boundary_id: str = None,
                          test: bool = False, snapshot: str = None):
    """
    POST to access_hub /api/internal/entrance/crossing: a tracked person crossed the
    camera's configured entrance boundary (core/entrance_monitor.py).
    direction: 'ENTRY' | 'EXIT'. capture_ts: unix time of the frame where they crossed.
    The backend merges the views of every camera at the entrance into one crossing and
    decides attendance; test=True crossings (a draft configuration) never touch attendance.
    """
    payload = {
        "camera_id": camera_id,
        "direction": direction,
        "capture_ts": float(capture_ts),
        "test": bool(test),
    }
    for key, value in (("organization_id", organization_id), ("employee_id", employee_id),
                       ("frame_age_seconds", frame_age_seconds), ("track_id", track_id),
                       ("confidence", confidence), ("config_version", config_version),
                       ("boundary_id", boundary_id), ("snapshot", snapshot)):
        if value is not None:
            payload[key] = value
    try:
        resp = requests.post(
            f"{ACCESS_HUB_URL}/api/internal/entrance/crossing",
            json=payload,
            headers=_HEADERS,
            timeout=5,
        )
        resp.raise_for_status()
        logger.info(f"[DBClient] {'Test ' if test else ''}{direction} crossing sent for "
                    f"{employee_id or 'unidentified person'} at camera {camera_id}")
    except Exception as e:
        logger.error(f"[DBClient] Failed to send {direction} crossing for {employee_id} at {camera_id}: {e}")


def send_camera_logs(events):
    """POST camera log events (recognition failures) to /api/internal/cameras/logs. Never raises."""
    try:
        requests.post(
            f"{ACCESS_HUB_URL}/api/internal/cameras/logs",
            json={"source": "recognizer", "events": events},
            headers=_HEADERS,
            timeout=5,
        ).raise_for_status()
    except Exception as e:
        logger.warning(f"[DBClient] Could not send camera logs: {e}")


def record_visitor_alert(visitor_id: str, event_type: str, camera_floor: str, ts: datetime,
                         camera_id: str = None, organization_id: str = None, snapshot: str = None,
                         track_key: str = None):
    """
    POST to access_hub /api/internal/visitor-alert.
    event_type: 'authorized' or 'unauthorized'
    snapshot: base64 JPEG of the person, shown as the alert's preview
    """
    payload = {
        "visitor_id":    visitor_id,
        "event_type":    event_type,
        "camera_floor":  camera_floor,
        "timestamp":     ts.isoformat() if isinstance(ts, datetime) else str(ts),
    }
    if track_key:
        payload["track_key"] = track_key
    if snapshot:
        payload["snapshot"] = snapshot
    _add_scope(payload, camera_id, organization_id)
    try:
        resp = requests.post(
            f"{ACCESS_HUB_URL}/api/internal/visitor-alert",
            json=payload,
            headers=_HEADERS,
            timeout=5,
        )
        resp.raise_for_status()
        logger.info(f"[DBClient] VMS alert '{event_type}' recorded for visitor {visitor_id}")
        return True
    except Exception as e:
        logger.error(f"[DBClient] Failed to record visitor alert for {visitor_id}: {e}")
        return False
