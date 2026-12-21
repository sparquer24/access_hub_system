"""Track-based recognition: re-check pacing, embedding fusion, one event per track, stats."""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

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
from core.face_tracker import FaceTracker, Track  # noqa: E402
from core.recent_faces import RecentFaces  # noqa: E402
from core.recognition_stats import RecognitionStats  # noqa: E402
from core.utils.image_id_utils import frame_meta  # noqa: E402

# Same scene helpers as test_face_recognizer_tracking.py (test modules are isolated, see conftest)
TS = 1717000000.0
IMAGE = np.random.default_rng(0).integers(0, 255, (720, 1280, 3), dtype=np.uint8)
FRONTAL = np.array([[85, 140], [115, 140], [100, 155], [88, 170], [112, 170]], dtype=np.float32)
LIMITS = dict(max_yaw=0.4, min_pitch=0.25, max_pitch=0.75, min_eye_distance=18, min_sharpness=20)


def sharp_face():
    return np.random.default_rng(1).integers(0, 255, (112, 112, 3), dtype=np.uint8)


def emp(employee_id="emp1", score=0.8, second=None):
    return {"match_found": True, "score": score, "second_score": second, "payload": {"employee_id": employee_id}}


def box_at(x, size=80):
    return [x, 200, size, int(size * 1.1)]


def landmarks_for(bbox):
    x, y, w, h = bbox
    return (FRONTAL - [100, 150]) * (w / 80.0) + [x, y]


def unit(v):
    return (v / np.linalg.norm(v)).astype(np.float32)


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
    p.snapshot_hold = 0
    p.recent = RecentFaces(ttl_seconds=900, max_per_person=20, threshold=0.5, margin=0.06)
    p.stats = RecognitionStats(0)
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


_rng = np.random.default_rng(42)
PERSON = unit(_rng.normal(size=512))
OTHER = unit(_rng.normal(size=512))


def view(cos, seed):
    """A face embedding with cosine `cos` to PERSON; its noise is independent per seed."""
    noise = np.random.default_rng(seed).normal(size=512)
    noise = unit(noise - PERSON * float(PERSON @ noise))
    return unit(cos * PERSON + (1 - cos * cos) ** 0.5 * noise)


class FakeQdrant:
    """Behaves like qdrant-api: a match only at score >= 0.45, second_score of another person."""

    def __init__(self, people, threshold=0.45):
        self.people = people  # person_id -> unit vector
        self.threshold = threshold
        self.queries = 0

    def __call__(self, embeddings, org=None):
        out = []
        for e in np.asarray(embeddings, dtype=np.float64):
            self.queries += 1
            n = np.linalg.norm(e)
            if n < 1e-9:
                out.append(None)
                continue
            scored = sorted(((float(v @ e / n), pid) for pid, v in self.people.items()), reverse=True)
            best, pid = scored[0]
            second = scored[1][0] if len(scored) > 1 else None
            out.append(emp(pid, score=best, second=second) if best >= self.threshold else None)
        return out


def feed(proc, vectors):
    """The embedder returns the next vector of `vectors` for each face it is given."""
    it = iter(vectors)
    proc.embedder.get_embeddings.side_effect = lambda faces: np.stack([next(it) for _ in faces])


# ── re-check pacing ───────────────────────────────────────────────────────────

class TestRecheckPacing:
    def test_decided_stranger_is_checked_every_few_seconds_not_every_frame(self, proc, deps):
        proc.unknown_recheck = 2.0
        out = [statuses(run(proc, [box_at(300)], 0.2 * k))[0] for k in range(4)]
        assert out[-1] == "unknown"
        aligned = proc.aligner.align_with_landmarks.call_count
        embedded = proc.embedder.get_embeddings.call_count
        # 1.2 s more of the same stranger standing still: still unknown, not aligned or embedded
        out = [statuses(run(proc, [box_at(300)], 0.8 + 0.2 * k))[0] for k in range(6)]
        assert out == ["unknown"] * 6
        assert proc.aligner.align_with_landmarks.call_count == aligned
        assert proc.embedder.get_embeddings.call_count == embedded
        assert proc.stats.snapshot()["skip_unknown"] == 6
        # 2 s after the last check: checked once again
        run(proc, [box_at(300)], 2.6)
        assert proc.aligner.align_with_landmarks.call_count == aligned + 1

    def test_stranger_coming_closer_is_checked_at_once(self, proc, deps):
        for k in range(4):
            run(proc, [box_at(300)], 0.2 * k)
        aligned = proc.aligner.align_with_landmarks.call_count
        run(proc, [box_at(300, size=110)], 0.8)  # 80 -> 110 px wide (>= 1.25x)
        assert proc.aligner.align_with_landmarks.call_count == aligned + 1

    def test_known_person_stepping_into_strangers_spot_is_recognised(self, proc, deps):
        for k in range(4):
            run(proc, [box_at(300)], 0.2 * k)
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        seen = [statuses(run(proc, [box_at(300)], 0.8 + 0.2 * k))[0] for k in range(25)]
        assert "recognized" in seen  # checked again every 2 s, so the employee is found
        deps.record_attendance_event.assert_called_once()

    def test_no_pacing_while_liveness_is_pending(self, proc, deps):
        proc.anti_spoof = FakeSpoof(0.97)
        proc.spoof_min_frames = 8
        for k in range(4):
            run(proc, [box_at(300)], 0.2 * k)
        aligned = proc.aligner.align_with_landmarks.call_count
        run(proc, [box_at(300)], 0.8)
        assert proc.aligner.align_with_landmarks.call_count == aligned + 1

    def test_face_too_small_to_judge_is_paced_after_verify_timeout(self, proc, deps):
        proc.verify_timeout = 2.0
        # eyes ~11 px: below MIN_EYE_DISTANCE, never a good face
        proc.aligner.align_with_landmarks.side_effect = lambda image, box: (
            sharp_face(), landmarks_for([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, 30.0, 30.0]))
        for k in range(10):
            run(proc, [box_at(300 + 3 * k, size=40)], 0.2 * k)  # 0 .. 1.8 s, slowly moving: checked
        assert proc.aligner.align_with_landmarks.call_count == 10
        for k in range(5):
            run(proc, [box_at(330 + 3 * k, size=40)], 2.0 + 0.2 * k)  # timed out: paced
        assert proc.aligner.align_with_landmarks.call_count == 10
        assert proc.stats.snapshot()["skip_unjudgeable"] == 5
        run(proc, [box_at(345, size=40)], 3.8)  # 2 s after the last check
        assert proc.aligner.align_with_landmarks.call_count == 11
        proc.embedder.get_embeddings.assert_not_called()

    def test_borderline_face_keeps_being_checked_and_is_reported(self, proc, deps):
        # A stranger's face hovering just under the eye-distance limit: now and then one frame
        # passes, so pacing the checks would lose the alert.
        proc.verify_timeout = 2.0

        def align(image, box):
            k = round(((box[0] + box[2]) / 2 - 300) / 4)  # frame number, from where the walker is
            # eyes ~19 px on every 11th frame (the first after the verify timeout), ~16 px (< 18) otherwise
            w = 50.0 if k % 11 == 10 else 43.0
            return sharp_face(), landmarks_for([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, w, w])
        proc.aligner.align_with_landmarks.side_effect = align
        out = [run(proc, [box_at(300 + 4 * k, size=60)], 0.3 * k)[0] for k in range(80)]  # slowly walking
        assert proc.stats.snapshot()["skip_unjudgeable"] == 0
        assert out[-1]["status"] == "unknown" and not out[-1].get("no_event")
        assert deps.record_visitor_alert.call_count == 1

    def test_pacing_off(self, proc, deps):
        proc.unknown_recheck = 0
        for k in range(10):
            run(proc, [box_at(300)], 0.2 * k)
        assert proc.aligner.align_with_landmarks.call_count == 10


# ── track embedding fusion ────────────────────────────────────────────────────

class TestFusion:
    def test_track_of_weak_faces_identified_by_fused_face(self, proc, deps):
        qdrant = FakeQdrant({"emp1": PERSON, "emp2": OTHER})
        deps.search_ams.side_effect = qdrant
        feed(proc, [view(0.42, s) for s in range(20)])  # every single face below 0.45
        seen = [run(proc, [box_at(300 + 20 * k)], 0.2 * k)[0] for k in range(4)]
        assert seen[2]["status"] == "recognized" and seen[2]["employee_id"] == "emp1"
        assert seen[2]["score"] >= 0.55  # the fused face's score
        kwargs = deps.record_attendance_event.call_args.kwargs
        assert kwargs["employee_id"] == "emp1" and kwargs["confidence"] >= 0.55
        stats = proc.stats.snapshot()
        assert stats["by_fusion"] == 1 and stats["confirmed"] == 1
        deps.record_visitor_alert.assert_not_called()

    def test_without_fusion_the_same_track_is_unknown(self, proc, deps):
        proc.fusion_enabled = False
        deps.search_ams.side_effect = FakeQdrant({"emp1": PERSON, "emp2": OTHER})
        feed(proc, [view(0.42, s) for s in range(20)])
        seen = [statuses(run(proc, [box_at(300 + 20 * k)], 0.2 * k))[0] for k in range(5)]
        assert "recognized" not in seen and seen[-1] == "unknown"

    def test_two_matches_and_fused_face_confirm(self, proc, deps):
        deps.search_ams.side_effect = FakeQdrant({"emp1": PERSON, "emp2": OTHER})
        feed(proc, [view(c, s) for s, c in enumerate([0.47, 0.43, 0.47, 0.47, 0.47])])
        seen = [statuses(run(proc, [box_at(300 + 20 * k)], 0.2 * k))[0] for k in range(3)]
        # votes alone: 2 matches (< 3) at 0.47 (< strong 0.55) would still be verifying
        assert seen == ["verifying", "verifying", "recognized"]

    def test_strangers_fused_face_matches_nobody(self, proc, deps):
        qdrant = FakeQdrant({"emp1": PERSON})
        deps.search_ams.side_effect = qdrant

        # Views of one stranger (cosine 0.7 to their own face), each a little like emp1
        face = np.random.default_rng(1000).normal(size=512)
        face = unit(face - PERSON * float(PERSON @ face) * 0.5)

        def stranger(s):
            v = around(face, 0.7, 1000 + s)
            return unit(v - PERSON * float(PERSON @ v) * 0.5)
        feed(proc, [stranger(s) for s in range(20)])
        seen = [statuses(run(proc, [box_at(300 + 20 * k)], 0.2 * k))[0] for k in range(5)]
        assert seen[-1] == "unknown"
        assert proc.stats.snapshot()["fused_hits"] == 0
        deps.record_attendance_event.assert_not_called()

    def test_ambiguous_fused_face_not_counted(self, proc, deps):
        twin = unit(PERSON + 0.02 * OTHER)  # a look-alike enrolled as emp2
        deps.search_ams.side_effect = FakeQdrant({"emp1": PERSON, "emp2": twin})
        feed(proc, [view(0.42, s) for s in range(20)])
        seen = [statuses(run(proc, [box_at(300 + 20 * k)], 0.2 * k))[0] for k in range(5)]
        assert "recognized" not in seen
        deps.record_attendance_event.assert_not_called()

    def test_fused_face_never_overrules_single_face_majority(self):
        t = Track(1, (0, 0, 10, 10), 0.0)
        for _ in range(3):
            t.vote(("employee", "emp2"), 0.5)
        t.fused = (("employee", "emp1"), 0.7, 5, 2)
        assert t.identity(4, 0.7, 2, 0.55) is None  # emp2 has 3 votes < 4, fused emp1 contradicted
        assert t._fused_identity(t.known_counts(), 0.7, 0.55) is None

    def test_fused_embedding_is_weighted_unit_mean(self):
        t = Track(1, (0, 0, 10, 10), 0.0, fusion_max=3)
        assert t.fused_embedding(1) is None
        t.add_fusion_face(np.array([2.0, 0.0]), 3.0)
        t.add_fusion_face(np.array([0.0, 5.0]), 1.0)
        assert t.fused_embedding(3) is None
        f = t.fused_embedding(2)
        assert abs(np.linalg.norm(f) - 1) < 1e-6 and f[0] > f[1] > 0  # weight 3 vs 1, lengths ignored
        for _ in range(3):
            t.add_fusion_face(np.array([0.0, 1.0]), 1.0)
        assert len(t.fusion) == 3 and t.fused_embedding(2)[0] == 0  # newest faces kept


# ── one event per identity per track ─────────────────────────────────────────

class TestEventOncePerTrack:
    def test_matched_visitor_stays_twelve_minutes_across_track_changes(self, proc, deps):
        meta = dict(camera_key='gate', camera_id='gate', organization_id='org', camera_floor='G')
        proc.snapshot_hold = 0
        for second in range(0, 721, 5):
            meta['timestamp'] = float(second)
            result = {'status': 'authorised', 'aadhar': 'visitor-id', 'bbox': [10, 10, 30, 30]}
            track = Track(second, (0, 0, 30, 30), float(second))
            proc._record_events('VMS', meta, [result], np.zeros((60, 60, 3), dtype=np.uint8), [track])
        deps.record_visitor_alert.assert_called_once()
        meta['timestamp'] = 755.0
        proc._record_events('VMS', meta, [result], None, [Track(755, (0, 0, 30, 30), 755.0)])
        assert deps.record_visitor_alert.call_count == 2

    def _stand(self, proc, seconds, start=0.0, x=300):
        for k in range(int(seconds / 0.3)):
            run(proc, [box_at(x)], start + 0.3 * k)

    def test_employee_standing_in_view_is_recorded_once(self, proc, deps):
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        self._stand(proc, 70)
        deps.record_attendance_event.assert_called_once()
        assert proc.stats.snapshot()["dup_blocked"] == 2  # the old behaviour: again at ~30 s and ~60 s

    def test_old_behaviour_when_switched_off(self, proc, deps):
        proc.event_once = False
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        self._stand(proc, 70)
        assert deps.record_attendance_event.call_count == 3
        assert len({c.kwargs["ts"] for c in deps.record_attendance_event.call_args_list}) == 1  # same arrival

    def test_stranger_standing_in_view_alerts_once(self, proc, deps):
        self._stand(proc, 35)
        assert deps.record_visitor_alert.call_count == 1

    def test_next_visit_is_a_new_track_and_recorded(self, proc, deps):
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        self._stand(proc, 3)
        self._stand(proc, 3, start=40.0)  # left (track closed after 3 s), came back 40 s later
        assert deps.record_attendance_event.call_count == 2

    def test_failed_send_is_recorded_again_later(self, proc, deps):
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        deps.record_attendance_event.side_effect = [RuntimeError("backend down"), None]
        self._stand(proc, 35)
        assert deps.record_attendance_event.call_count == 2  # retried after the cooldown


# ── another stranger stepping into a stranger's spot ─────────────────────────

def around(center, cos, seed):
    """A view of the person whose embedding is `center`: cosine `cos` to it."""
    noise = np.random.default_rng(seed).normal(size=512)
    noise = unit(noise - center * float(center @ noise))
    return unit(cos * center + (1 - cos * cos) ** 0.5 * noise)


STRANGER_A = unit(np.random.default_rng(501).normal(size=512))
STRANGER_B = unit(np.random.default_rng(502).normal(size=512))


class TestStrangerSwap:
    def test_second_stranger_in_same_spot_gets_own_track_and_alert(self, proc, deps):
        proc.unknown_cooldown = 10.0
        faces = [around(STRANGER_A, 0.7, s) for s in range(40)]
        feed(proc, faces + [around(STRANGER_B, 0.7, 100 + s) for s in range(40)])
        first = [run(proc, [box_at(300)], 0.3 * k)[0] for k in range(50)]  # A stands there 15 s
        assert first[-1]["status"] == "unknown"
        assert deps.record_visitor_alert.call_count == 1
        a_track = first[-1]["track_id"]
        # A leaves and B steps straight into the same spot (the box overlaps: same track)
        n_a = proc.embedder.get_embeddings.call_count
        feed(proc, [around(STRANGER_B, 0.7, 100 + s) for s in range(40)])
        later = [run(proc, [box_at(300)], 15.0 + 0.3 * k)[0] for k in range(20)]
        assert proc.embedder.get_embeddings.call_count > n_a
        assert later[-1]["track_id"] != a_track
        assert proc.stats.snapshot()["stranger_swaps"] == 1
        assert deps.record_visitor_alert.call_count == 2  # B reported with their own snapshot

    def test_same_stranger_with_varying_views_keeps_one_track(self, proc, deps):
        feed(proc, [around(STRANGER_A, 0.45, s) for s in range(80)])  # poor views, cosine ~0.2..0.45 to each other
        results = [run(proc, [box_at(300)], 0.3 * k)[0] for k in range(60)]
        assert len({r["track_id"] for r in results}) == 1
        assert proc.stats.snapshot()["stranger_swaps"] == 0
        assert deps.record_visitor_alert.call_count == 1

    def test_swap_check_off(self, proc, deps):
        proc.unknown_swap_similarity = 0
        feed(proc, [around(STRANGER_A, 0.7, s) for s in range(10)] + [around(STRANGER_B, 0.7, s) for s in range(60)])
        results = [run(proc, [box_at(300)], 0.3 * k)[0] for k in range(60)]
        assert len({r["track_id"] for r in results}) == 1


# ── stats ─────────────────────────────────────────────────────────────────────

class TestStats:
    def test_counts_and_log_line(self, proc, deps):
        deps.search_ams.side_effect = lambda e, org=None: [emp()] * len(e)
        for k in range(6):
            run(proc, [box_at(300 + 10 * k)], 0.2 * k)
        s = proc.stats.snapshot()
        assert s["frames"] == 6 and s["faces"] == 6
        assert s["confirmed"] == 1 and s["events"] == 1
        assert s["embedded"] + s["skip_confirmed"] == 6
        summary = RecognitionStats.summary(s)
        assert summary["confirm_frames"] == 3 and summary["embed_ms"] is not None

        now = [0.0]
        log = MagicMock()
        stats = RecognitionStats(60, log, clock=lambda: now[0])
        stats.add("frames")
        stats.maybe_log()
        log.info.assert_not_called()
        now[0] = 61
        stats.maybe_log()
        assert log.info.call_args.args[0].startswith("[STATS]")
