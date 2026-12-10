import base64
import io
import numpy as np
import cv2
import requests
import os
from PIL import Image  # keep for decoding only

# Albumentations for controlled augmentations
import albumentations as A

from app import celery
from app.utils.detector import ObjectDetector
from app.utils.arcface import FaceEmbedder
from app.utils.logger import setup_logger

logger = setup_logger("Celery_Worker")

detector = ObjectDetector()
embedder = FaceEmbedder()

FASTAPI_EMBEDDING_URL = "http://qdrant_api:8000/embedding"

ANNOTATED_DIR = "annotated_images"
BEST_FACE_DIR = "best_faces"
os.makedirs(ANNOTATED_DIR, exist_ok=True)
os.makedirs(BEST_FACE_DIR, exist_ok=True)


# ---------- Quality helpers ----------
def calculate_brightness_bgr(image_bgr: np.ndarray) -> float:
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    return float(np.mean(gray))  # 0..255

def calculate_sharpness_bgr(image_bgr: np.ndarray) -> float:
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())

def l2_normalize(x: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    n = np.linalg.norm(x)
    return x / max(n, eps)

def cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b))  # if both are unit length


# ---------- Albumentations pipeline (TOP 4) ----------
# Keep it gentle and identity-preserving
def build_augmentor():
    return A.Compose([
        A.HorizontalFlip(p=0.5),
        A.RandomBrightnessContrast(brightness_limit=0.20, contrast_limit=0.20, p=0.7),
        A.ShiftScaleRotate(shift_limit=0.02, scale_limit=0.05, rotate_limit=8,
                           border_mode=cv2.BORDER_REFLECT_101, p=0.5),
        #A.JpegCompression(quality_lower=70, quality_upper=95, p=0.3),
    ], p=1.0)

AUGMENTOR = build_augmentor()

def generate_augmented_faces(image_bgr: np.ndarray, num_variants: int = 25):
    """Return list of BGR images. Each call to AUGMENTOR samples new params."""
    out = []
    for _ in range(num_variants):
        aug = AUGMENTOR(image=image_bgr)["image"]
        out.append(aug)
    return out


# ---------- Per-image embedding aggregation ----------
def aggregate_image_to_prototype(face_bgr: np.ndarray,
                                 num_variants: int = 25,
                                 min_keep: int = 5,
                                 hard_sim_floor: float = 0.55) -> np.ndarray | None:
    """
    For a single original face crop:
    - generate ~25 augs,
    - get embeddings,
    - outlier-filter by cosine to provisional centroid,
    - quality-weighted mean,
    - L2-normalize and return 512-D vector.
    """
    # Generate augs
    aug_imgs = generate_augmented_faces(face_bgr, num_variants=num_variants)

    embs = []
    brightness = []
    sharpness = []

    for img_bgr in aug_imgs:
        emb = embedder.get_embedding(img_bgr)
        if emb is None or not isinstance(emb, np.ndarray):
            continue
        emb = emb.astype(np.float32).reshape(-1)
        if emb.shape[0] != 512:
            continue
        emb = l2_normalize(emb)
        embs.append(emb)

        # Quality metrics on the augmented image
        brightness.append(calculate_brightness_bgr(img_bgr))   # 0..255
        sharpness.append(calculate_sharpness_bgr(img_bgr))     # unbounded

    if not embs:
        return None

    embs = np.vstack(embs)  # (N,512)
    N = embs.shape[0]

    # ---- Outlier filtering by cosine to provisional centroid ----
    c0 = l2_normalize(np.mean(embs, axis=0))
    sims = (embs @ c0)  # cosine since unit vectors

    mu, sigma = float(np.mean(sims)), float(np.std(sims))
    dyn_thr = mu - 2.0 * sigma
    thr = max(dyn_thr, hard_sim_floor)  # avoid over-pruning on tight clusters

    keep_idx = np.where(sims >= thr)[0].tolist()
    if len(keep_idx) < min_keep:  # fallback: keep top-K by similarity
        keep_idx = np.argsort(sims)[-min_keep:].tolist()

    embs_kept = embs[keep_idx]

    # ---- Quality weights (normalize per-batch) ----
    b = np.array(brightness, dtype=np.float32)
    s = np.array(sharpness, dtype=np.float32)
    # only keep the survivors
    b = b[keep_idx]
    s = s[keep_idx]

    # normalize to [0,1] (robust min-max)
    def robust_minmax(x):
        lo, hi = np.percentile(x, 5), np.percentile(x, 95)
        if hi <= lo:
            return np.ones_like(x)
        y = (x - lo) / (hi - lo)
        return np.clip(y, 0.0, 1.0)

    b_n = robust_minmax(b)
    s_n = robust_minmax(s)
    q = 0.5 * b_n + 0.5 * s_n  # simple balanced weighting
    q_sum = float(np.sum(q))
    if q_sum <= 1e-9:
        q = np.ones_like(q) / len(q)
    else:
        q = q / q_sum

    # ---- Weighted mean on the sphere ----
    proto = l2_normalize(np.sum(embs_kept * q[:, None], axis=0))
    return proto


@celery.task()
def process_capture_task(data):
    """
    INPUT:
      data = {
        "frames": [base64_images...],   # RGB JPEGs
        "aadharcard": "<id>"
      }

    OUTPUT:
      {
        "face_found": bool,
        "num_prototypes": int,
        "qdrant_sync": bool,
        "best_face_path": str | None
      }
    """
    encoded_frames = data.get("frames", [])
    aadhar = data.get("aadharcard")

    if not encoded_frames:
        return {"error": "No frames received"}

    # decode frames (RGB)
    frame_arrays_rgb = []
    for i, encoded in enumerate(encoded_frames):
        try:
            img_bytes = base64.b64decode(encoded)
            img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
            frame_arrays_rgb.append(np.array(img))
        except Exception as e:
            logger.warning(f"[Frame {i}] Decoding error: {e}")

    # Detect faces in each frame, collect crops + save annotated images
    detections = []  # list[(score, face_rgb, meta)]
    for i, frame_rgb in enumerate(frame_arrays_rgb):
        bboxes = detector.detect(frame_rgb)  # expecting x_center,y_center,w,h
        if not bboxes:
            continue

        for bbox in bboxes:
            if not bbox or len(bbox) != 4:
                continue

            x_center, y_center, w, h = map(int, bbox)
            x1 = max(0, int(x_center - w / 2))
            y1 = max(0, int(y_center - h / 2))
            x2 = int(x_center + w / 2)
            y2 = int(y_center + h / 2)

            # annotate and save
            annotated_img = frame_rgb.copy()
            cv2.rectangle(annotated_img, (x1, y1), (x2, y2),
                          color=(0, 255, 0), thickness=2)
            annotated_bgr = cv2.cvtColor(annotated_img, cv2.COLOR_RGB2BGR)
            filename = f"{str(aadhar).replace('/', '_')}_{i}.jpg"
            cv2.imwrite(os.path.join(ANNOTATED_DIR, filename), annotated_bgr)

            # crop face
            face_rgb = frame_rgb[y1:y2, x1:x2]
            if face_rgb.size == 0:
                continue

            # brightness & sharpness for picking a global "best face" (UI)
            face_bgr = cv2.cvtColor(face_rgb, cv2.COLOR_RGB2BGR)
            b = calculate_brightness_bgr(face_bgr)
            s = calculate_sharpness_bgr(face_bgr)
            score = b + s

            detections.append((score, face_rgb, {"frame_idx": i, "bbox": [x1, y1, x2, y2]}))

    if not detections:
        return {"face_found": False, "num_prototypes": 0, "qdrant_sync": False, "best_face_path": None}

    # Select the single best face for UI display
    detections.sort(key=lambda x: x[0], reverse=True)
    best_score, best_face_rgb, best_meta = detections[0]
    best_face_bgr = cv2.cvtColor(best_face_rgb, cv2.COLOR_RGB2BGR)
    face_filename = f"{str(aadhar).replace('/', '_')}.jpg"
    best_face_path = os.path.join(BEST_FACE_DIR, face_filename)
    cv2.imwrite(best_face_path, best_face_bgr)
    logger.info(f"[Best Face] Saved best face to {best_face_path}")

    # Build one prototype per detected face (per image)
    prototypes = []
    for idx, (_, face_rgb, meta) in enumerate(detections):
        face_bgr = cv2.cvtColor(face_rgb, cv2.COLOR_RGB2BGR)
        proto = aggregate_image_to_prototype(face_bgr,
                                             num_variants=25,
                                             min_keep=5,
                                             hard_sim_floor=0.55)
        if proto is not None:
            prototypes.append((idx, proto))

    if not prototypes:
        logger.warning("[Embedding] All per-image aggregations failed.")
        return {
            "face_found": True,
            "num_prototypes": 0,
            "qdrant_sync": False,
            "best_face_path": best_face_path
        }

    # --------- Push X prototypes to Qdrant (one per original image) ---------
    all_ok = True
    for idx, proto in prototypes:
        try:
            payload = {
                "visitor_id": aadhar,
                "embedding": proto.tolist(),
                # optional metadata to help you later:
                #"source_index": idx,
                #"kind": "per_image_prototype"
            }
            res = requests.post(FASTAPI_EMBEDDING_URL, json=payload, timeout=5)
            res.raise_for_status()
        except Exception as e:
            all_ok = False
            logger.error(f"[Qdrant Push] Failed for idx={idx}: {e}")

    return {
        "face_found": True,
        "num_prototypes": len(prototypes),
        "qdrant_sync": all_ok,
        "best_face_path": best_face_path
    }