"""
Keeps the face index (Qdrant, via qdrant-api) in step with employee/visitor status:
deleted / deactivated employees/visitors are removed so the cameras stop recognizing them,
and reactivated employees are re-enrolled from their stored photos.

All calls run in a background thread: the change itself must never fail
or slow down because the face service is unreachable. Failures are logged; the
attendance endpoint also rejects inactive employees as a second line of defence.
"""
import base64
import os
import re
import threading

import cv2
import numpy as np
import requests

from app.utils.logger import setup_logger

logger = setup_logger("face_index")

# Base URL for the unified qdrant-api
QDRANT_API_BASE = os.environ.get("FASTAPI_EMBEDDING_URL", "http://localhost:8000").rsplit("/", 1)[0]

MAX_REENROLL_PHOTOS = 5
ENROLL_IMAGE_MAX_SIDE = int(os.environ.get("ENROLL_IMAGE_MAX_SIDE", 1024))
ENROLL_IMAGE_JPEG_QUALITY = int(os.environ.get("ENROLL_IMAGE_JPEG_QUALITY", 88))

# Extra views of a person's face (turned left/right, chin up/down) taken for enrollment;
# never the displayed photo (not primary)
FACE_ANGLE = "face_angle"
ANGLE_KEYS = ("left", "right", "up", "down")
_ANGLE_FILENAME_RE = re.compile(r"^(?:angle_)?(left|right|up|down)(?:\.\w+)?$", re.IGNORECASE)


def _delete_person_vectors(person_type: str, entity_id: str, organization_id: str = None):
    """
    Delete all vectors for a person from the unified collection.
    person_type: "employee" or "visitor"
    """
    try:
        url = f"{QDRANT_API_BASE}/embedding/{person_type}/{entity_id}"
        params = {}
        if organization_id:
            params["organization_id"] = organization_id

        r = requests.delete(url, params=params, timeout=10)
        r.raise_for_status()
        result = r.json()
        logger.info(f"[FACE_INDEX] Removed {result.get('deleted', 0)} face vector(s) for {person_type} {entity_id}")
        return True
    except Exception as e:
        logger.error(f"[FACE_INDEX] FAILED to remove face vectors for {person_type} {entity_id}: {e}")
        return False


def remove_employee_face(employee_id, organization_id: str = None):
    return _delete_person_vectors("employee", employee_id, organization_id)


def remove_visitor_face(visitor_id, organization_id: str = None):
    return _delete_person_vectors("visitor", visitor_id, organization_id)


def _b64_body(photo):
    """The base64 data of a photo, without a data: URL prefix."""
    return photo.split(",", 1)[1] if photo and photo.startswith("data:") else (photo or "")


def _compress_enrollment_b64(photo_b64):
    """
    Downscale oversized enrollment photos to ENROLL_IMAGE_MAX_SIDE and re-encode as
    optimized JPEG (ENROLL_IMAGE_JPEG_QUALITY). Falls back to the original base64 body
    if the input is not a decodable image (e.g. synthetic test payloads).
    """
    clean = _b64_body(photo_b64)
    if not clean:
        return clean
    try:
        raw = base64.b64decode(clean, validate=False)
        arr = np.frombuffer(raw, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            return clean
        h, w = img.shape[:2]
        max_side = max(h, w)
        if ENROLL_IMAGE_MAX_SIDE > 0 and max_side > ENROLL_IMAGE_MAX_SIDE:
            scale = ENROLL_IMAGE_MAX_SIDE / float(max_side)
            img = cv2.resize(
                img,
                (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                interpolation=cv2.INTER_AREA,
            )
        ok, buf = cv2.imencode(
            ".jpg",
            img,
            [cv2.IMWRITE_JPEG_QUALITY, ENROLL_IMAGE_JPEG_QUALITY, cv2.IMWRITE_JPEG_OPTIMIZE, 1],
        )
        if not ok:
            return clean
        return base64.b64encode(buf.tobytes()).decode("ascii")
    except Exception:
        return clean


def _data_url(image_base64, mime_type="image/jpeg"):
    """Ensure base64 image has a data: URL prefix for UI rendering."""
    if not image_base64:
        return None
    if image_base64.startswith("data:"):
        return image_base64
    return f"data:{mime_type or 'image/jpeg'};base64,{image_base64}"


def _angle_key_from_filename(file_name):
    if not file_name:
        return None
    m = _ANGLE_FILENAME_RE.match(file_name.strip())
    return m.group(1).lower() if m else None


def save_primary_face_photo(entity_type, entity_id, organization_id, photo_b64, capture_device="webcam"):
    """
    Store or update the entity's primary photo in the unified images table,
    skipping creation if the active primary photo already has identical base64 content.
    """
    from app.models.image import Image
    from app.services.image_service import ImageService

    clean = _b64_body(photo_b64)
    if not clean:
        return None

    current = Image.query.filter_by(
        entity_type=entity_type,
        entity_id=entity_id,
        organization_id=organization_id,
        primary=True,
        deleted=False,
        is_active=True,
    ).order_by(Image.created_at.desc()).first()

    if current and _b64_body(current.image_base64) == clean:
        return current

    stored_b64 = _compress_enrollment_b64(clean)
    if current and _b64_body(current.image_base64) == stored_b64:
        return current

    return ImageService.create_image(
        entity_type=entity_type,
        entity_id=entity_id,
        organization_id=organization_id,
        image_base64=stored_b64,
        image_type="photo",
        capture_device=capture_device,
        primary=True,
    )


def stored_face_angles(entity_type, entity_id, organization_id=None):
    """
    Saved face angle images as {angle_key: data_url} for edit modal prefill.
    """
    from app.models.image import Image

    query = Image.query.filter(
        Image.entity_type == entity_type,
        Image.entity_id == entity_id,
        Image.is_active.is_(True),
        Image.deleted.is_(False),
        Image.image_type == FACE_ANGLE,
    )
    if organization_id:
        query = query.filter(Image.organization_id == organization_id)

    rows = query.order_by(Image.created_at.desc()).all()
    angles = {}
    unlabeled = []
    for img in rows:
        if not img.image_base64:
            continue
        key = _angle_key_from_filename(img.file_name)
        if key:
            if key not in angles:
                angles[key] = _data_url(img.image_base64, img.mime_type)
        else:
            unlabeled.append(img)

    for img in unlabeled:
        fallback_key = next((k for k in ANGLE_KEYS if k not in angles), None)
        if not fallback_key:
            break
        angles[fallback_key] = _data_url(img.image_base64, img.mime_type)
    return angles


def stored_face_photos(entity_type, entity_id, limit=MAX_REENROLL_PHOTOS):
    """
    Stored face photos for an entity as base64 strings: the primary photo, then the
    face angle photos, then older photos (newest first). ID cards and signatures are skipped.
    """
    from sqlalchemy import case
    from app.models.image import Image  # local import: avoid circular imports at app start

    images = (
        Image.query.filter(
            Image.entity_type == entity_type,
            Image.entity_id == entity_id,
            Image.is_active.is_(True),
            Image.deleted.is_(False),
            Image.image_type.in_(("photo", "profile", FACE_ANGLE)),
        )
        .order_by(Image.primary.desc(), case((Image.image_type == FACE_ANGLE, 0), else_=1), Image.created_at.desc())
        .all()
    )
    if entity_type == "employee" and not images:
        # Self-service portraits are for display only. Retry from consented captures.
        from app.models import Onboarding
        from app.services.onboarding_files import enrollment_photos
        application = Onboarding.query.filter_by(employee_id=entity_id, state="approved").first()
        if application:
            return enrollment_photos(application)[:limit]
    deduped = []
    seen = set()
    for img in images:
        body = _b64_body(img.image_base64)
        if not body or body in seen:
            continue
        seen.add(body)
        deduped.append(img.image_base64)
        if len(deduped) >= limit:
            break
    return deduped


def photos_for_enrollment(
    entity_type,
    entity_id,
    organization_id,
    photos=None,
    face_angles=None,
    main_photo=None,
    limit=MAX_REENROLL_PHOTOS,
):
    """
    Persist face angle photos and return the ordered photo list [main, ...angles] to embed.

    - When `face_angles` dict ({left|right|up|down: b64}) is supplied, it becomes the
      authoritative angle set: matching active rows stay active (preserving unchanged angles
      during edit), removed/replaced ones are deactivated, and new ones are inserted with
      `file_name='<angle>.jpg'` so later edit prefill restores each exact slot.
    - When `face_angles` is None (legacy list-only callers), main_photo / existing primary
      is never duplicated as a face_angle, and stored angles are preserved if no new
      extra angles are passed.
    """
    from app.extensions import db
    from app.models.image import Image
    from app.services.image_service import ImageService

    photos = [p for p in (photos or []) if p]
    if not main_photo and photos:
        main_photo = photos[0]

    active = Image.query.filter(
        Image.entity_type == entity_type,
        Image.entity_id == entity_id,
        Image.is_active.is_(True),
        Image.deleted.is_(False),
        Image.image_type.in_(("photo", "profile", FACE_ANGLE)),
    ).all()
    active_angles = [img for img in active if img.image_type == FACE_ANGLE]
    primary_imgs = [img for img in active if img.image_type in ("photo", "profile") and img.primary]
    primary_bodies = {_b64_body(img.image_base64) for img in primary_imgs if img.image_base64}
    if main_photo:
        primary_bodies.add(_b64_body(main_photo))

    if face_angles is not None:
        # Authoritative keyed angle map from UI
        desired = {
            k: face_angles[k]
            for k in ANGLE_KEYS
            if face_angles.get(k) and isinstance(face_angles[k], str)
        }
        desired_bodies = {k: _b64_body(v) for k, v in desired.items()}

        kept_keys = set()
        deactivated = False
        for img in active_angles:
            img_key = _angle_key_from_filename(img.file_name)
            img_body = _b64_body(img.image_base64)
            if img_key in desired_bodies and img_body == desired_bodies[img_key] and img_key not in kept_keys:
                kept_keys.add(img_key)
            elif not img_key:
                # Promote legacy unlabeled face_angle rows instead of duplicating image rows on edit
                matched_key = next(
                    (k for k in ANGLE_KEYS if k not in kept_keys and desired_bodies.get(k) == img_body),
                    None,
                )
                if matched_key:
                    img.file_name = f"{matched_key}.jpg"
                    kept_keys.add(matched_key)
                    deactivated = True
                else:
                    img.is_active = False
                    deactivated = True
            else:
                img.is_active = False
                deactivated = True

        inserted = 0
        for key in ANGLE_KEYS:
            if key not in desired or key in kept_keys:
                continue
            ImageService.create_image(
                entity_type=entity_type,
                entity_id=entity_id,
                organization_id=organization_id,
                image_base64=_compress_enrollment_b64(desired_bodies[key]),
                image_type=FACE_ANGLE,
                file_name=f"{key}.jpg",
                capture_device="webcam",
                primary=False,
            )
            inserted += 1

        if deactivated and inserted == 0:
            db.session.commit()

        if inserted or deactivated:
            logger.info(
                f"[FACE_INDEX] Updated face angles for {entity_type} {entity_id}: "
                f"kept={len(kept_keys)}, inserted={inserted}"
            )

        resolved_main = main_photo or (primary_imgs[0].image_base64 if primary_imgs else None)
        ordered = ([resolved_main] if resolved_main else []) + [desired[k] for k in ANGLE_KEYS if k in desired]
        return ordered[:limit]

    # Legacy list-based path (no explicit face_angles map)
    extra_photos = [p for p in photos if _b64_body(p) not in primary_bodies]
    if extra_photos:
        stored_angle_bodies = {_b64_body(img.image_base64): img for img in active_angles if img.image_base64}
        desired_bodies = {_b64_body(p) for p in extra_photos}
        deactivated = False
        for img in active_angles:
            if _b64_body(img.image_base64) not in desired_bodies:
                img.is_active = False
                deactivated = True

        inserted = 0
        for photo in extra_photos:
            body = _b64_body(photo)
            if body in stored_angle_bodies:
                continue
            ImageService.create_image(
                entity_type=entity_type,
                entity_id=entity_id,
                organization_id=organization_id,
                image_base64=_compress_enrollment_b64(body),
                image_type=FACE_ANGLE,
                capture_device="webcam",
                primary=False,
            )
            inserted += 1

        if deactivated and inserted == 0:
            db.session.commit()
        return (([main_photo] if main_photo else []) + extra_photos)[:limit]

    # No new angles sent: preserve already stored angles for this person
    existing_angles = [
        img.image_base64
        for img in sorted(active_angles, key=lambda i: i.created_at or 0, reverse=True)
        if img.image_base64 and _b64_body(img.image_base64) not in primary_bodies
    ]
    base = [main_photo] if main_photo else [img.image_base64 for img in primary_imgs[:1]]
    return (base + existing_angles)[:limit]


def _in_background(fn, *args, **kwargs):
    threading.Thread(target=fn, args=args, kwargs=kwargs, daemon=True).start()


def on_employee_removed(employee_id, organization_id: str = None):
    """Call after an employee is deleted or deactivated (after commit)."""
    _in_background(remove_employee_face, employee_id, organization_id)


def on_employee_reactivated(employee_id):
    """Call after an employee is reactivated (after commit): re-enroll from stored photos."""
    from app.models.employee import Employee
    from app.utils.face_enrollment_background import process_face_enrollment_background

    employee = Employee.query.filter_by(id=employee_id).first()
    photos = stored_face_photos("employee", employee_id)
    if not photos:
        logger.warning(f"[FACE_INDEX] Employee {employee_id} reactivated but has no stored photo; enroll a new one")
        return
    _in_background(
        process_face_enrollment_background,
        entity_id=employee_id,
        images_b64=photos,
        organization_id=employee.organization_id if employee else None,
    )


def on_visitor_removed(visitor_id, organization_id: str = None):
    """Call after a visitor is deleted or deactivated (after commit)."""
    _in_background(remove_visitor_face, visitor_id, organization_id)
