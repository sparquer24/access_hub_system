"""
Bulk review and person-assignment actions for security alerts.

Lets operators resolve one or many alerts by:
  * marking them reviewed in bulk (clearing bell notifications + emitting updates), or
  * assigning them to a new/existing employee or a new/existing visitor, saving the
    alert snapshot(s) as face photos and queueing face re-enrollment so cameras
    recognize the person going forward instead of raising repeat unknown alerts.
"""
from __future__ import annotations

import re
import threading
import uuid
from datetime import datetime, date

from flask import current_app
from sqlalchemy import func

from ..extensions import db
from ..events.alerts import emit_alert_handled
from ..models import (
    Alert,
    Camera,
    Department,
    Employee,
    FloorLog,
    Image,
    Location,
    OrganizationVisitor,
    Role,
    Shift,
    User,
    VisitorHistoryDetails,
)
from ..models.audit_log import AuditLog
from ..services.notification_service import NotificationService
from ..utils.face_index import (
    ANGLE_KEYS,
    _b64_body,
    _compress_enrollment_b64,
    photos_for_enrollment,
    stored_face_angles,
    stored_face_photos,
)
from ..utils.face_prototype import MAX_ENROLL_PHOTOS
from ..utils.org_time import org_today


MAX_BULK_ALERTS = 100
MAX_ALERT_ENROLL_PHOTOS = 12
ASSIGNABLE_ALERT_TYPES = ("unknown_visitor", "unknown")
# Extra CCTV capture possibilities beyond cardinal head turns (left/right/up/down).
# Stored with image_type='photo' (primary=False) so stored_face_angles() never
# mislabels them as left/right/up/down, while stored_face_photos() still embeds them.
EXTENDED_CCTV_ANGLE_KEYS = (
    "three_quarter",
    "overhead",
    "night_ir",
    "far_view",
    "accessory",
    "motion",
)
ALL_ALERT_ANGLE_KEYS = ANGLE_KEYS + EXTENDED_CCTV_ANGLE_KEYS


def _validate_assignable_alerts(alerts: list[Alert]):
    """
    Only alerts for unidentified persons with a captured face photo may be
    converted/linked to a visitor or employee. Already-identified people,
    spoofs, unclear-face detections, and photo-less alerts are rejected.
    """
    for alert in alerts:
        if alert.visitor_id is not None or alert.employee_id is not None:
            raise ValueError("Only unidentified person alerts can be assigned as a visitor or employee.")
        if (alert.alert_type or "").lower() not in ASSIGNABLE_ALERT_TYPES:
            raise ValueError(
                "Only unidentified person alerts with a clear face can be assigned "
                "(spoof or unclear-face alerts cannot be assigned)."
            )
        if not alert.annotated_image_base64 or not str(alert.annotated_image_base64).strip():
            raise ValueError("Cannot assign an alert without a captured face photo.")


def _clean_face_angles(raw_angles) -> dict[str, str]:
    """Validate optional {angle_key: base64_str} dict including extended CCTV condition slots."""
    if raw_angles is None:
        return {}
    if not isinstance(raw_angles, dict):
        raise ValueError("face_angles must be an object keyed by supported angle names")
    invalid = [k for k in raw_angles if k not in ALL_ALERT_ANGLE_KEYS]
    if invalid:
        raise ValueError(f"Invalid face angle key(s): {', '.join(invalid)}")
    cleaned = {}
    for key, value in raw_angles.items():
        if value is None or value == "":
            continue
        if not isinstance(value, str):
            raise ValueError(f"Face angle '{key}' must be a base64 image string")
        cleaned[key] = value
    return cleaned


def _clean_alert_angle_tags(raw_tags) -> dict[str, str]:
    """Validate optional {alert_id: angle_key} map describing each alert snapshot's CCTV view."""
    if raw_tags is None:
        return {}
    if not isinstance(raw_tags, dict):
        raise ValueError("alert_angle_tags must be an object mapping alert_id to an angle key")
    cleaned = {}
    for alert_id, tag in raw_tags.items():
        if not tag or tag in ("auto", "front", "straight"):
            continue
        if tag not in ALL_ALERT_ANGLE_KEYS:
            raise ValueError(f"Invalid CCTV angle tag '{tag}'")
        cleaned[str(alert_id)] = str(tag)
    return cleaned
def _clean_ids(raw_ids, max_items=MAX_BULK_ALERTS):
    if (
        not isinstance(raw_ids, list)
        or not 1 <= len(raw_ids) <= max_items
        or not all(isinstance(i, str) and 0 < len(i) <= 36 for i in raw_ids)
    ):
        raise ValueError(f"Select between 1 and {max_items} valid alerts")
    # Preserve order while deduplicating
    seen = set()
    out = []
    for item in raw_ids:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _normalize_slug(text: str, fallback: str = "person") -> str:
    slug = re.sub(r"[^a-z0-9]+", ".", (text or "").strip().lower()).strip(".")
    return (slug[:28] or fallback)


def _generate_employee_code(organization_id: str) -> str:
    for _ in range(10):
        candidate = f"EMP-{uuid.uuid4().hex[:6].upper()}"
        exists = Employee.query.filter_by(
            organization_id=organization_id,
            employee_code=candidate,
            deleted_at=None,
        ).first()
        if not exists:
            return candidate
    return f"EMP-{uuid.uuid4().hex[:8].upper()}"


def _generate_visitor_phone(organization_id: str) -> str:
    """Unique short identifier stored in visitors.phone (String(20)) when no phone is provided."""
    for _ in range(10):
        candidate = f"ALT-{uuid.uuid4().hex[:8].upper()}"
        exists = OrganizationVisitor.query.filter_by(
            organization_id=organization_id,
            phone=candidate,
        ).first()
        if not exists:
            return candidate
    return f"ALT-{uuid.uuid4().hex[:12].upper()}"


def _unique_username_email(base_name: str):
    base = _normalize_slug(base_name, "employee")
    for _ in range(10):
        suffix = uuid.uuid4().hex[:6]
        username = f"{base}.{suffix}"[:64]
        email = f"{username}@employee.local"[:120]
        if not User.query.filter((User.username == username) | (User.email == email)).first():
            return username, email
    suffix = uuid.uuid4().hex[:10]
    username = f"emp.{suffix}"
    return username, f"{username}@employee.local"


def _create_user_for_employee(organization_id: str, full_name: str, custom_email: str | None = None):
    from werkzeug.security import generate_password_hash

    role = Role.query.filter(func.lower(Role.name) == "employee").first()
    if not role:
        raise ValueError("Employee role not found in system. Please contact administrator.")

    username, generated_email = _unique_username_email(full_name)
    email = (custom_email or "").strip().lower() or generated_email
    if custom_email:
        if User.query.filter(func.lower(User.email) == email).first():
            raise ValueError(f"A user account with email '{email}' already exists")

    user = User(
        id=str(uuid.uuid4()),
        email=email,
        username=username,
        password_hash=generate_password_hash(uuid.uuid4().hex),
        role_id=role.id,
        organization_id=organization_id,
        is_active=True,
    )
    db.session.add(user)
    db.session.flush()
    return user


def _ordered_alert_snapshots(alerts: list[Alert], primary_alert_id: str | None = None) -> list[str]:
    """Unique non-empty snapshot base64 strings from alerts, primary first."""
    ordered = list(alerts)
    if primary_alert_id:
        ordered.sort(key=lambda a: 0 if a.id == primary_alert_id else 1)

    out = []
    seen = set()
    for alert in ordered:
        raw = alert.annotated_image_base64
        if not raw:
            continue
        body = _b64_body(raw)
        if not body or body in seen:
            continue
        seen.add(body)
        out.append(raw)
        if len(out) >= MAX_ENROLL_PHOTOS:
            break
    return out


def _save_person_photos(entity_type: str, entity_id: str, organization_id: str, snapshots: list[str],
                        user_id: str | None = None, tagged_snapshots: list[tuple[str, str | None]] | None = None,
                        allow_primary: bool = True) -> int:
    """
    Save alert snapshot(s) into `images` without overwriting an existing primary photo.
    When `allow_primary` is False (e.g. linking to an existing person), snapshots are
    ALWAYS stored with primary=False so the person's main profile photo is never replaced.
    Cardinal angle tags (left/right/up/down) are stored as image_type='face_angle';
    extended CCTV condition tags (overhead, night_ir, etc.) are stored as
    image_type='photo' with file_name='cctv_<tag>.jpg'.
    Returns number of new images stored.
    """
    items = tagged_snapshots if tagged_snapshots is not None else [(s, None) for s in snapshots]
    if not items:
        return 0

    existing_primary = Image.query.filter_by(
        entity_type=entity_type,
        entity_id=entity_id,
        organization_id=organization_id,
        primary=True,
        deleted=False,
        is_active=True,
    ).first()

    existing_bodies = {
        _b64_body(row.image_base64)
        for row in Image.query.filter(
            Image.entity_type == entity_type,
            Image.entity_id == entity_id,
            Image.organization_id == organization_id,
            Image.deleted.is_(False),
            Image.is_active.is_(True),
        ).all()
        if row.image_base64
    }

    stored = 0
    for idx, (snap, tag) in enumerate(items):
        clean_body = _b64_body(snap)
        if not clean_body or clean_body in existing_bodies:
            continue
        compressed = _compress_enrollment_b64(clean_body)
        if not compressed or compressed in existing_bodies:
            continue
        is_cardinal_angle = tag in ANGLE_KEYS
        if is_cardinal_angle:
            image_type = "face_angle"
            file_name = f"{tag}.jpg"
        elif tag in EXTENDED_CCTV_ANGLE_KEYS:
            image_type = "photo"
            file_name = f"cctv_{tag}.jpg"
        else:
            image_type = "photo"
            file_name = f"alert-{uuid.uuid4().hex[:8]}.jpg"

        make_primary = (
            allow_primary
            and not is_cardinal_angle
            and existing_primary is None
            and idx == 0
            and stored == 0
        )
        img = Image(
            id=str(uuid.uuid4()),
            entity_type=entity_type,
            entity_id=entity_id,
            organization_id=organization_id,
            image_base64=compressed,
            image_type=image_type,
            file_name=file_name,
            file_size=len(compressed),
            mime_type="image/jpeg",
            captured_by=str(user_id) if user_id else None,
            capture_device="alert_camera",
            primary=make_primary,
            is_active=True,
            deleted=False,
        )
        db.session.add(img)
        existing_bodies.add(clean_body)
        existing_bodies.add(compressed)
        if make_primary:
            existing_primary = img
        stored += 1

    db.session.flush()
    return stored


def _save_extended_cctv_angles(entity_type: str, entity_id: str, organization_id: str,
                               extended_angles: dict[str, str], user_id: str | None = None) -> int:
    """Save extended CCTV condition photos (overhead, night_ir, etc.) as non-primary face samples."""
    if not extended_angles:
        return 0
    saved = 0
    for key, raw_b64 in extended_angles.items():
        clean_body = _b64_body(raw_b64)
        if not clean_body:
            continue
        compressed = _compress_enrollment_b64(clean_body)
        # Deactivate previous photo for this exact CCTV condition slot to avoid duplicates
        Image.query.filter_by(
            entity_type=entity_type,
            entity_id=entity_id,
            organization_id=organization_id,
            image_type="photo",
            file_name=f"cctv_{key}.jpg",
            primary=False,
            is_active=True,
            deleted=False,
        ).update({"is_active": False}, synchronize_session=False)

        img = Image(
            id=str(uuid.uuid4()),
            entity_type=entity_type,
            entity_id=entity_id,
            organization_id=organization_id,
            image_base64=compressed,
            image_type="photo",
            file_name=f"cctv_{key}.jpg",
            file_size=len(compressed),
            mime_type="image/jpeg",
            captured_by=str(user_id) if user_id else None,
            capture_device="alert_camera",
            primary=False,
            is_active=True,
            deleted=False,
        )
        db.session.add(img)
        saved += 1
    db.session.flush()
    return saved


def _enroll_alert_entity_with_status(app, model, id_key, url, log_prefix, entity_id, photos, organization_id):
    """Background enrollment supporting up to MAX_ALERT_ENROLL_PHOTOS (primary + angles + CCTV views)."""
    import requests
    from ..utils.face_enrollment_background import logger as enroll_logger
    from ..utils.face_prototype import enroll_photos
    from ..api.embedding_gen.routes import _set_enrollment_status

    with app.app_context():
        result = {}
        try:
            ok = enroll_photos(
                entity_id,
                photos,
                url,
                id_key,
                enroll_logger,
                log_prefix,
                organization_id=organization_id,
                result=result,
                max_photos=MAX_ALERT_ENROLL_PHOTOS,
            )
            if ok:
                _set_enrollment_status(model, entity_id, "enrolled", stored=result.get("stored"))
            else:
                _set_enrollment_status(
                    model,
                    entity_id,
                    "failed",
                    result.get("reason") or "No usable face found",
                    stored=0,
                )
        except requests.RequestException as e:
            enroll_logger.exception(f"{log_prefix} FAILED - face database unreachable for {entity_id}: {e}")
            _set_enrollment_status(model, entity_id, "failed", "Face database is unreachable. Retry in a minute.")
        except Exception as e:
            enroll_logger.exception(f"{log_prefix} FAILED - face enrollment for {entity_id}: {e}")
            _set_enrollment_status(model, entity_id, "failed", f"Enrollment error: {e}")
        finally:
            db.session.remove()


def _queue_face_enrollment(entity_type: str, entity_id: str, organization_id: str) -> tuple[bool, int]:
    """
    Collect up to MAX_ALERT_ENROLL_PHOTOS (primary + cardinal angles + CCTV condition samples)
    and trigger background enrollment into Qdrant.
    """
    from ..utils.face_enrollment_background import FASTAPI_EMBEDDING_URL
    from ..utils.generate_faceenrollment_background_vms import FASTAPI_EMBEDDING_URL_VMS

    photos = stored_face_photos(entity_type, entity_id, limit=MAX_ALERT_ENROLL_PHOTOS)
    if not photos:
        return False, 0

    if entity_type == "employee":
        model, id_key, url, prefix = Employee, "employee_id", FASTAPI_EMBEDDING_URL, "[ENROLL_ALERT]"
    else:
        model, id_key, url, prefix = OrganizationVisitor, "visitor_id", FASTAPI_EMBEDDING_URL_VMS, "[ENROLL_VMS_ALERT]"

    entity = db.session.get(model, entity_id)
    if entity is not None:
        entity.face_enrollment_status = "processing"
        entity.face_enrollment_error = None
        entity.face_enrollment_updated_at = datetime.utcnow()
        db.session.commit()

    app_obj = current_app._get_current_object()
    threading.Thread(
        target=_enroll_alert_entity_with_status,
        args=(app_obj, model, id_key, url, prefix, entity_id, photos, organization_id),
        daemon=True,
    ).start()
    return True, len(photos)


def _resolve_visit_location(organization_id: str, requested_location_id: str | None, alerts: list[Alert]) -> Location | None:
    if requested_location_id:
        loc = Location.query.filter_by(
            id=requested_location_id,
            organization_id=organization_id,
            deleted_at=None,
        ).first()
        if not loc:
            raise ValueError("Selected location was not found in this organization")
        return loc

    for alert in alerts:
        if alert.location_id:
            loc = Location.query.filter_by(
                id=alert.location_id,
                organization_id=organization_id,
                deleted_at=None,
            ).first()
            if loc:
                return loc
        if alert.camera_id:
            cam = Camera.query.filter_by(id=alert.camera_id, organization_id=organization_id).first()
            if cam and cam.location_id:
                loc = Location.query.filter_by(
                    id=cam.location_id,
                    organization_id=organization_id,
                    deleted_at=None,
                ).first()
                if loc:
                    return loc

    return Location.query.filter_by(
        organization_id=organization_id,
        is_active=True,
        deleted_at=None,
    ).order_by(Location.created_at.asc()).first()


def _parse_date(value, fallback: date) -> date:
    if not value:
        return fallback
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("Invalid date format. Use YYYY-MM-DD.")


def _mark_alerts_reviewed(alerts: list[Alert], organization_id: str, user_id: str | None) -> list[tuple[str, list[str]]]:
    """Mark alerts handled and stage their bell notifications as read (caller commits & emits)."""
    now = datetime.utcnow()
    for alert in alerts:
        alert.alert_status = "handled"
        alert.handled_by = str(user_id) if user_id is not None else None
        alert.handled_at = now
        alert.updated_at = now
    db.session.flush()
    notif_pairs = []
    for alert in alerts:
        ids = NotificationService.mark_alert_notifications_read(
            organization_id, alert.id, commit=False, emit=False
        )
        notif_pairs.append((str(alert.id), ids))
    return notif_pairs


def _emit_reviewed_events(alerts: list[Alert], organization_id: str, notif_pairs: list[tuple[str, list[str]]]):
    from ..extensions import socketio

    for alert_id, ids in notif_pairs:
        try:
            payload = {"organization_id": organization_id, "ids": ids, "alert_id": alert_id}
            socketio.emit("notifications_read", payload, room=f"org_{organization_id}")
            socketio.emit("notifications_read", payload, room=f"alerts_{organization_id}")
        except Exception:
            current_app.logger.exception("Failed to emit notifications_read websocket event")
    for alert in alerts:
        try:
            emit_alert_handled(alert)
        except Exception:
            current_app.logger.exception("Failed to emit alert_handled websocket event")


def bulk_acknowledge_alerts(organization_id: str, raw_ids, user_id: str | None = None) -> dict:
    ids = _clean_ids(raw_ids, MAX_BULK_ALERTS)
    alerts = Alert.query.filter(
        Alert.organization_id == organization_id,
        Alert.id.in_(ids),
    ).all()
    if len(alerts) != len(ids):
        raise ValueError("One or more selected alerts were not found. Please refresh and try again.")

    unhandled = [a for a in alerts if a.alert_status != "handled"]
    notif_pairs = _mark_alerts_reviewed(unhandled, organization_id, user_id) if unhandled else []

    db.session.add(AuditLog(
        user_id=str(user_id) if user_id else None,
        organization_id=organization_id,
        action="bulk_acknowledge_alerts",
        entity_type="organizations",
        entity_id=organization_id,
        new_values={"alert_ids": ids, "updated": len(unhandled)},
    ))
    db.session.commit()
    if unhandled:
        _emit_reviewed_events(unhandled, organization_id, notif_pairs)
    return {"updated": len(unhandled), "ids": [a.id for a in unhandled]}


def assign_alerts_to_person(organization_id: str, payload: dict, user_id: str | None = None) -> dict:
    """
    Assign one or more alerts to a new or existing employee or visitor.

    Saves selected snapshot(s) as face photo(s) (preserving any existing primary photo),
    queues background face enrollment into Qdrant, links alert & unknown floor_log rows,
    optionally checks a visitor in for today so cameras authorize them immediately,
    and optionally marks the alerts reviewed.
    """
    if not isinstance(payload, dict):
        raise ValueError("Invalid request body")

    alert_ids = _clean_ids(payload.get("alert_ids"), max_items=50)
    action = (payload.get("action") or "").strip().lower()
    if action not in ("new_employee", "existing_employee", "new_visitor", "existing_visitor"):
        raise ValueError("action must be new_employee, existing_employee, new_visitor, or existing_visitor")

    enroll_face = bool(payload.get("enroll_face", True))
    mark_reviewed = bool(payload.get("mark_reviewed", True))
    check_in_today = bool(payload.get("check_in_today", True))
    primary_alert_id = payload.get("primary_alert_id")
    face_angles = _clean_face_angles(payload.get("face_angles"))
    alert_angle_tags = _clean_alert_angle_tags(payload.get("alert_angle_tags"))

    alerts = Alert.query.filter(
        Alert.organization_id == organization_id,
        Alert.id.in_(alert_ids),
    ).all()
    if len(alerts) != len(alert_ids):
        raise ValueError("One or more selected alerts were not found. Please refresh and try again.")

    _validate_assignable_alerts(alerts)

    snapshots = _ordered_alert_snapshots(alerts, primary_alert_id=primary_alert_id)
    person_type = "employee" if "employee" in action else "visitor"
    visit_created = False
    target_employee = None
    target_visitor = None

    if action == "new_employee":
        full_name = (payload.get("full_name") or "").strip()
        if not full_name:
            raise ValueError("Employee full name is required")

        department_id = (payload.get("department_id") or "").strip()
        dept = (
            Department.query.filter_by(
                id=department_id,
                organization_id=organization_id,
                deleted_at=None,
            ).first()
            if department_id
            else Department.query.filter_by(
                organization_id=organization_id,
                is_active=True,
                deleted_at=None,
            ).order_by(Department.created_at.asc()).first()
        )
        if not dept:
            raise ValueError("Please select a valid department (create one first if none exist)")

        employee_code = (payload.get("employee_code") or "").strip() or _generate_employee_code(organization_id)
        existing_code = Employee.query.filter_by(
            organization_id=organization_id,
            employee_code=employee_code,
            deleted_at=None,
        ).first()
        if existing_code:
            raise ValueError(f"Employee code '{employee_code}' already exists in this organization")

        shift_id = (payload.get("shift_id") or "").strip() or None
        if shift_id:
            shift = Shift.query.filter_by(id=shift_id, organization_id=organization_id, deleted_at=None).first()
            if not shift:
                raise ValueError("Selected shift was not found in this organization")

        user = _create_user_for_employee(organization_id, full_name, payload.get("email"))
        target_employee = Employee(
            id=str(uuid.uuid4()),
            user_id=user.id,
            organization_id=organization_id,
            department_id=dept.id,
            employee_code=employee_code,
            full_name=full_name,
            phone_number=(payload.get("phone_number") or "").strip() or None,
            designation=(payload.get("designation") or "").strip() or None,
            gender=(payload.get("gender") or "").strip() or None,
            employment_type=(payload.get("employment_type") or "").strip() or "full_time",
            shift_id=shift_id,
            joining_date=org_today(organization_id),
            is_active=True,
            face_enrollment_status="none",
        )
        db.session.add(target_employee)
        db.session.flush()

    elif action == "existing_employee":
        employee_id = (payload.get("employee_id") or "").strip()
        if not employee_id:
            raise ValueError("Please select an existing employee")
        target_employee = Employee.query.filter_by(
            id=employee_id,
            organization_id=organization_id,
            deleted_at=None,
        ).first()
        if not target_employee:
            raise ValueError("Selected employee was not found in this organization")
        if not target_employee.is_active:
            raise ValueError("Selected employee is inactive. Reactivate them first.")

    elif action == "new_visitor":
        name = (payload.get("name") or "").strip()
        if not name:
            raise ValueError("Visitor name is required")
        phone = (payload.get("phone") or "").strip() or _generate_visitor_phone(organization_id)
        if len(phone) > 20:
            raise ValueError("Phone number must be 20 characters or fewer")
        target_visitor = OrganizationVisitor.query.filter_by(
            organization_id=organization_id,
            phone=phone,
        ).first()
        if target_visitor:
            # Reuse existing visitor matched by phone instead of creating duplicate
            target_visitor.name = name
            if payload.get("email"):
                target_visitor.email = payload["email"].strip()
            if payload.get("gender"):
                target_visitor.gender = payload["gender"].strip()
        else:
            target_visitor = OrganizationVisitor(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                name=name,
                phone=phone,
                email=(payload.get("email") or "").strip() or None,
                gender=(payload.get("gender") or "").strip() or None,
                face_enrollment_status="none",
            )
            db.session.add(target_visitor)
            db.session.flush()

    elif action == "existing_visitor":
        visitor_id = (payload.get("visitor_id") or "").strip()
        if not visitor_id:
            raise ValueError("Please select an existing visitor")
        target_visitor = OrganizationVisitor.query.filter_by(
            id=visitor_id,
            organization_id=organization_id,
        ).first()
        if not target_visitor:
            raise ValueError("Selected visitor was not found in this organization")

    # Optional active visit check-in so a newly assigned/linked visitor is immediately authorized
    if target_visitor is not None and check_in_today:
        today = org_today(organization_id)
        to_date = _parse_date(payload.get("to_date"), today)
        if to_date < today:
            raise ValueError("Visit end date cannot be before today")
        location = _resolve_visit_location(organization_id, payload.get("allowed_location_id"), alerts)
        if location:
            existing_active = VisitorHistoryDetails.query.filter(
                VisitorHistoryDetails.organization_id == organization_id,
                VisitorHistoryDetails.visitor_id == target_visitor.id,
                VisitorHistoryDetails.is_checked_in.is_(True),
                VisitorHistoryDetails.from_date <= today,
                (VisitorHistoryDetails.to_date.is_(None) | (VisitorHistoryDetails.to_date >= today)),
            ).first()
            if not existing_active:
                visit = VisitorHistoryDetails(
                    id=str(uuid.uuid4()),
                    visitor_id=target_visitor.id,
                    organization_id=organization_id,
                    visitor_type=(payload.get("visitor_type") or "guest").strip() or "guest",
                    host_name=(payload.get("host_name") or "").strip() or None,
                    host_number=(payload.get("host_number") or "").strip() or None,
                    purpose_of_visit=(payload.get("purpose_of_visit") or "Approved from alert").strip(),
                    allowed_location_id=location.id,
                    allowed_floor=(payload.get("allowed_floor") or location.floor or None),
                    allowed_tower=location.building,
                    from_date=today,
                    to_date=to_date,
                    check_in_time=datetime.utcnow(),
                    is_checked_in=True,
                )
                db.session.add(visit)
                visit_created = True

    person_id = target_employee.id if target_employee else target_visitor.id
    person_name = target_employee.full_name if target_employee else target_visitor.name

    # Save alert photo(s) onto the target person.
    # For existing people, ALWAYS keep their main profile photo untouched (primary=False).
    # Cardinal angles (left/right/up/down) go into face_angle; extended CCTV condition
    # samples (overhead, night_ir, three_quarter, etc.) go into photo with cctv_<key>.jpg.
    photos_saved = 0
    angles_saved = 0
    is_existing_target = action in ("existing_employee", "existing_visitor")
    if enroll_face and snapshots:
        ordered_alerts = list(alerts)
        if primary_alert_id:
            ordered_alerts.sort(key=lambda a: 0 if a.id == primary_alert_id else 1)
        tagged_snapshots = [
            (a.annotated_image_base64, alert_angle_tags.get(a.id))
            for a in ordered_alerts
            if a.annotated_image_base64
        ][:MAX_ALERT_ENROLL_PHOTOS]
        photos_saved = _save_person_photos(
            person_type,
            person_id,
            organization_id,
            snapshots,
            user_id=user_id,
            tagged_snapshots=tagged_snapshots,
            allow_primary=not is_existing_target,
        )
    if enroll_face and face_angles:
        cardinal_angles = {k: v for k, v in face_angles.items() if k in ANGLE_KEYS}
        extended_angles = {k: v for k, v in face_angles.items() if k in EXTENDED_CCTV_ANGLE_KEYS}
        if cardinal_angles:
            existing_angles = stored_face_angles(person_type, person_id, organization_id=organization_id)
            merged_angles = {**existing_angles, **cardinal_angles}
            primary_img = Image.query.filter_by(
                entity_type=person_type,
                entity_id=person_id,
                organization_id=organization_id,
                primary=True,
                deleted=False,
                is_active=True,
            ).order_by(Image.created_at.desc()).first()
            photos_for_enrollment(
                person_type,
                person_id,
                organization_id,
                face_angles=merged_angles,
                main_photo=primary_img.image_base64 if primary_img else None,
                limit=MAX_ALERT_ENROLL_PHOTOS,
            )
            angles_saved += len(cardinal_angles)
        if extended_angles:
            angles_saved += _save_extended_cctv_angles(
                person_type, person_id, organization_id, extended_angles, user_id=user_id
            )

    # Link selected alert rows & unknown floor logs to the identified person
    now = datetime.utcnow()
    for alert in alerts:
        if person_type == "employee":
            alert.employee_id = person_id
            alert.visitor_id = None
        else:
            alert.visitor_id = person_id
            alert.employee_id = None
        alert.updated_at = now

    floor_logs = FloorLog.query.filter(
        FloorLog.organization_id == organization_id,
        FloorLog.alert_id.in_(alert_ids),
    ).all()
    for log in floor_logs:
        if log.person_type == "unknown":
            log.person_type = person_type
            if person_type == "employee":
                log.employee_id = person_id
                log.visitor_id = None
            else:
                log.visitor_id = person_id
                log.employee_id = None

    notif_pairs = _mark_alerts_reviewed(alerts, organization_id, user_id) if mark_reviewed else []

    db.session.add(AuditLog(
        user_id=str(user_id) if user_id else None,
        organization_id=organization_id,
        action="assign_alerts_person",
        entity_type="organizations",
        entity_id=organization_id,
        new_values={
            "alert_ids": alert_ids,
            "assignment_action": action,
            "person_type": person_type,
            "person_id": person_id,
            "person_name": person_name,
            "photos_saved": photos_saved,
            "angles_saved": angles_saved,
            "visit_created": visit_created,
            "mark_reviewed": mark_reviewed,
        },
    ))
    db.session.commit()
    if mark_reviewed:
        _emit_reviewed_events(alerts, organization_id, notif_pairs)

    enrollment_started = False
    enrollment_photos = 0
    if enroll_face and (snapshots or face_angles):
        try:
            enrollment_started, enrollment_photos = _queue_face_enrollment(person_type, person_id, organization_id)
        except Exception:
            current_app.logger.exception(
                f"[ALERTS_ASSIGN] Failed to queue face enrollment for {person_type} {person_id}"
            )

    return {
        "action": action,
        "person_type": person_type,
        "person_id": person_id,
        "person_name": person_name,
        "alerts_updated": len(alerts),
        "photos_saved": photos_saved,
        "angles_saved": angles_saved,
        "enrollment_started": enrollment_started,
        "enrollment_photos": enrollment_photos,
        "visit_created": visit_created,
    }
