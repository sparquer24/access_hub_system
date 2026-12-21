"""
Camera-down alerts, so a camera that stops sending frames is noticed outside its
camera log. A background sweep (every CAMERA_HEALTH_SWEEP_SECONDS) looks at every
active, configured camera with the same effective status the web app shows
(CameraRuntimeService.describe, so a dead camera manager counts too) and:

  * down (offline / disconnected / error / connecting) for CAMERA_DOWN_ALERT_MINUTES
    -> camera log `camera_down_alert` + one bell notification;
  * back online after such an alert -> camera log `camera_recovered` + notification.

Whether a camera is currently alerted is read from its latest of those two camera log
entries, so a backend restart neither repeats nor forgets an alert. Several cameras of
one organization changing in the same sweep share one notification (a restarted
pipeline is one message, not one per camera). Cameras with notifications turned off
(`notification_enabled`) are logged but not notified.
"""
import os
import time
from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy import and_, func

from ..extensions import db, socketio
from ..models import Camera, CameraLog, Organization
from ..utils.scaling import Leader
from .camera_log_service import CameraLogService
from .camera_runtime_service import CameraRuntimeService

DOWN_EVENT = 'camera_down_alert'
UP_EVENT = 'camera_recovered'
DOWN_STATUSES = ('offline', 'disconnected', 'error', 'connecting')

_started = False


def _env_int(name, default):
    try:
        return max(0, int(os.getenv(name, str(default))))
    except ValueError:
        return default


def down_after():
    """How long a camera must be down before it is alerted on (timedelta); zero = off."""
    return timedelta(minutes=_env_int('CAMERA_DOWN_ALERT_MINUTES', 5))


def _minutes(delta):
    return max(1, int(round(delta.total_seconds() / 60)))


class CameraHealthService:

    @staticmethod
    def _alerted(camera_ids):
        """{camera_id: True} for cameras whose latest down/recovered log entry is a down alert."""
        if not camera_ids:
            return {}
        types = (DOWN_EVENT, UP_EVENT)
        latest = (db.session.query(CameraLog.camera_id, func.max(CameraLog.created_at).label('ts'))
                  .filter(CameraLog.camera_id.in_(camera_ids), CameraLog.event_type.in_(types))
                  .group_by(CameraLog.camera_id)
                  .subquery())
        rows = (db.session.query(CameraLog.camera_id, CameraLog.event_type)
                .join(latest, and_(CameraLog.camera_id == latest.c.camera_id,
                                   CameraLog.created_at == latest.c.ts))
                .filter(CameraLog.event_type.in_(types))
                .all())
        return {camera_id: event_type == DOWN_EVENT for camera_id, event_type in rows}

    @staticmethod
    def _down_since(camera, status, now):
        """When `camera` was last known to be working (its last frame), else when its status changed."""
        age = status.get('last_frame_age_seconds')
        if age is not None:
            return now - timedelta(seconds=age)
        return camera.status_changed_at or camera.created_at or now

    @staticmethod
    def sweep(now=None):
        """
        Check every monitored camera once; the caller needs an app context.
        Returns {'down': [camera ids alerted], 'recovered': [camera ids]}.
        """
        threshold = down_after()
        result = {'down': [], 'recovered': []}
        if not threshold:
            return result
        now = now or datetime.utcnow()

        cameras = (Camera.query.join(Camera.organization)
                   .filter(Organization.is_active.is_(True), Organization.deleted_at.is_(None))
                   .filter(Camera.deleted_at.is_(None), Camera.is_active.is_(True),
                           Camera.source_url.isnot(None), Camera.source_url != '')
                   .all())
        if not cameras:
            return result
        statuses = CameraRuntimeService.describe_many(cameras)
        alerted = CameraHealthService._alerted([c.id for c in cameras])

        by_org = {}  # org id -> {'down': [(camera, minutes)], 'recovered': [(camera, minutes)]}
        for camera in cameras:
            status = statuses.get(camera.id) or {}
            connection = status.get('connection_status')
            is_alerted = alerted.get(camera.id, False)

            if connection in DOWN_STATUSES and not is_alerted:
                since = CameraHealthService._down_since(camera, status, now)
                if now - since < threshold:
                    continue
                mins = _minutes(now - since)
                CameraLogService.log(
                    camera, DOWN_EVENT, 'error', f"Camera down for {mins} min ({connection})",
                    {'connection_status': connection, 'down_since': since.isoformat() + 'Z',
                     'error_message': status.get('error_message')},
                )
                result['down'].append(camera.id)
                if camera.notification_enabled is not False:
                    by_org.setdefault(camera.organization_id, {'down': [], 'recovered': []})['down'].append(
                        (camera, mins, status.get('error_message')))

            elif connection == 'online' and is_alerted:
                down_log = (CameraLog.query
                            .filter_by(camera_id=camera.id, event_type=DOWN_EVENT)
                            .order_by(CameraLog.created_at.desc()).first())
                down_since = None
                if down_log and down_log.details and down_log.details.get('down_since'):
                    try:
                        down_since = datetime.fromisoformat(down_log.details['down_since'].rstrip('Z'))
                    except ValueError:
                        down_since = None
                mins = _minutes(now - down_since) if down_since else None
                CameraLogService.log(
                    camera, UP_EVENT, 'success',
                    f"Camera back online after {mins} min" if mins else 'Camera back online',
                    {'down_minutes': mins},
                )
                result['recovered'].append(camera.id)
                if camera.notification_enabled is not False:
                    by_org.setdefault(camera.organization_id, {'down': [], 'recovered': []})['recovered'].append(
                        (camera, mins, None))

        db.session.commit()

        for org_id, changes in by_org.items():
            if changes['down']:
                CameraHealthService._notify(org_id, changes['down'], down=True)
            if changes['recovered']:
                CameraHealthService._notify(org_id, changes['recovered'], down=False)
        return result

    @staticmethod
    def _notify(org_id, items, down):
        from .notification_service import NotificationService
        names = [camera.name for camera, _, _ in items]
        listed = ', '.join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else '')
        if down:
            if len(items) == 1:
                camera, mins, error = items[0]
                title = f"Camera offline: {camera.name}"
                where = camera.location.name if camera.location else None
                message = (f"No video for {mins} min" + (f" at {where}" if where else '')
                           + (f". {error}" if error else '.'))
            else:
                title = f"{len(items)} cameras offline"
                message = f"No video from {listed}."
            ntype = 'camera_offline'
        else:
            if len(items) == 1:
                camera, mins, _ = items[0]
                title = f"Camera back online: {camera.name}"
                message = f"Video restored after {mins} min." if mins else 'Video restored.'
            else:
                title = f"{len(items)} cameras back online"
                message = f"Video restored on {listed}."
            ntype = 'camera_online'
        try:
            NotificationService.create_notification(
                organization_id=org_id, type=ntype, title=title, message=message,
                data={'camera_ids': [camera.id for camera, _, _ in items], 'camera_names': names},
            )
        except Exception:
            db.session.rollback()
            current_app.logger.exception('[CAMERA_HEALTH] notification failed')


def _sweep_forever(app):
    interval = _env_int('CAMERA_HEALTH_SWEEP_SECONDS', 60)
    # Let the camera manager report in after a restart before judging anything
    socketio.sleep(interval)
    leader = Leader('camera_health', ttl_seconds=interval * 2 + 30)
    while True:
        started = time.time()
        # One worker sweeps: a sweep from each would notify everybody once per worker
        if leader.held():
            with app.app_context():
                try:
                    CameraHealthService.sweep()
                except Exception:
                    db.session.rollback()
                    current_app.logger.exception('[CAMERA_HEALTH] sweep failed')
                finally:
                    db.session.remove()
        socketio.sleep(max(5, interval - (time.time() - started)))


def start_camera_health_monitor(app):
    """Start the sweep once per process (the backend runs one gunicorn worker); 0 seconds = off."""
    global _started
    if _started or not _env_int('CAMERA_HEALTH_SWEEP_SECONDS', 60) or not down_after():
        return
    _started = True
    socketio.start_background_task(_sweep_forever, app)
