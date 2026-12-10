import threading

from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required

from app.middlewares.rbac_middleware import require_any_permission
from app.utils.helpers import assert_org_access

from app.models import Employee, OrganizationVisitor
from app.utils.face_index import ANGLE_KEYS, photos_for_enrollment, save_primary_face_photo, stored_face_photos
from app.utils.face_prototype import MAX_ENROLL_PHOTOS

face_enroll_bp = Blueprint("face_enroll_bp", __name__, url_prefix="/api/v1")


def _parse_enroll_request():
    """
    Returns (entity_id, img_b64, images_b64, face_angles, error_response).
    At least one photo is required, via img_b64, images_b64, or face_angles.
    """
    data = request.get_json(silent=True) or {}
    entity_id = data.get("entity_id")
    img_b64 = data.get("img_b64")
    images_b64 = data.get("images_b64") or []
    face_angles = data.get("face_angles")

    if not isinstance(images_b64, list) or not all(isinstance(i, str) for i in images_b64):
        return None, None, None, None, (jsonify({"ok": False, "error": "images_b64 must be a list of base64 strings"}), 400)
    if face_angles is not None:
        if not isinstance(face_angles, dict):
            return None, None, None, None, (jsonify({"ok": False, "error": "face_angles must be an object keyed by left/right/up/down"}), 400)
        invalid_keys = [k for k in face_angles if k not in ANGLE_KEYS]
        if invalid_keys:
            return None, None, None, None, (jsonify({"ok": False, "error": f"Invalid face angle keys: {', '.join(invalid_keys)}"}), 400)
        if not all(isinstance(v, str) for v in face_angles.values() if v is not None):
            return None, None, None, None, (jsonify({"ok": False, "error": "face_angles values must be base64 strings"}), 400)

    angle_count = sum(1 for v in (face_angles or {}).values() if v)
    if not entity_id or not (img_b64 or images_b64 or angle_count):
        return None, None, None, None, (jsonify({"ok": False, "error": "entity_id and img_b64 (or images_b64) are required"}), 400)
    if len(images_b64) + (1 if img_b64 else 0) + angle_count > MAX_ENROLL_PHOTOS:
        return None, None, None, None, (jsonify({"ok": False, "error": f"at most {MAX_ENROLL_PHOTOS} photos per enrollment"}), 400)
    return entity_id, img_b64, images_b64, face_angles, None


def _organization_of(model, entity_id):
    """The person's organization; vectors are stored with it so cameras only match their own org."""
    entity = model.query.filter_by(id=entity_id).first()
    return entity.organization_id if entity else None


def _start(target, entity_id, img_b64, images_b64, organization_id):
    # Kept for legacy / test compatibility: runs target in a daemon thread.
    threading.Thread(
        target=target,
        kwargs={
            "entity_id": entity_id,
            "img_b64": img_b64,
            "images_b64": images_b64,
            "organization_id": organization_id,
        },
        daemon=True,
    ).start()


def _set_enrollment_status(model, entity_id, status, error=None, stored=None):
    from datetime import datetime
    from app.extensions import db

    entity = model.query.filter_by(id=entity_id).first()
    if not entity:
        return
    entity.face_enrollment_status = status
    entity.face_enrollment_error = (error or None) and str(error)[:255]
    entity.face_enrollment_updated_at = datetime.utcnow()
    if stored is not None:
        entity.face_photos_enrolled = stored
    db.session.commit()


def _enroll_entity_with_status(app, model, id_key, url, log_prefix, entity_id, photos, organization_id):
    import requests
    from app.extensions import db
    from app.utils.face_enrollment_background import logger as enroll_logger
    from app.utils.face_prototype import enroll_photos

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


def _start(model, id_key, url, log_prefix, entity_id, photos, organization_id):
    from flask import current_app

    _set_enrollment_status(model, entity_id, "processing")
    threading.Thread(
        target=_enroll_entity_with_status,
        args=(current_app._get_current_object(), model, id_key, url, log_prefix, entity_id, photos, organization_id),
        daemon=True,
    ).start()


@face_enroll_bp.route("/face/enroll", methods=["POST"])
@jwt_required()
@require_any_permission("employees:update", "employees:create")
def face_enroll():
    """
    Enroll face for recognition (Employee)
    ---
    tags:
      - Face Recognition
    security:
      - Bearer: []
    """
    from app.utils.face_enrollment_background import FASTAPI_EMBEDDING_URL

    entity_id, img_b64, images_b64, face_angles, error = _parse_enroll_request()
    if error:
        return error

    organization_id = _organization_of(Employee, entity_id)
    if not organization_id:
        return jsonify({"ok": False, "error": f"employee {entity_id} not found"}), 404
    assert_org_access(organization_id)

    photos = ([img_b64] if img_b64 else []) + list(images_b64 or [])
    if img_b64:
        save_primary_face_photo("employee", entity_id, organization_id, img_b64)
    photos = photos_for_enrollment(
        "employee",
        entity_id,
        organization_id,
        photos=photos,
        face_angles=face_angles,
        main_photo=img_b64,
    )
    _start(
        Employee, "employee_id", FASTAPI_EMBEDDING_URL, "[ENROLL]", entity_id, photos, organization_id
    )
    return jsonify({
        "ok": True,
        "message": "Attendance Enrollment has been started and is processing in the background",
        "photos": len(photos),
    }), 202


@face_enroll_bp.route("/face/check", methods=["POST"])
@jwt_required()
@require_any_permission("employees:update", "employees:create", "visitors:create", "visitors:update")
def face_check():
    """
    Check one photo before enrolling it (synchronous)
    ---
    tags:
      - Face Recognition
    security:
      - Bearer: []
    """
    from app.utils.face_prototype import check_photo, decode_image_b64

    img_b64 = (request.get_json(silent=True) or {}).get("img_b64")
    if not isinstance(img_b64, str) or not img_b64:
        return jsonify({"ok": False, "error": "img_b64 is required"}), 400
    try:
        frame_rgb = decode_image_b64(img_b64)
    except Exception:
        return jsonify({"ok": False, "error": "img_b64 is not a readable image"}), 400
    return jsonify({"ok": True, **check_photo(frame_rgb)}), 200


@face_enroll_bp.route("/face/enroll/<string:employee_id>/retry", methods=["POST"])
@jwt_required()
@require_any_permission("employees:update", "employees:create")
def face_enroll_retry(employee_id):
    """
    Re-run enrollment for one employee from the photos already stored
    ---
    tags:
      - Face Recognition
    security:
      - Bearer: []
    """
    from app.utils.face_enrollment_background import FASTAPI_EMBEDDING_URL

    organization_id = _organization_of(Employee, employee_id)
    if not organization_id:
        return jsonify({"ok": False, "error": f"employee {employee_id} not found"}), 404
    assert_org_access(organization_id)
    photos = stored_face_photos("employee", employee_id)
    if not photos:
        return jsonify({"ok": False, "error": "No stored photo for this employee. Upload a photo first."}), 400
    _start(
        Employee, "employee_id", FASTAPI_EMBEDDING_URL, "[ENROLL]", employee_id, photos, organization_id
    )
    return jsonify({"ok": True, "message": "Enrollment restarted", "photos": len(photos)}), 202


@face_enroll_bp.route("/face/enroll_VMS", methods=["POST"])
@jwt_required()
@require_any_permission("visitors:create", "visitors:update")
def face_enroll_vms():
    """
    Enroll face for VMS recognition (Visitor)
    ---
    tags:
      - Face Recognition
    security:
      - Bearer: []
    """
    from app.utils.generate_faceenrollment_background_vms import FASTAPI_EMBEDDING_URL_VMS

    entity_id, img_b64, images_b64, face_angles, error = _parse_enroll_request()
    if error:
        return error

    organization_id = _organization_of(OrganizationVisitor, entity_id)
    if not organization_id:
        return jsonify({"ok": False, "error": f"visitor {entity_id} not found"}), 404
    assert_org_access(organization_id)

    photos = ([img_b64] if img_b64 else []) + list(images_b64 or [])
    if img_b64:
        save_primary_face_photo("visitor", entity_id, organization_id, img_b64)
    photos = photos_for_enrollment(
        "visitor",
        entity_id,
        organization_id,
        photos=photos,
        face_angles=face_angles,
        main_photo=img_b64,
    )
    _start(
        OrganizationVisitor, "visitor_id", FASTAPI_EMBEDDING_URL_VMS, "[ENROLL_VMS]", entity_id, photos, organization_id
    )
    return jsonify({
        "ok": True,
        "message": "VMS enrollment has been started and is processing in the background",
        "photos": len(photos),
    }), 202


@face_enroll_bp.route("/face/enroll_VMS/<string:visitor_id>/retry", methods=["POST"])
@jwt_required()
@require_any_permission("visitors:create", "visitors:update")
def face_enroll_vms_retry(visitor_id):
    """
    Re-run VMS enrollment for one visitor from the photos already stored
    ---
    tags:
      - Face Recognition
    security:
      - Bearer: []
    """
    from app.utils.generate_faceenrollment_background_vms import FASTAPI_EMBEDDING_URL_VMS

    organization_id = _organization_of(OrganizationVisitor, visitor_id)
    if not organization_id:
        return jsonify({"ok": False, "error": f"visitor {visitor_id} not found"}), 404
    assert_org_access(organization_id)
    photos = stored_face_photos("visitor", visitor_id)
    if not photos:
        return jsonify({"ok": False, "error": "No stored photo for this visitor. Upload a photo first."}), 400
    _start(
        OrganizationVisitor, "visitor_id", FASTAPI_EMBEDDING_URL_VMS, "[ENROLL_VMS]", visitor_id, photos, organization_id
    )
    return jsonify({"ok": True, "message": "Visitor enrollment restarted", "photos": len(photos)}), 202
