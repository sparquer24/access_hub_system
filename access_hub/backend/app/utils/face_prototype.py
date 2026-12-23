"""
Shared enrollment pipeline: one photo -> a 512-D prototype embedding (plus optional camera-look copies).

  1. Detect faces (YOLO) and take the largest one (the person being enrolled).
  2. Align it to the ArcFace 112x112 layout using SCRFD landmarks (face_align.py),
     exactly as the live face_recognizer does.
  3. Embed the aligned face plus gentle augmentations in one batched model call.
  4. Drop outlier embeddings and average the rest, weighted by image quality.

Used by both AMS (employee) and VMS (visitor) enrollment. A person can be enrolled
from several photos (straight, turned left and right, chin up and down): each photo
becomes its own vector, and live matching takes the closest one, which helps a lot
for faces seen at an angle. check_photo() lets the app verify each angle as it is taken.

Camera-look vectors (ENROLL_VARIANTS): enrollment photos are sharp, close and in colour;
CCTV faces are small, compressed, often motion-blurred, and grey under night-time IR.
A real person's camera face then scores just under the match threshold against their
photo vector. So each photo also gets, by default:
  cctv   the face shrunk to 14..26 px between the eyes, blurred, noisy, JPEG-compressed
  night  the same, in greyscale (the recognizer turns IR faces grey the same way, to_gray3)
Each is the average of VARIANT_VIEWS such views, stored as its own vector: averaged into
the photo vector they would blur it. qdrant-api never uses them for the duplicate check.

OFF by default. Checked on 2026-12-22 against 199 real camera faces (median 18 px between the
eyes, all daylight): cctv vectors raised the right person's score by ~0.035 but every other
person's by ~0.03 too, and unknown faces matching someone went from 14 to 24 of 176. Night
vectors are untested (no IR faces in that data). Turn on with ENROLL_VARIANTS=night (or
cctv,night) only after testing on your own cameras, then re-run scripts/reenroll_faces.py.
"""
import base64
import ctypes
import gc
import io
import os
import threading
import time
from contextlib import contextmanager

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

# The three models and their inference buffers hold about 800 MB of the backend's memory once
# one enrollment or photo check has run, and used to keep it for good. They are dropped after
# this many seconds without use and loaded again (about 2 s) by the next one. 0 = keep them.
try:
    MODEL_IDLE_SECONDS = max(0.0, float(os.environ.get("FACE_MODEL_IDLE_SECONDS", 600)))
except ValueError:
    MODEL_IDLE_SECONDS = 600.0
_last_used = 0.0
_in_use = 0           # calls inside _models_in_use(); the models are never dropped under them
_reaper_running = False


def _load_locked():
    """Load what is missing (caller holds _lock); enrollments run in background threads."""
    global _detector, _embedder, _aligner, _last_used
    _last_used = time.monotonic()
    if _detector is None:
        _detector = ObjectDetector()
    if _embedder is None:
        _embedder = FaceEmbedder()
    if _aligner is None:
        _aligner = FaceAligner(providers=["CPUExecutionProvider"])
    _start_reaper()
    return _detector, _embedder, _aligner


def _models():
    """(detector, embedder, aligner), loaded on first use."""
    with _lock:
        return _load_locked()


@contextmanager
def _models_in_use():
    """The models, kept loaded until the block ends (the idle clock restarts then)."""
    global _in_use, _last_used
    with _lock:
        models = _load_locked()
        _in_use += 1
    try:
        yield models
    finally:
        with _lock:
            _in_use -= 1
            _last_used = time.monotonic()


def _start_reaper():
    """One daemon thread per load that drops the models once idle (caller holds _lock)."""
    global _reaper_running
    if _reaper_running or MODEL_IDLE_SECONDS <= 0:
        return
    _reaper_running = True
    threading.Thread(target=_reap_when_idle, name="face-model-reaper", daemon=True).start()


def _reap_when_idle():
    global _reaper_running
    check_every = min(60.0, max(1.0, MODEL_IDLE_SECONDS / 4))
    while True:
        time.sleep(check_every)
        if release_idle_models():
            break
    with _lock:
        _reaper_running = False
        if _detector is not None:
            # A call loaded them again while this thread was finishing: watch the new set
            _start_reaper()


def release_idle_models(now=None):
    """
    Drop the models when unused for MODEL_IDLE_SECONDS. True when nothing is loaded any more.
    Never while a photo is being processed (_models_in_use); between the photos of one
    enrollment the gap is seconds, far below the idle time.
    """
    global _detector, _embedder, _aligner
    now = time.monotonic() if now is None else now
    with _lock:
        if _detector is None and _embedder is None and _aligner is None:
            return True
        if _in_use or now - _last_used < MODEL_IDLE_SECONDS:
            return False
        _detector = _embedder = _aligner = None
    gc.collect()
    _trim_heap()
    return True


def _trim_heap():
    """Hand freed heap pages back to the OS (glibc keeps them otherwise: ~170 MB measured)."""
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass  # not glibc (Windows / macOS dev machines)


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


_VARIANT_NAMES = ("cctv", "night")
# Comma-separated variants made for every enrollment photo; empty = the photo vector only
ENROLL_VARIANTS = tuple(
    v for v in (s.strip() for s in os.environ.get("ENROLL_VARIANTS", "").split(","))
    if v in _VARIANT_NAMES
)
# Degraded views averaged into each variant vector
VARIANT_VIEWS = int(os.environ.get("ENROLL_VARIANT_VIEWS", 12))
# Aligned 112 px faces are shrunk to this many pixels before being blown up again. The eyes
# are ~35 px apart at 112, so 44..84 px is 14..26 px between the eyes: the small faces the
# cameras match from (the recognizer's MIN_EYE_DISTANCE is 15).
CCTV_MIN_SIDE, CCTV_MAX_SIDE = 44, 84


def to_gray3(face_bgr):
    """
    Greyscale face, still 3-channel BGR for ArcFace.
    IMPORTANT: same as face_recognition_mastercode/face-recognizer/core/night.py to_gray3.
    """
    gray = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2GRAY)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def _motion_blur(img, length, angle_deg):
    kernel = np.zeros((length, length), dtype=np.float32)
    kernel[length // 2, :] = 1.0
    rot = cv2.getRotationMatrix2D(((length - 1) / 2, (length - 1) / 2), angle_deg, 1.0)
    kernel = cv2.warpAffine(kernel, rot, (length, length))
    total = float(kernel.sum())
    if total <= 1e-6:
        return img
    return cv2.filter2D(img, -1, kernel / total)


def cctv_view(aligned_bgr, rng):
    """One random camera-like view of a 112x112 aligned face: small, jittered, blurred, noisy, JPEG."""
    size = aligned_bgr.shape[0]
    # Landmarks found on a small face are a few pixels off: shift / rotate / scale a little
    rot = cv2.getRotationMatrix2D((size / 2, size / 2), rng.uniform(-5, 5), rng.uniform(0.95, 1.05))
    rot[:, 2] += rng.uniform(-2.5, 2.5, size=2)
    out = cv2.warpAffine(aligned_bgr, rot, (size, size), borderMode=cv2.BORDER_REFLECT_101)
    side = int(rng.uniform(CCTV_MIN_SIDE, CCTV_MAX_SIDE))
    out = cv2.resize(out, (side, side), interpolation=cv2.INTER_AREA)
    out = cv2.resize(out, (size, size), interpolation=cv2.INTER_LINEAR)
    if rng.random() < 0.5:  # walking past the camera
        out = _motion_blur(out, int(rng.integers(3, 8)), rng.uniform(0, 180))
    out = out.astype(np.float32) * rng.uniform(0.75, 1.15) + rng.uniform(-25, 15)
    # Same noise on every channel: grey stays grey
    out += rng.normal(0, rng.uniform(1.5, 5.0), size=out.shape[:2])[..., None]
    out = np.clip(out, 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, int(rng.uniform(30, 70))])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR) if ok else out


def night_view(aligned_bgr, rng):
    """One random IR-camera-like view: grey, skin brighter and flatter (IR glow), then camera-degraded."""
    gray = cv2.cvtColor(aligned_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    gray = np.power(gray, rng.uniform(0.6, 1.3))
    mean = float(gray.mean())
    gray = np.clip(mean + (gray - mean) * rng.uniform(0.6, 1.0), 0, 1)
    out = cv2.cvtColor((gray * 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)
    return to_gray3(cctv_view(out, rng))


_VIEW_MAKERS = {"cctv": cctv_view, "night": night_view}


def _inliers(embs, logger=None, log_prefix=""):
    """Indices of the L2-normalised embeddings close to their provisional centroid."""
    c0 = l2_normalize(embs.mean(axis=0))
    sims = embs @ c0
    thr = max(float(sims.mean()) - 2 * float(sims.std()), 0.55)
    keep_idx = np.where(sims >= thr)[0]
    if keep_idx.size == 0:
        keep_idx = np.argsort(sims)[-5:]
    if logger is not None:
        logger.info(f"{log_prefix} Kept {len(keep_idx)}/{len(embs)} embeddings (thr={thr:.3f})")
    return keep_idx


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
    with _models_in_use() as (detector, _, aligner):
        return _main_face_with(detector, aligner, frame_bgr)


def _main_face_with(detector, aligner, frame_bgr):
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


def aligned_face_vectors(aligned, embedder, logger, log_prefix="[ENROLL]", turned=False, num_variants=25,
                         variants=None, views=None, rng=None):
    """
    [(variant, L2-normalised (512,) vector)] for one 112x112 aligned face: "photo" first,
    then each of `variants` (default ENROLL_VARIANTS). [] when embedding failed.
    All views go through ArcFace in one batched call.
    """
    variants = ENROLL_VARIANTS if variants is None else tuple(v for v in variants if v in _VIEW_MAKERS)
    views = VARIANT_VIEWS if views is None else views
    rng = rng if rng is not None else np.random.default_rng()

    augmentor = AUGMENTOR_TURNED if turned else AUGMENTOR
    faces = [aligned] + [augmentor(image=aligned)["image"] for _ in range(num_variants)]
    n_photo = len(faces)
    for variant in variants:
        faces += [_VIEW_MAKERS[variant](aligned, rng) for _ in range(views)]
    embs = embedder.get_embeddings(faces)
    if embs is None or embs.shape != (len(faces), 512):
        logger.warning(f"{log_prefix} Embedding failed")
        return []
    embs = l2_normalize(embs)

    # Photo vector: drop outliers far from the provisional centroid, then a
    # quality-weighted mean (brightness + sharpness)
    photo_embs = embs[:n_photo]
    keep_idx = _inliers(photo_embs, logger, log_prefix)
    brightness = np.array([calculate_brightness_bgr(faces[i]) for i in keep_idx])
    sharpness = np.array([calculate_sharpness_bgr(faces[i]) for i in keep_idx])
    q = 0.5 * _robust_minmax(brightness) + 0.5 * _robust_minmax(sharpness)
    q_sum = float(q.sum())
    q = q / q_sum if q_sum > 1e-9 else np.ones_like(q) / len(q)
    photo = l2_normalize((photo_embs[keep_idx] * q[:, None]).sum(axis=0))
    out = [("photo", photo)]

    # Variant vectors: plain mean of their inlier views (quality weights would favour the
    # least degraded views, which is the opposite of the point)
    start = n_photo
    for variant in variants:
        variant_embs = embs[start:start + views]
        start += views
        keep = _inliers(variant_embs)
        vec = l2_normalize(variant_embs[keep].mean(axis=0))
        out.append((variant, vec))
        logger.info(f"{log_prefix} {variant} vector from {len(keep)}/{views} views "
                    f"(similarity to photo vector {float(vec @ photo):.3f})")
    return out


def build_face_vectors(frame_rgb, logger, log_prefix="[ENROLL]", num_variants=25, variants=None, rng=None):
    """[(variant, L2-normalised (512,) vector)], photo first; [] if no usable face was found."""
    with _models_in_use() as (_, embedder, _):
        return _build_face_vectors_with(embedder, frame_rgb, logger, log_prefix, num_variants, variants, rng)


def _build_face_vectors_with(embedder, frame_rgb, logger, log_prefix, num_variants, variants, rng):
    frame_bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)

    aligned, landmarks, _, boxes = _main_face(frame_bgr)
    n_faces = len(boxes)
    logger.info(f"{log_prefix} Detected {n_faces} face(s)")
    if n_faces == 0:
        return []
    if aligned is None:
        logger.warning(f"{log_prefix} No facial landmarks found (face turned away, blurred or covered)")
        return []
    info = face_pose.describe(landmarks, aligned)
    turned = info["yaw"] is not None and abs(info["yaw"]) >= face_pose.TURNED_YAW
    logger.info(f"{log_prefix} Face aligned: yaw={info['yaw']} pitch={info['pitch']} "
                f"eyes={info['eye_distance']}px sharpness={info['sharpness']}"
                f"{' (turned: no mirrored copies)' if turned else ''}"
                f"{' - warning: ' + info['issue'] if info['issue'] else ''}")
    return aligned_face_vectors(aligned, embedder, logger, log_prefix, turned=turned, num_variants=num_variants,
                                variants=variants, rng=rng)


def build_face_prototype(frame_rgb, logger, log_prefix="[ENROLL]", num_variants=25):
    """Returns an L2-normalised (512,) prototype, or None if no usable face was found."""
    vectors = build_face_vectors(frame_rgb, logger, log_prefix, num_variants=num_variants, variants=())
    return vectors[0][1] if vectors else None


# Photos beyond this add little and slow enrollment down.
MAX_ENROLL_PHOTOS = 5


def decode_image_b64(img_b64):
    """Base64 (optionally a data: URL) -> RGB numpy array."""
    if img_b64.startswith("data:"):
        img_b64 = img_b64.split(",", 1)[1]
    pil = Image.open(io.BytesIO(base64.b64decode(img_b64))).convert("RGB")
    return np.array(pil)


def enroll_photos(entity_id, photos_b64, url, id_key, logger, log_prefix, organization_id=None, result=None,
                  max_photos=None):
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
    cap = MAX_ENROLL_PHOTOS if max_photos is None else max(1, int(max_photos))
    photos_b64 = [p for p in photos_b64 if p][:cap]
    result['photos'] = len(photos_b64)

    # Determine person_type from id_key
    person_type = "employee" if id_key == "employee_id" else "visitor"
    logger.info(f"{log_prefix} Enrolling {person_type} {entity_id} (organization_id={organization_id}) from {len(photos_b64)} photo(s)")

    vectors, variants, photos_used = [], [], 0
    for n, photo in enumerate(photos_b64, 1):
        prefix = f"{log_prefix}[photo {n}/{len(photos_b64)}]"
        try:
            frame_rgb = decode_image_b64(photo)
        except Exception as e:
            logger.warning(f"{prefix} Could not decode image: {e}")
            continue
        photo_vectors = build_face_vectors(frame_rgb, logger, log_prefix=prefix)
        if not photo_vectors:
            logger.warning(f"{prefix} No usable face; photo skipped")
            continue
        photos_used += 1
        for variant, vec in photo_vectors:
            variants.append(variant)
            vectors.append(vec)

    if not vectors:
        logger.warning(f"{log_prefix} ABORT - no usable face in any photo for {id_key}={entity_id}")
        result['reason'] = 'No clear face found in the photo. Use a well-lit, front-facing photo of one person.'
        return False

    logger.info(f"{log_prefix} Pushing {len(vectors)} vector(s) from {photos_used} photo(s) to {url}")

    # Send all vectors together so qdrant-api checks duplicates across every angle
    # and replaces the person's vectors atomically instead of overwriting previous angles.
    # variants[i] names vectors[i]: qdrant-api checks duplicates on "photo" vectors only.
    r = requests.post(
        url,
        json={
            "visitor_id": entity_id,  # qdrant-api Data schema uses visitor_id as person_id
            "person_type": person_type,
            "embeddings": [v.tolist() for v in vectors],
            "variants": variants,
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
    result['stored'] = photos_used  # shown as "photos enrolled"
    result['vectors'] = len(vectors)
    logger.info(f"{log_prefix} SUCCESS - Enrollment complete for {person_type} {entity_id} "
                f"({photos_used} photo(s), {len(vectors)} vectors stored)")
    return True
