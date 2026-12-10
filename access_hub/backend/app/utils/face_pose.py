"""
Head pose and quality of a face in an enrollment photo, from the 5 SCRFD landmarks.

Enrolling a person from several angles (straight, turned left and right, chin up and
down) gives one vector per angle, and the cameras match a turned or walking face
against the closest one. These measures let the app check each photo while it is
taken: is there one clear face, is it big and sharp enough, and is the head really
turned (or tilted) compared with the straight photo.

pose_ratios() and sharpness() are the same measures as the live cameras use
(face_recognition_mastercode/face-recognizer/core/face_quality.py), so the numbers
mean the same thing at enrollment and at the gate.
"""
import cv2
import numpy as np

# Below this many pixels between the eyes a face has too little detail to enroll from
MIN_EYE_DISTANCE = 40
# Laplacian variance of the 112x112 aligned face; below this it is blurred
MIN_SHARPNESS = 30
# Cameras use faces turned up to the recognizer's MAX_YAW_RATIO (0.60 by default); an
# enrolled view turned further than that is never compared with anything
MAX_YAW = 0.6
# Pitch (nose between eye line 0 and mouth 1, ~0.5 straight) beyond these is too far
MIN_PITCH, MAX_PITCH = 0.15, 0.85
# Faces turned at least this much are enrolled without mirrored copies (a mirrored
# left view is a right view; averaging both would blur the angle the photo adds)
TURNED_YAW = 0.12

MESSAGES = {
    "no_face": "No face found. Look at the camera with your whole face in view.",
    "no_landmarks": "The face isn't clear enough (covered, blurred or turned too far).",
    "too_small": "The face is too small. Move closer to the camera.",
    "blurred": "The photo is blurred. Hold still and try again.",
    "turned_too_far": "Turned too far. Turn your head a little less.",
    "tilted_too_far": "Tilted too far. Move your chin a little less.",
}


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


def describe(landmarks, aligned_bgr):
    """
    Pose and quality of one face: {yaw, pitch, eye_distance, sharpness, issue}.
    issue is None for a usable enrollment photo, else a key of MESSAGES.
    """
    yaw, pitch, eye_distance = pose_ratios(landmarks)
    sharp = sharpness(aligned_bgr)
    issue = None
    if eye_distance < MIN_EYE_DISTANCE:
        issue = "too_small"
    elif not abs(yaw) <= MAX_YAW:
        issue = "turned_too_far"
    elif not (MIN_PITCH <= pitch <= MAX_PITCH):
        issue = "tilted_too_far"
    elif sharp < MIN_SHARPNESS:
        issue = "blurred"
    return {
        "yaw": round(yaw, 3) if np.isfinite(yaw) else None,
        "pitch": round(pitch, 3) if np.isfinite(pitch) else None,
        "eye_distance": round(eye_distance, 1),
        "sharpness": round(sharp, 1),
        "issue": issue,
    }
