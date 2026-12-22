"""
What a person looks like, part by part: hair, face (skin), shirt and pants colours.

Used to decide whether a person who reappears after being hidden for a few seconds (behind a
pillar, another person, a door) is the same person whose tracking session was waiting for them
(core.person_sessions), or someone else who stepped into the same spot. Position alone can't
tell those apart; colours of the clothes and hair usually can.

Each part is an HSV colour histogram (_part_hist), unit length, so two views compare by cosine:
coloured pixels by hue and saturation (not brightness, which changes from one light to the
next), colourless ones (black, grey, white: hair, dark trousers, white shirts) by brightness
alone, since their hue means nothing. The same shirt seen again scores about 0.85..1.0; a
differently coloured one, or black against grey hair, well below 0.6.

Parts come from the person detector's box when there is one, otherwise from the face box
(the shirt below it, the hair above it). A part cut off by the frame edge is left out rather
than compared on what little is visible. The skin part exists only for a visible face: from
behind, the head shows hair, which must not count as a different skin tone.

Comparing two looks (same_person):
  * the shirt must be visible in both and match (CLOTHES threshold);
  * pants, when visible in both, must match too;
  * hair, when visible in both, must not clearly differ (HEAD threshold, more lenient:
    the head is small and lit differently from one spot to the next);
  * skin, only when both views showed the face, likewise.
Two people in the same colours still look alike here: this narrows mistakes, it can't rule
them out.
"""
import cv2  # type: ignore
import numpy as np

from core.recent_bodies import _region_color_name  # type: ignore

PARTS = ("hair", "skin", "shirt", "pants")
# A part must keep at least this share of its area inside the frame to be described
MIN_VISIBLE_SHARE = 0.6
# Smallest person box (px) worth describing
MIN_PERSON_W, MIN_PERSON_H = 20, 48
# Parts are resized to this before the histogram (cheap, and size-independent)
PATCH_SIZE = (24, 24)


# Pixels with less saturation than this (or darker than DARK_V) count as colourless
GREY_SATURATION = 45
DARK_V = 40


def _part_hist(hsv):
    """12 hue x 3 saturation bins for coloured pixels + 8 brightness bins for colourless ones."""
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    grey = (s < GREY_SATURATION) | (v < DARK_V)
    colour = ~grey
    hist = np.zeros(12 * 3 + 8, dtype=np.float32)
    if np.any(colour):
        hb = np.minimum(h[colour].astype(np.int32) * 12 // 180, 11)
        sb = np.minimum((s[colour].astype(np.int32) - GREY_SATURATION) * 3 // (256 - GREY_SATURATION), 2)
        np.add.at(hist, hb * 3 + sb, 1.0)
    if np.any(grey):
        vb = np.minimum(v[grey].astype(np.int32) * 8 // 256, 7)
        np.add.at(hist, 36 + vb, 1.0)
    return hist


class Look:
    """Colour histograms (unit vectors) and colour names of the visible parts."""
    __slots__ = ("hists", "colors", "face_visible")

    def __init__(self, hists, colors, face_visible):
        self.hists = hists
        self.colors = colors
        self.face_visible = face_visible

    def describe(self):
        return ", ".join(f"{p}={self.colors[p]}" for p in PARTS if p in self.colors) or "nothing visible"


def _visible(region, shape):
    """The part of `region` (x1, y1, x2, y2 floats) inside the frame, as ints, or None when too
    little of it is visible or it is too small to carry colour."""
    x1, y1, x2, y2 = region
    area = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if area <= 0:
        return None
    frame_h, frame_w = shape[:2]
    cx1, cy1 = max(0.0, x1), max(0.0, y1)
    cx2, cy2 = min(float(frame_w), x2), min(float(frame_h), y2)
    inside = max(0.0, cx2 - cx1) * max(0.0, cy2 - cy1)
    if inside / area < MIN_VISIBLE_SHARE:
        return None
    ix1, iy1, ix2, iy2 = int(cx1), int(cy1), int(cx2), int(cy2)
    if ix2 - ix1 < 4 or iy2 - iy1 < 4:
        return None
    return ix1, iy1, ix2, iy2


def _regions(person_box, face_box):
    """Where each part is, from the person box (preferred) or the face box. xyxy floats."""
    regions = {}
    if person_box is not None:
        x1, y1, x2, y2 = map(float, person_box)
        w, h = x2 - x1, y2 - y1
        if w >= MIN_PERSON_W and h >= MIN_PERSON_H:
            # A standing person: head ~ the top 13%, torso to ~55%, legs below.
            regions["hair"] = (x1 + 0.32 * w, y1, x2 - 0.32 * w, y1 + 0.05 * h)
            regions["shirt"] = (x1 + 0.25 * w, y1 + 0.20 * h, x2 - 0.25 * w, y1 + 0.50 * h)
            regions["pants"] = (x1 + 0.28 * w, y1 + 0.60 * h, x2 - 0.28 * w, y1 + 0.88 * h)
    if face_box is not None:
        fx1, fy1, fx2, fy2 = map(float, face_box)
        fw, fh = fx2 - fx1, fy2 - fy1
        if fw >= 8 and fh >= 8:
            # Cheeks and nose: skin, away from eyes, eyebrows and beard
            regions["skin"] = (fx1 + 0.25 * fw, fy1 + 0.40 * fh, fx2 - 0.25 * fw, fy1 + 0.70 * fh)
            if "hair" not in regions:
                regions["hair"] = (fx1 + 0.20 * fw, fy1 - 0.22 * fh, fx2 - 0.20 * fw, fy1 + 0.05 * fh)
            if "shirt" not in regions:
                regions["shirt"] = (fx1 - 0.30 * fw, fy2 + 0.60 * fh, fx2 + 0.30 * fw, fy2 + 2.20 * fh)
            if "pants" not in regions:
                regions["pants"] = (fx1 - 0.20 * fw, fy2 + 3.40 * fh, fx2 + 0.20 * fw, fy2 + 5.20 * fh)
    return regions


def describe(image_bgr, person_box=None, face_box=None):
    """
    The Look of a person, from their person-detector box and/or face box (both x1, y1, x2, y2
    in frame pixels), or None when no part is visible enough. face_box means the face itself is
    visible (a face detection); without it there is no skin part.
    """
    if image_bgr is None or (person_box is None and face_box is None):
        return None
    hists, colors = {}, {}
    for part, region in _regions(person_box, face_box).items():
        box = _visible(region, image_bgr.shape)
        if box is None:
            continue
        x1, y1, x2, y2 = box
        patch = image_bgr[y1:y2, x1:x2]
        if patch.size == 0:
            continue
        hsv = cv2.cvtColor(cv2.resize(patch, PATCH_SIZE, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV)
        hist = _part_hist(hsv)
        norm = float(np.linalg.norm(hist))
        if norm <= 1e-6:
            continue
        hists[part] = hist / norm
        colors[part] = _region_color_name(hsv)
    if not hists:
        return None
    return Look(hists, colors, face_visible=face_box is not None)


def part_scores(a, b):
    """Cosine similarity per part visible in both looks (skin only if both showed the face)."""
    scores = {}
    for part in PARTS:
        if part not in a.hists or part not in b.hists:
            continue
        if part == "skin" and not (a.face_visible and b.face_visible):
            continue
        scores[part] = float(np.dot(a.hists[part], b.hists[part]))
    return scores


def same_person(a, b, clothes_threshold, head_threshold):
    """
    (verdict, score, part scores): verdict True when the looks agree, False when a part clearly
    differs, None when they can't be compared (no shirt visible in one of them). score is the
    mean of the compared parts' similarities (to pick the best of several candidates).
    """
    if a is None or b is None:
        return None, 0.0, {}
    scores = part_scores(a, b)
    if "shirt" not in scores:
        return None, 0.0, scores
    score = sum(scores.values()) / len(scores)
    for part in ("shirt", "pants"):
        if part in scores and scores[part] < clothes_threshold:
            return False, score, scores
    for part in ("hair", "skin"):
        if part in scores and scores[part] < head_threshold:
            return False, score, scores
    return True, score, scores
