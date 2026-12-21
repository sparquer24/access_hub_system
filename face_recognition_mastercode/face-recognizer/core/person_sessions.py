"""
Person tracking sessions: one per person, per camera visit, from entry to confirmed exit.

A Track (core.face_tracker) follows one face / body box and ends TRACK_MAX_AGE_SECONDS after it
was last seen. A session is the person's whole visit, and outlives a track that ended because
the person was hidden for a moment:

  DETECTED       first box of a new person (face detector or person detector)
  CONFIRMED      a real person: the person detector saw them in PERSON_MIN_FRAMES frames over
                 PERSON_MIN_SECONDS (its confidence, PERSON_DETECT_CONF, is applied by the
                 detector), or their face has been decided
  FACE_CHECKING  confirmed, and faces were seen, but nobody decided yet
  RECOGNIZED / UNKNOWN / SPOOF
                 their face decided who they are. The first decision holds: a recognized
                 person's session never becomes unknown or no-face
  EXIT_PENDING   not seen for TRACK_MAX_AGE_SECONDS: the track ended. A new track that appears
                 near where they were lost (PERSON_REJOIN_MAX_SHIFT), within the grace period,
                 and looks the same (shirt, pants, hair, skin colours: core.appearance) carries
                 on this session instead of starting another
  EXITED         not seen for PERSON_EXIT_SECONDS: finished, with exactly one outcome

Outcomes (decide):
  recognized / unknown / spoof   the face decided (their events were sent while they were seen)
  no_face        a confirmed person who moved (objects don't), whose face was never usable in
                 the whole visit, and whose exit is confirmed: the camera kept sending frames
                 without them for TRACK_MAX_AGE_SECONDS. This is the "left without face" alert.
  uncertain      anything the system can't stand behind, never alerted: a usable face that
                 matched nobody yet (face_undecided), recognition unavailable while they were
                 seen, not moving (could be an object), identified only by clothing, camera
                 lost (stopped sending frames, so the exit is not confirmed), not confirmed as a
                 person.

Session ids, e.g. CAM3F2A9C1B-TB1K2Q7X-P000124: camera, recognizer start (time + random, so a
restart or a second replica never reuses an id), sequence. The backend makes alerts unique per
(camera, session id, alert type), so a retry or a replayed report can't add a second alert.

State is in memory. Sessions open when the recognizer stops are lost without an outcome: never
an alert for a visit whose end was not seen.
"""
import itertools
import random
import re
import string
import time
from collections import deque

import cv2  # type: ignore

from core import appearance as looks  # type: ignore

DETECTED = "DETECTED"
CONFIRMED = "CONFIRMED"
FACE_CHECKING = "FACE_CHECKING"
RECOGNIZED = "RECOGNIZED"
UNKNOWN_STATE = "UNKNOWN"
SPOOF = "SPOOF"
EXIT_PENDING = "EXIT_PENDING"
EXITED = "EXITED"

_ALPHABET = string.digits + string.ascii_uppercase
# A body snapshot is kept at most this large (longest side, px)
BODY_SNAPSHOT_MAX_SIDE = 480
# One appearance sample per this many seconds of a session (and at most LOOK_SAMPLES of them)
LOOK_EVERY_SECONDS = 0.4
LOOK_SAMPLES = 6
# A new track continues a waiting session only if it appeared at least this long after the
# session was last seen: within that, the tracker itself links the box.
REJOIN_MIN_GAP_SECONDS = 0.5


def _base36(n):
    out = ""
    n = max(0, int(n))
    while True:
        n, r = divmod(n, 36)
        out = _ALPHABET[r] + out
        if n == 0:
            return out


class SessionIds:
    """Session ids unique across cameras, recognizer restarts and replicas."""

    def __init__(self, boot=None):
        if boot is None:
            rnd = random.SystemRandom()
            boot = _base36(time.time()) + "".join(rnd.choice(_ALPHABET) for _ in range(2))
        self.boot = boot
        self._seq = itertools.count(1)

    def new(self, camera_id):
        cam = re.sub(r"[^A-Za-z0-9]", "", str(camera_id or "")).upper()[:8] or "X"
        return f"CAM{cam}-{self.boot}-P{next(self._seq):06d}"


def _center(box):
    return (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0


def _width(box):
    return max(float(box[2] - box[0]), 1.0)


def _shift(a, b):
    """Centre distance in widths of the larger box."""
    (ax, ay), (bx, by) = _center(a), _center(b)
    return ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5 / max(_width(a), _width(b))


def _size_ratio(a, b):
    wa, wb = _width(a), _width(b)
    return max(wa, wb) / min(wa, wb)


class PersonSession:
    def __init__(self, session_id, meta, ts, track):
        self.id = session_id
        self.camera_key = meta.get("camera_key")
        self.camera_id = meta.get("camera_id")
        self.organization_id = meta.get("organization_id")
        self.project_name = meta.get("project_name")
        self.camera_floor = meta.get("camera_floor")
        self.entry_ts = ts
        self.last_seen_ts = ts
        self.track = track
        self.track_ids = [track.id] if track is not None else []
        self.state = DETECTED
        # Observations: every frame the person was seen in is one face-detection attempt (the
        # face detector ran on the whole frame)
        self.frames = 0
        self.person_frames = 0       # frames the person detector found their body
        self.faces_detected = 0      # frames a face box was on them
        self.usable_faces = 0        # ... good enough to match (quality gate passed)
        self.poor_faces = 0          # ... too small, turned, blurred or without landmarks
        self.recognition_errors = 0  # usable faces that couldn't be looked up (service down)
        # Decisions (first one holds)
        self.identity = None         # (kind, id) their own face confirmed
        self.identity_score = None
        self.clothing_identity = None  # (kind, id) known only from clothing (core.recent_bodies)
        self.unknown = False
        self.spoof = False
        self.face_moved = False
        # Body motion (person-detector boxes), to tell a person from an object
        self._body_origin = None
        self._body_shift = 0.0
        self._body_growth = 1.0
        self.last_box = None         # xyxy: body box when known, else the face box
        self.looks = deque(maxlen=LOOK_SAMPLES)
        self._last_look_ts = None
        self.best_body = None        # BGR crop of the largest body view
        self._best_body_area = 0.0
        # (kind, identity) -> frame time of the event this session recorded
        self.recorded = {}
        self.rejoins = 0
        self.outcome = None
        self.reason = None
        self.exit_status = None

    @property
    def duration(self):
        return max(0.0, self.last_seen_ts - self.entry_ts)

    def decided(self):
        return self.identity is not None or self.unknown or self.spoof

    def note_body(self, box):
        cx, cy = _center(box)
        w = _width(box)
        if self._body_origin is None:
            self._body_origin = (cx, cy, w)
            return
        ox, oy, ow = self._body_origin
        self._body_shift = max(self._body_shift, ((cx - ox) ** 2 + (cy - oy) ** 2) ** 0.5 / ow)
        self._body_growth = max(self._body_growth, w / ow, ow / w)

    def body_moved(self, min_shift, min_growth):
        return self._body_shift >= min_shift or self._body_growth >= min_growth

    def face_status(self):
        if self.faces_detected == 0:
            return "never_detected"
        if self.usable_faces == 0:
            return "poor_quality_only"
        if self.recognition_errors >= self.usable_faces:
            return "recognition_unavailable"
        return "usable"

    def absorb(self, other):
        """Take over a young session that turned out to be this person reappearing."""
        self.frames += other.frames
        self.person_frames += other.person_frames
        self.faces_detected += other.faces_detected
        self.usable_faces += other.usable_faces
        self.poor_faces += other.poor_faces
        self.recognition_errors += other.recognition_errors
        if self.identity is None and other.identity is not None:
            self.identity, self.identity_score = other.identity, other.identity_score
        self.clothing_identity = self.clothing_identity or other.clothing_identity
        self.unknown = self.unknown or other.unknown
        self.spoof = self.spoof or other.spoof
        self.face_moved = self.face_moved or other.face_moved
        if other._body_origin is not None:
            if self._body_origin is None:
                self._body_origin = other._body_origin
            else:
                self.note_body(_box_around(other._body_origin))
            self._body_shift = max(self._body_shift, other._body_shift)
            self._body_growth = max(self._body_growth, other._body_growth)
        self.last_seen_ts = max(self.last_seen_ts, other.last_seen_ts)
        self.last_box = other.last_box or self.last_box
        self.looks.extend(other.looks)
        if other._best_body_area > self._best_body_area:
            self.best_body, self._best_body_area = other.best_body, other._best_body_area
        for tid in other.track_ids:
            if tid not in self.track_ids:
                self.track_ids.append(tid)
        self.recorded.update(other.recorded)

    def summary(self, to_iso):
        """Everything the backend stores about the visit (snapshot added by the caller)."""
        kind, person_id = self.identity if self.identity else (None, None)
        return {
            "session_id": self.id,
            "camera_id": self.camera_id,
            "organization_id": self.organization_id,
            "camera_floor": self.camera_floor,
            "outcome": self.outcome,
            "reason": self.reason,
            "entry_ts": to_iso(self.entry_ts),
            "exit_ts": to_iso(self.last_seen_ts),
            "duration_seconds": round(self.duration, 2),
            "frames": self.frames,
            "person_frames": self.person_frames,
            "face_attempts": self.frames,
            "faces_detected": self.faces_detected,
            "usable_faces": self.usable_faces,
            "poor_quality_faces": self.poor_faces,
            "recognition_errors": self.recognition_errors,
            "face_status": self.face_status(),
            "exit_status": self.exit_status,
            "person_type": kind,
            "person_id": person_id,
            "confidence": None if self.identity_score is None else round(float(self.identity_score), 4),
            "track_ids": list(self.track_ids),
            "rejoins": self.rejoins,
            "appearance": self.looks[-1].describe() if self.looks else None,
        }


def _box_around(origin):
    cx, cy, w = origin
    return (cx - w / 2, cy - w, cx + w / 2, cy + w)


class PersonSessions:
    def __init__(self, *, enabled=True, track_max_age=3.0, exit_seconds=8.0, min_person_frames=3,
                 min_person_seconds=1.0, min_move=0.5, min_growth=1.25, rejoin_max_shift=2.0,
                 rejoin_max_frames=3, clothes_similarity=0.80, head_similarity=0.60, max_per_camera=200,
                 clock=time.monotonic, ids=None, logger=None):
        self.enabled = bool(enabled)
        self.track_max_age = float(track_max_age)
        # A session can't end before its track does
        self.exit_seconds = max(float(exit_seconds), self.track_max_age + 1.0)
        self.min_person_frames = int(min_person_frames)
        self.min_person_seconds = float(min_person_seconds)
        self.min_move = float(min_move)
        self.min_growth = float(min_growth)
        self.rejoin_max_shift = float(rejoin_max_shift)
        self.rejoin_max_frames = int(rejoin_max_frames)
        self.clothes_similarity = float(clothes_similarity)
        self.head_similarity = float(head_similarity)
        self.max_per_camera = int(max_per_camera)
        self.clock = clock
        self.ids = ids or SessionIds()
        self.logger = logger
        self._active = {}   # camera_key -> {session_id: PersonSession}
        self._cameras = {}  # camera_key -> [latest frame ts, clock() when it arrived]

    # ── camera clocks ───────────────────────────────────────────────────────
    def frame(self, camera_key, ts):
        """A frame of `camera_key` was processed (with or without people in it)."""
        cam = self._cameras.get(camera_key)
        if cam is None:
            self._cameras[camera_key] = [ts, self.clock()]
        elif ts >= cam[0]:
            cam[0], cam[1] = ts, self.clock()

    def camera_now(self, camera_key):
        """The camera's current time: its latest frame's, moved on by the time since it arrived
        (so sessions of a camera that stopped sending frames still end)."""
        cam = self._cameras.get(camera_key)
        if cam is None:
            return None
        return cam[0] + max(0.0, self.clock() - cam[1])

    def active(self, camera_key=None):
        if camera_key is not None:
            return list(self._active.get(camera_key, {}).values())
        return [s for sessions in self._active.values() for s in sessions.values()]

    # ── decisions about a session ───────────────────────────────────────────
    def confirmed(self, s):
        """A real person, by the person detector (several frames over some time) or their face."""
        if s.decided():
            return True
        return s.person_frames >= self.min_person_frames and s.duration >= self.min_person_seconds

    def moved(self, s):
        return s.face_moved or s.body_moved(self.min_move, self.min_growth)

    def decide(self, s):
        """(outcome, reason) of a finished session; see the module docstring."""
        if s.identity is not None:
            return "recognized", None
        if s.spoof:
            return "spoof", None
        if s.unknown:
            return "unknown", None
        if s.usable_faces > 0:
            if s.recognition_errors >= s.usable_faces:
                return "uncertain", "recognition_unavailable"
            return "uncertain", "face_undecided"
        if not self.confirmed(s):
            return "uncertain", "not_confirmed"
        if s.clothing_identity is not None:
            return "uncertain", "clothing_match"
        if not self.moved(s):
            return "uncertain", "not_moving"
        if s.exit_status != "confirmed":
            return "uncertain", "camera_lost"
        return "no_face", None

    def _state(self, s):
        if s.identity is not None:
            return RECOGNIZED
        if s.spoof:
            return SPOOF
        if s.unknown:
            return UNKNOWN_STATE
        if not self.confirmed(s):
            return DETECTED
        return FACE_CHECKING if s.faces_detected else CONFIRMED

    # ── following people ────────────────────────────────────────────────────
    def attach(self, track, meta, ts, box=None, look_fn=None):
        """
        The session of `track` (seen this frame at `box`, xyxy): its own, a waiting session it
        continues (the person reappearing, same place and look), or a new one. look_fn() gives
        the person's core.appearance.Look in this frame (only called when needed).
        """
        camera_key = meta.get("camera_key")
        session = getattr(track, "session", None)
        if session is not None and session.camera_key == camera_key:
            if (session.rejoins == 0 and session.frames < self.rejoin_max_frames and not session.recorded
                    and not session.decided() and not getattr(track, "handed_over", False)):
                # Young session: the person may only now be visible enough to recognise them
                # as someone who was hidden a moment ago
                older = self._rejoin_candidate(camera_key, session.entry_ts, box, look_fn, exclude=session)
                if older is not None:
                    self._merge(older, session, track)
                    return older
            return session
        if not getattr(track, "handed_over", False):
            older = self._rejoin_candidate(camera_key, ts, box, look_fn)
            if older is not None:
                self._continue(older, track, ts)
                return older
        return self._start(track, meta, ts)

    def _start(self, track, meta, ts):
        camera_key = meta.get("camera_key")
        sessions = self._active.setdefault(camera_key, {})
        if self.max_per_camera > 0 and len(sessions) >= self.max_per_camera:
            oldest = min(sessions.values(), key=lambda s: s.last_seen_ts)
            oldest.outcome, oldest.reason, oldest.state = "uncertain", "overflow", EXITED
            del sessions[oldest.id]
            self._log("warning", "[SESSION %s] dropped: more than %d people followed on camera %s",
                      oldest.id, self.max_per_camera, camera_key)
        s = PersonSession(self.ids.new(meta.get("camera_id") or camera_key), meta, ts, track)
        sessions[s.id] = s
        track.session = s
        self._log("info", "[SESSION %s] started: track %s on camera %s", s.id, track.id, camera_key)
        return s

    def _continue(self, s, track, ts):
        old = s.track
        if old is not None and old is not track and getattr(old, "session", None) is s:
            old.session = None
        s.track = track
        track.session = s
        if track.id not in s.track_ids:
            s.track_ids.append(track.id)
        s.rejoins += 1
        self._log("info", "[SESSION %s] continued by track %s after %.1fs out of sight",
                  s.id, track.id, ts - s.last_seen_ts)

    def _merge(self, older, young, track):
        sessions = self._active.get(young.camera_key, {})
        sessions.pop(young.id, None)
        gap = young.entry_ts - older.last_seen_ts
        older.absorb(young)
        self._continue(older, track, older.last_seen_ts)
        self._log("info", "[SESSION %s] absorbed %s (same person, back after %.1fs)", older.id, young.id, gap)

    def _rejoin_candidate(self, camera_key, ts, box, look_fn, exclude=None):
        """A waiting session this new box continues: lost between REJOIN_MIN_GAP_SECONDS and
        exit_seconds ago, near this spot, and the same look (core.appearance.same_person)."""
        if box is None or look_fn is None:
            return None
        candidates = []
        for s in self._active.get(camera_key, {}).values():
            if s is exclude or s.last_box is None or not s.looks:
                continue
            gap = ts - s.last_seen_ts
            if gap < REJOIN_MIN_GAP_SECONDS or gap >= self.exit_seconds:
                continue
            shift = _shift(box, s.last_box)
            if shift > self.rejoin_max_shift or _size_ratio(box, s.last_box) > 2.5:
                continue
            candidates.append((shift, s))
        if not candidates:
            return None
        look = look_fn()
        if look is None:
            return None  # can't tell who it is: a new session rather than a wrong merge
        best = None
        for shift, s in candidates:
            verdicts = [looks.same_person(look, sample, self.clothes_similarity, self.head_similarity)
                        for sample in s.looks]
            agreeing = [v for v in verdicts if v[0] is True]
            if not agreeing or any(v[0] is False for v in verdicts[-2:]):
                # Must look like them, and not clearly unlike their latest views
                if verdicts:
                    self._log("debug", "[SESSION %s] not continued: looks different (%s vs %s, parts %s)",
                              s.id, look.describe(), s.looks[-1].describe(), verdicts[-1][2])
                continue
            score = max(v[1] for v in agreeing)
            if best is None or (score, -shift) > (best[0], -best[1]):
                best = (score, shift, s)
        if best is None:
            return None
        self._log("info", "[SESSION %s] same look (%s, score %.2f) %.1f widths away",
                  best[2].id, look.describe(), best[0], best[1])
        return best[2]

    def looks_changed(self, s, ts, look_fn):
        """
        The session's track is back after a gap (REJOIN_MIN_GAP_SECONDS or more) and the person
        now clearly looks unlike the session's latest views: someone else stepped into the spot
        and the tracker linked them by position alone.
        """
        if look_fn is None or not s.looks or ts - s.last_seen_ts < REJOIN_MIN_GAP_SECONDS:
            return False
        look = look_fn()
        if look is None:
            return False
        verdicts = [looks.same_person(look, sample, self.clothes_similarity, self.head_similarity)
                    for sample in list(s.looks)[-2:]]
        if any(v[0] is True for v in verdicts) or not any(v[0] is False for v in verdicts):
            return False
        self._log("info", "[SESSION %s] someone else in the spot after %.1fs: %s, was %s (parts %s)",
                  s.id, ts - s.last_seen_ts, look.describe(), s.looks[-1].describe(), verdicts[-1][2])
        return True

    def observe(self, s, ts, *, face=False, usable=False, poor=False, recog_error=False,
                person_box=None, box=None, look_fn=None, image=None):
        """One frame in which the session's person was seen."""
        s.frames += 1
        s.last_seen_ts = max(s.last_seen_ts, ts)
        if face:
            s.faces_detected += 1
            if usable:
                s.usable_faces += 1
                if recog_error:
                    s.recognition_errors += 1
            elif poor:
                s.poor_faces += 1
        if person_box is not None:
            s.person_frames += 1
            s.note_body(person_box)
            if image is not None:
                self._keep_body_view(s, image, person_box)
        if box is not None:
            s.last_box = tuple(float(v) for v in box)
        if look_fn is not None and (s._last_look_ts is None or ts - s._last_look_ts >= LOOK_EVERY_SECONDS):
            look = look_fn()
            if look is not None:
                s.looks.append(look)
                s._last_look_ts = ts
        if s.state not in (EXITED,):
            s.state = self._state(s)

    @staticmethod
    def note_decision(s, *, identity=None, score=None, clothing_identity=None, unknown=False, spoof=False,
                      face_moved=False):
        if identity is not None and s.identity is None:
            s.identity, s.identity_score = identity, score
        if clothing_identity is not None and s.clothing_identity is None:
            s.clothing_identity = clothing_identity
        s.unknown = s.unknown or bool(unknown)
        s.spoof = s.spoof or bool(spoof)
        s.face_moved = s.face_moved or bool(face_moved)

    @staticmethod
    def _keep_body_view(s, image, box):
        frame_h, frame_w = image.shape[:2]
        x1, y1 = max(0, int(box[0])), max(0, int(box[1]))
        x2, y2 = min(frame_w, int(box[2])), min(frame_h, int(box[3]))
        area = float(max(0, x2 - x1) * max(0, y2 - y1))
        if area <= 0 or area < s._best_body_area * 1.1:
            return
        crop = image[y1:y2, x1:x2]
        if crop.size == 0:
            return
        scale = BODY_SNAPSHOT_MAX_SIDE / float(max(crop.shape[:2]))
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else crop.copy()
        s.best_body, s._best_body_area = crop, area

    # ── exits ───────────────────────────────────────────────────────────────
    def sweep(self):
        """Sessions whose person has been gone for exit_seconds: finished (outcome set) and removed."""
        finished = []
        for camera_key in list(self._active):
            sessions = self._active[camera_key]
            now = self.camera_now(camera_key)
            cam = self._cameras.get(camera_key)
            if now is None or cam is None:
                continue
            for s in list(sessions.values()):
                gap = now - s.last_seen_ts
                if gap >= self.exit_seconds:
                    # Confirmed only if frames kept coming without them for a track's lifetime
                    s.exit_status = "confirmed" if cam[0] - s.last_seen_ts >= self.track_max_age else "camera_lost"
                    s.outcome, s.reason = self.decide(s)
                    s.state = EXITED
                    if s.track is not None and getattr(s.track, "session", None) is s:
                        s.track.session = None
                    del sessions[s.id]
                    finished.append(s)
                elif gap > self.track_max_age:
                    s.state = EXIT_PENDING
            if not sessions:
                del self._active[camera_key]
        return finished

    def _log(self, level, msg, *args):
        if self.logger is not None:
            getattr(self.logger, level)(msg, *args)
