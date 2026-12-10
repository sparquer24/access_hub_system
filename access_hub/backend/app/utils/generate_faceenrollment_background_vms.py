import os

from app.utils.face_prototype import enroll_photos
from app.utils.logger import setup_logger

logger = setup_logger("face_enrollment_background_vms")

FASTAPI_EMBEDDING_URL_VMS = os.environ.get(
    "FASTAPI_EMBEDDING_URL_VMS",
    "http://localhost:8000/embedding",
)


def process_face_enrollment_background_vms(entity_id: str, img_b64: str = None, images_b64=None,
                                           organization_id: str = None) -> bool:
    """
    Visitor (VMS) enrollment: photo(s) -> aligned face prototype per photo -> Qdrant.
    Pass one photo as img_b64 and/or several as images_b64.
    Returns True when at least one embedding was stored.
    """
    photos = ([img_b64] if img_b64 else []) + list(images_b64 or [])
    try:
        return enroll_photos(entity_id, photos, FASTAPI_EMBEDDING_URL_VMS, "visitor_id", logger, "[ENROLL_VMS]",
                             organization_id=organization_id)
    except Exception as e:
        logger.exception(f"[ENROLL_VMS] FAILED - face enrollment for visitor_id={entity_id}: {e}")
        return False
