"""
Shared enrollment pipeline: one photo -> one 512-D prototype embedding.

  1. Detect faces (YOLO) and take the largest one (the person being enrolled).
  2. Align it to the ArcFace 112x112 layout using SCRFD landmarks (face_align.py),
     exactly as the live face_recognizer does.
  3. Embed the aligned face plus gentle augmentations in one batched model call.
  4. Drop outlier embeddings and average the rest, weighted by image quality.

Used by both AMS (employee) and VMS (visitor) enrollment. A person can be enrolled
from several photos (straight, turned left and right, chin up and down): each photo
becomes its own vector, and live matching takes the closest one, which helps a lot
for faces seen at an angle. check_photo() lets the app verify each angle as it is taken.
"""
import base64
import io
import threading

import albumentations as A
import cv2
import numpy as np
import requests
from PIL import Image

from app.utils import face_pose
from app.utils.arcface import FaceEmbedder
from app.utils.detector import ObjectDetector
from app.utils.face_align import FaceAligner

_lock = threading.Lock()
_detect_lock = threading.Lock()
_detector = None
_embedder = None
_aligner = None


def _models():
    """Lazy-load the models once; enrollments run in background threads."""
    global _detector, _embedder, _aligner
    with _lock:
        if _detector is None:
            _detector = ObjectDetector()
        if _embedder is None:
            _embedder = FaceEmbedder()
        if _aligner is None:
            _aligner = FaceAligner(providers=["CPUExecutionProvider"])
    return _detector, _embedder, _aligner


def calculate_brightness_bgr(image_bgr):
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    return float(np.mean(gray))


def calculate_sharpness_bgr(image_bgr):
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def l2_normalize(x, eps=1e-12):
    n = np.linalg.norm(x, axis=-1, keepdims=True)
    return x / np.maximum(n, eps)


# Gentle, identity-preserving augmentations of the aligned face. The small
# shift/scale/rotate also simulates the landmark jitter seen on live cameras.
_GENTLE = [
    A.RandomBrightnessContrast(brightness_limit=0.20, contrast_limit=0.20, p=0.7),
    A.ShiftScaleRotate(
        shift_limit=0.02,
        scale_limit=0.05,
        rotate_limit=8,
        border_mode=cv2.BORDER_REFLECT_101,
        p=0.5,
    ),
]
AUGMENTOR = A.Compose([A.HorizontalFlip(p=0.5)] + _GENTLE, p=1.0)
# For a turned face: a mirrored copy would be the opposite angle, and averaging the
# two would blur away the angle this photo was taken to add
AUGMENTOR_TURNED = A.Compose(list(_GENTLE), p=1.0)


def _robust_minmax(x):
    lo, hi = np.percentile(x, 5), np.percentile(x, 95)
    if hi <= lo:
        return np.ones_like(x)
    return np.clip((x - lo) / (hi - lo), 0, 1)


def _main_face(frame_bgr):
    """
    (aligned 112x112 face, landmarks, box, all boxes) of the largest face. box and all
    boxes are (x1, y1, x2, y2) in pixels; aligned and landmarks are None when the face has
    no usable landmarks, and everything is None / [] when there is no face.
    """
    detector, _, aligner = _models()
    # Photo checks run on request threads next to background enrollments; the YOLO
    # predictor isn't safe to call from several threads at once
    with _detect_lock:
        boxes = [
            (xc - w / 2, yc - h / 2, xc + w / 2, yc + h / 2)
            for xc, yc, w, h in (b for b in detector.detect(frame_bgr) if b and len(b) == 4)
        ]
        if not boxes:
            return None, None, None, []
        # Largest face = the person being enrolled, not someone in the background
        box = max(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
        aligned, landmarks = aligner.align_with_landmarks(frame_bgr, box)
    return aligned, landmarks, box, boxes


# Another face at least this share of the main face's height is a second person near
# the camera. Smaller ones are far in the background: the largest face is the one
# enrolled, and the app crops the photo to it (passport framing), so they don't matter.
NEAR_FACE_RATIO = 0.5


def check_photo(frame_rgb):
    """
    Is this a usable enrollment photo, and how is the head posed? For checking each
    angle while it is taken. Returns {usable, faces, yaw, pitch, eye_distance, sharpness,
    issue, message, box}; yaw/pitch are compared with the straight photo by the app.
    faces counts the faces near the camera (see NEAR_FACE_RATIO). box is the enrolled face
    as [x1, y1, x2, y2] fractions of the photo's width and height, for cropping the photo
    to it; None when there is no face.
    """
    aligned, landmarks, box, boxes = _main_face(cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR))
    faces, box_out = 0, None
    if box is not None:
        height, width = frame_rgb.shape[:2]
        main_h = box[3] - box[1]
        faces = sum(1 for b in boxes if (b[3] - b[1]) >= NEAR_FACE_RATIO * main_h)
        box_out = [
            round(min(max(box[0] / width, 0.0), 1.0), 4),
            round(min(max(box[1] / height, 0.0), 1.0), 4),
            round(min(max(box[2] / width, 0.0), 1.0), 4),
            round(min(max(box[3] / height, 0.0), 1.0), 4),
        ]
    if faces == 0 or aligned is None:
        issue = "no_face" if faces == 0 else "no_landmarks"
        return {"usable": False, "faces": faces, "yaw": None, "pitch": None, "eye_distance": None,
                "sharpness": None, "issue": issue, "message": face_pose.MESSAGES[issue], "box": box_out}
    info = face_pose.describe(landmarks, aligned)
    return {"usable": info["issue"] is None, "faces": faces, **info,
            "message": face_pose.MESSAGES.get(info["issue"]), "box": box_out}


def build_face_prototype(frame_rgb, logger, log_prefix="[ENROLL]", num_variants=25):
    """Returns an L2-normalised (512,) prototype, or None if no usable face was found."""
    _, embedder, _ = _models()
    frame_bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)

    aligned, landmarks, _, boxes = _main_face(frame_bgr)
    n_faces = len(boxes)
    logger.info(f"{log_prefix} Detected {n_faces} face(s)")
    if n_faces == 0:
        return None
    if aligned is None:
        logger.warning(f"{log_prefix} No facial landmarks found (face turned away, blurred or covered)")
        return None
    info = face_pose.describe(landmarks, aligned)
    turned = info["yaw"] is not None and abs(info["yaw"]) >= face_pose.TURNED_YAW
    logger.info(f"{log_prefix} Face aligned: yaw={info['yaw']} pitch={info['pitch']} "
                f"eyes={info['eye_distance']}px sharpness={info['sharpness']}"
                f"{' (turned: no mirrored copies)' if turned else ''}"
                f"{' - warning: ' + info['issue'] if info['issue'] else ''}")

    augmentor = AUGMENTOR_TURNED if turned else AUGMENTOR
    faces = [aligned] + [augmentor(image=aligned)["image"] for _ in range(num_variants)]
    embs = embedder.get_embeddings(faces)
    if embs is None or embs.shape != (len(faces), 512):
        logger.warning(f"{log_prefix} Embedding failed")
        return None
    embs = l2_normalize(embs)

    # Drop outliers far from the provisional centroid
    c0 = l2_normalize(embs.mean(axis=0))
    sims = embs @ c0
    thr = max(float(sims.mean()) - 2 * float(sims.std()), 0.55)
    keep_idx = np.where(sims >= thr)[0]
    if keep_idx.size == 0:
        keep_idx = np.argsort(sims)[-5:]
    logger.info(f"{log_prefix} Kept {len(keep_idx)}/{len(embs)} embeddings (thr={thr:.3f})")

    # Quality-weighted mean (brightness + sharpness)
    brightness = np.array([calculate_brightness_bgr(faces[i]) for i in keep_idx])
    sharpness = np.array([calculate_sharpness_bgr(faces[i]) for i in keep_idx])
    q = 0.5 * _robust_minmax(brightness) + 0.5 * _robust_minmax(sharpness)
    q_sum = float(q.sum())
    q = q / q_sum if q_sum > 1e-9 else np.ones_like(q) / len(q)

    return l2_normalize((embs[keep_idx] * q[:, None]).sum(axis=0))


# Photos beyond this add little and slow enrollment down.
MAX_ENROLL_PHOTOS = 5


def decode_image_b64(img_b64):
    """Base64 (optionally a data: URL) -> RGB numpy array."""
    if img_b64.startswith("data:"):
        img_b64 = img_b64.split(",", 1)[1]
    pil = Image.open(io.BytesIO(base64.b64decode(img_b64))).convert("RGB")
    return np.array(pil)


def enroll_photos(entity_id, photos_b64, url, id_key, logger, log_prefix, organization_id=None, result=None):
    """
    Build one prototype per usable photo and store them all for this person in a
    single request (replacing anything stored before). Photos without a usable face
    are skipped. Returns True when at least one vector was stored.
    organization_id is stored with the vectors so cameras only match their own organization's people.
    result (optional dict) receives 'photos', 'stored' and, on failure, 'reason' for the UI.

    Now uses unified collection with person_type. Prevents duplicate face enrollment
    across visitor/employee in the same organization.
    """
    result = result if result is not None else {}
    photos_b64 = [p for p in photos_b64 if p][:MAX_ENROLL_PHOTOS]
    result['photos'] = len(photos_b64)

    # Determine person_type from id_key
    person_type = "employee" if id_key == "employee_id" else "visitor"
    logger.info(f"{log_prefix} Enrolling {person_type} {entity_id} (organization_id={organization_id}) from {len(photos_b64)} photo(s)")

    prototypes = []
    for n, photo in enumerate(photos_b64, 1):
        prefix = f"{log_prefix}[photo {n}/{len(photos_b64)}]"
        try:
            frame_rgb = decode_image_b64(photo)
        except Exception as e:
            logger.warning(f"{prefix} Could not decode image: {e}")
            continue
        proto = build_face_prototype(frame_rgb, logger, log_prefix=prefix)
        if proto is None:
            logger.warning(f"{prefix} No usable face; photo skipped")
            continue
        prototypes.append(proto)

    if not prototypes:
        logger.warning(f"{log_prefix} ABORT - no usable face in any photo for {id_key}={entity_id}")
        result['reason'] = 'No clear face found in the photo. Use a well-lit, front-facing photo of one person.'
        return False

    logger.info(f"{log_prefix} Pushing {len(prototypes)} vector(s) to {url}")

    # Send all prototypes together so qdrant-api checks duplicates across every angle
    # and replaces the person's vectors atomically instead of overwriting previous angles.
    r = requests.post(
        url,
        json={
            "visitor_id": entity_id,  # qdrant-api Data schema uses visitor_id as person_id
            "person_type": person_type,
            "embeddings": [p.tolist() for p in prototypes],
            "organization_id": organization_id,
        },
        timeout=15,
    )
    logger.info(f"{log_prefix} Response: status={r.status_code}, body={r.text[:200]}")

    if r.status_code == 409:
        raw = r.json()
        error_data = raw.get("detail") if isinstance(raw.get("detail"), dict) else raw
        result['reason'] = error_data.get('error', 'Face already registered in this organization')
        result['duplicate'] = True
        result['existing_person_type'] = error_data.get('existing_person_type')
        result['existing_person_id'] = error_data.get('existing_person_id')
        result['similarity_score'] = error_data.get('similarity_score')
        logger.warning(f"{log_prefix} DUPLICATE FACE - {result['reason']}")
        return False

    r.raise_for_status()
    result['stored'] = len(prototypes)
    logger.info(f"{log_prefix} SUCCESS - Enrollment complete for {person_type} {entity_id} ({len(prototypes)} vectors stored)")
    return True
