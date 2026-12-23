"""
Night (IR) faces.

At night many cameras switch to infrared: the picture turns grey and skin looks brighter and
flatter. Enrollment makes a "night" vector per photo from a greyscale copy of the face
(access_hub/backend/app/utils/face_prototype.py night_view). So an IR face is turned fully grey
the same way before it is embedded: leftover colour tints of the IR image then don't count.
"""
import cv2  # type: ignore
import numpy as np


def is_ir(aligned_bgr, max_saturation):
    """True when the 112x112 aligned face has almost no colour (an IR / black-and-white picture)."""
    if max_saturation <= 0 or aligned_bgr is None or aligned_bgr.ndim != 3:
        return False
    h, w = aligned_bgr.shape[:2]
    centre = aligned_bgr[h // 4:h * 3 // 4, w // 4:w * 3 // 4]  # skin, not background
    return float(np.mean(cv2.cvtColor(centre, cv2.COLOR_BGR2HSV)[..., 1])) < max_saturation


def to_gray3(face_bgr):
    """
    Greyscale face, still 3-channel BGR for ArcFace.
    IMPORTANT: same as access_hub/backend/app/utils/face_prototype.py to_gray3.
    """
    gray = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2GRAY)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
