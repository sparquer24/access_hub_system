"""
Unified floor log and unauthorized-entry alerts.

Every movement on an organization's premises goes through here, whoever saw it:

    camera  ──► employee  ──► access rules ──► floor log (+ alert on a violation)  [+ attendance, by the caller]
            ──► former employee ──► floor log + alert
            ──► visitor   ──► authorize_visitor() + access rules
                              ├─ authorized   ──► floor log
                              └─ unauthorized ──► floor log + alert
            ──► unknown   ──► floor log + alert
    reception / kiosk / pre-registration check-in & check-out ──► floor log

The access rules (services/access_rules_service.py) add zones,
grants, visit zones and hours, the watchlist and the emergency override. A camera
without a zone keeps the rules below unchanged.

Which of these an organization gets depends on its modules (app/utils/modules.py)
and on the camera's own switches:

  * employees are authorized unless the access rules say otherwise (blocklist,
    restricted / no-entry zone without a grant, zone closed); without zones they
    are never alerted on;
  * alerts need Visitor Management or Access Control. Unrecognized people (and
    spoofs) raise them at every camera, attendance and tracking alike;
    unauthorized registered visitors on cameras with visitor tracking on or in a
    zone; blocked / watched people wherever they are seen;
  * a face shown on a photo or screen (the recognizer's liveness check) is a
    'spoof' alert, kept apart from ordinary unknown people;
  * repeat sightings at the same camera within the merge window are counted on
    the open alert instead of raising a new one, unknown people included (their
    floor log row merges with the alert; the row's photo is the latest face, the
    alert's the first);
  * a camera's `notification_enabled` off mutes its bell notifications only;
  * a visitor who checked out is still let through for a short grace period
    (VISITOR_CHECKOUT_GRACE_MINUTES) so walking out past the cameras isn't an alert;
  * attendance is the caller's job and only happens with Employee Management.

Times are stored in UTC like visitor and LPR logs (see utils/org_time.py) and
returned with a "Z" so browsers show them in local time; a visit's validity is
judged on the organization's local date.
"""

import base64
import binascii
import os
import re
import uuid
from datetime import datetime, timedelta, timezone

from flask import current_app
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, load_only

from ..extensions import db, socketio
from ..models import (
    Alert, Camera, Employee, FloorLog, Image, OrganizationVisitor, PersonTrackingSession, VisitorHistoryDetails,
)
from ..models.alerts import NO_FACE_ALERT, NO_FACE_NAME
from ..utils import modules as mod
from ..utils.org_time import org_zone, utc_to_org_local
from .access_rules_service import AccessRulesService

SNAPSHOT_ENTITY = 'floor_log'
MAX_SNAPSHOT_BYTES = 2 * 1024 * 1024

UNKNOWN_NAME = 'Unknown person'

PERSON_TYPES = ('employee', 'visitor', 'unknown')

REASON_LABELS = {
    'employee': 'Registered employee',
    'active_visit': 'Checked-in visitor',
    'pre_registered': 'Pre-registered for today',
    'no_active_visit': 'Not checked in',
    'visit_expired': 'Visit ended or expired',
    'floor_not_allowed': 'Not allowed on this floor',
    'unregistered_person': 'Not registered',
    'spoof_detected': 'Face shown on a photo or screen',
    'no_face_detected': 'Left without the face being seen',
    'recently_checked_out': 'Leaving after check-out',
    'outside_visit_hours': 'Outside visit hours',
    'zone_not_allowed': 'Zone not in the visit',
    'zone_restricted': 'Restricted zone, no permission',
    'zone_no_entry': 'No-entry zone',
    'after_hours': 'Outside the zone\'s open hours',
    'blocklisted': 'Blocked person',
    'watchlisted': 'On the watchlist',
    'former_employee': 'Former or deactivated employee',
    'public_zone': 'Public area',
    'emergency_override': 'Emergency override active',
    'reception_check_in': 'Checked in at reception',
    'reception_check_out': 'Checked out at reception',
    'kiosk_check_in': 'Checked in at kiosk',
    'pass_check_in': 'Checked in with pass',
    'legacy_movement_log': 'Imported movement',
}


def _merge_window():
    try:
        return max(0, int(os.getenv('FLOOR_LOG_MERGE_SECONDS', '120')))
    except ValueError:
        return 120


def _checkout_grace():
    """How long after checking out a visitor may still be seen leaving without an alert."""
    try:
        return timedelta(minutes=max(0, int(os.getenv('VISITOR_CHECKOUT_GRACE_MINUTES', '20'))))
    except ValueError:
        return timedelta(minutes=20)


def _iso_utc(value):
    return (value.isoformat() + 'Z') if value else None


def _valid_jpeg_size(snapshot_b64):
    """Byte size if `snapshot_b64` is a base64 JPEG within limits, else None."""
    if not isinstance(snapshot_b64, str) or len(snapshot_b64) > MAX_SNAPSHOT_BYTES * 4 // 3 + 4:
        return None
    try:
        raw = base64.b64decode(snapshot_b64, validate=True)
    except (binascii.Error, ValueError):
        return None
    return len(raw) if raw[:2] == b'\xff\xd8' else None


_ORDINALS = {
    'ground': '0', 'g': '0', 'gf': '0', 'lobby': '0', 'basement': 'b',
    'first': '1', 'second': '2', 'third': '3', 'fourth': '4', 'fifth': '5',
    'sixth': '6', 'seventh': '7', 'eighth': '8', 'ninth': '9', 'tenth': '10',
}
_FLOOR_WORDS = {'floor', 'flr', 'fl', 'level', 'lvl'}


def normalize_floor(value):
    """
    Comparable floor key: '1st Floor', 'First floor', 'Level 1', '1' -> '1';
    'Ground Floor' -> '0'; 'Tower A - 3rd Floor' -> '3' (the floor number wins
    over building words); names without a number are compared as words.
    """
    if not value:
        return ''
    words = re.sub(r'[^a-z0-9]', ' ', str(value).lower()).split()
    out = []
    for w in words:
        if w in _FLOOR_WORDS:
            continue
        w = _ORDINALS.get(w, w)
        w = re.sub(r'^(\d+)(st|nd|rd|th)$', r'\1', w)
        out.append(w)
    numbers = [w for w in out if w.isdigit() or w == 'b']
    return numbers[-1] if numbers else ' '.join(out)


def direction_for_camera(camera):
    camera_type = (camera.camera_type or '').upper() if camera else ''
    if camera_type == 'CHECK_IN':
        return 'ENTRY'
    if camera_type == 'CHECK_OUT':
        return 'EXIT'
    return 'SEEN'


def _camera_place(camera):
    """(location_id, floor, building) of a camera."""
    if camera is None:
        return None, None, None
    loc = camera.location
    return camera.location_id, (loc.floor if loc else None), (loc.building if loc else None)


def _is_gate(camera):
    """Entrances and exits: every visitor passes them, whatever floor they may visit."""
    if camera is None:
        return True
    if (camera.camera_type or '').upper() in ('CHECK_IN', 'CHECK_OUT'):
        return True
    loc = camera.location
    return bool(loc and (loc.location_type or '').upper() in ('ENTRY', 'EXIT'))


def visible_person_types(modules):
    """Which people an organization's modules let it see in the floor log."""
    if not modules:
        return ()
    types = set()
    if modules.get(mod.ACCESS_CONTROL):
        types.update(PERSON_TYPES)
    if modules.get(mod.VISITOR_MANAGEMENT):
        types.update(('visitor', 'unknown'))
    if modules.get(mod.EMPLOYEE_ATTENDANCE):
        types.add('employee')
    return tuple(t for t in PERSON_TYPES if t in types)


def alerts_enabled(organization_id, camera):
    """Unauthorized visitors are alerted on only with VMS or Access Control, on cameras that track visitors."""
    if camera is not None and not camera.visitor_tracking_enabled:
        return False
    return mod.has_module(organization_id, mod.VISITOR_MANAGEMENT, mod.ACCESS_CONTROL)


def unknown_alerts_enabled(organization_id, camera):
    """
    Unknown people and spoofs are alerted on at every camera, attendance and
    tracking alike (whatever its visitor-tracking switch), with VMS or Access
    Control (the modules that show alerts). UNKNOWN_ALERTS_ALL_CAMERAS=false
    goes back to visitor-tracking cameras only.
    """
    if os.getenv('UNKNOWN_ALERTS_ALL_CAMERAS', 'true').lower() == 'false':
        return alerts_enabled(organization_id, camera)
    return mod.has_module(organization_id, mod.VISITOR_MANAGEMENT, mod.ACCESS_CONTROL)


def alert_person_name(alert):
    """Who an alert is about, for screens and notifications."""
    if alert.visitor is not None:
        return alert.visitor.name
    if alert.employee is not None:
        return alert.employee.full_name
    if alert.alert_type == NO_FACE_ALERT:
        return NO_FACE_NAME
    return 'Spoof attempt' if alert.alert_type == 'spoof' else UNKNOWN_NAME


def no_face_alerts_enabled(organization_id, camera):
    """
    "Person left without face" alerts follow the unknown-person switches (modules, cameras),
    and NO_FACE_ALERTS_ENABLED=false turns them off on their own.
    """
    if os.getenv('NO_FACE_ALERTS_ENABLED', 'true').lower() == 'false':
        return False
    return unknown_alerts_enabled(organization_id, camera)


def session_dedup_key(camera, session_id, alert_type):
    """The unique key of one tracking session's alert of one type (alerts.dedup_key)."""
    if not session_id:
        return None
    return f"{camera.id if camera is not None else '-'}:{str(session_id)[:64]}:{alert_type}"[:160]


SESSION_OUTCOMES = ('recognized', 'unknown', 'spoof', 'no_face', 'uncertain')
_last_session_cleanup = [None]


def _session_retention_days():
    try:
        return max(0, int(os.getenv('PERSON_SESSION_RETENTION_DAYS', '90')))
    except ValueError:
        return 90


def _parse_utc(value):
    """ISO time from the recognizer as naive UTC, or None."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _int(value):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


class FloorLogService:

    # ── visitor authorization ────────────────────────────────────────────────

    @staticmethod
    def _floor_allowed(visit, camera):
        if _is_gate(camera):
            return True
        loc = camera.location
        if loc is None:
            return True
        if visit.allowed_location_id and visit.allowed_location_id == loc.id:
            return True
        camera_floor = normalize_floor(loc.floor)
        if not camera_floor:
            return True  # camera's floor unknown: nothing to compare
        allowed = normalize_floor(visit.allowed_floor) or normalize_floor(
            visit.allowed_location.floor if visit.allowed_location else None)
        if not allowed:
            return True  # visit has no floor restriction
        return camera_floor == allowed

    @staticmethod
    def authorize_visitor(visitor, camera, event_time_utc):
        """
        (access_status, reason, visit) for a registered visitor seen by `camera`.
        Authorized only with a visit that is open right now (checked in and not
        checked out, or pre-registered for today, or checked out within the
        grace period so they can walk out) and, away from the gates, only on the
        floor / location the visit allows.
        """
        today = utc_to_org_local(event_time_utc, visitor.organization_id).date()
        visits = (VisitorHistoryDetails.query
                  .filter(VisitorHistoryDetails.visitor_id == visitor.id,
                          VisitorHistoryDetails.organization_id == visitor.organization_id)
                  .order_by(VisitorHistoryDetails.check_in_time.desc().nullslast(),
                            VisitorHistoryDetails.created_at.desc())
                  .limit(20).all())

        def in_dates(v):
            start = v.from_date or today
            end = v.to_date or v.from_date or today
            return start <= today <= end

        visit = next((v for v in visits if v.is_checked_in and v.check_out_time is None), None)
        reason = 'active_visit'
        if visit is None:
            visit = next((v for v in visits if v.is_pre_registered and not v.is_checked_in
                          and v.check_out_time is None and in_dates(v)), None)
            reason = 'pre_registered'
        if visit is None:
            grace = _checkout_grace()
            if grace:
                # Checked out at reception moments ago and now walking out past the cameras.
                # No upper bound: seen before the check-out was pressed means still checked in.
                visit = next((v for v in visits if v.check_out_time is not None
                              and v.check_out_time >= event_time_utc - grace), None)
                reason = 'recently_checked_out'
        if visit is None:
            latest = visits[0] if visits else None
            return 'unauthorized', ('visit_expired' if latest else 'no_active_visit'), latest
        if visit.to_date and visit.to_date < today:
            return 'unauthorized', 'visit_expired', visit
        if not AccessRulesService.visit_hours_ok(visit, visitor.organization_id, event_time_utc):
            return 'unauthorized', 'outside_visit_hours', visit
        # A camera in an access zone: the zone decides, not the floor
        zone_check = AccessRulesService.visitor_zone_check(visitor, visit, camera, event_time_utc)
        if zone_check is not None:
            allowed, zone_reason = zone_check
            return ('authorized', reason, visit) if allowed else ('unauthorized', zone_reason, visit)
        if not FloorLogService._floor_allowed(visit, camera):
            return 'unauthorized', 'floor_not_allowed', visit
        return 'authorized', reason, visit

    # ── writing ─────────────────────────────────────────────────────────────

    @staticmethod
    def _store_snapshot(log, snapshot, camera, replace=False):
        size = _valid_jpeg_size(snapshot) if snapshot else None
        if not size:
            return
        if replace:
            current = Image.query.filter_by(entity_type=SNAPSHOT_ENTITY, entity_id=log.id, deleted=False).first()
            if current is not None:
                current.image_base64, current.file_size = snapshot, size
                return
        db.session.add(Image(
            entity_type=SNAPSHOT_ENTITY,
            entity_id=log.id,
            organization_id=log.organization_id,
            image_base64=snapshot,
            image_type='snapshot',
            file_size=size,
            mime_type='image/jpeg',
            capture_device='camera',
            capture_location=camera.name if camera else None,
        ))

    @staticmethod
    def record(*, organization_id, person_type, event_time, camera=None, employee=None,
               visitor=None, visit=None, access_status='authorized', reason=None,
               direction=None, source='camera', confidence=None, snapshot=None,
               alert=None, alert_created=True, presence_event=None, attendance_record=None,
               location_id=None, floor=None, building=None):
        """
        Add (or merge into) a floor log row; the caller commits.
        Returns (log, created). A known person seen again at the same camera, in
        the same direction and with the same decision within the merge window
        updates that row. Unknown people (who can't be told apart) are merged only
        along with their alert: a sighting counted on an open alert updates that
        alert's latest row at this camera, whose photo becomes the latest face
        (the alert keeps the first one).
        """
        if person_type not in PERSON_TYPES:
            raise ValueError(f"person_type must be one of {', '.join(PERSON_TYPES)}")
        direction = direction or direction_for_camera(camera)
        cam_location, cam_floor, cam_building = _camera_place(camera)
        location_id = location_id or cam_location
        floor = floor or cam_floor
        building = building or cam_building

        window = _merge_window()
        if camera is not None and person_type == 'unknown' and alert is not None and not alert_created and window:
            existing = (FloorLog.query
                        .filter(FloorLog.alert_id == alert.id,
                                FloorLog.camera_id == camera.id,
                                FloorLog.last_seen_at >= event_time - timedelta(seconds=window))
                        .order_by(FloorLog.last_seen_at.desc())
                        .first())
            if existing is not None:
                existing.last_seen_at = max(existing.last_seen_at, event_time)
                existing.first_seen_at = min(existing.first_seen_at, event_time)
                existing.sighting_count = (existing.sighting_count or 1) + 1
                if snapshot:
                    FloorLogService._store_snapshot(existing, snapshot, camera, replace=True)
                return existing, False

        if camera is not None and person_type != 'unknown' and window:
            query = FloorLog.query.filter(
                FloorLog.organization_id == organization_id,
                FloorLog.camera_id == camera.id,
                FloorLog.person_type == person_type,
                FloorLog.direction == direction,
                FloorLog.access_status == access_status,
                FloorLog.last_seen_at >= event_time - timedelta(seconds=window),
                FloorLog.last_seen_at <= event_time + timedelta(seconds=window),
            )
            if person_type == 'employee':
                query = query.filter(FloorLog.employee_id == employee.id)
            else:
                query = query.filter(FloorLog.visitor_id == visitor.id)
            existing = query.order_by(FloorLog.last_seen_at.desc()).first()
            if existing is not None:
                existing.last_seen_at = max(existing.last_seen_at, event_time)
                existing.first_seen_at = min(existing.first_seen_at, event_time)
                existing.sighting_count = (existing.sighting_count or 1) + 1
                if confidence is not None:
                    existing.confidence = max(existing.confidence or 0.0, float(confidence))
                existing.alert_id = existing.alert_id or (alert.id if alert else None)
                existing.presence_event_id = existing.presence_event_id or (presence_event.id if presence_event else None)
                existing.attendance_record_id = existing.attendance_record_id or (
                    attendance_record.id if attendance_record else None)
                return existing, False

        if person_type == 'employee':
            name = employee.full_name
        elif person_type == 'visitor':
            name = visitor.name
        else:
            name = UNKNOWN_NAME

        log = FloorLog(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            person_type=person_type,
            employee_id=employee.id if employee else None,
            visitor_id=visitor.id if visitor else None,
            visit_id=visit.id if visit else None,
            person_name=name,
            access_status=access_status,
            reason=reason,
            direction=direction,
            source=source,
            camera_id=camera.id if camera else None,
            location_id=location_id,
            floor=floor,
            building=building,
            first_seen_at=event_time,
            last_seen_at=event_time,
            sighting_count=1,
            confidence=float(confidence) if confidence is not None else None,
            alert_id=alert.id if alert else None,
            presence_event_id=presence_event.id if presence_event else None,
            attendance_record_id=attendance_record.id if attendance_record else None,
        )
        db.session.add(log)
        db.session.flush()
        # Employees' and alerted people's photos are already stored with the
        # presence event / alert; keep our own copy only for the rest, and for a
        # sighting counted on an earlier alert (its photo is someone else's moment).
        if snapshot and presence_event is None and (alert is None or not alert_created):
            FloorLogService._store_snapshot(log, snapshot, camera)
        return log, True

    @staticmethod
    def raise_alert(*, organization_id, camera, visitor, alert_type, reason, event_time, snapshot,
                    location_id=None, floor=None, employee=None, severity=None, session_id=None):
        """
        Add an alert (or count another sighting on the open alert of the same type
        for the same visitor / employee, or for unknown people, at the same
        camera); the caller commits. Returns (alert, created).

        Unknown people are merged too: one stranger standing in front of a camera
        would otherwise raise a new alert every few seconds. Two strangers within
        the window share one alert; each still has their own floor log row and photo.

        With session_id (the recognizer's tracking session of one person) there is no
        merging across people: the alert is that person's, one per (camera, session,
        type). The same event sent again (a retry, a second worker, a replay after a
        restart) returns the existing alert, created False; the unique dedup_key makes
        that hold even for two requests at the same moment.
        """
        cam_location, cam_floor, _ = _camera_place(camera)
        location_id = location_id or cam_location
        floor = floor or cam_floor

        dedup_key = session_dedup_key(camera, session_id, alert_type)
        if dedup_key is not None:
            existing = FloorLogService._alert_by_key(dedup_key)
            if existing is not None:
                return existing, False

        window = _merge_window()
        if dedup_key is None and camera is not None and window:
            if visitor is not None:
                same_person = Alert.visitor_id == visitor.id
            elif employee is not None:
                same_person = Alert.employee_id == employee.id
            else:
                same_person = Alert.visitor_id.is_(None) & Alert.employee_id.is_(None)
            existing = (Alert.query
                        .options(load_only(Alert.id, Alert.sighting_count, Alert.last_seen_at, Alert.alert_time))
                        .filter(Alert.organization_id == organization_id,
                                same_person,
                                Alert.camera_id == camera.id,
                                Alert.alert_type == alert_type,
                                Alert.alert_status != 'handled',
                                func.coalesce(Alert.last_seen_at, Alert.alert_time)
                                >= event_time - timedelta(seconds=window))
                        .order_by(Alert.alert_time.desc())
                        .first())
            if existing is not None:
                existing.sighting_count = (existing.sighting_count or 1) + 1
                existing.last_seen_at = max(existing.last_seen_at or existing.alert_time, event_time)
                return existing, False

        now = datetime.utcnow()
        alert = Alert(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            visitor_id=visitor.id if visitor else None,
            employee_id=employee.id if employee else None,
            severity=severity,
            camera_id=camera.id if camera else None,
            location_id=location_id,
            floor=floor,
            reason=reason,
            alert_type=alert_type,
            alert_time=event_time,
            last_seen_at=event_time,
            sighting_count=1,
            annotated_image_base64=snapshot,
            alert_status='yet_to_handle',
            created_at=now,
            updated_at=now,
            session_id=str(session_id)[:64] if session_id else None,
            dedup_key=dedup_key,
        )
        if dedup_key is not None:
            try:
                with db.session.begin_nested():
                    db.session.add(alert)
                    db.session.flush()
            except IntegrityError:
                # Another request stored this session's alert first
                existing = Alert.query.filter(Alert.dedup_key == dedup_key).first()
                if existing is None:
                    raise
                return existing, False
        else:
            db.session.add(alert)
            db.session.flush()
        if employee is None:  # visitor_alerts is about visitors and unknown people only
            FloorLogService._legacy_visitor_alert(alert, camera)
        return alert, True

    @staticmethod
    def _legacy_visitor_alert(alert, camera):
        """Older reports read visitor_alerts; keep writing it, without failing the event."""
        from sqlalchemy import text
        try:
            with db.session.begin_nested():
                db.session.execute(text("""
                    INSERT INTO visitor_alerts
                        (id, visitor_id, organization_id, alert_type, current_floor, allowed_floor,
                         alert_time, acknowledged, created_at)
                    VALUES (:id, :visitor_id, :org_id, :alert_type, :current_floor, :allowed_floor,
                            :alert_time, false, :created_at)
                """), {
                    'id': alert.id, 'visitor_id': alert.visitor_id, 'org_id': alert.organization_id,
                    'alert_type': alert.alert_type, 'current_floor': alert.floor or 'N/A',
                    'allowed_floor': 'Restricted', 'alert_time': alert.alert_time,
                    'created_at': alert.created_at,
                })
        except Exception as e:  # table missing / schema drift: the alert itself still counts
            current_app.logger.warning(f"[FLOOR_LOG] visitor_alerts copy skipped: {e}")

    # ── camera events ───────────────────────────────────────────────────────

    @staticmethod
    def employee_sighting(*, employee, camera, event_time, confidence=None, snapshot=None,
                          presence_event=None, attendance_record=None, direction=None):
        """
        A recognized employee. Authorized unless the access rules say otherwise
        (blocklist, restricted / no-entry zone without a grant, zone closed); a
        violation is logged and alerted with VMS or Access Control, and never
        stops attendance (the caller's job). Caller commits.
        Returns (log, alert or None, alert_created).
        """
        org_id = employee.organization_id
        decision = AccessRulesService.decide_employee(employee, camera, event_time)
        alert, alert_created = None, False
        if decision.alert_type and mod.has_module(org_id, mod.VISITOR_MANAGEMENT, mod.ACCESS_CONTROL):
            alert, alert_created = FloorLogService.raise_alert(
                organization_id=org_id, camera=camera, visitor=None, employee=employee,
                alert_type=decision.alert_type, reason=decision.reason, severity=decision.severity,
                event_time=event_time, snapshot=snapshot,
            )
        log, _ = FloorLogService.record(
            organization_id=org_id, person_type='employee', event_time=event_time,
            camera=camera, employee=employee, access_status=decision.access_status, reason=decision.reason,
            direction=direction, confidence=confidence, snapshot=snapshot, alert=alert,
            alert_created=alert_created, presence_event=presence_event, attendance_record=attendance_record,
        )
        return log, alert, alert_created

    @staticmethod
    def former_employee_sighting(*, employee, camera, event_time, confidence=None, snapshot=None):
        """
        A deactivated or deleted employee whose face is still recognized: no
        attendance, an unauthorized floor log row and a critical alert (with VMS
        or Access Control). Caller commits. Returns (log, alert or None, alert_created).
        """
        org_id = employee.organization_id
        alert, alert_created = None, False
        if unknown_alerts_enabled(org_id, camera):
            alert, alert_created = FloorLogService.raise_alert(
                organization_id=org_id, camera=camera, visitor=None, employee=employee,
                alert_type='former_employee', reason='former_employee', severity='critical',
                event_time=event_time, snapshot=snapshot,
            )
        log, _ = FloorLogService.record(
            organization_id=org_id, person_type='employee', event_time=event_time, camera=camera,
            employee=employee, access_status='unauthorized', reason='former_employee',
            confidence=confidence, snapshot=snapshot, alert=alert, alert_created=alert_created,
        )
        return log, alert, alert_created

    @staticmethod
    def visitor_sighting(*, visitor, camera, event_time, confidence=None, snapshot=None):
        """
        A recognized visitor: decide authorized / unauthorized (visit, zone, hours,
        watchlist), log it, alert on violations. Caller commits.
        Returns (log, alert or None, alert_created).
        """
        org_id = visitor.organization_id
        status, reason, visit = FloorLogService.authorize_visitor(visitor, camera, event_time)
        decision = AccessRulesService.decide_visitor(visitor, camera, event_time, status, reason)
        alert, alert_created = None, False
        # Visitor rules alert on visitor-tracking cameras and on cameras in a zone;
        # the blocklist and watchlist wherever the person is seen.
        wanted = decision.alert_type and (
            alerts_enabled(org_id, camera)
            or (mod.has_module(org_id, mod.VISITOR_MANAGEMENT, mod.ACCESS_CONTROL)
                and (decision.alert_type in ('blocklist', 'watchlist')
                     or AccessRulesService.zone_for(camera) is not None)))
        if wanted:
            alert, alert_created = FloorLogService.raise_alert(
                organization_id=org_id, camera=camera, visitor=visitor,
                alert_type=decision.alert_type, reason=decision.reason, severity=decision.severity,
                event_time=event_time, snapshot=snapshot,
            )
        log, _ = FloorLogService.record(
            organization_id=org_id, person_type='visitor', event_time=event_time,
            camera=camera, visitor=visitor, visit=visit, access_status=decision.access_status,
            reason=decision.reason, confidence=confidence, snapshot=snapshot, alert=alert,
            alert_created=alert_created,
        )
        return log, alert, alert_created

    @staticmethod
    def unknown_alert_type(spoof=False):
        return ('spoof', 'spoof_detected') if spoof else ('unknown_visitor', 'unregistered_person')

    @staticmethod
    def session_alert(camera, session_id, alert_type):
        """The alert this tracking session already raised of this type, or None."""
        key = session_dedup_key(camera, session_id, alert_type)
        return FloorLogService._alert_by_key(key) if key else None

    @staticmethod
    def _alert_by_key(dedup_key):
        return Alert.query.filter(Alert.dedup_key == dedup_key).first()

    @staticmethod
    def unknown_sighting(*, organization_id, camera, event_time, snapshot=None, floor=None, spoof=False,
                         session_id=None):
        """
        Someone the cameras don't recognize, or (spoof=True) a face shown on a
        photo or screen, at any camera. Ignored (None, None, False) when the
        organization doesn't do unauthorized-person detection; only logged (no
        alert) in a zone with unknown-person alerts turned off. With session_id,
        each person (tracking session) gets an alert of their own, once.
        """
        if not unknown_alerts_enabled(organization_id, camera):
            return None, None, False
        alert_type, reason = FloorLogService.unknown_alert_type(spoof)
        alert, created = None, False
        if spoof or AccessRulesService.unknown_alert_wanted(camera):
            alert, created = FloorLogService.raise_alert(
                organization_id=organization_id, camera=camera, visitor=None, alert_type=alert_type,
                reason=reason, event_time=event_time, snapshot=snapshot, floor=floor,
                severity=AccessRulesService.unknown_severity(camera, spoof=spoof), session_id=session_id,
            )
        log, _ = FloorLogService.record(
            organization_id=organization_id, person_type='unknown', event_time=event_time, camera=camera,
            access_status='unauthorized', reason=reason, snapshot=snapshot, alert=alert,
            alert_created=created, floor=floor,
        )
        return log, alert, created

    # ── person tracking sessions (face recognizer) ──────────────────────────

    @staticmethod
    def person_session(*, organization_id, camera, data):
        """
        A finished tracking session of one person at one camera (face-recognizer
        core/person_sessions.py): stored once per session_id, and, for outcome no_face with
        raise_alert, the "person left without face" alert (one per session, where
        unknown-person alerts are on). A session sent again changes nothing.
        Caller commits. Returns (row, created, alert or None, alert_created).

        The alert is checked here too, not only trusted from the recognizer: it needs a
        person seen by the person detector, no usable face at all and a confirmed exit.
        Lacking any of those the session is stored as sent, without an alert.
        """
        session_id = str(data.get('session_id') or '')[:64]
        existing = PersonTrackingSession.query.filter_by(session_id=session_id).first()
        if existing is not None:
            alert = db.session.get(Alert, existing.alert_id) if existing.alert_id else None
            return existing, False, alert, False

        entry_at = _parse_utc(data.get('entry_ts')) or datetime.utcnow()
        exit_at = _parse_utc(data.get('exit_ts'))
        outcome = data.get('outcome') if data.get('outcome') in SESSION_OUTCOMES else 'uncertain'
        person_type = data.get('person_type') if data.get('person_type') in ('employee', 'visitor') else None
        try:
            duration = max(0.0, float(data.get('duration_seconds')))
        except (TypeError, ValueError):
            duration = (exit_at - entry_at).total_seconds() if exit_at else None
        try:
            confidence = float(data['confidence']) if data.get('confidence') is not None else None
        except (TypeError, ValueError):
            confidence = None
        track_ids = data.get('track_ids') if isinstance(data.get('track_ids'), list) else None
        row = PersonTrackingSession(
            id=str(uuid.uuid4()),
            session_id=session_id,
            organization_id=organization_id,
            camera_id=camera.id if camera is not None else None,
            entry_at=entry_at,
            exit_at=exit_at,
            duration_seconds=duration,
            outcome=outcome,
            reason=(str(data['reason'])[:40] if data.get('reason') else None),
            person_type=person_type,
            person_id=(str(data['person_id'])[:36] if person_type and data.get('person_id') else None),
            confidence=confidence,
            frames=_int(data.get('frames')),
            person_frames=_int(data.get('person_frames')),
            faces_detected=_int(data.get('faces_detected')),
            usable_faces=_int(data.get('usable_faces')),
            poor_quality_faces=_int(data.get('poor_quality_faces')),
            recognition_errors=_int(data.get('recognition_errors')),
            face_status=(str(data['face_status'])[:30] if data.get('face_status') else None),
            exit_status=(str(data['exit_status'])[:20] if data.get('exit_status') else None),
            track_ids=[str(t)[:20] for t in track_ids[:50]] if track_ids else None,
            rejoins=_int(data.get('rejoins')),
            appearance=(str(data['appearance'])[:160] if data.get('appearance') else None),
            created_at=datetime.utcnow(),
        )

        alert, alert_created = None, False
        no_face = (outcome == 'no_face' and bool(data.get('raise_alert'))
                   and row.usable_faces == 0 and row.person_frames > 0 and row.exit_status == 'confirmed')
        if outcome == 'no_face' and data.get('raise_alert') and not no_face:
            current_app.logger.warning(
                f"[SESSION] {session_id}: no-face alert refused (usable_faces={row.usable_faces}, "
                f"person_frames={row.person_frames}, exit={row.exit_status})")
        if (no_face and no_face_alerts_enabled(organization_id, camera)
                and AccessRulesService.unknown_alert_wanted(camera)):
            snapshot = data.get('snapshot') if _valid_jpeg_size(data.get('snapshot')) else None
            alert, alert_created = FloorLogService.raise_alert(
                organization_id=organization_id, camera=camera, visitor=None, alert_type=NO_FACE_ALERT,
                reason='no_face_detected', event_time=exit_at or entry_at, snapshot=snapshot,
                severity='warning', session_id=session_id,
            )
        if alert is None:
            # An alert the session raised while the person was seen (unknown person, spoof)
            alert_row = (Alert.query.filter(Alert.session_id == session_id)
                         .order_by(Alert.alert_time.asc()).first())
            row.alert_id = alert_row.id if alert_row else None
        else:
            row.alert_id = alert.id
        try:
            with db.session.begin_nested():
                db.session.add(row)
                db.session.flush()
        except IntegrityError:
            existing = PersonTrackingSession.query.filter_by(session_id=session_id).first()
            if existing is None:
                raise
            return existing, False, alert, alert_created
        FloorLogService._cleanup_sessions()
        return row, True, alert, alert_created

    @staticmethod
    def _cleanup_sessions():
        """Delete sessions older than PERSON_SESSION_RETENTION_DAYS (0 = keep), at most once an hour."""
        days = _session_retention_days()
        now = datetime.utcnow()
        if not days or (_last_session_cleanup[0] and now - _last_session_cleanup[0] < timedelta(hours=1)):
            return
        _last_session_cleanup[0] = now
        try:
            with db.session.begin_nested():
                PersonTrackingSession.query.filter(
                    PersonTrackingSession.created_at < now - timedelta(days=days)).delete(synchronize_session=False)
        except Exception as e:
            current_app.logger.warning(f"[SESSION] cleanup of old sessions skipped: {e}")

    # ── reception / kiosk ───────────────────────────────────────────────────

    @staticmethod
    def visit_movement(visit, direction, source='reception', reason=None, event_time=None):
        """
        A visitor checked in (ENTRY) or out (EXIT) by reception, the kiosk or a
        pass. Never raises: the check-in itself must not fail because of the log.
        Caller commits.
        """
        try:
            visitor = visit.visitor
            if visitor is None:
                return None
            loc = visit.allowed_location
            log, _ = FloorLogService.record(
                organization_id=visit.organization_id, person_type='visitor',
                event_time=event_time or datetime.utcnow(), visitor=visitor, visit=visit,
                access_status='authorized',
                reason=reason or ('reception_check_in' if direction == 'ENTRY' else 'reception_check_out'),
                direction=direction, source=source,
                location_id=visit.allowed_location_id,
                floor=visit.allowed_floor or (loc.floor if loc else None),
                building=visit.allowed_tower or (loc.building if loc else None),
            )
            return log
        except Exception as e:
            current_app.logger.warning(f"[FLOOR_LOG] could not log visit {getattr(visit, 'id', '?')} {direction}: {e}")
            return None

    @staticmethod
    def employee_movement(employee, attendance_record, direction, source='manual',
                          reason=None, event_time=None, camera_id=None):
        """
        An employee checked in (ENTRY) or out (EXIT) manually via the app/API.
        Never raises: attendance check-in/out must not fail because of the log.
        Caller commits.
        """
        try:
            if employee is None:
                return None
            camera = Camera.query.filter_by(id=camera_id).first() if camera_id else None
            log, _ = FloorLogService.record(
                organization_id=employee.organization_id,
                person_type='employee',
                event_time=event_time or datetime.utcnow(),
                camera=camera,
                employee=employee,
                access_status='authorized',
                reason=reason or ('manual_check_in' if direction == 'ENTRY' else 'manual_check_out'),
                direction=direction,
                source=source,
                attendance_record=attendance_record,
            )
            return log
        except Exception as e:
            current_app.logger.warning(
                f"[FLOOR_LOG] could not log employee {getattr(employee, 'id', '?')} {direction}: {e}"
            )
            return None

    # ── realtime ────────────────────────────────────────────────────────────

    @staticmethod
    def publish(log, alert=None, alert_created=False):
        """After commit: push the movement (and a new alert) to the organization's screens."""
        if log is None and alert is None:
            return
        try:
            if log is not None:
                payload = FloorLogService.serialize_many([log])[0]
                socketio.emit('floor_log', payload, room=f'org_{log.organization_id}')
                if log.person_type in ('visitor', 'unknown'):
                    # Screens written before the unified log listen for this
                    socketio.emit('visitor_movement_logged', payload, room=f'org_{log.organization_id}')
            if alert is not None and alert_created:
                camera = alert.camera
                payload = {
                    'id': alert.id,
                    'organization_id': alert.organization_id,
                    'visitor_id': alert.visitor_id,
                    'employee_id': alert.employee_id,
                    'visitor_name': alert_person_name(alert),
                    'person_type': 'visitor' if alert.visitor_id else 'employee' if alert.employee_id else 'unknown',
                    'severity': alert.severity,
                    'alert_type': alert.alert_type,
                    'reason': alert.reason,
                    'reason_label': REASON_LABELS.get(alert.reason),
                    'alert_time': _iso_utc(alert.alert_time),
                    'alert_status': alert.alert_status,
                    'camera_id': alert.camera_id,
                    'camera_name': camera.name if camera else None,
                    'location_id': alert.location_id,
                    'location_name': alert.location.name if alert.location else None,
                    'floor': alert.floor,
                    'current_floor': alert.floor,
                    'has_annotated_image': bool(alert.annotated_image_base64),
                    'session_id': alert.session_id,
                    'tracking': alert.tracking_summary(),
                }
                socketio.emit('new_alert', payload, room=f'alerts_{alert.organization_id}')
                socketio.emit('new_alert', payload, room=f'org_{alert.organization_id}')
        except Exception:
            current_app.logger.exception('[FLOOR_LOG] realtime publish failed')

    @staticmethod
    def notify_alert(alert):
        """
        In-app bell notification for a new unauthorized-entry alert, unless the
        camera's notifications are off (the alert itself is still recorded and
        shown on the Alerts tab).
        """
        try:
            from .notification_service import NotificationService
            camera = alert.camera
            if camera is not None and camera.notification_enabled is False:
                return
            where = alert.floor or (alert.location.name if alert.location else None) or 'site'
            name = alert_person_name(alert)
            unknown = alert.alert_type == 'unknown_visitor'
            NotificationService.create_notification(
                organization_id=alert.organization_id,
                type='unknown_visitor' if unknown else 'security_alert',
                title=f"Alert: {name} on {camera.name if camera else 'site camera'}",
                message=f"{REASON_LABELS.get(alert.reason, 'Unauthorized')} — {where}, "
                        f"{utc_to_org_local(alert.alert_time, alert.organization_id).strftime('%H:%M:%S')}.",
                data={
                    'alert_id': alert.id,
                    'camera_id': alert.camera_id,
                    'camera_name': camera.name if camera else None,
                    'camera_floor': alert.floor,
                    'location_id': alert.location_id,
                    'alert_type': alert.alert_type,
                    'reason': alert.reason,
                    'severity': alert.severity,
                    'employee_id': alert.employee_id,
                    'visitor_name': name,
                },
            )
        except Exception:
            current_app.logger.exception('[FLOOR_LOG] alert notification failed')

    # ── reading ─────────────────────────────────────────────────────────────

    @staticmethod
    def _local_day_bounds_utc(organization_id, date_from=None, date_to=None):
        """Organization-local dates -> naive UTC datetimes [start, end)."""
        zone = org_zone(organization_id)

        def to_utc(d):
            local = datetime(d.year, d.month, d.day, tzinfo=zone)
            return local.astimezone(timezone.utc).replace(tzinfo=None)

        start = to_utc(date_from) if date_from else None
        end = to_utc(date_to + timedelta(days=1)) if date_to else None
        return start, end

    @staticmethod
    def _base_query(organization_id, filters, person_types):
        query = FloorLog.query.filter(FloorLog.organization_id == organization_id)
        query = query.filter(FloorLog.person_type.in_(person_types))
        start, end = FloorLogService._local_day_bounds_utc(
            organization_id, filters.get('date_from'), filters.get('date_to'))
        if start:
            query = query.filter(FloorLog.first_seen_at >= start)
        if end:
            query = query.filter(FloorLog.first_seen_at < end)
        for column in ('camera_id', 'location_id', 'employee_id', 'visitor_id', 'source'):
            if filters.get(column):
                query = query.filter(getattr(FloorLog, column) == filters[column])
        if filters.get('direction'):
            query = query.filter(FloorLog.direction == filters['direction'].upper())
        if filters.get('floor'):
            query = query.filter(func.lower(FloorLog.floor) == filters['floor'].lower())
        if filters.get('q'):
            term = f"%{filters['q'].strip()}%"
            query = (query.outerjoin(Employee, Employee.id == FloorLog.employee_id)
                     .outerjoin(OrganizationVisitor, OrganizationVisitor.id == FloorLog.visitor_id)
                     .filter(or_(FloorLog.person_name.ilike(term),
                                 Employee.employee_code.ilike(term),
                                 OrganizationVisitor.phone.ilike(term))))
        return query

    @staticmethod
    def list_logs(organization_id, filters):
        """
        (logs, total, summary) for the organization, newest first. Only the person
        types the organization's modules allow are returned. `summary` counts the
        same date / camera range by person type and unauthorized, ignoring the
        type and status filters, for the tab badges.
        """
        modules = mod.modules_for_org_id(organization_id)
        allowed = visible_person_types(modules)
        requested = [t for t in (filters.get('person_types') or []) if t in PERSON_TYPES]
        person_types = [t for t in (requested or allowed) if t in allowed]
        if not person_types:
            return [], 0, {'total': 0, 'employee': 0, 'visitor': 0, 'unknown': 0, 'unauthorized': 0}

        query = FloorLogService._base_query(organization_id, filters, person_types)
        if filters.get('access_status'):
            query = query.filter(FloorLog.access_status == filters['access_status'])

        total = query.count()
        logs = (query.options(
                    joinedload(FloorLog.camera).load_only(Camera.id, Camera.name, Camera.camera_type),
                    joinedload(FloorLog.location),
                    joinedload(FloorLog.employee).load_only(Employee.id, Employee.employee_code, Employee.full_name),
                    joinedload(FloorLog.visitor).load_only(OrganizationVisitor.id, OrganizationVisitor.phone,
                                                           OrganizationVisitor.name),
                    joinedload(FloorLog.alert).load_only(Alert.id, Alert.alert_status),
                )
                .order_by(FloorLog.first_seen_at.desc(), FloorLog.id)
                .offset(filters.get('offset', 0)).limit(filters.get('limit', 50)).all())

        summary_rows = (FloorLogService._base_query(organization_id, filters, allowed)
                        .with_entities(FloorLog.person_type, FloorLog.access_status, func.count(FloorLog.id))
                        .group_by(FloorLog.person_type, FloorLog.access_status).all())
        summary = {'total': 0, 'employee': 0, 'visitor': 0, 'unknown': 0, 'unauthorized': 0}
        for person_type, status, count in summary_rows:
            summary['total'] += count
            summary[person_type] = summary.get(person_type, 0) + count
            if status == 'unauthorized':
                summary['unauthorized'] += count
        summary['visible_person_types'] = list(allowed)
        return logs, total, summary

    @staticmethod
    def serialize_many(logs):
        """API shape, with which rows have a photo (one query, image bodies not loaded)."""
        if not logs:
            return []
        own_ids = [l.id for l in logs]
        presence_ids = [l.presence_event_id for l in logs if l.presence_event_id]
        with_image = set()
        rows = (Image.query.with_entities(Image.entity_type, Image.entity_id)
                .filter(or_(Image.entity_type == SNAPSHOT_ENTITY, Image.entity_type == 'presence_event'),
                        Image.entity_id.in_(own_ids + presence_ids),
                        Image.deleted == False)  # noqa: E712
                .all())
        for entity_type, entity_id in rows:
            with_image.add((entity_type, entity_id))

        out = []
        for l in logs:
            camera, location = l.camera, l.location
            employee, visitor = l.employee, l.visitor
            has_snapshot = ((SNAPSHOT_ENTITY, l.id) in with_image
                            or (l.presence_event_id and ('presence_event', l.presence_event_id) in with_image)
                            or bool(l.alert_id))
            out.append({
                'id': l.id,
                'organization_id': l.organization_id,
                'person_type': l.person_type,
                'person_id': l.employee_id or l.visitor_id,
                'employee_id': l.employee_id,
                'visitor_id': l.visitor_id,
                'visit_id': l.visit_id,
                'name': l.person_name or (employee.full_name if employee else visitor.name if visitor else UNKNOWN_NAME),
                'employee_code': employee.employee_code if employee else None,
                'visitor_phone': visitor.phone if visitor else None,
                'access_status': l.access_status,
                'reason': l.reason,
                'reason_label': REASON_LABELS.get(l.reason, l.reason),
                'direction': l.direction,
                'source': l.source,
                'camera_id': l.camera_id,
                'camera_name': camera.name if camera else None,
                'location_id': l.location_id,
                'location_name': location.name if location else None,
                'floor': l.floor,
                'building': l.building,
                'first_seen_at': _iso_utc(l.first_seen_at),
                'last_seen_at': _iso_utc(l.last_seen_at),
                'sighting_count': l.sighting_count or 1,
                'confidence': round(l.confidence, 3) if l.confidence is not None else None,
                'alert_id': l.alert_id,
                'alert_status': l.alert.alert_status if l.alert_id and l.alert else None,
                'has_snapshot': bool(has_snapshot),
                # Field names of the old visitor movement log, for older screens
                'status': l.access_status,
                'tower': l.building,
                'entry_time': _iso_utc(l.first_seen_at),
                'exit_time': _iso_utc(l.last_seen_at) if l.direction == 'EXIT' else None,
                'created_at': _iso_utc(l.created_at),
            })
        return out

    @staticmethod
    def get_log(organization_id, log_id):
        return FloorLog.query.filter_by(id=log_id, organization_id=organization_id).first()

    @staticmethod
    def snapshot_data_url(log):
        """The person's photo for a log row as a data URL, or None."""
        img = (Image.query.filter_by(entity_type=SNAPSHOT_ENTITY, entity_id=log.id, deleted=False).first())
        if img is None and log.presence_event_id:
            img = Image.query.filter_by(entity_type='presence_event', entity_id=log.presence_event_id,
                                        deleted=False).first()
        if img is not None:
            return f"data:{img.mime_type or 'image/jpeg'};base64,{img.image_base64}"
        if log.alert_id:
            raw = (db.session.query(Alert.annotated_image_base64)
                   .filter(Alert.id == log.alert_id).scalar())
            if raw:
                return raw if raw.startswith('data:image') else f"data:image/jpeg;base64,{raw}"
        return None
