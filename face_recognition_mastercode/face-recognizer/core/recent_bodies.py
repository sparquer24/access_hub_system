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


# Someone in front of a person covers part of their body box. Their clothes would then be
# partly the other person's, in memory and in matches (in a crowd, the person behind would
# take the name of the one in front). Only the centre strip of the box is described (see
# extract_body_signature), so only cover of that strip counts.
BODY_STRIP = (12 / 64, 52 / 64)
# A face covering this share of its own area inside the body (below the person's own head),
# or a person box at least as close to the camera covering this share of the strip, blocks it.
BODY_BLOCKING_SHARE = 0.3


def _area(box):
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _intersection(a, b):
    return (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))


def body_view_blocked(region, own_face=None, other_faces=(), other_bodies=()):
    """
    True when someone else stands in front of body `region` (x1, y1, x2, y2), so its clothes
    can't be told from theirs: another face (xyxy) lies in the body below this person's head
    (a person nearer the camera), or another person box (xyxy) whose bottom is at least as
    low, i.e. no farther away, covers much of the body's centre strip. `own_face` (xyxy) is
    this person's face; without it the top fifth of the region is taken as the head.
    People behind (higher in the frame) and beside at head height don't block.
    """
    if region is None:
        return False
    x1, y1, x2, y2 = [float(v) for v in region]
    w, h = max(x2 - x1, 1.0), max(y2 - y1, 1.0)
    head_bottom = float(own_face[3]) if own_face is not None else y1 + 0.2 * h
    torso = (x1, max(y1, head_bottom), x2, y2)
    if torso[3] > torso[1]:
        for face in other_faces:
            if face is None:
                continue
            area = _area(face)
            if area > 0 and _area(_intersection(face, torso)) >= BODY_BLOCKING_SHARE * area:
                return True
    strip = (x1 + BODY_STRIP[0] * w, y1, x1 + BODY_STRIP[1] * w, y2)
    strip_area = _area(strip)
    for body in other_bodies:
        if body is None or len(body) != 4:
            continue
        if float(body[3]) < y2 - 0.05 * h:
            continue  # its feet are higher in the frame: farther away, behind this person
        if strip_area > 0 and _area(_intersection(body, strip)) >= BODY_BLOCKING_SHARE * strip_area:
            return True
    return False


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
