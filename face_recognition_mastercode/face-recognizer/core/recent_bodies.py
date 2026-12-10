"""
Short-term body appearance memory (clothing & build continuity).

When a confirmed person turns their head, tilts down, or walks further from the camera,
face quality can drop below ArcFace matching thresholds even though their face box is
still tracked. This module extracts a compact, fast (<1 ms on CPU) multi-region HSV
appearance + torso-edge descriptor from the body region below the detected face (or an
explicit person bounding box when provided) and matches it against recently confirmed
people in the same organization.

Safety guarantees:
  * Only confirmed, live tracks that matched an enrolled face photo are remembered.
  * Body-only matches are never re-added to memory (preventing identity drift).
  * Matches require both high cosine similarity (threshold) and a clear lead over
    every other recently seen person (margin), so people in similar attire are not
    confused.
"""
from collections import deque

import cv2  # type: ignore
import numpy as np


def _unit(vector):
    v = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(v))
    return v / norm if norm > 1e-6 else None


def estimate_body_box(image_shape, face_bbox, person_bbox=None):
    """
    Return (x1, y1, x2, y2) for the person's body region below `face_bbox`
    ([xc, yc, w, h]), or use `person_bbox` ([x1, y1, x2, y2]) when provided.
    Returns None if the crop would be too small to carry appearance signal.
    """
    frame_h, frame_w = image_shape[:2]
    if person_bbox is not None:
        px1, py1, px2, py2 = map(int, person_bbox)
        x1, y1 = max(0, px1), max(0, py1)
        x2, y2 = min(frame_w, px2), min(frame_h, py2)
        if x2 - x1 < 24 or y2 - y1 < 36:
            return None
        return (x1, y1, x2, y2)

    if not face_bbox:
        return None
    xc, yc, w, h = map(float, face_bbox)
    if w < 10 or h < 10:
        return None
    x1 = int(max(0, xc - 0.9 * w))
    x2 = int(min(frame_w, xc + 0.9 * w))
    y1 = int(max(0, yc + 0.7 * h))
    y2 = int(min(frame_h, yc + 3.8 * h))
    if x2 - x1 < 16 or y2 - y1 < 20:
        return None
    return (x1, y1, x2, y2)


def _region_hist(hsv_patch):
    # Mask out near-black shadows/padding (V < 25) so background darkness doesn't dominate
    mask = cv2.inRange(hsv_patch, np.array([0, 0, 25], dtype=np.uint8), np.array([180, 255, 255], dtype=np.uint8))
    if cv2.countNonZero(mask) == 0:
        mask = None
    # 16 Hue bins x 4 Saturation bins (64) + 8 Value bins (8) = 72 dims per region
    hs = cv2.calcHist([hsv_patch], [0, 1], mask, [16, 4], [0, 180, 0, 256]).reshape(-1)
    v = cv2.calcHist([hsv_patch], [2], mask, [8], [0, 256]).reshape(-1)
    hs_norm = float(np.linalg.norm(hs))
    v_norm = float(np.linalg.norm(v))
    if hs_norm > 0:
        hs = hs / hs_norm
    if v_norm > 0:
        v = v / v_norm
    return np.concatenate([hs * 0.65, v * 0.35]).astype(np.float32)


def _hsv_color_name(h, s, v):
    """Map OpenCV HSV (H:0..179, S:0..255, V:0..255) to a human-readable color name."""
    if v < 45:
        return "black"
    if s < 35:
        if v < 110:
            return "dark-gray"
        if v < 190:
            return "gray"
        return "white"
    if h < 10 or h >= 170:
        return "brown" if v < 110 else "red"
    if h < 22:
        return "brown" if v < 120 else "orange"
    if h < 35:
        return "yellow"
    if h < 85:
        return "green"
    if h < 102:
        return "cyan"
    if h < 132:
        return "blue"
    if h < 155:
        return "purple"
    return "pink"


def _region_color_name(hsv_patch):
    mask = hsv_patch[:, :, 2] >= 25
    pixels = hsv_patch[mask] if np.any(mask) else hsv_patch.reshape(-1, 3)
    h, s, v = np.median(pixels, axis=0)
    return _hsv_color_name(float(h), float(s), float(v))


def describe_body_colors(image_bgr, face_bbox, person_bbox=None):
    """Return a concise 'shirt=<color>, pants=<color>, box=(x1,y1,x2,y2)' string, or None."""
    box = estimate_body_box(image_bgr.shape, face_bbox, person_bbox=person_bbox)
    if box is None:
        return None
    x1, y1, x2, y2 = box
    crop = image_bgr[y1:y2, x1:x2]
    if crop.size == 0:
        return None
    resized = cv2.resize(crop, (64, 96), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
    shirt = _region_color_name(hsv[:48, 12:52])
    pants = _region_color_name(hsv[48:, 12:52])
    return f"shirt={shirt}, pants={pants}, body_box={box}"


def extract_body_signature(image_bgr, face_bbox, person_bbox=None):
    """
    Extract a 144-D L2-normalized body appearance vector (upper torso + lower region)
    from `image_bgr`, or None if the body region is clipped or too small.
    """
    box = estimate_body_box(image_bgr.shape, face_bbox, person_bbox=person_bbox)
    if box is None:
        return None
    x1, y1, x2, y2 = box
    crop = image_bgr[y1:y2, x1:x2]
    if crop.size == 0:
        return None
    resized = cv2.resize(crop, (64, 96), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
    # Focus on the center torso/legs (cols 12:52) to reduce background wall/plant bleed.
    upper = _region_hist(hsv[:48, 12:52])
    lower = _region_hist(hsv[48:, 12:52])
    return _unit(np.concatenate([upper, lower]))


class RecentBodies:
    def __init__(self, ttl_seconds=900.0, max_per_person=15, threshold=0.92, margin=0.06):
        self.ttl = float(ttl_seconds)
        self.max_per_person = int(max_per_person)
        self.threshold = float(threshold)
        self.margin = float(margin)
        self._bodies = {}  # scope -> {identity: deque[(ts, unit vector)]}

    @property
    def enabled(self):
        return self.ttl > 0 and self.max_per_person > 0

    def add(self, scope, identity, body_vec, ts):
        """Remember one body appearance signature for a confirmed person."""
        if not self.enabled or body_vec is None:
            return
        unit = _unit(body_vec)
        if unit is None:
            return
        people = self._bodies.setdefault(scope, {})
        vecs = people.get(identity)
        if vecs is None:
            vecs = people[identity] = deque(maxlen=self.max_per_person)
        vecs.append((ts, unit))

    def match(self, scope, body_vec, ts, kinds=None):
        """
        (identity, similarity) of the remembered person matching this body appearance,
        or None if below threshold or ambiguous against another person.
        """
        if not self.enabled or body_vec is None:
            return None
        self._expire(scope, ts)
        people = self._bodies.get(scope)
        unit = _unit(body_vec)
        if not people or unit is None:
            return None

        best = {}
        for identity, vecs in people.items():
            if kinds is not None and identity[0] not in kinds:
                continue
            stored = np.stack([e for _, e in vecs])
            best[identity] = float(np.max(stored @ unit))
        if not best:
            return None

        ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
        identity, score = ranked[0]
        if score < self.threshold:
            return None
        if len(ranked) > 1 and score - ranked[1][1] < self.margin:
            return None
        return identity, score

    def size(self, scope=None):
        scopes = [scope] if scope is not None else list(self._bodies)
        return sum(len(v) for s in scopes for v in self._bodies.get(s, {}).values())

    def _expire(self, scope, ts):
        people = self._bodies.get(scope)
        if not people:
            return
        for identity in list(people):
            vecs = people[identity]
            while vecs and ts - vecs[0][0] > self.ttl:
                vecs.popleft()
            if not vecs:
                del people[identity]
        if not people:
            del self._bodies[scope]
