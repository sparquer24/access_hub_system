"""
Large crowds: many people walking together, crossing, hiding each other and turning away.
The real tracker / recognizer runs on synthetic scenes (tests/unit/crowd_sim.py) with fake
models that give each face a noisy embedding of its own person.
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

for _mod in ("services.arcface", "services.face_align", "services.db_client", "core.consumer"):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()
if isinstance(sys.modules.get("core.face_processor"), MagicMock):
    del sys.modules["core.face_processor"]

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)
_here = str(Path(__file__).parent)
if _here not in sys.path:
    sys.path.insert(0, _here)

import core.face_processor as fp_module  # noqa: E402
from core.event_gate import EventGate  # noqa: E402
from core.face_processor import FaceProcessor  # noqa: E402
from core.face_budget import FaceBudget  # noqa: E402
from core.face_tracker import FaceTracker, Track, head_fit  # noqa: E402
from core.recent_bodies import RecentBodies, body_view_blocked  # noqa: E402
from core.recent_faces import RecentFaces  # noqa: E402
from core.utils.image_id_utils import frame_meta  # noqa: E402
from crowd_sim import Person, simulate  # noqa: E402


class FakeSpoof:
    def real_scores(self, image, boxes):
        return [0.97] * len(boxes)


def make_proc():
    """A FaceProcessor with the production settings (docker-compose defaults)."""
    p = FaceProcessor()
    p.events = EventGate(min_hits=1, window=3, cooldown=30)
    p.tracker = FaceTracker(0.25, 1.75, 3.0, max_size_ratio=2.8)
    p.min_votes, p.min_agreement, p.min_unknown_votes = 3, 0.7, 2
    p.strong_votes, p.strong_score = 2, 0.55
    p.match_threshold, p.match_margin = 0.45, 0.06
    p.quality_limits = dict(max_yaw=0.6, min_pitch=0.15, max_pitch=0.85, min_eye_distance=15, min_sharpness=12)
    p.anti_spoof = FakeSpoof()
    p.spoof_threshold, p.spoof_min_frames = 0.6, 2
    p.snapshot_hold = 0
    p.recognized_skip_seconds = 3.0
    p.unknown_recheck = 3.0
    p.recent = RecentFaces(ttl_seconds=900, max_per_person=20, threshold=0.5, margin=0.06)
    p.recent_bodies = RecentBodies(900, 15, 0.92, 0.06)
    p.stats.log_seconds = 0
    # The budget measures real time per face; off here so results don't depend on machine load
    # (the fake models are fast anyway). _fixed_budget() sets a fixed one.
    p.budget.budget_ms = 0
    return p


# ── scenes ───────────────────────────────────────────────────────────────────

def walking_group(turned=()):
    """12 people in 3 rows of 4 walking toward the camera; the last two are strangers."""
    people, pid = [], 1
    for row, (y, size) in enumerate(((150, 55), (250, 62), (350, 70))):
        for col in range(4):
            x = 300 + 120 * col + 60 * row
            people.append(Person(pid, enrolled=pid <= 10, x=x, y=y, size=size, vy=35, growth=4, jitter=3,
                                 turned=turned if pid in (2, 5, 7, 10) else ()))
            pid += 1
    return people


@pytest.mark.parametrize('visitors', [False, True])
def test_twenty_faces_all_checked_and_recorded_under_a_tight_budget(visitors):
    people = [Person(i + 1, enrolled=True, x=140 + 185 * (i % 5), y=110 + 125 * (i // 5),
                     size=65, vy=18) for i in range(20)]
    proc = make_proc()
    proc.budget.limit = lambda: 1
    m = simulate(proc, fp_module, frame_meta, people, crowd_mode=True, seconds=2, noise=(0.01, 0.02),
                 visitors=visitors)
    assert m.max_aligned_per_frame == 20
    assert m.wrong_events == []
    assert sorted(m.events) == sorted(f'p{i}' for i in range(1, 21))


def test_twenty_unknown_tracks_have_distinct_events(monkeypatch):
    import numpy as np
    proc = make_proc()
    sender = MagicMock()
    monkeypatch.setattr(fp_module, 'record_visitor_alert', sender)
    meta = {**frame_meta({}, 'VMS_A_01_entry_100'), 'camera_id': 'c1', 'organization_id': 'org1'}
    tracks = [Track(i, (10, 20, 30, 40), 100) for i in range(20)]
    results = [{'status': 'unknown', 'bbox': [20, 30, 20, 20]} for _ in tracks]
    for _ in range(2):
        proc._record_events('VMS', meta, results, np.zeros((80, 90, 3), dtype=np.uint8), tracks)
    assert sender.call_count == 20
    assert len({call.kwargs['track_key'] for call in sender.call_args_list}) == 20


def test_moving_people_without_faces_get_one_photo_each_and_static_object_none(monkeypatch):
    import numpy as np
    import base64
    proc = make_proc()
    sender = MagicMock()
    monkeypatch.setattr(fp_module, 'record_visitor_alert', sender)
    attendance = MagicMock()
    monkeypatch.setattr(fp_module, 'record_attendance_event', attendance)
    image = np.zeros((300, 1000, 3), dtype=np.uint8)
    for t, shift, jitter in [(100, 0, 0), (100.5, 6, 2), (101, 12, -2), (102, 18, 0), (103, 18, 1)]:
        bodies = [[10 + i * 50, 50 + shift, 45 + i * 50, 230 + shift] for i in range(18)]
        bodies.append([920 + jitter, 50, 980 + jitter, 230])
        meta = {**frame_meta({}, f'AMS_A_01_entry_{t}'), 'camera_id': 'c1', 'organization_id': 'org1',
                'person_bboxes': bodies, 'person_evidence': True}
        proc.process_faces('frame', image, [], meta)
        live = meta.get('_live_body_results', [])
        assert [b['box'] for b in live] == (bodies[:-1] if t >= 102 else [])
        assert all(b['status'] == 'unverified' and b['person_id'] is None for b in live)
        if t < 102:
            sender.assert_not_called()
    sender.assert_not_called()
    proc.flush_events(force=True)
    assert sender.call_count == 18
    assert len({call.kwargs['track_key'] for call in sender.call_args_list}) == 18
    assert all(base64.b64decode(call.kwargs['snapshot']).startswith(b'\xff\xd8') for call in sender.call_args_list)
    assert not image.any()
    attendance.assert_not_called()


def crossing_groups():
    """Two groups of 5 cross each other in front of the camera; the nearer group hides the other."""
    people = []
    for k in range(5):
        people.append(Person(1 + k, enrolled=True, x=60 + 120 * k, y=300, size=70, vx=180, jitter=2))
        people.append(Person(6 + k, enrolled=k != 4, x=740 + 120 * k, y=335, size=74, vx=-180, jitter=2))
    return people


def milling_crowd(seed=0):
    """16 people standing close together (1.4 face widths apart) and shuffling about."""
    import numpy as np
    rng = np.random.default_rng(seed)
    people, pid = [], 1
    for row in range(4):
        for col in range(4):
            people.append(Person(pid, enrolled=pid % 5 != 0, x=420 + 85 * col + 40 * (row % 2), y=180 + 105 * row,
                                 size=60, vx=float(rng.uniform(-25, 25)), vy=float(rng.uniform(-15, 15)), jitter=4))
            pid += 1
    return people


SCENES = {
    "walking-5fps": dict(people=walking_group, fps=5, seconds=6, miss_rate=0.1),
    "walking-3fps": dict(people=walking_group, fps=3, seconds=6, miss_rate=0.1),
    "crossing-5fps": dict(people=crossing_groups, fps=5, seconds=6, miss_rate=0.05),
    "crossing-3fps": dict(people=crossing_groups, fps=3, seconds=6, miss_rate=0.05),
    "milling-5fps": dict(people=milling_crowd, seeded=True, fps=5, seconds=10, miss_rate=0.15),
    "milling-3fps": dict(people=milling_crowd, seeded=True, fps=3, seconds=10, miss_rate=0.15),
    "turning-5fps": dict(people=lambda: walking_group(turned=((2.0, 4.0),)), fps=5, seconds=6, miss_rate=0.05),
}


SEEDS = range(5)


def run_scene(name, seed, proc=None):
    cfg = dict(SCENES[name])
    people = cfg.pop("people")(seed) if cfg.pop("seeded", False) else cfg.pop("people")()
    return simulate(proc or make_proc(), fp_module, frame_meta, people, seed=seed, **cfg)


def totals(name):
    """The scene run with several seeds (detection misses, sway, embedding noise), summed up."""
    runs = [run_scene(name, seed) for seed in SEEDS]
    return dict(
        runs=runs,
        recognised=sum(len(m.recognised) for m in runs), enrolled=sum(len(m.enrolled) for m in runs),
        wrong_names=sum(m.wrong_name_frames for m in runs), faces=sum(m.faces for m in runs),
        wrong_events=[e for m in runs for e in m.wrong_events],
        dup_events=sum(len(m.events) - len(set(m.events)) for m in runs),
        mixed=sum(m.mixed_tracks for m in runs), tracks=sum(len(m.track_people) for m in runs),
        body_ok=sum(m.body_names for m in runs), body_wrong=sum(m.wrong_body_names for m in runs),
        slowest=max(max(m.first_recognised.values(), default=0) for m in runs),
    )


# Most a scene may get wrong, summed over SEEDS: share of faces shown with someone else's name,
# and share of named face-less bodies (turned away / hidden) that carry someone else's name.
# Set with headroom over the results of 2026-12-11. Over 15 seeds, before -> after the crowd work
# (wrong names on faces; named face-less bodies right/wrong):
#   walking 5fps   0 -> 0      bodies 261/133 -> 430/0
#   turning 5fps   14 -> 0     bodies 351/466 -> 845/0
#   crossing 5fps  64 -> 2     bodies 166/371 -> 273/6
#   crossing 3fps  184 -> 3    bodies 123/110 -> 59/8   (recognised 130/135 -> 135/135)
#   milling 5fps   121 -> 67   bodies 1123/677 -> 1678/172
#   milling 3fps   47 -> 38    bodies 596/407 -> 1009/77
LIMITS = {
    "walking-5fps": (0.0, 0.0),
    "walking-3fps": (0.0, 0.0),
    "turning-5fps": (0.0, 0.0),
    "crossing-5fps": (0.005, 0.05),
    "crossing-3fps": (0.01, None),   # too few named bodies at 3 fps for a share to mean much
    "milling-5fps": (0.012, 0.10),
    "milling-3fps": (0.015, 0.08),
}


@pytest.mark.parametrize("name", sorted(SCENES))
def test_crowd_scene(name):
    t = totals(name)
    print(f"\n[{name}] recognised={t['recognised']}/{t['enrolled']} wrong_names={t['wrong_names']}/{t['faces']} "
          f"wrong_events={len(t['wrong_events'])} dup_events={t['dup_events']} mixed={t['mixed']}/{t['tracks']} "
          f"body ok/wrong={t['body_ok']}/{t['body_wrong']} slowest={t['slowest']:.2f}s")
    # Never an attendance event in someone else's name, never twice for one person
    assert t["wrong_events"] == []
    assert t["dup_events"] == 0
    # Everyone enrolled is recognised, within a few seconds
    assert t["recognised"] == t["enrolled"]
    assert t["slowest"] <= 4.0
    max_names, max_bodies = LIMITS[name]
    assert t["wrong_names"] <= max_names * t["faces"]
    if max_bodies is not None:
        assert t["body_wrong"] <= max_bodies * max(1, t["body_ok"] + t["body_wrong"])


def _fixed_budget(faces_per_frame):
    """A processor whose face budget allows `faces_per_frame` faces (a CPU at ~250/n ms per face)."""
    p = make_proc()
    p.budget.budget_ms = 250.0
    p.budget.cost_ms = p.budget.budget_ms / faces_per_frame
    p.budget.min_faces = faces_per_frame
    p.budget.record = lambda faces, seconds: None
    return p


@pytest.mark.parametrize("name", ["walking-5fps", "crossing-5fps", "turning-5fps"])
def test_crowd_on_a_slow_cpu_checks_four_faces_per_frame_and_still_names_everyone(name):
    runs = [run_scene(name, seed, proc=_fixed_budget(4)) for seed in SEEDS]
    assert max(m.max_aligned_per_frame for m in runs) <= 4
    assert sum(len(m.recognised) for m in runs) == sum(len(m.enrolled) for m in runs)
    assert [e for m in runs for e in m.wrong_events] == []
    assert max(max(m.first_recognised.values()) for m in runs) <= 2.0


# ── the pieces ───────────────────────────────────────────────────────────────

TS = 1717000000.0


def xyxy(xc, yc, w, h=None):
    h = h or w * 1.1
    return (xc - w / 2, yc - h / 2, xc + w / 2, yc + h / 2)


class TestHeadFit:
    BODY = (400, 100, 560, 520)   # 160 x 420 person box

    def test_face_at_the_top_centre_fits(self):
        assert head_fit(xyxy(480, 150, 55), self.BODY) < 0.2

    def test_face_low_in_the_box_is_someone_in_front(self):
        assert head_fit(xyxy(480, 420, 55), self.BODY) is None

    def test_face_beside_the_box_does_not_fit(self):
        assert head_fit(xyxy(590, 150, 55), self.BODY) is None

    def test_face_size_must_suit_the_body(self):
        assert head_fit(xyxy(480, 110, 8, 9), self.BODY) is None      # a far face against a near body
        assert head_fit(xyxy(480, 150, 200), self.BODY) is None       # a near face against a far body

    def test_half_hidden_person_box_still_fits(self):
        # only head and shoulders visible in a crowd: the face is still ~0.7 face heights from the top
        assert head_fit(xyxy(480, 150, 55), (400, 100, 560, 260)) is not None


class TestPairing:
    def test_front_person_keeps_their_own_body_not_the_smaller_one_behind(self):
        behind_face, behind_body = xyxy(480, 150, 50), [400, 100, 560, 520]
        front_face, front_body = xyxy(490, 240, 70), [380, 180, 600, 700]
        # the front face lies inside the upper body of the person behind, whose box is smaller
        pairs = FaceProcessor._pair_faces_to_persons([front_face, behind_face], [behind_body, front_body])
        assert pairs == {0: 1, 1: 0}

    def test_each_body_goes_to_one_face(self):
        faces = [xyxy(480, 150, 55), xyxy(486, 152, 55)]   # duplicate detections of one head
        assert len(set(FaceProcessor._pair_faces_to_persons(faces, [[400, 100, 560, 520]]).values())) == 1


class TestBodyViewBlocked:
    BODY = (400, 100, 560, 520)
    FACE = xyxy(480, 150, 55)

    def test_someone_in_front_blocks_the_clothes(self):
        in_front_face = xyxy(470, 330, 60)
        assert body_view_blocked(self.BODY, self.FACE, [in_front_face], [])
        assert body_view_blocked(self.BODY, self.FACE, [], [[380, 260, 580, 700]])

    def test_people_behind_or_beside_do_not(self):
        behind_face, behind_body = xyxy(470, 90, 40), [420, 60, 540, 400]
        beside_face, beside_body = xyxy(640, 150, 55), [560, 100, 720, 520]
        assert not body_view_blocked(self.BODY, self.FACE, [behind_face, beside_face], [behind_body, beside_body])


class TestFaceBudget:
    def test_limit_follows_measured_cost(self):
        b = FaceBudget(250, 4)
        assert b.limit() == 5                    # 50 ms prior
        for _ in range(30):
            b.record(10, 0.05)                   # 5 ms per face (a GPU)
        assert b.limit() >= 40
        for _ in range(30):
            b.record(4, 0.4)                     # 100 ms per face
        assert b.limit() == 4                    # never below the minimum

    def test_off(self):
        assert FaceBudget(0, 4).limit() is None

    def test_undecided_and_longest_waiting_faces_first(self):
        p = make_proc()
        p.budget.budget_ms, p.budget.cost_ms, p.budget.min_faces = 250.0, 125.0, 2   # 2 faces per frame
        boxes = [xyxy(100 + 120 * k, 200, 60) for k in range(5)]
        tracks = p.tracker.update("cam", TS, boxes)
        for t in tracks[:2]:                                     # confirmed people: lowest priority
            for _ in range(3):
                t.vote(("employee", "e%d" % t.id), 0.8)
        tracks[2].last_checked_at = TS - 0.2                     # undecided, checked a moment ago
        tracks[3].last_checked_at = TS - 0.8                     # undecided, waiting longer
        chosen = p._within_budget(list(range(5)), tracks, boxes, TS + 0.2)
        assert chosen == [3, 4]                                  # tracks[4]: new face (counts as waiting 1 s)
        assert p.stats.snapshot()["deferred"] == 3


class TestCrowdedRecheck:
    def _confirmed(self, p, box):
        t = Track(1, box, TS)
        for _ in range(3):
            t.vote(("employee", "e1"), 0.8)
        for _ in range(2):
            t.add_liveness(0.97)
        t.linked_by_overlap, t.last_verified_at = True, TS
        return t

    def test_confirmed_face_next_to_others_is_checked_again_sooner(self):
        p = make_proc()
        box = xyxy(400, 200, 60)
        t = self._confirmed(p, box)
        assert p._can_skip_recognition(t, box, TS + 1.5, crowded=False)
        assert not p._can_skip_recognition(t, box, TS + 1.5, crowded=True)
        assert p._can_skip_recognition(t, box, TS + 0.5, crowded=True)

    def test_which_faces_are_crowded(self):
        p = make_proc()
        boxes = [xyxy(100, 200, 60), xyxy(200, 200, 60), xyxy(700, 200, 60), None]
        assert p._crowded(boxes) == {0, 1}


class TestClothingNeverConfirmsAFace:
    def test_one_weak_face_plus_clothing_is_not_a_face_confirmation(self):
        p = make_proc()
        t = Track(1, xyxy(400, 200, 60), TS)
        t.vote(("employee", "e1"), 0.47)                    # one face match, just over the threshold
        t.vote(("employee", "e1"), 0.95, from_face=False)   # the clothes of someone seen earlier
        for _ in range(2):
            t.add_liveness(0.97)
        args = (p.min_votes, p.min_agreement, p.strong_votes, p.strong_score)
        assert t.identity(*args) == ("employee", "e1")      # shown (clothing helps keep the name) ...
        assert t.identity(*args, face_only=True) is None    # ... but the faces alone confirm nobody
        result = p._track_result("AMS", t, [400, 200, 60, 66], None)
        assert result["status"] == "recognized" and result.get("no_event") and result.get("body_only")

    def test_faces_decide_even_when_clothing_disagrees(self):
        t = Track(1, xyxy(400, 200, 60), TS)
        for _ in range(2):
            t.vote(("employee", "e2"), 0.95, from_face=False)
        for _ in range(3):
            t.vote(("employee", "e1"), 0.8)
        assert t.identity(3, 0.7, 2, 0.55) == ("employee", "e1")


class TestCrowdTracking:
    def test_person_behind_does_not_take_the_track_of_the_one_who_left_the_spot(self):
        tracker = FaceTracker(0.25, 1.75, 3.0)
        a = b = None
        for k in range(4):   # A walks right, B walks left on a line just below
            a2, b2 = tracker.update("cam", TS + 0.2 * k, [xyxy(300 + 40 * k, 300, 70), xyxy(600 - 40 * k, 335, 70)])
            a, b = a or a2, b or b2
            assert (a2, b2) == (a, b)
        # A is hidden for a frame; B walks into the spot A had a frame ago
        (b2,) = tracker.update("cam", TS + 0.8, [xyxy(440, 335, 70)])
        assert b2 is b
        a2, b2 = tracker.update("cam", TS + 1.0, [xyxy(500, 300, 70), xyxy(400, 335, 70)])
        assert (a2, b2) == (a, b)

    def test_returning_face_rejoins_its_body_not_a_nearer_old_face(self):
        tracker = FaceTracker(0.25, 1.75, 3.0)
        a, n = tracker.update("cam", TS, [xyxy(400, 200, 60), xyxy(470, 300, 60)])
        a.body_box = (322, 150, 478, 620)
        tracker.update_bodies("cam", TS + 0.2, [(322, 170, 478, 640)])   # A turns away, body followed
        for k in range(2, 10):
            tracker.update_bodies("cam", TS + 0.2 * k, [(322, 150 + 10 * k, 478, 620 + 10 * k)])
        # A faces the camera again at the head of their body; N's old face box is nearer to it
        (back,) = tracker.update("cam", TS + 2.0, [xyxy(400, 290, 60)])
        assert back is a

    def test_turned_away_body_does_not_continue_a_neighbours_track(self):
        tracker = FaceTracker(0.25, 1.75, 3.0)
        (a,) = tracker.update_bodies("cam", TS, [(300, 100, 460, 520)])
        # one body width to the side, a frame later: someone else
        (other,) = tracker.update_bodies("cam", TS + 0.2, [(470, 100, 630, 520)])
        assert other is not a


class TestHeldBoxes:
    def _confirmed_walker(self, p, x0=400):
        tracks = None
        for k in range(4):
            box = xyxy(x0 + 40 * k, 200, 60)
            tracks = p.tracker.update("cam", TS + 0.2 * k, [box])
        t = tracks[0]
        for _ in range(3):
            t.vote(("employee", "e1"), 0.8)
        for _ in range(2):
            t.add_liveness(0.97)
        return t

    def _held(self, p, ts, face_boxes=(), shape=(720, 1280, 3)):
        import numpy as np
        meta = {"timestamp": ts, "camera_key": "cam"}
        p._hold_lost_people(meta, np.zeros(shape, dtype=np.uint8), [], set(), face_boxes=list(face_boxes))
        return meta.get("_live_body_results", [])

    def test_lost_face_keeps_its_named_box(self):
        p = make_proc()
        self._confirmed_walker(p)
        assert len(self._held(p, TS + 1.0)) == 1

    def test_not_drawn_on_the_face_now_in_front_of_them(self):
        p = make_proc()
        t = self._confirmed_walker(p)
        x = (t.box[0] + t.box[2]) / 2 + t.velocity[0] * 0.4
        assert self._held(p, TS + 1.0, [xyxy(x, 205, 62)]) == []

    def test_not_pinned_to_the_border_after_walking_out(self):
        p = make_proc()
        self._confirmed_walker(p, x0=1150)
        assert self._held(p, TS + 1.6) == []


class TestFaceSwapOnUndecidedTrack:
    def test_face_unlike_the_tracks_earlier_faces_starts_a_new_track(self):
        import numpy as np
        from types import SimpleNamespace
        p = make_proc()
        rng = np.random.default_rng(0)
        a, b = (v / np.linalg.norm(v) for v in rng.normal(size=(2, 512)).astype(np.float32))
        (t,) = p.tracker.update("cam", TS, [xyxy(400, 200, 60)])
        t.add_fusion_face(a, 1.0)
        t.add_fusion_face(a, 1.0)
        t.vote(("employee", "e1"), 0.5)        # undecided: one match so far
        tracks = [t]
        meta = {"timestamp": TS + 0.2, "camera_key": "cam"}
        similarity = float(t.fused_embedding(2) @ b)
        p._check_face_swap("AMS", meta, tracks, 0, similarity, b, SimpleNamespace(score=1.0))
        assert tracks[0] is not t and not tracks[0].votes
        assert p.stats.snapshot()["stranger_swaps"] == 1
        # the same person's face (similar) keeps the track
        tracks = [tracks[0]]
        before = tracks[0]
        before.add_fusion_face(b, 1.0)
        p._check_face_swap("AMS", meta, tracks, 0, 0.8, b, SimpleNamespace(score=1.0))
        assert tracks[0] is before

    def test_a_poor_view_of_the_person_the_track_matched_keeps_the_track(self):
        from types import SimpleNamespace
        p = make_proc()
        (t,) = p.tracker.update("cam", TS, [xyxy(400, 200, 60)])
        t.vote(("employee", "e1"), 0.5)
        tracks = [t]
        meta = {"timestamp": TS + 0.2, "camera_key": "cam"}
        p._check_face_swap("AMS", meta, tracks, 0, 0.1, None, SimpleNamespace(score=1.0), ("employee", "e1"))
        assert tracks[0] is t
