"""
Face quality gate: decides whether a detected face is good enough to identify someone.

A side profile, a face tilted far up/down, a tiny face or a motion-blurred one gives
an ArcFace embedding that sits "between" people, which is how half-visible faces end
up matching the wrong person, or the right person only sometimes. Such faces are still
tracked and drawn, but they never vote on who the person is.

All checks use the 5 SCRFD landmarks (left eye, right eye, nose, left/right mouth
corner, in frame pixels) and the 112x112 aligned face.
"""
from collections import namedtuple

import cv2  # type: ignore
import numpy as np

Quality = namedtuple("Quality", "ok reason score yaw pitch eye_distance sharpness")


def pose_ratios(landmarks):
    """
    (yaw, pitch, eye_distance) from 5 landmarks, measured in the eye-line frame so a
    tilted (rolled) head doesn't count as turned.
    yaw:   nose offset along the eye line / eye distance; 0 frontal, sign = direction.
    pitch: nose position between eye line (0) and mouth line (1); ~0.5 frontal.
    """
    lm = np.asarray(landmarks, dtype=np.float64).reshape(5, 2)
    left_eye, right_eye, nose, mouth_l, mouth_r = lm
    eye_vec = right_eye - left_eye
    eye_distance = float(np.linalg.norm(eye_vec))
    if eye_distance < 1e-6:
        return float("inf"), float("nan"), 0.0
    u = eye_vec / eye_distance
    v = np.array([-u[1], u[0]])
    eye_mid = (left_eye + right_eye) / 2
    mouth_mid = (mouth_l + mouth_r) / 2
    yaw = float(np.dot(nose - eye_mid, u) / eye_distance)
    mouth_depth = float(np.dot(mouth_mid - eye_mid, v))
    pitch = float(np.dot(nose - eye_mid, v) / mouth_depth) if abs(mouth_depth) > 1e-6 else float("nan")
    return yaw, pitch, eye_distance


def sharpness(aligned_bgr):
    """Variance of the Laplacian of the aligned face (higher = sharper)."""
    gray = cv2.cvtColor(aligned_bgr, cv2.COLOR_BGR2GRAY) if aligned_bgr.ndim == 3 else aligned_bgr
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def assess(landmarks, aligned_bgr, max_yaw, min_pitch, max_pitch, min_eye_distance, min_sharpness):
    """
    Quality of one face. score (0..1+) ranks faces of the same person for picking the
    best snapshot: larger, sharper and more frontal is better.
    """
    lm = np.asarray(landmarks, dtype=np.float64).reshape(5, 2)
    left_eye, right_eye, _, mouth_l, mouth_r = lm
    yaw, pitch, eye_distance = pose_ratios(lm)
    sharp = sharpness(aligned_bgr)
    reason = None
    if eye_distance < min_eye_distance:
        reason = "too_small"
    else:
        u = (right_eye - left_eye) / eye_distance
        v = np.array([-u[1], u[0]])
        eye_mid = (left_eye + right_eye) / 2
        mouth_mid = (mouth_l + mouth_r) / 2
        mouth_depth = float(np.dot(mouth_mid - eye_mid, v))
        mouth_width = float(np.linalg.norm(mouth_r - mouth_l))
        if mouth_depth <= 0.05 * eye_distance or mouth_width <= 0.1 * eye_distance:
            reason = "invalid_landmarks"
        elif not abs(yaw) <= max_yaw:
            reason = "turned_sideways"
        elif not (min_pitch <= pitch <= max_pitch):
            reason = "tilted"
        elif sharp < min_sharpness:
            reason = "blurred"
    frontal = max(0.0, 1.0 - abs(yaw) / max(max_yaw, 1e-6)) if np.isfinite(yaw) else 0.0
    score = (eye_distance / 60.0) * min(sharp, 300.0) / 300.0 * (0.5 + 0.5 * frontal)
    return Quality(reason is None, reason, float(score), yaw, pitch, eye_distance, sharp)
