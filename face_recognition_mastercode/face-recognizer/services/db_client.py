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


def record_person_session(payload: dict):
    """
    POST a finished person tracking session to /api/internal/person-session (the tracking record;
    with outcome 'no_face' and raise_alert, also the "person left without face" alert). The backend
    stores each session_id once, so a retry never duplicates it. Raises RetryableError when it may
    work later.
    """
    if _post_once("/api/internal/person-session", payload):
        logger.info(f"[DBClient] Session {payload.get('session_id')} recorded ({payload.get('outcome')})")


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


class RetryableError(Exception):
    """The backend did not take the call, but may next time (network, timeout, 5xx, 429)."""


def _post_once(path, payload):
    """POST; True on success, False when the backend refused it for good (4xx), RetryableError otherwise."""
    try:
        resp = requests.post(f"{ACCESS_HUB_URL}{path}", json=payload, headers=_HEADERS, timeout=5)
    except Exception as e:
        raise RetryableError(str(e)) from e
    if resp.status_code >= 500 or resp.status_code == 429:
        raise RetryableError(f"HTTP {resp.status_code}")
    if resp.status_code >= 400:
        logger.error(f"[DBClient] {path} refused ({resp.status_code}): {resp.text[:200]}")
        return False
    return True


def record_visitor_alert(visitor_id: str, event_type: str, camera_floor: str, ts: datetime,
                         camera_id: str = None, organization_id: str = None, snapshot: str = None,
                         session_id: str = None, raise_on_error: bool = False):
    """
    POST to access_hub /api/internal/visitor-alert.
    event_type: 'authorized' or 'unauthorized'
    snapshot: base64 JPEG of the person, shown as the alert's preview
    session_id: the person's tracking session (core.person_sessions): the backend keeps one
    alert per camera, session and alert type, so this call may be retried safely.
    raise_on_error: raise RetryableError when it may succeed later (the caller retries).
    """
    payload = {
        "visitor_id":    visitor_id,
        "event_type":    event_type,
        "camera_floor":  camera_floor,
        "timestamp":     ts.isoformat() if isinstance(ts, datetime) else str(ts),
    }
    if snapshot:
        payload["snapshot"] = snapshot
    if session_id:
        payload["session_id"] = session_id
    _add_scope(payload, camera_id, organization_id)
    if raise_on_error:
        if _post_once("/api/internal/visitor-alert", payload):
            logger.info(f"[DBClient] VMS alert '{event_type}' recorded (session {session_id})")
        return
    try:
        resp = requests.post(
            f"{ACCESS_HUB_URL}/api/internal/visitor-alert",
            json=payload,
            headers=_HEADERS,
            timeout=5,
        )
        resp.raise_for_status()
        logger.info(f"[DBClient] VMS alert '{event_type}' recorded for visitor {visitor_id}")
    except Exception as e:
        logger.error(f"[DBClient] Failed to record visitor alert for {visitor_id}: {e}")
