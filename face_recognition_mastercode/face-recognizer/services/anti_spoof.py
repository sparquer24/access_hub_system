"""
Passive face anti-spoofing (liveness): tells a real face from a photo or video of a
face shown on a phone, tablet, monitor or printout.

Model: MiniFASNetV2 (Silent-Face-Anti-Spoofing by minivision-ai, Apache-2.0; ONNX
export from github.com/yakhyo/face-anti-spoofing). It looks at the face *and its
surroundings* (the crop is 2.7x the face box), so it sees screen bezels, moire,
glare and the flat lighting of a display.

Input:  80x80 BGR crop, float32 pixel values 0..255 (no normalisation), NCHW.
Output: 3 logits; softmax index 1 = real face, 0 and 2 = spoof types.

A single frame can be wrong (motion blur, backlight), so callers should average the
score over several frames of the same tracked face (core.face_tracker does this).
"""
import os

import cv2  # type: ignore
import numpy as np
from config import ORT_THREADS, ONNX_PROVIDERS, session_providers  # type: ignore
from utils.logger import setup_logger  # type: ignore

logger = setup_logger("AntiSpoof")

REAL_CLASS = 1


def _softmax(x):
    e = np.exp(x - np.max(x, axis=1, keepdims=True))
    return e / e.sum(axis=1, keepdims=True)


def liveness_crop(image_bgr, box_xyxy, scale=2.7, size=(80, 80)):
    """
    Square-ish crop `scale` times the face box around its centre (shrunk if it would
    leave the frame, as in the reference implementation), resized to `size` (w, h).
    """
    src_h, src_w = image_bgr.shape[:2]
    x1, y1, x2, y2 = [float(v) for v in box_xyxy]
    box_w, box_h = max(1.0, x2 - x1), max(1.0, y2 - y1)
    scale = min((src_h - 1) / box_h, (src_w - 1) / box_w, scale)
    new_w, new_h = box_w * scale, box_h * scale
    cx, cy = x1 + box_w / 2, y1 + box_h / 2
    left = max(0, int(cx - new_w / 2))
    top = max(0, int(cy - new_h / 2))
    right = min(src_w - 1, int(cx + new_w / 2))
    bottom = min(src_h - 1, int(cy + new_h / 2))
    crop = image_bgr[top:bottom + 1, left:right + 1]
    if crop.size == 0:
        return None
    return cv2.resize(crop, size)


class AntiSpoof:
    """Batched MiniFASNet scorer. real_scores() returns P(real) per face, or None on failure."""

    def __init__(self, model_path, scale=2.7):
        import onnxruntime as ort  # type: ignore  # imported here so the module loads without it (tests)
        options = ort.SessionOptions()
        options.log_severity_level = 3
        options.intra_op_num_threads = ORT_THREADS
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        try:
            available = ort.get_available_providers()
            providers = session_providers(ONNX_PROVIDERS, available)
            self.session = ort.InferenceSession(model_path, sess_options=options, providers=providers)
        except Exception as e:
            logger.warning(f"Anti-spoof GPU session failed ({e}); using CPU")
            self.session = ort.InferenceSession(model_path, sess_options=options, providers=["CPUExecutionProvider"])
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        h, w = inp.shape[2], inp.shape[3]
        self.size = (int(w) if isinstance(w, int) else 80, int(h) if isinstance(h, int) else 80)
        # The exported model may have a fixed batch size of 1
        self.batched = not isinstance(inp.shape[0], int) or inp.shape[0] != 1
        self.output_name = self.session.get_outputs()[0].name
        self.scale = scale
        logger.info(f"Anti-spoofing model loaded: {os.path.basename(model_path)}, providers {self.session.get_providers()}")

    def real_scores(self, image_bgr, boxes_xyxy):
        if not boxes_xyxy:
            return []
        crops = [liveness_crop(image_bgr, b, self.scale, self.size) for b in boxes_xyxy]
        valid = [i for i, c in enumerate(crops) if c is not None]
        scores = [None] * len(crops)
        if not valid:
            return scores
        blob = np.stack([crops[i] for i in valid]).astype(np.float32).transpose(0, 3, 1, 2)
        try:
            if self.batched:
                logits = self.session.run([self.output_name], {self.input_name: blob})[0]
            else:
                logits = np.concatenate([
                    self.session.run([self.output_name], {self.input_name: blob[j:j + 1]})[0]
                    for j in range(len(valid))
                ])
        except Exception as e:
            logger.error(f"Anti-spoof inference failed: {e}")
            return None
        probs = _softmax(np.asarray(logits, dtype=np.float32))
        for j, i in enumerate(valid):
            scores[i] = float(probs[j, REAL_CLASS])
        return scores


def load_anti_spoof(enabled, model_path, scale):
    """The scorer, or None when disabled or the model file is missing (logged loudly)."""
    if not enabled:
        logger.warning("Anti-spoofing is DISABLED (ANTI_SPOOF_ENABLED=false): photos on a phone can be accepted")
        return None
    if not os.path.isfile(model_path):
        logger.error(f"Anti-spoofing model not found at {model_path}: liveness check is OFF. "
                     "Rebuild the face-recognizer image to download it.")
        return None
    try:
        return AntiSpoof(model_path, scale)
    except Exception as e:
        logger.error(f"Could not load anti-spoofing model {model_path}: {e}; liveness check is OFF")
        return None
