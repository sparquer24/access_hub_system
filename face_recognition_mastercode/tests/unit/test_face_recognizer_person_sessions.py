"""
Person tracking sessions (core/person_sessions.py), appearance (core/appearance.py) and the
alerts built on them in core/face_processor.py:

  * every person gets a session id, unique across cameras and restarts;
  * a person whose face is never usable gets exactly one "left without face" report, after
    their exit is confirmed; never while they are still in view, never for an object, a glimpse,
    a recognized or unknown person, or when the camera stopped sending frames;
  * a person hidden for a few seconds continues their session only if they look the same
    (shirt, pants, hair colours); someone else in the spot gets their own;
  * strangers get one alert each, keyed by their session, capped per camera;
  * failed session sends are retried, and repeats carry the same session id (the backend's
    unique key makes them one alert).
"""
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
from core import appearance as looks  # noqa: E402
from core.event_gate import EventGate  # noqa: E402
from core.face_processor import FaceProcessor  # noqa: E402
from core.face_tracker import FaceTracker  # noqa: E402
from core.person_sessions import PersonSessions, SessionIds  # noqa: E402
from core.recent_faces import RecentFaces  # noqa: E402
from core.utils.image_id_utils import frame_meta  # noqa: E402

TS = 1717000000.0
FRAME = 0.25  # 4 fps
FRONTAL = np.array([[85, 140], [115, 140], [100, 155], [88, 170], [112, 170]], dtype=np.float32)
LIMITS = dict(max_yaw=0.4, min_pitch=0.25, max_pitch=0.75, min_eye_distance=18, min_sharpness=20)

BLACK, WHITE = (20, 20, 20), (235, 235, 235)
BLUE, RED, GREEN, YELLOW = (200, 60, 30), (40, 40, 210), (40, 170, 40), (40, 210, 230)
SKIN, GREY_HAIR = (140, 170, 215), (150, 150, 150)
BACKGROUND = (90, 110, 100)


def sharp_face():
    return np.random.default_rng(1).integers(0, 255, (112, 112, 3), dtype=np.uint8)


def landmarks_for(bbox):
    x, y, w, h = bbox
    s = w / 80.0
    return (FRONTAL - [100, 150]) * s + [x, y]


class FakeSpoof:
    def real_scores(self, image, boxes):
        return [0.97] * len(boxes)


_BACKDROP = np.clip(np.full((720, 1280, 3), BACKGROUND, dtype=np.int16)
                    + np.random.default_rng(7).integers(-6, 6, (720, 1280, 3)), 0, 255).astype(np.uint8)


def scene(people=()):
    """Frame with people: each (x, shirt, pants, hair) is drawn as a 120 x 360 person at x."""
    frame = _BACKDROP.copy()
    boxes = []
    for x, shirt, pants, hair in people:
        x1, y1, w, h = int(x), 100, 120, 360
        frame[y1:y1 + 22, x1 + 30:x1 + 90] = hair          # hair
        frame[y1 + 22:y1 + 48, x1 + 35:x1 + 85] = SKIN     # face / neck
        frame[y1 + 48:y1 + 200, x1:x1 + w] = shirt         # shirt
        frame[y1 + 200:y1 + h, x1 + 10:x1 + w - 10] = pants  # pants
        boxes.append([x1, y1, x1 + w, y1 + h])
    return frame, boxes


def person(x, shirt=BLUE, pants=BLACK, hair=BLACK):
    return (x, shirt, pants, hair)


@pytest.fixture
def proc():
    p = FaceProcessor()
    p.embedder = MagicMock()
    p.embedder.get_embeddings.side_effect = lambda faces: np.ones((len(faces), 512), dtype=np.float32)
    p.aligner = MagicMock()
    p.aligner.align_with_landmarks.side_effect = lambda image, box: (
        sharp_face(), landmarks_for([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, box[2] - box[0], box[3] - box[1]]))
    p.events = EventGate(min_hits=1, window=3, cooldown=30)
    p.tracker = FaceTracker(max_age=3.0)
    p.min_votes, p.min_agreement, p.min_unknown_votes = 3, 0.7, 2
    p.match_threshold, p.match_margin = 0.45, 0.06
    p.quality_limits = dict(LIMITS)
    p.anti_spoof = FakeSpoof()
    p.spoof_threshold, p.spoof_min_frames = 0.6, 2
    p.snapshot_hold = 0
    p.recent = RecentFaces(ttl_seconds=0, max_per_person=20, threshold=0.5, margin=0.06)
    p.recent_bodies.ttl = 0  # clothing memory off: these tests are about sessions
    p.sessions = PersonSessions(track_max_age=3.0, exit_seconds=8.0, min_person_frames=3, min_person_seconds=1.0,
                                clock=lambda: p.clock(), ids=SessionIds(boot="BOOT1"))
    now = [1000.0]
    p.clock = lambda: now[0]
    p._now = now
    p.session_alert_cap = 10
    p.session_send_retries = 3
    return p


@pytest.fixture
def deps():
    with patch.object(fp_module, "search_qdrant_batch", side_effect=lambda e, org=None: [None] * len(e)) as sq, \
         patch.object(fp_module, "search_qdrant_batch_AMS", side_effect=lambda e, org=None: [None] * len(e)) as sq_ams, \
         patch.object(fp_module.qdrant_client, "last_error", return_value=None) as last_error, \
         patch.object(fp_module, "record_visitor_alert") as rva, \
         patch.object(fp_module, "record_attendance_event") as rae, \
         patch.object(fp_module, "record_presence_event") as rpe, \
         patch.object(fp_module, "record_person_session") as rps, \
         patch.object(fp_module, "SEARCH_ALL_PEOPLE", True):
        yield MagicMock(search=sq, search_ams=sq_ams, last_error=last_error, record_visitor_alert=rva,
                        record_attendance_event=rae, record_presence_event=rpe, record_person_session=rps)


def run(p, t, people=(), faces=None, camera="cam-1", person_boxes=True, project="AMS"):
    """One frame at TS + t: `people` drawn; faces = list of face bboxes [xc, yc, w, h] (None: no faces)."""
    p._now[0] = 1000.0 + t
    frame, boxes = scene(people)
    meta = {**frame_meta({}, f"{project}_A_01_entry_{TS + t}"), "camera_key": camera, "camera_id": camera,
            "organization_id": "org-1", "direction": "CHECK_IN", "camera_floor": "G"}
    if person_boxes:
        meta["person_bboxes"] = boxes
    return p.process_faces("img", frame, faces or [], meta)


def walk(p, start, stop, x0, dx, people_fn=None, faces_fn=None, **kw):
    """Frames from t=start to t<stop, a person at x0 + dx per frame."""
    k, t, out = 0, start, []
    while t < stop - 1e-9:
        x = x0 + dx * k
        people = people_fn(x) if people_fn else [person(x)]
        out.append(run(p, t, people, faces=faces_fn(x) if faces_fn else None, **kw))
        k += 1
        t = start + k * FRAME
    return out


def empty(p, start, stop, **kw):
    t = start
    while t < stop - 1e-9:
        run(p, t, [], **kw)
        t += FRAME


def reports(deps):
    return [c.args[0] for c in deps.record_person_session.call_args_list]


def face_at(x):
    """A face box on the drawn person's head (centre format)."""
    return [x + 60, 135, 50, 56]


# ── ids ──────────────────────────────────────────────────────────────────────

class TestSessionIds:
    def test_format_and_unique(self):
        ids = SessionIds(boot="ABC12")
        a, b = ids.new("3f2a9c1b-0000-0000"), ids.new("3f2a9c1b-0000-0000")
        assert a == "CAM3F2A9C1B-ABC12-P000001" and b.endswith("P000002")

    def test_restart_never_reuses_ids(self):
        first, second = SessionIds(), SessionIds()
        assert first.boot != second.boot
        assert first.new("cam") != second.new("cam")


# ── appearance ───────────────────────────────────────────────────────────────

class TestAppearance:
    def _look(self, shirt=BLUE, pants=BLACK, hair=BLACK, x=300, face=False):
        frame, boxes = scene([person(x, shirt, pants, hair)])
        fb = (x + 35, 122, x + 85, 148) if face else None
        return looks.describe(frame, person_box=boxes[0], face_box=fb)

    def test_same_person_moved_matches(self):
        verdict, score, parts = looks.same_person(self._look(x=300), self._look(x=520), 0.8, 0.6)
        assert verdict is True and score > 0.9
        assert set(parts) == {"hair", "shirt", "pants"}  # no skin: the face wasn't seen

    def test_other_shirt_or_pants_or_hair_differs(self):
        base = self._look()
        assert looks.same_person(base, self._look(shirt=RED), 0.8, 0.6)[0] is False
        assert looks.same_person(base, self._look(pants=WHITE), 0.8, 0.6)[0] is False
        assert looks.same_person(base, self._look(hair=YELLOW), 0.8, 0.6)[0] is False

    def test_colour_names(self):
        look = self._look(shirt=RED, pants=BLUE)
        assert look.colors["shirt"] == "red" and look.colors["pants"] == "blue"
        assert "shirt=red" in look.describe()

    def test_skin_only_compared_with_face_visible_both_times(self):
        with_face, back = self._look(face=True), self._look(face=False)
        assert "skin" in with_face.hists
        assert "skin" not in looks.part_scores(with_face, back)
        assert "skin" in looks.part_scores(with_face, self._look(face=True, x=500))

    def test_cut_off_by_frame_edge_is_not_described(self):
        frame, _ = scene([person(300)])
        assert looks.describe(frame, person_box=(1250, 100, 1370, 460)) is None


# ── no-face alert ────────────────────────────────────────────────────────────

class TestNoFaceAlert:
    def test_person_without_face_gets_one_alert_after_exit(self, proc, deps):
        walk(proc, 0, 3, 100, 40)                       # 12 frames, walking, never a face
        assert reports(deps) == []                      # still nobody alerted
        empty(proc, 3, 12)                              # gone; the camera keeps streaming
        sent = reports(deps)
        assert len(sent) == 1
        r = sent[0]
        assert r["outcome"] == "no_face" and r["raise_alert"] is True
        assert r["face_status"] == "never_detected" and r["exit_status"] == "confirmed"
        assert r["usable_faces"] == 0 and r["face_attempts"] == r["frames"] == 12
        assert r["session_id"].startswith("CAMCAM1-BOOT1-P")
        assert r["snapshot"] is not None and r["duration_seconds"] == pytest.approx(2.75)
        empty(proc, 12, 30)
        assert len(reports(deps)) == 1                  # never again
        deps.record_visitor_alert.assert_not_called()   # and never "unauthorized"

    def test_no_alert_while_still_in_view(self, proc, deps):
        walk(proc, 0, 60, 100, 2)                       # a minute in view, moving slowly
        assert reports(deps) == []

    def test_object_that_never_moves_is_not_a_person(self, proc, deps):
        walk(proc, 0, 5, 300, 0)                        # a coat stand the detector calls "person"
        empty(proc, 5, 15)
        r = reports(deps)
        assert len(r) == 1 and r[0]["outcome"] == "uncertain" and r[0]["reason"] == "not_moving"
        assert r[0]["raise_alert"] is False

    def test_glimpse_is_not_reported(self, proc, deps):
        walk(proc, 0, 0.5, 100, 40)                     # 2 frames
        empty(proc, 0.5, 12)
        assert reports(deps) == []

    def test_poor_faces_only_still_alerts(self, proc, deps):
        # a face box on them every frame, always too small to judge
        walk(proc, 0, 3, 100, 40, faces_fn=lambda x: [[x + 60, 135, 20, 22]])
        empty(proc, 3, 12)
        r = [s for s in reports(deps) if s["raise_alert"]]
        assert len(r) == 1 and r[0]["face_status"] == "poor_quality_only" and r[0]["faces_detected"] > 0

    def test_face_found_later_means_no_no_face_alert(self, proc, deps):
        walk(proc, 0, 2, 100, 40)                                         # back turned
        walk(proc, 2, 4, 420, 40, faces_fn=lambda x: [face_at(x)])        # turns: clear face, stranger
        empty(proc, 4, 14)
        outcomes = [r["outcome"] for r in reports(deps)]
        assert "no_face" not in outcomes and "unknown" in outcomes
        assert deps.record_visitor_alert.call_count == 1

    def test_recognized_person_never_gets_no_face_alert(self, proc, deps):
        deps.search_ams.side_effect = lambda e, org=None: [
            {"score": 0.9, "second_score": None, "payload": {"employee_id": "emp1"}}] * len(e)
        walk(proc, 0, 2, 100, 40, faces_fn=lambda x: [face_at(x)])
        walk(proc, 2, 4, 420, 40)                                         # then turns away
        empty(proc, 4, 14)
        r = reports(deps)
        assert [s["outcome"] for s in r] == ["recognized"]
        assert r[0]["person_type"] == "employee" and r[0]["person_id"] == "emp1"
        assert deps.record_attendance_event.call_count == 1

    def test_two_faceless_people_get_independent_alerts(self, proc, deps):
        walk(proc, 0, 3, 100, 40, people_fn=lambda x: [person(x), person(x + 600, RED, WHITE)])
        empty(proc, 3, 12)
        r = [s for s in reports(deps) if s["raise_alert"]]
        assert len(r) == 2 and r[0]["session_id"] != r[1]["session_id"]

    def test_camera_that_stops_sending_frames_is_not_an_exit(self, proc, deps):
        walk(proc, 0, 3, 100, 40)
        proc._now[0] += 20                 # no frames at all: the camera dropped
        proc.flush_events()                # the consumer's timer
        r = reports(deps)
        assert len(r) == 1 and r[0]["outcome"] == "uncertain" and r[0]["reason"] == "camera_lost"
        assert r[0]["raise_alert"] is False and r[0]["exit_status"] == "camera_lost"

    def test_camera_reconnects_and_works_again(self, proc, deps):
        walk(proc, 0, 3, 100, 40)
        proc._now[0] += 20
        proc.flush_events()
        walk(proc, 30, 33, 100, 40)        # frames again, a new person
        empty(proc, 33, 42)
        assert [r["outcome"] for r in reports(deps)] == ["uncertain", "no_face"]

    def test_no_person_detector_means_no_no_face_alerts(self, proc, deps):
        walk(proc, 0, 3, 100, 40, person_boxes=False)
        empty(proc, 3, 12, person_boxes=False)
        assert reports(deps) == []

    def test_lookup_failure_is_uncertain_not_unknown(self, proc, deps):
        deps.last_error.return_value = "qdrant down"
        walk(proc, 0, 3, 100, 40, faces_fn=lambda x: [face_at(x)])
        empty(proc, 3, 12)
        deps.record_visitor_alert.assert_not_called()
        r = reports(deps)
        assert len(r) == 1 and r[0]["outcome"] == "uncertain" and r[0]["reason"] == "recognition_unavailable"
        assert r[0]["face_status"] == "recognition_unavailable"

    def test_alerts_off_still_records_the_session(self, proc, deps):
        proc.no_face_alerts = False
        walk(proc, 0, 3, 100, 40)
        empty(proc, 3, 12)
        r = reports(deps)
        assert len(r) == 1 and r[0]["outcome"] == "no_face" and r[0]["raise_alert"] is False

    def test_records_no_face_only(self, proc, deps):
        proc.session_records = "no_face"
        walk(proc, 0, 3, 100, 40, faces_fn=lambda x: [face_at(x)])   # a stranger: not reported
        walk(proc, 20, 23, 100, 40, people_fn=lambda x: [person(x, RED)])
        empty(proc, 23, 32)
        assert [r["outcome"] for r in reports(deps)] == ["no_face"]


# ── occlusion: same session only for the same look ──────────────────────────

class TestOcclusion:
    def test_hidden_for_a_few_seconds_continues_the_session(self, proc, deps):
        walk(proc, 0, 2, 100, 40)                        # walking right ...
        empty(proc, 2, 6)                                # behind a pillar for 4 s (track ends at 3 s)
        walk(proc, 6, 8, 420, 40)                        # ... out the other side, same clothes
        empty(proc, 8, 18)
        r = reports(deps)
        assert len(r) == 1 and r[0]["rejoins"] == 1 and len(r[0]["track_ids"]) == 2
        assert r[0]["raise_alert"] is True               # one visit, one alert

    def test_someone_else_in_the_spot_gets_their_own_session(self, proc, deps):
        walk(proc, 0, 2, 100, 40)                                         # blue shirt
        empty(proc, 2, 6)
        walk(proc, 6, 8, 420, 40, people_fn=lambda x: [person(x, RED, WHITE)])  # red shirt, white pants
        empty(proc, 8, 18)
        r = [s for s in reports(deps) if s["raise_alert"]]
        assert len(r) == 2 and r[0]["session_id"] != r[1]["session_id"]
        assert all(s["rejoins"] == 0 for s in r)

    def test_other_hair_colour_is_someone_else(self, proc, deps):
        walk(proc, 0, 2, 100, 40)
        empty(proc, 2, 6)
        walk(proc, 6, 8, 420, 40, people_fn=lambda x: [person(x, hair=GREY_HAIR)])
        empty(proc, 8, 18)
        assert len([s for s in reports(deps) if s["raise_alert"]]) == 2

    def test_tracker_link_to_a_different_look_is_split(self, proc, deps):
        # Gone for 1.5 s only: the tracker links the next box in that spot by position alone.
        walk(proc, 0, 2, 100, 40)
        empty(proc, 2, 3.5)
        walk(proc, 3.5, 6, 420, 40, people_fn=lambda x: [person(x, GREEN, WHITE)])
        empty(proc, 6, 16)
        r = [s for s in reports(deps) if s["raise_alert"]]
        assert len(r) == 2

    def test_too_far_away_is_a_new_session(self, proc, deps):
        walk(proc, 0, 2, 100, 40)
        empty(proc, 2, 6)
        walk(proc, 6, 8, 1000, 10)                       # same clothes, other side of the room
        empty(proc, 8, 18)
        assert len([s for s in reports(deps) if s["raise_alert"]]) == 2

    def test_gone_past_the_grace_period_is_a_new_visit(self, proc, deps):
        walk(proc, 0, 2, 100, 40)
        empty(proc, 2, 12)                               # exit confirmed at 8 s
        walk(proc, 12, 14, 420, 40)
        empty(proc, 14, 24)
        assert len([s for s in reports(deps) if s["raise_alert"]]) == 2


# ── per-session unknown alerts ───────────────────────────────────────────────

class TestStrangerAlerts:
    def test_two_strangers_in_one_frame_get_two_alerts(self, proc, deps):
        walk(proc, 0, 3, 100, 30,
             people_fn=lambda x: [person(x), person(x + 600, RED, WHITE)],
             faces_fn=lambda x: [face_at(x), face_at(x + 600)])
        assert deps.record_visitor_alert.call_count == 2
        ids = {c.kwargs["session_id"] for c in deps.record_visitor_alert.call_args_list}
        assert len(ids) == 2 and all(c.kwargs["raise_on_error"] for c in deps.record_visitor_alert.call_args_list)

    def test_one_stranger_one_alert_however_long_they_stay(self, proc, deps):
        walk(proc, 0, 60, 100, 1, faces_fn=lambda x: [face_at(x)])
        assert deps.record_visitor_alert.call_count == 1

    def test_stranger_hidden_and_back_is_not_alerted_twice(self, proc, deps):
        walk(proc, 0, 2, 100, 40, faces_fn=lambda x: [face_at(x)])
        empty(proc, 2, 6)
        walk(proc, 6, 8, 420, 40, faces_fn=lambda x: [face_at(x)])
        assert deps.record_visitor_alert.call_count == 1

    def test_cap_per_camera_sends_the_rest_without_session(self, proc, deps):
        proc.session_alert_cap = 1
        walk(proc, 0, 3, 100, 30,
             people_fn=lambda x: [person(x), person(x + 600, RED, WHITE)],
             faces_fn=lambda x: [face_at(x), face_at(x + 600)])
        calls = deps.record_visitor_alert.call_args_list
        assert len(calls) == 2
        assert sum(1 for c in calls if c.kwargs.get("session_id")) == 1

    def test_old_behaviour_when_switched_off(self, proc, deps):
        proc.session_unknown_alerts = False
        walk(proc, 0, 3, 100, 30,
             people_fn=lambda x: [person(x), person(x + 600, RED, WHITE)],
             faces_fn=lambda x: [face_at(x), face_at(x + 600)])
        assert deps.record_visitor_alert.call_count == 1
        assert "session_id" not in deps.record_visitor_alert.call_args.kwargs

    def test_cameras_are_independent(self, proc, deps):
        walk(proc, 0, 3, 100, 30, faces_fn=lambda x: [face_at(x)], camera="cam-1")
        walk(proc, 3, 6, 100, 30, faces_fn=lambda x: [face_at(x)], camera="cam-2")
        ids = [c.kwargs["session_id"] for c in deps.record_visitor_alert.call_args_list]
        assert len(ids) == 2 and ids[0].startswith("CAMCAM1-") and ids[1].startswith("CAMCAM2-")


# ── retries ──────────────────────────────────────────────────────────────────

class TestRetries:
    def test_failed_session_report_is_sent_again_with_the_same_id(self, proc, deps):
        deps.record_person_session.side_effect = [RuntimeError("backend down"), RuntimeError("still down"), None]
        walk(proc, 0, 3, 100, 40)
        empty(proc, 3, 12)
        assert deps.record_person_session.call_count == 1
        proc._now[0] += 2.1
        proc.flush_events()
        proc._now[0] += 4.1
        proc.flush_events()
        assert deps.record_person_session.call_count == 3
        ids = {c.args[0]["session_id"] for c in deps.record_person_session.call_args_list}
        assert len(ids) == 1
        proc._now[0] += 60
        proc.flush_events()
        assert deps.record_person_session.call_count == 3  # delivered: not again

    def test_gives_up_after_the_retries(self, proc, deps):
        deps.record_person_session.side_effect = RuntimeError("down")
        walk(proc, 0, 3, 100, 40)
        empty(proc, 3, 12)
        for _ in range(6):
            proc._now[0] += 20
            proc.flush_events()
        assert deps.record_person_session.call_count == 1 + proc.session_send_retries

    def test_failed_stranger_alert_is_retried(self, proc, deps):
        deps.record_visitor_alert.side_effect = [RuntimeError("down"), None]
        walk(proc, 0, 2, 100, 30, faces_fn=lambda x: [face_at(x)])
        assert deps.record_visitor_alert.call_count == 1
        proc._now[0] += 2.1
        proc.flush_events()
        calls = deps.record_visitor_alert.call_args_list
        assert len(calls) == 2 and calls[0].kwargs["session_id"] == calls[1].kwargs["session_id"]
        walk(proc, 4.2, 6, 160, 30, faces_fn=lambda x: [face_at(x)])
        assert deps.record_visitor_alert.call_count == 2
