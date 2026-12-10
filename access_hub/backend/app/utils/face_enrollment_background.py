import os

from app.utils.face_prototype import decode_image_b64, enroll_photos  # noqa: F401 (decode re-exported)
from app.utils.logger import setup_logger

logger = setup_logger("face_enrollment_background")

# Directories for saving annotated + best faces
ANNOTATED_DIR = os.environ.get("ANNOTATED_DIR", "annotated_images")
BEST_FACE_DIR = os.environ.get("BEST_FACE_DIR", "best_faces")
os.makedirs(ANNOTATED_DIR, exist_ok=True)
os.makedirs(BEST_FACE_DIR, exist_ok=True)

# Qdrant ingestion API
FASTAPI_EMBEDDING_URL = os.environ.get("FASTAPI_EMBEDDING_URL", "http://localhost:8000/embedding_AMS")


def process_face_enrollment_background(entity_id: str, img_b64: str = None, images_b64=None,
                                       organization_id: str = None) -> bool:
    """
    Employee (AMS) enrollment: photo(s) -> aligned face prototype per photo -> Qdrant.
    Pass one photo as img_b64 and/or several as images_b64.
    Returns True when at least one embedding was stored.
    """
    photos = ([img_b64] if img_b64 else []) + list(images_b64 or [])
    try:
        return enroll_photos(entity_id, photos, FASTAPI_EMBEDDING_URL, "employee_id", logger, "[ENROLL]",
                             organization_id=organization_id)
    except Exception as e:
        logger.exception(f"[ENROLL] FAILED — face enrollment for entity_id={entity_id}: {e}")
        return False
