"""Tracking, face quality, anti-spoofing and stricter matching in the face recognizer."""
import base64
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pytest

for _mod in ("services.arcface", "services.face_align", "services.db_client", "core.consumer"):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()
if isinstance(sys.modules.get("core.face_processor"), MagicMock):
    del sys.modules["core.face_processor"]

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

import core.face_processor as fp_module  # noqa: E402
from core.event_gate import EventGate  # noqa: E402
from core.face_processor import FaceProcessor  # noqa: E402
from core.face_quality import assess, pose_ratios  # noqa: E402
from core.face_tracker import FaceTracker, Track, UNKNOWN  # noqa: E402
from core.recent_faces import RecentFaces  # noqa: E402
from core.utils.image_id_utils import frame_meta  # noqa: E402
from services.anti_spoof import liveness_crop, load_anti_spoof  # noqa: E402

TS = 1717000000.0
# A frame with texture, so aligned crops / snapshots aren't flat
IMAGE = np.random.default_rng(0).integers(0, 255, (720, 1280, 3), dtype=np.uint8)
FRONTAL = np.array([[85, 140], [115, 140], [100, 155], [88, 170], [112, 170]], dtype=np.float32)
LIMITS = dict(max_yaw=0.4, min_pitch=0.25, max_pitch=0.75, min_eye_distance=18, min_sharpness=20)


def sharp_face():
    return np.random.default_rng(1).integers(0, 255, (112, 112, 3), dtype=np.uint8)


def blurred_face():
    return cv2.GaussianBlur(sharp_face(), (31, 31), 10)


def emp(employee_id="emp1", score=0.8, second=None):
    return {"match_found": True, "score": score, "second_score": second, "payload": {"employee_id": employee_id}}


# ── quality ──────────────────────────────────────────────────────────────────

class TestQuality:
    def test_frontal_face_passes(self):
        q = assess(FRONTAL, sharp_face(), **LIMITS)
        assert q.ok and q.reason is None
        assert abs(q.yaw) < 0.01 and abs(q.pitch - 0.5) < 0.01

    def test_turned_head_rejected(self):
        lm = FRONTAL.copy()
        lm[2, 0] += 15  # nose half an eye-distance to the side
        assert assess(lm, sharp_face(), **LIMITS).reason == "turned_sideways"

    def test_tilted_head_rejected(self):
        lm = FRONTAL.copy()
        lm[2, 1] = 142  # nose almost on the eye line: looking far up/down
        assert assess(lm, sharp_face(), **LIMITS).reason == "tilted"

    def test_small_face_rejected(self):
        lm = FRONTAL.copy()
        lm[:, 0] = 100 + (lm[:, 0] - 100) / 3  # eyes 10 px apart
        assert assess(lm, sharp_face(), **LIMITS).reason == "too_small"

    def test_blurred_face_rejected(self):
        assert assess(FRONTAL, blurred_face(), **LIMITS).reason == "blurred"

    def test_rolled_head_is_still_frontal(self):
        angle = np.deg2rad(25)
        rot = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
        lm = (FRONTAL - 100) @ rot.T + 100
        yaw, pitch, _ = pose_ratios(lm)
        assert abs(yaw) < 0.01 and abs(pitch - 0.5) < 0.01

    def test_bigger_sharper_face_scores_higher(self):
        big = (FRONTAL - 100) * 2 + 100
        assert assess(big, sharp_face(), **LIMITS).score > assess(FRONTAL, sharp_face(), **LIMITS).score


# ── tracker ──────────────────────────────────────────────────────────────────

class TestTracker:
    def test_moving_face_keeps_its_track(self):
        tracker = FaceTracker()
        first = tracker.update("cam", TS, [(100, 100, 180, 190)])[0]
        # walked 60 px to the right in one frame: no overlap left, but well within one face width
        second = tracker.update("cam", TS + 0.2, [(160, 105, 240, 195)])[0]
        third = tracker.update("cam", TS + 0.4, [(230, 110, 310, 200)])[0]
        assert first is second is third
        assert third.frames == 3

    def test_far_away_face_gets_new_track(self):
        tracker = FaceTracker()
        a = tracker.update("cam", TS, [(100, 100, 180, 190)])[0]
        b = tracker.update("cam", TS + 0.2, [(800, 100, 880, 190)])[0]
        assert a is not b

    def test_two_people_keep_separate_tracks(self):
        tracker = FaceTracker()
        a, b = tracker.update("cam", TS, [(100, 100, 180, 190), (600, 100, 680, 190)])
        b2, a2 = tracker.update("cam", TS + 0.2, [(610, 100, 690, 190), (110, 100, 190, 190)])
        assert a2 is a and b2 is b

    def test_track_expires(self):
        tracker = FaceTracker(max_age=2.0)
        a = tracker.update("cam", TS, [(100, 100, 180, 190)])[0]
        b = tracker.update("cam", TS + 3, [(100, 100, 180, 190)])[0]
        assert a is not b

    def test_cameras_are_independent(self):
        tracker = FaceTracker()
        a = tracker.update("cam-a", TS, [(100, 100, 180, 190)])[0]
        b = tracker.update("cam-b", TS, [(100, 100, 180, 190)])[0]
        assert a is not b

    def test_empty_slots_stay_empty(self):
        assert FaceTracker().update("cam", TS, [None, (1, 1, 50, 50)])[0] is None

    def test_runner_keeps_track_with_velocity(self):
        # ~1.6 face-widths (130 px) per frame: more than the old fixed 1-face-width limit
        tracker = FaceTracker()
        boxes = [(100 + 130 * i, 100, 180 + 130 * i, 190) for i in range(5)]
        tracks = [tracker.update("cam", TS + 0.2 * i, [b])[0] for i, b in enumerate(boxes)]
        assert all(t is tracks[0] for t in tracks)

    def test_missed_frame_does_not_split_the_track(self):
        # A blurred / dropped frame in between: the face moved two frames' worth
        tracker = FaceTracker()
        a = tracker.update("cam", TS, [(100, 100, 180, 190)])[0]
        b = tracker.update("cam", TS + 0.2, [(170, 100, 250, 190)])[0]
        c = tracker.update("cam", TS + 0.6, [(310, 100, 390, 190)])[0]
        assert a is b is c

    def test_long_gap_does_not_grab_a_far_face(self):
        # The allowance grows with the gap, but only up to a limit
        tracker = FaceTracker(max_age=4.0)
        a = tracker.update("cam", TS, [(100, 100, 180, 190)])[0]
        b = tracker.update("cam", TS + 3.0, [(1200, 100, 1280, 190)])[0]
        assert a is not b

    def test_crossing_people_follow_their_motion(self):
        # Two people walking toward each other: prediction keeps each on their own track
        tracker = FaceTracker()
        a, b = tracker.update("cam", TS, [(100, 100, 180, 190), (500, 100, 580, 190)])
        a1, b1 = tracker.update("cam", TS + 0.2, [(180, 100, 260, 190), (420, 100, 500, 190)])
        b2, a2 = tracker.update("cam", TS + 0.4, [(340, 100, 420, 190), (260, 100, 340, 190)])
        assert a1 is a and b1 is b
        assert a2 is a and b2 is b


class TestTrackDecisions:
    def test_identity_needs_enough_votes(self):
        t = Track(1, (0, 0, 1, 1), TS)
        t.vote(("employee", "e1"), 0.8)
        t.vote(("employee", "e1"), 0.8)
        assert t.identity(3, 0.7) is None
        t.vote(("employee", "e1"), 0.8)
        assert t.identity(3, 0.7) == ("employee", "e1")

    def test_two_clear_matches_confirm_a_fast_walker(self):
        t = Track(1, (0, 0, 1, 1), TS)
        t.vote(("employee", "e1"), 0.62)
        assert t.identity(3, 0.7, 2, 0.55) is None
        t.vote(("employee", "e1"), 0.60)
        assert t.identity(3, 0.7, 2, 0.55) == ("employee", "e1")

    def test_two_borderline_matches_still_need_a_third(self):
        t = Track(1, (0, 0, 1, 1), TS)
        t.vote(("employee", "e1"), 0.48)
        t.vote(("employee", "e1"), 0.50)
        assert t.identity(3, 0.7, 2, 0.55) is None

    def test_fast_path_still_requires_agreement(self):
        t = Track(1, (0, 0, 1, 1), TS)
        t.vote(("employee", "e1"), 0.7)
        t.vote(("employee", "e1"), 0.7)
        t.vote(("employee", "e2"), 0.7)
        assert t.identity(3, 0.7, 2, 0.55) is None

    def test_conflicting_matches_are_not_trusted(self):
        t = Track(1, (0, 0, 1, 1), TS)
        for person in ("e1", "e2", "e1", "e2", "e1"):
            t.vote(("employee", person), 0.6)
        assert t.identity(3, 0.7) is None

    def test_unknown_frames_do_not_cancel_a_confirmed_person(self):
        t = Track(1, (0, 0, 1, 1), TS)
        for _ in range(3):
            t.vote(("employee", "e1"), 0.8)
        t.vote(UNKNOWN)
        t.vote(UNKNOWN)
        assert t.identity(3, 0.7) == ("employee", "e1")
        assert not t.is_unknown(4, 3)

    def test_stranger_needs_several_unmatched_faces(self):
        t = Track(1, (0, 0, 1, 1), TS)
        for _ in range(3):
            t.vote(UNKNOWN)
        assert not t.is_unknown(4, 3)
        t.vote(UNKNOWN)
        assert t.is_unknown(4, 3)

    def test_liveness_states(self):
        t = Track(1, (0, 0, 1, 1), TS)
        assert t.liveness_state(0.6, 3) == "pending"
        for s in (0.9, 0.95, 0.85):
            t.add_liveness(s)
        assert t.liveness_state(0.6, 3) == "live"
        for s in (0.05, 0.02, 0.1, 0.0, 0.01, 0.03):
            t.add_liveness(s)
        assert t.liveness_state(0.6, 3) == "spoof"

    def test_keeps_best_snapshot(self):
        t = Track(1, (0, 0, 1, 1), TS)
        t.offer_snapshot(0.2, np.zeros((10, 10, 3), np.uint8))
        t.offer_snapshot(0.9, np.ones((40, 40, 3), np.uint8))
        t.offer_snapshot(0.5, np.zeros((20, 20, 3), np.uint8))
        assert t.best_crop.shape == (40, 40, 3)


# ── anti-spoof helpers ───────────────────────────────────────────────────────

class TestAntiSpoofHelpers:
    def test_liveness_crop_is_model_sized(self):
        crop = liveness_crop(IMAGE, (600, 300, 680, 390), scale=2.7, size=(80, 80))
        assert crop.shape == (80, 80, 3)

    def test_liveness_crop_near_edge(self):
        assert liveness_crop(IMAGE, (0, 0, 60, 70)).shape == (80, 80, 3)

    def test_missing_model_disables_check(self, tmp_path):
        assert load_anti_spoof(True, str(tmp_path / "missing.onnx"), 2.7) is None

    def test_disabled(self):
        assert load_anti_spoof(False, "whatever.onnx", 2.7) is None


# ── processor with default track settings ────────────────────────────────────

def box_at(x, size=80):
    """[x_center, y_center, w, h] of a face; landmarks follow it."""
    return [x, 200, size, int(size * 1.1)]


def landmarks_for(bbox, yaw_shift=0.0):
    x, y, w, h = bbox
    s = w / 80.0
    lm = (FRONTAL - [100, 150]) * s + [x, y]
    lm[2, 0] += yaw_shift * 30 * s
    return lm


class FakeSpoof:
    def __init__(self, score):
        self.score = score

    def real_scores(self, image, boxes):
        return [self.score] * len(boxes)


@pytest.fixture
def proc():
    p = FaceProcessor()
    p.embedder = MagicMock()
    p.embedder.get_embeddings.side_effect = lambda faces: np.zeros((len(faces), 512), dtype=np.float32)
    p.aligner = MagicMock()
    p.aligner.align_with_landmarks.side_effect = lambda image, box: (
        sharp_face(), landmarks_for([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, box[2] - box[0], box[3] - box[1]]))
    p.events = EventGate(min_hits=1, window=3, cooldown=30)
    p.tracker = FaceTracker()
    p.min_votes, p.min_agreement, p.min_unknown_votes = 3, 0.7, 4
    p.match_threshold, p.match_margin = 0.45, 0.06
    p.quality_limits = dict(LIMITS)
    p.anti_spoof = FakeSpoof(0.97)
    p.spoof_threshold, p.spoof_min_frames = 0.6, 3
    p.snapshot_hold = 0  # events sent at once; TestHeldEvents covers the hold
    p.recent = RecentFaces(ttl_seconds=900, max_per_person=20, threshold=0.5, margin=0.06)
    return p


@pytest.fixture
def deps():
    with patch.object(fp_module, "search_qdrant_batch", side_effect=lambda e, org=None: [None] * len(e)) as sq, \
         patch.object(fp_module, "search_qdrant_batch_AMS", side_effect=lambda e, org=None: [None] * len(e)) as sq_ams, \
         patch.object(fp_module.qdrant_client, "last_error", return_value=None), \
         patch.object(fp_module, "record_visitor_alert") as rva, \
         patch.object(fp_module, "record_attendance_event") as rae, \
         patch.object(fp_module, "record_presence_event") as rpe:
        yield MagicMock(search=sq, search_ams=sq_ams, record_visitor_alert=rva,
                        record_attendance_event=rae, record_presence_event=rpe)


def run(p, bboxes, t, camera="cam-1"):
    meta = {**frame_meta({}, f"AMS_A_01_entry_{TS + t}"), "camera_key": camera, "camera_id": camera,
            "organization_id": "org-1", "direction": "CHECK_IN"}
    return p.process_faces("img", IMAGE, bboxes, meta)


def statuses(results):
    return [r["status"] for r in results]


class TestTrackedRecognition:
    def test_identified_after_three_good_matches_then_checked_in_once(self, proc, deps):
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        seen = [statuses(run(proc, [box_at(300 + 40 * k)], 0.2 * k))[0] for k in range(5)]
        assert seen == ["verifying", "verifying", "recognized", "recognized", "recognized"]
        deps.record_attendance_event.assert_called_once()
        kwargs = deps.record_attendance_event.call_args.kwargs
        assert kwargs["employee_id"] == "emp1"
        # stamped when the person first appeared, not when they were confirmed
        assert kwargs["ts"] == fp_module._to_datetime(TS)

    def test_identity_kept_while_face_turns_or_blurs(self, proc, deps):
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        for k in range(3):
            run(proc, [box_at(300 + 30 * k)], 0.2 * k)
        # person turns away: no landmarks at all
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (None, None)
        r = run(proc, [box_at(400)], 0.6)[0]
        assert r["status"] == "recognized" and r["employee_id"] == "emp1"
        # below MIN_FACE_SIZE for a moment (walking away) — still the same person
        with patch.object(fp_module, "MIN_FACE_SIZE", 50):
            r = run(proc, [box_at(420, size=45)], 0.8)[0]
        assert r["status"] == "recognized"

    def test_profile_face_never_votes(self, proc, deps):
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (
            sharp_face(), landmarks_for([(box[0] + box[2]) / 2, 200, box[2] - box[0], 88], yaw_shift=0.6))
        for k in range(5):
            assert run(proc, [box_at(300 + 20 * k)], 0.2 * k)[0]["status"] in ("verifying", "no_face")
        proc.embedder.get_embeddings.assert_not_called()
        deps.record_attendance_event.assert_not_called()

    def test_weak_matches_do_not_identify(self, proc, deps):
        deps.search_ams.side_effect = lambda e, org=None: [emp(score=0.41)] * len(e)
        for k in range(6):
            r = run(proc, [box_at(300)], 0.2 * k)[0]
        assert r["status"] == "unknown"
        deps.record_attendance_event.assert_not_called()

    def test_ambiguous_matches_do_not_identify(self, proc, deps):
        deps.search_ams.side_effect = lambda e, org=None: [emp(score=0.62, second=0.6)] * len(e)
        for k in range(6):
            r = run(proc, [box_at(300)], 0.2 * k)[0]
        assert r["status"] == "verifying"
        deps.record_attendance_event.assert_not_called()

    def test_occasional_wrong_match_is_outvoted(self, proc, deps):
        answers = iter(["emp1", "emp1", "emp2", "emp1", "emp1", "emp1"])
        deps.search_ams.side_effect = lambda e, org=None: [emp(next(answers))]
        for k in range(6):
            r = run(proc, [box_at(300)], 0.2 * k)[0]
        assert r["employee_id"] == "emp1"
        assert {c.kwargs["employee_id"] for c in deps.record_attendance_event.call_args_list} == {"emp1"}

    def test_stranger_reported_after_several_frames(self, proc, deps):
        out = [statuses(run(proc, [box_at(300)], 0.2 * k))[0] for k in range(4)]
        assert out == ["verifying", "verifying", "verifying", "unknown"]
        assert deps.record_visitor_alert.call_args.kwargs["event_type"] == "unauthorized"


class TestAntiSpoofing:
    def test_phone_photo_of_employee_is_rejected(self, proc, deps):
        proc.anti_spoof = FakeSpoof(0.03)
        deps.search_ams.side_effect = lambda e, org=None: [emp(score=0.9)] * len(e)
        results = [run(proc, [box_at(300)], 0.2 * k)[0] for k in range(5)]
        assert statuses(results)[-1] == "spoof"
        assert all(r["status"] != "recognized" for r in results)
        deps.record_attendance_event.assert_not_called()
        kwargs = deps.record_visitor_alert.call_args.kwargs
        assert kwargs["visitor_id"] == "unknown" and kwargs["event_type"] == "spoof"
        assert base64.b64decode(kwargs["snapshot"])[:2] == b"\xff\xd8"

    def test_no_attendance_until_liveness_confirmed(self, proc, deps):
        proc.spoof_min_frames = 5
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        seen = [statuses(run(proc, [box_at(300)], 0.2 * k))[0] for k in range(5)]
        assert seen == ["verifying"] * 4 + ["recognized"]
        deps.record_attendance_event.assert_called_once()

    def test_spoof_alert_can_be_turned_off(self, proc, deps):
        proc.anti_spoof = FakeSpoof(0.03)
        with patch.object(fp_module, "ANTI_SPOOF_ALERT", False):
            for k in range(5):
                run(proc, [box_at(300)], 0.2 * k)
        deps.record_visitor_alert.assert_not_called()


class TestSnapshot:
    def test_event_uses_best_quality_view_at_full_resolution(self, proc, deps):
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        # face grows as the person approaches; the largest view is in frame 1
        sizes = [80, 160, 100]
        for k, size in enumerate(sizes):
            run(proc, [box_at(400, size)], 0.2 * k)
        snapshot = deps.record_attendance_event.call_args.kwargs["snapshot"]
        img = cv2.imdecode(np.frombuffer(base64.b64decode(snapshot), np.uint8), cv2.IMREAD_COLOR)
        # head-and-shoulders crop of the 160 px face: 3 face-widths wide, never downscaled
        assert img.shape[1] == 480


# ── re-identification of recently confirmed people ──────────────────────────

_rng = np.random.default_rng(7)


def unit(v):
    return (v / np.linalg.norm(v)).astype(np.float32)


PERSON = unit(_rng.normal(size=512))
# A direction orthogonal to PERSON
_side = _rng.normal(size=512)
_side = unit(_side - PERSON * float(PERSON @ _side))
# Another view of the same person: cosine 0.8 to PERSON
PERSON_LATER = unit(0.8 * PERSON + 0.6 * _side)
STRANGER = _side  # cosine 0 to PERSON


class TestRecentFaces:
    def test_remembered_person_matches(self):
        mem = RecentFaces(ttl_seconds=60, threshold=0.5)
        mem.add("org", ("employee", "e1"), PERSON, TS)
        identity, score = mem.match("org", PERSON_LATER, TS + 10)
        assert identity == ("employee", "e1") and abs(score - 0.8) < 1e-4

    def test_dissimilar_face_does_not_match(self):
        mem = RecentFaces(ttl_seconds=60, threshold=0.5)
        mem.add("org", ("employee", "e1"), PERSON, TS)
        assert mem.match("org", STRANGER, TS + 1) is None

    def test_look_alikes_are_ambiguous(self):
        mem = RecentFaces(ttl_seconds=60, threshold=0.5, margin=0.06)
        mem.add("org", ("employee", "e1"), PERSON, TS)
        mem.add("org", ("employee", "e2"), unit(PERSON + 0.01 * _side), TS)
        assert mem.match("org", PERSON_LATER, TS + 1) is None

    def test_forgotten_after_ttl(self):
        mem = RecentFaces(ttl_seconds=60, threshold=0.5)
        mem.add("org", ("employee", "e1"), PERSON, TS)
        assert mem.match("org", PERSON, TS + 61) is None
        assert mem.size() == 0

    def test_organizations_are_separate(self):
        mem = RecentFaces(ttl_seconds=60, threshold=0.5)
        mem.add("org-a", ("employee", "e1"), PERSON, TS)
        assert mem.match("org-b", PERSON, TS) is None

    def test_kinds_filter(self):
        mem = RecentFaces(ttl_seconds=60, threshold=0.5)
        mem.add("org", ("visitor", "v1"), PERSON, TS)
        assert mem.match("org", PERSON, TS, kinds={"employee"}) is None
        assert mem.match("org", PERSON, TS, kinds={"visitor"})[0] == ("visitor", "v1")

    def test_keeps_newest_faces_per_person(self):
        mem = RecentFaces(ttl_seconds=60, max_per_person=3)
        for k in range(5):
            mem.add("org", ("employee", "e1"), PERSON, TS + k)
        assert mem.size("org") == 3

    def test_empty_embedding_ignored_and_off_switch(self):
        mem = RecentFaces(ttl_seconds=60)
        mem.add("org", ("employee", "e1"), np.zeros(512), TS)
        assert mem.size() == 0
        off = RecentFaces(ttl_seconds=0)
        off.add("org", ("employee", "e1"), PERSON, TS)
        assert off.match("org", PERSON, TS) is None


def embeds(vector):
    return lambda faces: np.tile(vector, (len(faces), 1))


def confirm_person(p, deps, camera="cam-1", start=0.0):
    """Five frames of a person matching their enrolled photo: confirmed, live, remembered."""
    p.embedder.get_embeddings.side_effect = embeds(PERSON)
    deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
    for k in range(5):
        r = run(p, [box_at(300 + 20 * k)], start + 0.2 * k, camera=camera)[0]
    assert r["status"] == "recognized"


class TestReidentification:
    def test_person_walking_by_later_is_recognised_without_enrolled_match(self, proc, deps):
        confirm_person(proc, deps)
        assert proc.recent.size() > 0
        # A minute later on another camera: the face only weakly resembles the enrolled
        # photo (motion, angle, light) but closely resembles the faces seen earlier
        proc.embedder.get_embeddings.side_effect = embeds(PERSON_LATER)
        deps.search_ams.side_effect = lambda e, org=None: [emp(score=0.38)] * len(e)
        seen = [run(proc, [box_at(700 + 20 * k)], 60 + 0.2 * k, camera="cam-2")[0] for k in range(5)]
        assert seen[-1]["status"] == "recognized"
        assert seen[-1]["employee_id"] == "emp1"
        assert "unknown" not in [r["status"] for r in seen]
        deps.record_visitor_alert.assert_not_called()
        assert [c.kwargs["employee_id"] for c in deps.record_attendance_event.call_args_list] == ["emp1", "emp1"]

    def test_also_when_enrolled_search_finds_nobody(self, proc, deps):
        confirm_person(proc, deps)
        proc.embedder.get_embeddings.side_effect = embeds(PERSON_LATER)
        deps.search_ams.side_effect = lambda e, org=None: [None] * len(e)
        for k in range(4):
            r = run(proc, [box_at(700)], 60 + 0.2 * k, camera="cam-2")[0]
        assert r["status"] == "recognized"

    def test_stranger_still_reported(self, proc, deps):
        confirm_person(proc, deps)
        proc.embedder.get_embeddings.side_effect = embeds(STRANGER)
        deps.search_ams.side_effect = lambda e, org=None: [None] * len(e)
        out = [run(proc, [box_at(700)], 60 + 0.2 * k, camera="cam-2")[0]["status"] for k in range(4)]
        assert out[-1] == "unknown"
        assert deps.record_visitor_alert.call_args.kwargs["event_type"] == "unauthorized"

    def test_forgotten_after_memory_time(self, proc, deps):
        proc.recent = RecentFaces(ttl_seconds=30, threshold=0.5)
        confirm_person(proc, deps)
        proc.embedder.get_embeddings.side_effect = embeds(PERSON_LATER)
        deps.search_ams.side_effect = lambda e, org=None: [None] * len(e)
        out = [run(proc, [box_at(700)], 120 + 0.2 * k, camera="cam-2")[0]["status"] for k in range(4)]
        assert out[-1] == "unknown"

    def test_only_enrolled_matches_are_remembered(self, proc, deps):
        confirm_person(proc, deps)
        size = proc.recent.size()
        proc.embedder.get_embeddings.side_effect = embeds(PERSON_LATER)
        deps.search_ams.side_effect = lambda e, org=None: [None] * len(e)
        for k in range(6):
            run(proc, [box_at(700)], 60 + 0.2 * k, camera="cam-2")
        # recognised from memory, but those faces are not added back (no drift)
        assert proc.recent.size() == size

    def test_spoof_is_never_remembered(self, proc, deps):
        proc.anti_spoof = FakeSpoof(0.03)
        proc.embedder.get_embeddings.side_effect = embeds(PERSON)
        deps.search_ams.side_effect = lambda e, org=None: [emp(score=0.9)] * len(e)
        for k in range(5):
            run(proc, [box_at(300)], 0.2 * k)
        assert proc.recent.size() == 0

    def test_unconfirmed_track_is_not_remembered(self, proc, deps):
        proc.embedder.get_embeddings.side_effect = embeds(PERSON)
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        for k in range(2):  # 2 matches < TRACK_MIN_VOTES
            run(proc, [box_at(300)], 0.2 * k)
        assert proc.recent.size() == 0


# ── events wait a moment for a better snapshot ───────────────────────────────

class TestHeldEvents:
    @pytest.fixture
    def held(self, proc):
        now = [1000.0]
        proc.clock = lambda: now[0]
        proc.snapshot_hold = 3.0
        return proc, now

    def test_sent_after_hold_with_the_closer_view(self, held, deps):
        proc, now = held
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        results = [run(proc, [box_at(400, 80)], 0.2 * k)[0] for k in range(3)]
        assert results[-1]["status"] == "recognized" and results[-1].get("event_recorded")
        deps.record_attendance_event.assert_not_called()  # held for a better view

        # the person walks closer: twice the face size
        for k in range(3, 5):
            now[0] += 0.2
            run(proc, [box_at(400, 160)], 0.2 * k)
        deps.record_attendance_event.assert_not_called()

        now[0] += 3.0
        proc.flush_events()
        deps.record_attendance_event.assert_called_once()
        kwargs = deps.record_attendance_event.call_args.kwargs
        assert kwargs["ts"] == fp_module._to_datetime(TS)  # still when the person arrived
        img = cv2.imdecode(np.frombuffer(base64.b64decode(kwargs["snapshot"]), np.uint8), cv2.IMREAD_COLOR)
        assert img.shape[1] == 480  # 3 x the 160 px face, not 3 x 80

    def test_next_frame_sends_due_events(self, held, deps):
        proc, now = held
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        for k in range(3):
            run(proc, [box_at(400)], 0.2 * k)
        now[0] += 3.1
        run(proc, [], 0.8)
        deps.record_attendance_event.assert_called_once()

    def test_force_flush_sends_everything(self, held, deps):
        proc, _ = held
        for k in range(4):
            run(proc, [box_at(400)], 0.2 * k)  # a stranger
        deps.record_visitor_alert.assert_not_called()
        proc.flush_events(force=True)
        deps.record_visitor_alert.assert_called_once()
        assert base64.b64decode(deps.record_visitor_alert.call_args.kwargs["snapshot"])[:2] == b"\xff\xd8"

    def test_one_failing_event_does_not_drop_others(self, held, deps):
        proc, now = held
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        deps.record_attendance_event.side_effect = RuntimeError("backend down")
        for k in range(3):
            run(proc, [box_at(400)], 0.2 * k, camera="cam-a")
            run(proc, [box_at(400)], 0.2 * k, camera="cam-b")
        now[0] += 5
        proc.flush_events()
        assert deps.record_attendance_event.call_count == 2
        assert proc._held == []


class TestOptimizationSafeguards:
    def test_far_or_blurry_faces_do_not_trigger_false_spoof(self, proc, deps):
        proc.anti_spoof = MagicMock()
        proc.anti_spoof.real_scores.return_value = [0.02]
        # Blurred face (quality.ok=False) must skip anti-spoof
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (
            blurred_face(),
            landmarks_for([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, box[2] - box[0], box[3] - box[1]]),
        )
        for k in range(4):
            r = run(proc, [box_at(300, size=100)], 0.2 * k)[0]
            assert r["status"] != "spoof"
        proc.anti_spoof.real_scores.assert_not_called()

        # Far face (eyes=18.75px < anti_spoof_min_eye_distance=22px) passes matching quality
        # and must skip anti-spoof, still confirming unknown without false-spoofing
        proc.anti_spoof_min_eye_distance = 22.0
        proc.min_unknown_votes = 2
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (
            sharp_face(),
            landmarks_for([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, 50.0, 50.0]),  # eyes = 18.75px
        )
        far_statuses = [run(proc, [box_at(300, size=50)], 1.0 + 0.2 * k)[0]["status"] for k in range(3)]
        assert far_statuses == ["verifying", "unknown", "unknown"]
        proc.anti_spoof.real_scores.assert_not_called()

    def test_clear_close_face_still_undergoes_anti_spoof(self, proc, deps):
        proc.anti_spoof = FakeSpoof(0.03)
        proc.anti_spoof_min_eye_distance = 22.0
        proc.spoof_min_frames = 2
        deps.search_ams.side_effect = lambda e, org=None: [emp(score=0.9)] * len(e)
        # size=120 -> eyes = 36px >= 22px
        r1 = run(proc, [box_at(300, size=120)], 0.0)[0]
        r2 = run(proc, [box_at(300, size=120)], 0.2)[0]
        assert r1["status"] == "verifying"
        assert r2["status"] == "spoof"
        deps.record_attendance_event.assert_not_called()

    def test_unknown_confirmed_in_two_frames_while_known_requires_three(self, deps):
        p = FaceProcessor()
        p.embedder = MagicMock()
        p.embedder.get_embeddings.side_effect = lambda faces: np.zeros((len(faces), 512), dtype=np.float32)
        p.aligner = MagicMock()
        p.aligner.align_with_landmarks.side_effect = lambda image, box: (
            sharp_face(),
            landmarks_for([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, box[2] - box[0], box[3] - box[1]]),
        )
        p.events = EventGate(min_hits=1, window=3, cooldown=30)
        p.anti_spoof = FakeSpoof(0.97)
        p.snapshot_hold = 0

        # Unknown visitor confirmed in 2 frames (TRACK_MIN_UNKNOWN_VOTES=2)
        u1 = run(p, [box_at(200, size=100)], 0.0)[0]
        u2 = run(p, [box_at(200, size=100)], 0.2)[0]
        assert u1["status"] == "verifying"
        assert u2["status"] == "unknown"

        # Known employee (weak score < strong_score 0.55) still requires TRACK_MIN_VOTES=3
        deps.search_ams.side_effect = lambda e, org=None: [emp("emp-k", score=0.48)] * len(e)
        k1 = run(p, [box_at(600, size=100)], 0.0)[0]
        k2 = run(p, [box_at(600, size=100)], 0.2)[0]
        k3 = run(p, [box_at(600, size=100)], 0.4)[0]
        assert [k1["status"], k2["status"], k3["status"]] == ["verifying", "verifying", "recognized"]

    def test_tracker_continuity_across_large_size_jump(self):
        tracker = FaceTracker()  # default max_size_ratio=2.8
        t1 = tracker.update("cam", TS, [(100, 100, 140, 140)])[0]       # width 40
        t2 = tracker.update("cam", TS + 0.5, [(100, 100, 200, 200)])[0]  # width 100 (2.5x <= 2.8)
        t3 = tracker.update("cam", TS + 1.0, [(100, 100, 400, 400)])[0]  # width 300 (3.0x > 2.8)
        assert t1 is t2
        assert t3 is not t2

    def test_separate_unknown_and_known_cooldowns(self, proc, deps):
        proc.events = EventGate(min_hits=1, window=3, cooldown=30)
        proc.unknown_cooldown = 10.0
        proc.min_unknown_votes = 2
        proc.spoof_min_frames = 2

        # Trigger first unknown alert at t=0.2
        run(proc, [box_at(200, size=100)], 0.0)
        run(proc, [box_at(200, size=100)], 0.2)
        assert deps.record_visitor_alert.call_count == 1

        # New unknown track at t=11s (> 10s unknown_cooldown, < 30s known cooldown) fires again
        run(proc, [box_at(500, size=100)], 11.0)
        run(proc, [box_at(500, size=100)], 11.2)
        assert deps.record_visitor_alert.call_count == 2

        # Known employee keeps 30s cooldown
        deps.search_ams.side_effect = lambda e, org=None: [emp("emp-cd", score=0.8)] * len(e)
        for k in range(3):
            run(proc, [box_at(800, size=100)], 0.2 * k)
        assert deps.record_attendance_event.call_count == 1
        for k in range(3):
            run(proc, [box_at(800, size=100)], 15.0 + 0.2 * k)
        assert deps.record_attendance_event.call_count == 1

    def test_missing_and_extreme_closeup_faces_handled_safely(self, proc, deps):
        # Missing landmarks (e.g. extreme close-up clipping face) -> no_face, no crash
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (None, None)
        res = run(proc, [[640, 360, 700, 700]], 0.0)
        assert res[0]["status"] == "no_face"
        # Anti-spoof crop shrinks scale automatically when face nearly fills frame
        crop = liveness_crop(IMAGE, (100, 20, 600, 700), scale=2.7)
        assert crop is not None and crop.shape == (80, 80, 3)


class TestBodyContinuity:
    def _scene_with_shirt(self, color_bgr, cx=300, cy=150):
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        # Draw a distinct torso/lower-body block below the face at (cx, cy, 80, 80)
        frame[cy + 40:cy + 360, cx - 120:cx + 120] = color_bgr
        return frame

    def test_recent_bodies_matches_similar_attire_and_rejects_ambiguous(self):
        from core.recent_bodies import RecentBodies, extract_body_signature

        red_frame = self._scene_with_shirt((20, 20, 220), cx=300, cy=150)
        blue_frame = self._scene_with_shirt((220, 40, 20), cx=600, cy=150)
        v_red = extract_body_signature(red_frame, [300, 150, 80, 80])
        v_blue = extract_body_signature(blue_frame, [600, 150, 80, 80])
        assert v_red is not None and v_red.shape == (144,)

        mem = RecentBodies(ttl_seconds=900, max_per_person=10, threshold=0.82, margin=0.06)
        mem.add("org-1", ("employee", "emp1"), v_red, TS)
        assert mem.match("org-1", v_red, TS + 10)[0] == ("employee", "emp1")
        assert mem.match("org-1", v_blue, TS + 10) is None
        assert mem.match("org-2", v_red, TS + 10) is None
        assert mem.match("org-1", v_red, TS + 901) is None

        # Re-add emp1 before testing ambiguity (the t+901 check above expired emp1)
        mem.add("org-1", ("employee", "emp1"), v_red, TS + 902)
        mem.add("org-1", ("employee", "emp2"), v_red, TS + 905)
        assert mem.match("org-1", v_red, TS + 910) is None

    def test_confirmed_employee_reidentified_by_body_when_face_turns(self, proc, deps):
        from core.recent_bodies import RecentBodies

        proc.recent.ttl = 0  # isolate body continuity path
        proc.recent_bodies = RecentBodies(ttl_seconds=900, max_per_person=10, threshold=0.82, margin=0.06)
        proc.embedder.get_embeddings.side_effect = embeds(PERSON)
        deps.search_ams.side_effect = lambda e, org=None: [emp("emp1", score=0.85)] * len(e)

        red_scene = self._scene_with_shirt((20, 20, 220), cx=300, cy=150)
        meta1 = lambda t: {**frame_meta({}, f"AMS_A_01_entry_{TS + t}"), "camera_key": "cam-1",
                           "camera_id": "cam-1", "organization_id": "org-1", "direction": "CHECK_IN"}
        for k in range(3):
            proc.process_faces("img", red_scene, [[300, 150, 80, 80]], meta1(0.2 * k))
        assert proc.recent_bodies.size("org-1") == 3

        # Later track: person re-enters wearing same shirt, face turned sideways (quality.ok=False)
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (
            sharp_face(),
            landmarks_for([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, box[2] - box[0], box[3] - box[1]], yaw_shift=0.7),
        )
        # (walking: a box that has not moved could be a plant, and gets no clothing match)
        for k in range(4):
            later_scene = self._scene_with_shirt((20, 20, 220), cx=600 + 40 * k, cy=150)
            res = proc.process_faces("img2", later_scene, [[600 + 40 * k, 150, 80, 80]], meta1(10.0 + 0.2 * k))
        assert res[0]["status"] == "recognized"
        assert res[0]["employee_id"] == "emp1"

        # Even if they turn full side-profile (no landmarks at all), a new track still holds identity by body
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (None, None)
        for k in range(4):
            profile_scene = self._scene_with_shirt((20, 20, 220), cx=850 + 40 * k, cy=150)
            res_p = proc.process_faces("img3", profile_scene, [[850 + 40 * k, 150, 80, 80]], meta1(20.0 + 0.2 * k))
        assert res_p[0]["status"] == "recognized"
        assert res_p[0]["employee_id"] == "emp1"

    def test_spoof_track_body_is_never_remembered(self, proc, deps):
        from core.recent_bodies import RecentBodies

        proc.recent_bodies = RecentBodies(ttl_seconds=900, max_per_person=10, threshold=0.82, margin=0.06)
        proc.anti_spoof = FakeSpoof(0.03)
        proc.embedder.get_embeddings.side_effect = embeds(PERSON)
        deps.search_ams.side_effect = lambda e, org=None: [emp("emp1", score=0.9)] * len(e)
        red_scene = self._scene_with_shirt((20, 20, 220), cx=300, cy=150)
        meta1 = {**frame_meta({}, f"AMS_A_01_entry_{TS}"), "camera_key": "cam-1",
                 "camera_id": "cam-1", "organization_id": "org-1", "direction": "CHECK_IN"}
        for k in range(4):
            proc.process_faces("img", red_scene, [[300, 150, 80, 80]], {**meta1, "timestamp": TS + 0.2 * k})
        assert proc.recent_bodies.size("org-1") == 0

    def test_confirmed_track_skips_redundant_face_recognition_for_three_seconds(self, proc, deps):
        proc.recognized_skip_seconds = 3.0
        proc.embedder.get_embeddings.side_effect = embeds(PERSON)
        deps.search_ams.side_effect = lambda e, org=None: [emp("emp1", score=0.85)] * len(e)

        # First 3 frames confirm emp1 (3 embedder calls)
        for k in range(3):
            res = run(proc, [box_at(300, size=100)], 0.2 * k)
        assert res[0]["status"] == "recognized"
        calls_at_confirm = proc.embedder.get_embeddings.call_count
        assert calls_at_confirm == 3

        # Next frames within 3s (t=0.6..2.8s) keep returning recognized WITHOUT re-running embedder/aligner
        for k in range(3, 12):
            res = run(proc, [box_at(300, size=100)], 0.2 * k)
            assert res[0]["status"] == "recognized"
            assert res[0]["employee_id"] == "emp1"
        assert proc.embedder.get_embeddings.call_count == calls_at_confirm

        # After 3.0s (t=3.5s >= 0.4 + 3.0), verification runs once again
        res = run(proc, [box_at(300, size=100)], 3.5)
        assert res[0]["status"] == "recognized"
        assert proc.embedder.get_embeddings.call_count == calls_at_confirm + 1

    def test_out_of_order_older_frame_does_not_move_track_box_backward(self):
        tracker = FaceTracker(max_age=3.0)
        t1 = tracker.update("cam-1", 10.2, [(200, 100, 280, 180)])[0]
        assert t1.box == (200, 100, 280, 180)
        # An older frame (ts=10.0) from another detector replica arrives late
        t2 = tracker.update("cam-1", 10.0, [(160, 100, 240, 180)])[0]
        assert t2 is t1
        assert t1.box == (200, 100, 280, 180)
        assert t1.last_seen == 10.2

    def test_back_turned_person_keeps_track_and_live_box_without_face(self, proc, deps):
        proc.embedder.get_embeddings.side_effect = embeds(PERSON)
        deps.search_ams.side_effect = lambda e, org=None: [emp("emp1", score=0.85)] * len(e)

        img = np.zeros((480, 640, 3), dtype=np.uint8)
        img[160:280, 240:360] = (180, 40, 20)   # shirt
        img[280:430, 240:360] = (25, 25, 25)    # pants
        pbox = [220, 60, 380, 440]

        # 1. Confirm emp1 with face + person_bboxes
        for k in range(3):
            meta = {"camera_key": "cam-1", "camera_id": "cam-1", "project_name": "AMS",
                    "direction": "CHECK_IN", "organization_id": "org-1",
                    "timestamp": 0.2 * k, "person_bboxes": [pbox]}
            res = proc.process_faces(f"f{k}", img, [[300, 110, 90, 90]], meta)
        assert res[0]["status"] == "recognized"
        orig_track_id = res[0]["track_id"]

        # 2. Person turns 180 degrees away: NO face detected (bboxes=[]), only person_bboxes
        meta_back = {"camera_key": "cam-1", "camera_id": "cam-1", "project_name": "AMS",
                     "direction": "CHECK_IN", "organization_id": "org-1",
                     "timestamp": 0.8, "person_bboxes": [pbox]}
        res_back = proc.process_faces("f3", img, [], meta_back)
        assert res_back == []
        live_bodies = meta_back.get("_live_body_results", [])
        assert len(live_bodies) == 1
        assert live_bodies[0]["track_id"] == orig_track_id
        assert live_bodies[0]["status"] == "known"
        assert live_bodies[0]["person_id"] == "emp1"

        # 3. New track 10s later with back turned: RecentBodies still re-identifies emp1
        for k in range(2):
            meta_later = {"camera_key": "cam-1", "camera_id": "cam-1", "project_name": "AMS",
                          "direction": "CHECK_IN", "organization_id": "org-1",
                          "timestamp": 10.0 + 0.2 * k, "person_bboxes": [pbox]}
            proc.process_faces(f"fl{k}", img, [], meta_later)
        live_later = meta_later.get("_live_body_results", [])
        assert len(live_later) == 1
        assert live_later[0]["status"] == "known"
        assert live_later[0]["person_id"] == "emp1"

    def test_plant_without_person_or_landmarks_never_matches_recent_body_or_shows_unknown(self, proc, deps):
        from core.recent_bodies import RecentBodies

        proc.recent_bodies = RecentBodies(ttl_seconds=900, max_per_person=10, threshold=0.92, margin=0.06)
        proc.embedder.get_embeddings.side_effect = embeds(PERSON)
        deps.search_ams.side_effect = lambda e, org=None: [emp("sanjeeva", score=0.9)] * len(e)

        scene = self._scene_with_shirt((30, 120, 30), cx=300, cy=150)
        for k in range(3):
            meta = {"camera_key": "cam-1", "camera_id": "cam-1", "project_name": "AMS",
                    "direction": "CHECK_IN", "organization_id": "org-1",
                    "timestamp": TS + 0.2 * k, "person_bboxes": [[220, 60, 380, 440]]}
            proc.process_faces(f"s{k}", scene, [[300, 110, 80, 80]], meta)

        # Now a false face detection lands on a plant where person_bboxes is empty and SCRFD finds no landmarks
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (None, None)
        for k in range(4):
            meta_plant = {"camera_key": "cam-1", "camera_id": "cam-1", "project_name": "AMS",
                          "direction": "CHECK_IN", "organization_id": "org-1",
                          "timestamp": TS + 10.0 + 0.2 * k, "person_bboxes": []}
            res = proc.process_faces(f"p{k}", scene, [[300, 110, 80, 80]], meta_plant)
            assert res[0]["status"] == "no_face"
            assert res[0].get("not_a_face") is True

    def test_turned_away_person_does_not_trigger_false_spoof(self, proc, deps):
        proc.anti_spoof = FakeSpoof(0.05)  # would classify as spoof if invoked
        proc.anti_spoof_min_eye_distance = 22.0
        proc.anti_spoof_max_yaw = 0.35
        proc.spoof_min_frames = 2
        proc.quality_limits = {**LIMITS, "max_yaw": 0.60}
        # Face is turned sharply sideways (yaw=0.50 > anti_spoof_max_yaw=0.35)
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (
            sharp_face(),
            landmarks_for([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, 120.0, 120.0], yaw_shift=0.50),
        )
        for k in range(4):
            r = run(proc, [box_at(300, size=120)], 0.2 * k)[0]
            assert r["status"] != "spoof"
        deps.record_visitor_alert.assert_not_called()

    def test_stalled_verifying_track_resolves_after_timeout(self, proc, deps):
        proc.verify_timeout = 2.0
        # 1 vote only, followed by blurred frames (not enough votes to confirm, nor unknown votes)
        deps.search_ams.side_effect = lambda e, org=None: [emp("emp1", score=0.6)] * len(e)
        r0 = run(proc, [box_at(300, size=80)], 0.0)[0]
        assert r0["status"] == "verifying"

        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (
            blurred_face(),
            landmarks_for([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, 80.0, 80.0]),
        )
        # Blurred frames keep the track alive (gaps within the tracker's max age)
        for t in (0.6, 1.2, 1.8):
            run(proc, [box_at(300, size=80)], t)
        r_late = run(proc, [box_at(300, size=80)], 2.2)[0]
        assert r_late["status"] == "unknown"

    def test_body_only_track_keeps_same_id_when_face_reappears(self):
        tracker = FaceTracker(max_age=3.0)
        pbox = (200, 60, 380, 440)
        body_track = tracker.update_bodies("cam-1", TS, [pbox])[0]
        assert body_track.box is None
        face_track = tracker.update("cam-1", TS + 0.2, [(250, 80, 330, 160)])[0]
        assert face_track.id == body_track.id

    def test_unmatched_faceless_body_does_not_show_verifying_box(self, proc, deps):
        pbox = [520, 260, 635, 475]  # e.g., chair/plant false person detection or unidentified back
        for k in range(3):
            meta = {"camera_key": "cam-1", "camera_id": "cam-1", "project_name": "AMS",
                    "direction": "CHECK_IN", "organization_id": "org-1",
                    "timestamp": TS + 0.2 * k, "person_bboxes": [pbox]}
            proc.process_faces(f"u{k}", IMAGE, [], meta)
            assert "_live_body_results" not in meta


# ── objects mistaken for faces, clothing-only matches, stable tracks ────────────

class TestObjectsAndClothing:
    """Plants and objects the face detector fires on; strangers in a known person's clothes."""

    @staticmethod
    def _scene(color_bgr, cx, cy=150):
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame[cy + 40:cy + 360, cx - 120:cx + 120] = color_bgr
        return frame

    @staticmethod
    def _meta(t):
        return {**frame_meta({}, f"AMS_A_01_entry_{TS + t}"), "camera_key": "cam-1", "camera_id": "cam-1",
                "organization_id": "org-1", "direction": "CHECK_IN"}

    @staticmethod
    def _turn(proc, yaw):
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (
            sharp_face(),
            landmarks_for([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, box[2] - box[0], box[3] - box[1]],
                          yaw_shift=yaw),
        )

    def _confirm(self, proc, deps, who="ramesh", color=(20, 20, 220)):
        from core.recent_bodies import RecentBodies
        proc.min_unknown_votes, proc.spoof_min_frames = 2, 2        # production values
        proc.recent_bodies = RecentBodies(900, 15, 0.92, 0.06)       # production BODY_REID_*
        proc.embedder.get_embeddings.side_effect = embeds(PERSON)
        deps.search_ams.side_effect = lambda e, org=None: [emp(who, score=0.85)] * len(e)
        scene = self._scene(color, cx=300)
        for k in range(4):   # walking in: the face moves
            r = proc.process_faces("r", scene, [[300 + 40 * k, 150, 80, 80]], self._meta(0.2 * k))
        assert r[0]["status"] == "recognized" and r[0]["employee_id"] == who
        assert proc.recent_bodies.size("org-1") > 0
        deps.record_attendance_event.reset_mock()
        deps.record_visitor_alert.reset_mock()

    def test_still_object_is_hidden_never_unknown_and_its_spot_remembered(self, proc, deps):
        proc.min_unknown_votes = 2
        proc.anti_spoof_min_eye_distance = 1000   # objects are too small / odd for liveness
        statuses_seen = []
        for k in range(20):   # 4 s of a plant giving "faces" that match nobody
            r = run(proc, [box_at(900, size=80)], 0.2 * k)[0]
            statuses_seen.append(r["status"])
            assert r["status"] != "unknown"
        assert r.get("not_a_face") is True
        deps.record_visitor_alert.assert_not_called()
        # Detection flickers off for 5 s; the next one in the same spot is hidden at once
        r = run(proc, [box_at(902, size=78)], 9.0)[0]
        assert r.get("not_a_face") is True

    def test_plant_never_takes_the_name_of_someone_in_the_same_colour(self, proc, deps):
        self._confirm(proc, deps, who="sanjeeva", color=(30, 120, 30))
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (None, None)  # no face landmarks
        plant = self._scene((30, 120, 30), cx=900)
        for k in range(25):
            r = proc.process_faces("p", plant, [[900, 150, 80, 80]], self._meta(60.0 + 0.2 * k))
            assert r[0].get("employee_id") != "sanjeeva"
        assert r[0].get("not_a_face") is True
        deps.record_attendance_event.assert_not_called()

    def test_stranger_in_same_shirt_stays_unknown_after_turning_away(self, proc, deps):
        self._confirm(proc, deps)
        proc.embedder.get_embeddings.side_effect = embeds(STRANGER)
        deps.search_ams.side_effect = lambda e, org=None: [None] * len(e)
        scene = self._scene((20, 20, 220), cx=700)
        for k in range(3):    # clear face, matches nobody
            r = proc.process_faces("s", scene, [[700 + 30 * k, 150, 80, 80]], self._meta(60.0 + 0.2 * k))
        assert r[0]["status"] == "unknown"
        self._turn(proc, 0.7)  # turns sideways on the same track
        for k in range(3, 8):
            r = proc.process_faces("s", scene, [[700 + 30 * k, 150, 80, 80]], self._meta(60.0 + 0.2 * k))
            assert r[0].get("employee_id") != "ramesh"
        assert not any(c.kwargs.get("employee_id") == "ramesh"
                       for c in deps.record_attendance_event.call_args_list)

    def test_clothing_only_match_is_shown_but_never_logged(self, proc, deps):
        self._confirm(proc, deps)
        self._turn(proc, 0.7)  # never shows a usable face
        scene = self._scene((20, 20, 220), cx=700)
        for k in range(4):
            r = proc.process_faces("b", scene, [[700 + 30 * k, 150, 80, 80]], self._meta(60.0 + 0.2 * k))
        assert r[0]["status"] == "recognized" and r[0]["employee_id"] == "ramesh"
        assert r[0].get("body_only") is True
        deps.record_attendance_event.assert_not_called()

    def test_distant_person_keeps_one_track_and_a_visible_box(self, proc, deps):
        ids, faces = set(), []
        from core.live_view import build_faces
        for k in range(6):    # face 24 px: below MIN_FACE_SIZE, walking
            bbox = [300 + 30 * k, 200, 24, 26]
            r = run(proc, [bbox], 0.2 * k)[0]
            ids.add(r.get("track_id"))
            faces = build_faces([bbox], [r])
        assert len(ids) == 1 and None not in ids
        assert faces and faces[0]["status"] in ("verifying", "unknown")

    def test_still_stranger_checked_live_is_unknown_and_not_hidden_later(self, proc, deps):
        proc.min_unknown_votes, proc.spoof_min_frames = 2, 2
        for k in range(25):   # standing still at the desk for 5 s, clear live face, no match
            r = run(proc, [box_at(500)], 0.2 * k)[0]
        assert r["status"] == "unknown"
        assert deps.record_visitor_alert.called

    def test_unfinished_liveness_resolves_instead_of_verifying_forever(self, proc, deps):
        proc.spoof_min_frames = 3
        proc.anti_spoof = FakeSpoof(0.3)   # one doubtful liveness frame, then the face turns
        deps.search_ams.side_effect = lambda e, org=None: [emp("emp1", score=0.85)] * len(e)
        run(proc, [box_at(300)], 0.0)
        proc.anti_spoof_max_yaw = 0.1
        self._turn(proc, 0.3)              # still matchable, no longer eligible for liveness
        for k in range(1, 15):
            r = run(proc, [box_at(300 + 30 * k)], 0.2 * k)[0]
        assert r["status"] != "verifying"
        deps.record_attendance_event.assert_not_called()

    def test_confirmed_person_keeps_named_box_for_track_life_after_turning_away(self, proc, deps):
        proc.tracker.max_age = 3.0     # production TRACK_MAX_AGE_SECONDS
        self._confirm(proc, deps)      # Ramesh walks in, face-confirmed, live
        last_box = None
        for t in (1.0, 2.0, 2.9):      # back to the camera: no face, no person detector (CPU mode)
            meta = self._meta(0.6 + t)
            assert proc.process_faces("back", self._scene((20, 20, 220), cx=300), [], meta) == []
            held = meta.get("_live_body_results", [])
            assert len(held) == 1 and held[0]["person_id"] == "ramesh" and held[0]["held"] is True
            assert held[0]["event"] is False
            if last_box is not None:
                assert held[0]["box"] == last_box   # follows the last motion for 1 s, then stays put
            if t >= 2.0:
                last_box = held[0]["box"]
        meta = self._meta(0.6 + 3.2)   # track expired (3 s): box gone
        proc.process_faces("back", self._scene((20, 20, 220), cx=300), [], meta)
        assert "_live_body_results" not in meta
        deps.record_attendance_event.assert_not_called()

    def test_stranger_is_not_held_after_face_lost(self, proc, deps):
        proc.min_unknown_votes, proc.spoof_min_frames = 2, 2
        for k in range(4):
            r = run(proc, [box_at(300 + 40 * k)], 0.2 * k)[0]
        assert r["status"] == "unknown"
        meta = {**frame_meta({}, f"AMS_A_01_entry_{TS + 1.5}"), "camera_key": "cam-1", "camera_id": "cam-1",
                "organization_id": "org-1", "direction": "CHECK_IN"}
        proc.process_faces("img", IMAGE, [], meta)
        assert "_live_body_results" not in meta


# ── someone else steps into a recognised person's spot ───────────────────────

class TestTrackHandover:
    """A recognised person's track must not keep their name when other people walk through
    it: each newcomer would otherwise get an attendance event in that name."""

    @staticmethod
    def _faces(deps, who):
        def search(e, org=None):
            return [emp(who["id"], score=who.get("score", 0.8)) if who["id"] else None for _ in e]
        deps.search_ams.side_effect = search

    def test_stranger_in_the_same_spot_gets_a_new_track_and_no_event(self, proc, deps):
        who = {"id": "emp1"}
        self._faces(deps, who)
        first = [run(proc, [box_at(300 + 20 * k)], 0.2 * k)[0] for k in range(4)]
        assert first[-1]["status"] == "recognized" and deps.record_attendance_event.call_count == 1
        who["id"] = None  # he leaves; a stranger steps into the spot a moment later
        out = [run(proc, [box_at(380 + (k % 5) * 10)], 1.0 + 0.2 * k)[0] for k in range(200)]  # 40 s
        assert deps.record_attendance_event.call_count == 1  # only his own check-in
        assert out[-1]["status"] == "unknown"
        assert out[-1]["track_id"] != first[-1]["track_id"]
        # checked again within the skip window (3 s), then no longer shown under his name
        assert all(r.get("employee_id") != "emp1" for r in out[20:])

    def test_carried_name_never_records_after_cooldown(self, proc, deps):
        who = {"id": "emp1"}
        self._faces(deps, who)
        for k in range(4):
            run(proc, [box_at(300)], 0.2 * k)
        # face lost (turned / blurred) for 40 s: the name stays on screen but records nothing
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (None, None)
        out = [run(proc, [box_at(300 + (k % 4) * 10)], 1.0 + 0.2 * k)[0] for k in range(200)]
        assert out[-1]["status"] == "recognized" and out[-1].get("no_event")
        assert deps.record_attendance_event.call_count == 1

    def test_one_poor_frame_of_the_same_person_keeps_the_track(self, proc, deps):
        who = {"id": "emp1"}
        self._faces(deps, who)
        a = [run(proc, [box_at(300 + (k % 4) * 10)], 0.2 * k)[0] for k in range(19)][-1]
        who["id"] = None
        b = run(proc, [box_at(350)], 3.8)[0]  # past the skip window: matches nobody once
        who["id"] = "emp1"
        c = run(proc, [box_at(360)], 4.0)[0]
        assert a["track_id"] == b["track_id"] == c["track_id"]
        assert c["status"] == "recognized" and c["employee_id"] == "emp1"

    def test_weak_match_to_the_same_person_is_not_a_contradiction(self, proc, deps):
        who = {"id": "emp1"}
        self._faces(deps, who)
        a = [run(proc, [box_at(300 + (k % 4) * 10)], 0.2 * k)[0] for k in range(19)][-1]
        who["score"] = 0.41  # below MATCH_THRESHOLD, still him at the top
        out = [run(proc, [box_at(340 + (k % 3) * 10)], 3.8 + 0.2 * k)[0] for k in range(10)]
        assert {r["track_id"] for r in out} == {a["track_id"]}
        assert out[-1]["employee_id"] == "emp1"

    def test_score_is_the_faces_own(self, proc, deps):
        scores = iter([0.9, 0.8, 0.62])
        deps.search_ams.side_effect = lambda e, org=None: [emp(score=next(scores)) for _ in e]
        for k in range(3):
            run(proc, [box_at(300 + 30 * k)], 0.2 * k)
        assert deps.record_attendance_event.call_args.kwargs["confidence"] == pytest.approx(0.62)

    def test_snapshot_only_from_faces_that_matched_the_person(self, proc, deps):
        now = [1000.0]
        proc.clock = lambda: now[0]
        proc.snapshot_hold = 3.0
        who = {"id": "emp1"}
        self._faces(deps, who)
        for k in range(19):
            run(proc, [box_at(400 + (k % 4) * 10, 80)], 0.2 * k)
        who["id"] = None  # a bigger, sharper face that matches nobody joins the track once
        run(proc, [box_at(400, 160)], 3.8)
        now[0] += 5
        proc.flush_events()
        kwargs = deps.record_attendance_event.call_args.kwargs
        img = cv2.imdecode(np.frombuffer(base64.b64decode(kwargs["snapshot"]), np.uint8), cv2.IMREAD_COLOR)
        assert img.shape[1] == 240  # 3 x his 80 px face, not 3 x the stranger's 160 px face
