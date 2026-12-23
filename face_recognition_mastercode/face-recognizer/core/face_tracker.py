"""
Per-camera face tracking with identity and liveness voting.

Without tracking, every frame is judged on its own: a person walking toward the
camera turns their head, blurs, or is half-visible for a frame, and the result flips
between "authorised" and "unknown". With tracking, each detection is linked to the
same face in earlier frames (box overlap, or a short centre shift for fast walkers),
and the *track* decides:

  * identity  — only after TRACK_MIN_VOTES good-quality matches to one person who
                holds at least TRACK_MIN_AGREEMENT of the track's matches. Bad frames
                don't vote, so once confirmed the person stays identified while they
                move, turn or blur;
  * unknown   — only after several good-quality faces that matched nobody (and no
                real support for anyone), so a known person isn't flagged on one bad frame;
  * liveness  — average anti-spoof score over the track's frames; a phone or photo
                is rejected even if the face on it matches an employee;
  * fusion    — the newest good-quality face embeddings are averaged (weighted by quality)
                into one fused face, looked up like a single face. Its match confirms the
                person with fewer single-face matches (FUSION_MIN_VOTES), or none when it is
                strong, but never against what most single faces matched.

Each track also keeps its best-quality head-and-shoulders crop per person its faces matched,
used as the snapshot of that person's event (never a view of someone else on the track).

A track follows a box, not a person: when someone steps into the spot a recognised person
just left, the new face can be linked to their track. Two clear faces in a row that match
nobody, or match someone else, hand the track over (FaceTracker.hand_over): that face
starts a new, unnamed track. And a name the track already carries never records an event
by itself: the face must have matched that person within EVENT_FACE_MATCH_SECONDS.

Crowds. Faces are linked in this order: overlap with where a track's face is now (a moving
face is compared only with where its motion puts it, never where it was: the person behind
walks into the spot the one in front just left), then at the head of a track's body box
(head_fit; a person followed by their body while turned away gets their own track back),
then the nearest face. Face-less person boxes continue a track only within a body's
step of where its motion puts it (update_bodies). Clothing matches can keep a name on
screen, but the faces alone decide whom a track is confirmed as for events
(identity(face_only=True)): a clothing similarity is no face score.

A track ends when its face isn't seen for TRACK_MAX_AGE_SECONDS. The person's next
appearance is a new track; core.recent_faces remembers confirmed people for a few
minutes so that track can be identified even from faces the enrolled photo doesn't match.

State is in memory per recognizer process. With several recognizer replicas RabbitMQ
spreads one camera's frames across them, which fragments tracks; run one replica per
set of cameras (or a single replica) for the best tracking.
"""
import itertools
from collections import Counter, deque

UNKNOWN = ("unknown", "unknown")

# Votes and liveness scores kept per track (older ones drop off, so a track that
# swaps to another person during a crossing recovers).
MAX_VOTES = 30
MAX_LIVENESS = 15
# Good-quality face embeddings kept per track for fusion (newest win)
FUSION_MAX_FACES = 8


def _iou(a, b):
    xx1, yy1 = max(a[0], b[0]), max(a[1], b[1])
    xx2, yy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, xx2 - xx1) * max(0.0, yy2 - yy1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _center_shift(a, b):
    """Centre distance of two boxes in units of the larger box width."""
    acx, acy = (a[0] + a[2]) / 2, (a[1] + a[3]) / 2
    bcx, bcy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    size = max(a[2] - a[0], b[2] - b[0], 1.0)
    return ((acx - bcx) ** 2 + (acy - bcy) ** 2) ** 0.5 / size


def _size_ratio(a, b):
    wa, wb = max(a[2] - a[0], 1.0), max(b[2] - b[0], 1.0)
    return max(wa, wb) / min(wa, wb)


def _center(box):
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _shifted(box, dx, dy):
    return (box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)


# Nominal gap between processed frames (5 fps). The allowed centre shift grows with
# the real gap, so a frame lost to blur or to a busy detector doesn't split the track.
FRAME_INTERVAL = 0.2
# ... but never beyond this many face-widths: after a long gap, a face further away is more
# likely someone else (a moving person is followed by the motion prediction instead).
MAX_SHIFT_FACE_WIDTHS = 3.0
# Weight of the newest motion when updating a track's velocity (0..1).
VELOCITY_SMOOTHING = 0.6
# A face's motion is projected forward at most this long (it may have stopped behind someone) ...
MAX_PREDICT_SECONDS = 1.0
# ... and once its track has this many frames, it is compared only with where the motion puts
# it, not also with where it last was (its first motion may come from a wrong link).
MOTION_TRUSTED_AFTER = 3
# A spot where an object was mistaken for a face is remembered this long after it was last
# seen there; a new box overlapping it this much starts out as that object.
STATIC_ZONE_SECONDS = 600.0
STATIC_ZONE_IOU = 0.4
MAX_STATIC_ZONES = 32

# ── where a face sits in its person's box (head_fit) ─────────────────────────
# A face is at the top of its person box, centred across the shoulders, about 0.7 face heights
# below the box top (hair above the face). That holds whether the box shows the whole body or,
# in a crowd, only the head and shoulders of someone half hidden behind others, so faces are
# placed by face heights from the box top, not by a share of the box height.
HEAD_MAX_SIDE_OFFSET = 0.6       # face centre from the box's centre line, in box widths (0.5 = edge)
HEAD_DEPTH_RANGE = (-0.3, 2.5)   # face centre below the box top, in face heights ...
HEAD_EXPECTED_DEPTH = 0.7
HEAD_MAX_BOX_DEPTH = 0.7         # ... and never below this share of the box height
FACE_TO_BODY_WIDTH = (0.1, 1.0)  # face width / person box width

# ── following bodies without a face (update_bodies) ──────────────────────────
# A face-less person box continues a track when it overlaps the track's body box this much, or
# its centre moved at most BODY_MAX_SHIFT body widths per FRAME_INTERVAL from where the track's
# motion puts it (BODY_MAX_SHIFT_CAP at most), and its height changed less than BODY_SIZE_RATIO.
# In a crowd the next person's body is about one body width away, so the old allowance of
# 1.2 widths in any frame let a turned-away body continue a neighbour's track (and name).
BODY_IOU_THRESHOLD = 0.3
BODY_MAX_SHIFT = 0.6
BODY_MAX_SHIFT_CAP = 1.2
BODY_SIZE_RATIO = 1.6


def head_fit(face, person, side_slack=0.0):
    """
    How well face box `face` (xyxy) sits where a head belongs in person box `person` (xyxy):
    a cost (0 = centred at the expected depth, lower is better), or None when it can't be
    that person's face (off to the side, too low, or a size that doesn't fit the body).
    """
    fx1, fy1, fx2, fy2 = [float(v) for v in face]
    px1, py1, px2, py2 = [float(v) for v in person]
    fw, fh = max(fx2 - fx1, 1.0), max(fy2 - fy1, 1.0)
    pw, ph = max(px2 - px1, 1.0), max(py2 - py1, 1.0)
    if not FACE_TO_BODY_WIDTH[0] <= fw / pw <= FACE_TO_BODY_WIDTH[1]:
        return None
    fcx, fcy = (fx1 + fx2) / 2, (fy1 + fy2) / 2
    side = abs(fcx - (px1 + px2) / 2) / pw
    depth = (fcy - py1) / fh
    if side > HEAD_MAX_SIDE_OFFSET + side_slack:
        return None
    if not HEAD_DEPTH_RANGE[0] <= depth <= HEAD_DEPTH_RANGE[1] or fcy > py1 + HEAD_MAX_BOX_DEPTH * ph:
        return None
    return 2.0 * side + 0.5 * abs(depth - HEAD_EXPECTED_DEPTH)


def _height_ratio(a, b):
    ha, hb = max(a[3] - a[1], 1.0), max(b[3] - b[1], 1.0)
    return max(ha, hb) / min(ha, hb)


class Track:
    def __init__(self, track_id, box, ts, fusion_max=FUSION_MAX_FACES):
        self.id = track_id
        self.box = box
        self.first_seen = ts
        self.evidence_sent = False
        self.visit_confirmed = False
        self.evidence_origin = None
        self.body_moved = False
        self.displaced_frames = 0
        self.person_frames = 0
        self.last_seen = ts
        # When `box` (the face) and, from face-less person boxes, `body_box` were last updated
        self.face_seen = ts if box is not None else None
        self.body_seen = None
        self.frames = 0
        self.votes = deque(maxlen=MAX_VOTES)     # (identity, score) per good-quality face
        # Per vote (same order): False for a clothing (body appearance) match, which only keeps
        # a name on screen and never counts towards the face votes that decide events
        self.vote_from_face = deque(maxlen=MAX_VOTES)
        self.liveness = deque(maxlen=MAX_LIVENESS)
        self.best_quality = -1.0
        self.best_crop = None
        # identity -> (quality, crop): best view among the faces that voted for that identity
        self._snapshots = {}
        # (identity, score, ts) of the latest face that matched someone on this track
        self.last_face_match = None
        # Clear faces in a row that contradicted the track's confirmed person
        self.contradictions = 0
        # This frame's box overlapped the previous one (IoU), not just lay near it or in its body box
        self.linked_by_overlap = False
        self.spoof_reported = False
        self.last_verified_at = None
        self._verified_box_area = 0.0
        self.last_body_summary = None
        self.body_box = None
        self.has_face_evidence = False
        self.first_verify_at = None
        # Face centre velocity in px/s (None until the face has been seen twice)
        self.velocity = None
        # Body box centre velocity in px/s, from face-less person boxes (update_bodies)
        self.body_velocity = None
        # (identity, embedding) of faces that matched an enrolled photo on their own; moved
        # to core.recent_faces once the track is confirmed as that person
        self.anchored = deque(maxlen=MAX_VOTES)
        # (identity, body_vec) stashed alongside anchored faces for short-term body continuity
        self.anchored_bodies = deque(maxlen=MAX_VOTES)
        # Motion since the track began, to tell a person from a plant or object the face
        # detector keeps firing on: real people move, objects stay put.
        self._origin = _center(box) if box is not None else None
        self._origin_width = max(box[2] - box[0], 1.0) if box is not None else None
        self._max_shift = 0.0       # furthest the centre got from where it began, in face widths
        self._max_growth = 1.0      # largest width change from the first box (either way)
        self.in_static_zone = False  # began where an object was seen recently (see FaceTracker)
        self.person_seen = box is None  # body-only tracks come from the person detector
        # Track embedding fusion: (embedding, weight) of the newest good-quality faces, and the
        # match of their weighted mean: (identity, score, faces, min_votes) or None
        self.fusion = deque(maxlen=max(1, int(fusion_max)))
        self.fused = None
        # When (frame time) and at what face width this track's face was last aligned / judged
        self.last_checked_at = None
        self.last_checked_width = 0.0
        # The last check found a face that can't become usable without coming closer
        # (no landmarks, or eyes far below MIN_EYE_DISTANCE)
        self.last_check_hopeless = False
        # (kind, id) this track recorded an event for -> frame time of it (TRACK_EVENT_ONCE)
        self.recorded = {}
        # Frame time the track was first confirmed as a person (for latency stats)
        self.confirmed_at = None
        # Camera learning (core/camera_learning.py): faces judged / of them IR, whether another
        # face was ever close by (boxes swap there), and whether this track was offered already
        self.judged_faces = 0
        self.ir_faces = 0
        self.ever_crowded = False
        self.camera_learned = False
        self.ever_contradicted = False  # a clear face once matched nobody / someone else after confirmation

    # ── evidence ─────────────────────────────────────────────────────────
    def vote(self, identity, score=None, from_face=True):
        """identity is (kind, id) for a match, UNKNOWN for a good face that matched nobody.
        from_face=False marks a clothing (body appearance) match."""
        self.votes.append((identity, score))
        self.vote_from_face.append(bool(from_face))

    def _votes(self, face_only=False):
        """(identity, score) of the track's votes; with face_only, without the clothing matches."""
        if not face_only:
            return list(self.votes)
        return [v for v, from_face in zip(self.votes, self.vote_from_face) if from_face]

    def has_unknown_face(self):
        """A good-quality face on this track matched nobody."""
        return any(identity == UNKNOWN for identity, _ in self.votes)

    def note_box(self, box):
        """Record how far the face moved / grew since the track began."""
        if box is None:
            return
        if self._origin is None:
            self._origin, self._origin_width = _center(box), max(box[2] - box[0], 1.0)
            return
        cx, cy = _center(box)
        shift = ((cx - self._origin[0]) ** 2 + (cy - self._origin[1]) ** 2) ** 0.5 / self._origin_width
        width = max(box[2] - box[0], 1.0)
        growth = max(width / self._origin_width, self._origin_width / width)
        self._max_shift = max(self._max_shift, shift)
        self._max_growth = max(self._max_growth, growth)

    def moved(self, min_shift, min_growth):
        return self._max_shift >= min_shift or self._max_growth >= min_growth

    def is_static(self, min_shift, min_growth, after_seconds):
        """
        True for a face box that has stayed put: for after_seconds since it appeared, or
        from the start when it began where an object was recently found static.
        """
        if self._origin is None or self.moved(min_shift, min_growth):
            return False
        return self.in_static_zone or (self.last_seen - self.first_seen) >= after_seconds

    def take_anchored(self, identity):
        """Embeddings of this track's faces that matched `identity`'s enrolled photo; clears the stash."""
        embeddings = [e for i, e in self.anchored if i == identity]
        self.anchored.clear()
        return embeddings

    def take_anchored_bodies(self, identity):
        """Body signatures stashed when `identity` matched an enrolled photo; clears the stash."""
        bodies = [b for i, b in self.anchored_bodies if i == identity]
        self.anchored_bodies.clear()
        return bodies

    def add_fusion_face(self, embedding, weight):
        """Keep a good-quality face's embedding for the track's fused embedding."""
        if embedding is None:
            return
        self.fusion.append((embedding, max(float(weight), 1e-3)))

    def fused_embedding(self, min_faces):
        """
        Quality-weighted mean of the kept face embeddings, unit length (each face is normalised
        first, so one large face can't swamp the rest beyond its weight), or None with fewer
        than min_faces faces.
        """
        if len(self.fusion) < max(1, min_faces):
            return None
        total = None
        for embedding, weight in self.fusion:
            e = embedding.astype("float64", copy=False)
            norm = float((e * e).sum()) ** 0.5
            if norm <= 1e-12:
                continue
            term = e * (weight / norm)
            total = term if total is None else total + term
        if total is None:
            return None
        norm = float((total * total).sum()) ** 0.5
        if norm <= 1e-12:
            return None
        return (total / norm).astype("float32")

    def mark_checked(self, ts, box):
        """This frame's face was aligned and judged (whatever the outcome)."""
        self.last_checked_at = ts
        if box is not None:
            self.last_checked_width = max(float(box[2] - box[0]), 1.0)

    def add_liveness(self, real_score):
        if real_score is not None:
            self.liveness.append(float(real_score))

    def wants_snapshot(self, quality, identity=None):
        """Would a view of this quality replace a kept snapshot (overall or of `identity`)?"""
        if quality > self.best_quality:
            return True
        return identity is not None and quality > self._snapshots.get(identity, (-1.0, None))[0]

    def offer_snapshot(self, quality, crop, identity=None):
        """Keep the crop if it's the best-quality view so far, overall and of `identity`
        (the person, or UNKNOWN, this face voted for)."""
        if crop is None:
            return
        if quality > self.best_quality:
            self.best_quality = quality
            self.best_crop = crop.copy()
        if identity is not None and quality > self._snapshots.get(identity, (-1.0, None))[0]:
            self._snapshots[identity] = (quality, crop.copy())

    def snapshot_for(self, identity):
        """Best view among the faces that voted for `identity`, or None."""
        kept = self._snapshots.get(identity)
        return kept[1] if kept is not None else None

    def note_face_match(self, identity, score, ts):
        """A face on this track matched `identity` (enrolled photo or recent-face memory)."""
        self.last_face_match = (identity, score, ts)

    def face_matched_recently(self, identity, now, window):
        """A face matched `identity` within `window` seconds before `now`."""
        m = self.last_face_match
        return m is not None and m[0] == identity and abs(now - m[2]) <= window

    def display_score(self, identity):
        """The latest face's own score for `identity`; the track average if no face gave one."""
        m = self.last_face_match
        if m is not None and m[0] == identity and m[1] is not None:
            return m[1]
        return self.mean_score(identity)

    # ── decisions ────────────────────────────────────────────────────────
    def known_counts(self, face_only=False):
        return Counter(identity for identity, _ in self._votes(face_only) if identity != UNKNOWN)

    def identity(self, min_votes, min_agreement, strong_votes=None, strong_score=None, face_only=False):
        """
        Confirmed (kind, id) of a known person, or None. With strong_votes / strong_score,
        fewer matches suffice when they are all clear ones (average similarity at least
        strong_score): someone running past may give only two good frames.
        The faces decide first (votes and fused face, clothing matches left out): the person
        they confirm is the track's identity, and the only one that can record events.
        Clothing matches count only when the faces alone confirm nobody (a name kept on screen
        for a turned-away person). A clothing similarity (~0.9) is no face score: it must not
        make one weak face match "strong". face_only=True gives the faces' decision only.
        """
        found = self._decide(min_votes, min_agreement, strong_votes, strong_score, face_only=True)
        if found is not None or face_only:
            return found
        return self._decide(min_votes, min_agreement, strong_votes, strong_score, face_only=False)

    def _decide(self, min_votes, min_agreement, strong_votes, strong_score, face_only):
        counts = self.known_counts(face_only)
        found = self._vote_identity(counts, min_votes, min_agreement, strong_votes, strong_score, face_only)
        return found if found is not None else self._fused_identity(counts, min_agreement, strong_score)

    def by_fusion(self, min_votes, min_agreement, strong_votes=None, strong_score=None):
        """The track is identified only thanks to its fused face (single-face votes alone aren't enough)."""
        counts = self.known_counts(face_only=True)
        return (self._vote_identity(counts, min_votes, min_agreement, strong_votes, strong_score, True) is None
                and self._fused_identity(counts, min_agreement, strong_score) is not None)

    def _vote_identity(self, counts, min_votes, min_agreement, strong_votes, strong_score, face_only=False):
        if not counts:
            return None
        identity, n = counts.most_common(1)[0]
        if n / sum(counts.values()) < min_agreement:
            return None
        if n >= min_votes:
            return identity
        if strong_votes and strong_score is not None and n >= strong_votes:
            scores = [s for i, s in self._votes(face_only) if i == identity and s is not None]
            if scores and sum(scores) / len(scores) >= strong_score:
                return identity
        return None

    def _fused_identity(self, counts, min_agreement, strong_score):
        """
        The person the track's fused face matched, when the single faces back it up: at least
        the fused match's min_votes single matches to them (holding min_agreement of the
        track's matches), or none contradicting it and a fused score of strong_score.
        """
        if self.fused is None:
            return None
        identity, score, _faces, min_votes = self.fused
        total = sum(counts.values())
        n = counts.get(identity, 0)
        if total and n / total < min_agreement:
            return None  # the single faces mostly matched someone else
        if min_votes and n >= min_votes:
            return identity
        if strong_score is not None and score >= strong_score:
            return identity
        return None

    def mean_score(self, identity):
        scores = [s for i, s in self.votes if i == identity and s is not None]
        if scores:
            return sum(scores) / len(scores)
        if self.fused is not None and self.fused[0] == identity:
            return self.fused[1]
        return None

    def is_unknown(self, min_unknown_votes, min_votes):
        """Enough good faces matched nobody and no one has real support."""
        unknown = sum(1 for identity, _ in self.votes if identity == UNKNOWN)
        counts = self.known_counts()
        best = counts.most_common(1)[0][1] if counts else 0
        return unknown >= min_unknown_votes and best < min_votes and unknown >= 3 * best

    def liveness_state(self, threshold, min_frames):
        """'live', 'spoof', or 'pending' (not enough evidence yet). None when liveness isn't checked."""
        if len(self.liveness) < min_frames:
            return "pending"
        mean = sum(self.liveness) / len(self.liveness)
        return "live" if mean >= threshold else "spoof"

    def liveness_mean(self):
        return sum(self.liveness) / len(self.liveness) if self.liveness else None


class FaceTracker:
    def __init__(self, iou_threshold=0.25, max_center_shift=1.75, max_age=2.0, max_size_ratio=2.8,
                 fusion_max=FUSION_MAX_FACES):
        self.fusion_max = fusion_max
        self.iou_threshold = iou_threshold
        self.max_center_shift = max_center_shift
        self.max_age = max_age
        self.max_size_ratio = max_size_ratio
        self._tracks = {}          # camera_key -> [Track]
        self._ids = itertools.count(1)
        # camera_key -> [[box, last_confirmed_ts]]: where an object was mistaken for a face
        self._static_zones = {}

    # ── static objects (plants, statues, posters the face detector fires on) ──
    def mark_static(self, camera_key, box, ts):
        """Remember that `box` holds an object, so a new track starting there is suspect at once."""
        if box is None:
            return
        zones = self._static_zones.setdefault(camera_key, [])
        for zone in zones:
            if _iou(zone[0], box) >= STATIC_ZONE_IOU:
                zone[0], zone[1] = box, max(zone[1], ts)
                return
        zones.append([box, ts])
        if len(zones) > MAX_STATIC_ZONES:
            zones.sort(key=lambda z: z[1])
            del zones[0]

    def in_static_zone(self, camera_key, box, ts):
        zones = self._static_zones.get(camera_key)
        if not zones or box is None:
            return False
        zones[:] = [z for z in zones if ts - z[1] <= STATIC_ZONE_SECONDS]
        return any(_iou(z[0], box) >= STATIC_ZONE_IOU for z in zones)

    def tracks(self, camera_key):
        return list(self._tracks.get(camera_key, []))

    def hand_over(self, camera_key, track, ts):
        """
        The face on `track` is someone else now (they stepped into the spot its person left):
        end `track` and return a new, unnamed track in its place, at the same box. The old
        track's name, votes, liveness and snapshots stay behind with it.
        """
        new = Track(next(self._ids), track.box, ts, self.fusion_max)
        new.body_box, new.velocity, new.person_seen = track.body_box, track.velocity, track.person_seen
        new.face_seen = ts
        new.has_face_evidence, new.frames, new.linked_by_overlap = True, 1, False
        tracks = self._tracks.get(camera_key, [])
        self._tracks[camera_key] = [new if t is track else t for t in tracks] if track in tracks else tracks + [new]
        return new

    def drop_track(self, camera_key, track):
        """Remove a discarded track (e.g. a single-frame false detection)."""
        if track is None:
            return
        tracks = self._tracks.get(camera_key)
        if not tracks:
            return
        remaining = [t for t in tracks if t is not track]
        if remaining:
            self._tracks[camera_key] = remaining
        else:
            self._tracks.pop(camera_key, None)

    def update(self, camera_key, ts, boxes):
        """
        Link this frame's face boxes (xyxy, or None for an empty slot) to the camera's
        tracks. Returns a list aligned with boxes: the Track of each box, or None.
        """
        tracks = [t for t in self._tracks.get(camera_key, []) if abs(ts - t.last_seen) <= self.max_age]

        candidates = []
        overlap = {}
        for di, box in enumerate(boxes):
            if box is None:
                continue
            for ti, track in enumerate(tracks):
                if track.box is None or self._body_newer(track):
                    continue  # no face yet, or turned away since: its body box places the face
                if _size_ratio(box, track.box) > self.max_size_ratio:
                    continue
                # Compare with where the face should be now: a fast walker moves several
                # face-widths between frames, which plain overlap misses.
                face_seen = track.face_seen if track.face_seen is not None else track.last_seen
                gap = abs(ts - face_seen)
                expected = track.box
                if track.velocity is not None and ts > face_seen:
                    dt = min(ts - face_seen, MAX_PREDICT_SECONDS)
                    expected = _shifted(track.box, track.velocity[0] * dt, track.velocity[1] * dt)
                allowed = min(self.max_center_shift * max(gap / FRAME_INTERVAL, 1.0),
                              max(MAX_SHIFT_FACE_WIDTHS, self.max_center_shift))
                if track.velocity is not None and track.frames >= MOTION_TRUSTED_AFTER:
                    # A moving person is where their motion puts them, not where they were: in a
                    # crowd, the person behind walks into the spot the one in front just left.
                    iou, shift = _iou(box, expected), _center_shift(box, expected)
                else:
                    iou = max(_iou(box, track.box), _iou(box, expected))
                    shift = min(_center_shift(box, track.box), _center_shift(box, expected))
                overlapping = iou >= self.iou_threshold
                if overlapping or shift <= allowed:
                    # Overlap first (largest first); among the rest, the smallest shift
                    candidates.append((overlapping, iou if overlapping else 0.0, -shift, di, ti))
                    overlap[(di, ti)] = overlapping
        candidates.sort(reverse=True)

        assigned = [None] * len(boxes)
        used_tracks = set()
        overlapped = set()

        def link(pairs):
            for *_, di, ti in pairs:
                if assigned[di] is not None or ti in used_tracks:
                    continue
                assigned[di] = tracks[ti]
                used_tracks.add(ti)
                if overlap.get((di, ti)):
                    overlapped.add(di)

        # 1. Faces overlapping where a track's face is now
        link([c for c in candidates if c[0]])

        # 2. Faces at the head of a track's body box: body-only tracks, and people followed by their
        # body while turned away, preserving the same track ID across face <-> back-turned <-> face
        # transitions. Before the nearby-face links below: a face turned away for a while is
        # stale, and the face coming back would be linked to whoever stood nearest to it. Only
        # the head spot counts: in a crowd, neighbours' faces lie inside each other's body boxes.
        body_candidates = []
        for di, box in enumerate(boxes):
            if box is None or assigned[di] is not None:
                continue
            for ti, track in enumerate(tracks):
                if ti in used_tracks or track.body_box is None:
                    continue
                # where the body box should be now (it is from an earlier frame), with a little
                # extra room sideways: the next person in a line walks into the old one
                cost = head_fit(box, self._expected_body(track, ts), side_slack=0.05)
                if cost is not None:
                    body_candidates.append((cost, di, ti))
        body_candidates.sort()
        link(body_candidates)

        # 3. Faces near where a track's face is now (fast walkers, a missed frame)
        link([c for c in candidates if not c[0]])

        for di, box in enumerate(boxes):
            if box is None:
                continue
            track = assigned[di]
            if track is None:
                track = Track(next(self._ids), box, ts, self.fusion_max)
                track.in_static_zone = self.in_static_zone(camera_key, box, ts)
                tracks.append(track)
                assigned[di] = track
            else:
                track.note_box(box)
            face_seen = track.face_seen if track.face_seen is not None else track.last_seen
            if track.box is not None and ts > face_seen and not self._body_newer(track):
                dt = ts - face_seen
                (ox, oy), (nx, ny) = _center(track.box), _center(box)
                v = ((nx - ox) / dt, (ny - oy) / dt)
                track.velocity = v if track.velocity is None else (
                    VELOCITY_SMOOTHING * v[0] + (1 - VELOCITY_SMOOTHING) * track.velocity[0],
                    VELOCITY_SMOOTHING * v[1] + (1 - VELOCITY_SMOOTHING) * track.velocity[1],
                )
            if ts >= track.last_seen or track.box is None:
                if self._body_newer(track) and track.body_velocity is not None:
                    track.velocity = track.body_velocity  # the body's motion while the face was away
                track.box = box
                track.last_seen = max(track.last_seen, ts)
                track.face_seen = ts
                track.body_velocity = None  # the face's motion is the newer one again
            track.has_face_evidence = True
            track.linked_by_overlap = di in overlapped
            track.frames += 1

        self._tracks[camera_key] = tracks
        if not tracks:
            self._tracks.pop(camera_key, None)
        return assigned

    def update_bodies(self, camera_key, ts, body_boxes, exclude_track_ids=None):
        """
        Match face-less person/body boxes (xyxy) against active tracks' `body_box`,
        or create new body-only tracks so confirmed people stay tracked when turned 180° away.
        """
        if not body_boxes:
            return []
        exclude = set(exclude_track_ids or ())
        tracks = [t for t in self._tracks.get(camera_key, []) if abs(ts - t.last_seen) <= self.max_age]
        candidates = []
        for di, b_box in enumerate(body_boxes):
            if b_box is None:
                continue
            for ti, track in enumerate(tracks):
                if track.id in exclude or track.body_box is None:
                    continue
                if _height_ratio(b_box, track.body_box) > BODY_SIZE_RATIO:
                    continue
                expected = self._expected_body(track, ts)
                iou = max(_iou(b_box, track.body_box), _iou(b_box, expected))
                shift = min(_center_shift(b_box, track.body_box), _center_shift(b_box, expected))
                gap = max(ts - track.last_seen, 0.0)
                allowed = min(BODY_MAX_SHIFT * max(gap / FRAME_INTERVAL, 1.0), BODY_MAX_SHIFT_CAP)
                if iou >= BODY_IOU_THRESHOLD or shift <= allowed:
                    candidates.append((iou >= BODY_IOU_THRESHOLD, iou, -shift, di, ti))
        candidates.sort(reverse=True)

        assigned = [None] * len(body_boxes)
        used = set()
        for *_, di, ti in candidates:
            if assigned[di] is not None or ti in used:
                continue
            assigned[di] = tracks[ti]
            used.add(ti)

        for di, b_box in enumerate(body_boxes):
            if b_box is None:
                continue
            track = assigned[di]
            if track is None:
                track = Track(next(self._ids), None, ts, self.fusion_max)
                tracks.append(track)
                assigned[di] = track
            elif track.body_box is not None and ts > track.last_seen:
                dt = ts - track.last_seen
                (ox, oy), (nx, ny) = _center(track.body_box), _center(b_box)
                v = ((nx - ox) / dt, (ny - oy) / dt)
                old = track.body_velocity
                track.body_velocity = v if old is None else (
                    VELOCITY_SMOOTHING * v[0] + (1 - VELOCITY_SMOOTHING) * old[0],
                    VELOCITY_SMOOTHING * v[1] + (1 - VELOCITY_SMOOTHING) * old[1],
                )
            # Without a face, require sustained displacement before publishing
            # a person. A fixed plant can jitter or briefly change box size.
            if track.evidence_origin is None:
                track.evidence_origin = (*_center(b_box), max(6, (b_box[3] - b_box[1]) * 0.06))
            elif ts > track.last_seen and not track.body_moved:
                ox, oy, threshold = track.evidence_origin
                cx, cy = _center(b_box)
                displaced = (cx - ox)**2 + (cy - oy)**2 >= threshold**2
                track.displaced_frames = track.displaced_frames + 1 if displaced else 0
                track.body_moved = track.displaced_frames >= 2
            if ts >= track.last_seen:
                track.body_box = tuple(b_box)
                track.last_seen = ts
                track.body_seen = ts
            track.frames += 1

        self._tracks[camera_key] = tracks
        return assigned

    @staticmethod
    def _body_newer(track):
        """The track's body was followed (face-less) after its face was last seen: turned away."""
        return track.body_seen is not None and (track.face_seen is None or track.body_seen > track.face_seen)

    @staticmethod
    def _expected_body(track, ts):
        """Where the track's body box should be at `ts`: moved along the body's (or, before the
        body was followed on its own, the face's) motion, for at most MAX_PREDICT_SECONDS."""
        velocity = track.body_velocity if track.body_velocity is not None else track.velocity
        if velocity is None or ts <= track.last_seen:
            return track.body_box
        dt = min(ts - track.last_seen, MAX_PREDICT_SECONDS)
        return _shifted(track.body_box, velocity[0] * dt, velocity[1] * dt)
