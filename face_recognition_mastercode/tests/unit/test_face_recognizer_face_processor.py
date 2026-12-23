"""Unit tests for face-recognizer/core/face_processor.py"""
import base64
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

# services.arcface / services.face_align → onnxruntime models (not in venv)
# services.db_client → HTTP client to access_hub; patched per test below
# core.consumer → pulls in the RabbitMQ / image publisher chain
for _mod in ("services.arcface", "services.face_align", "services.db_client", "core.consumer"):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

# test_face_recognizer_consumer.py stubs core.face_processor itself; drop that stub so
# the real module is imported here when both files run in one session.
if isinstance(sys.modules.get("core.face_processor"), MagicMock):
    del sys.modules["core.face_processor"]

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

import core.face_processor as fp_module  # noqa: E402
from core.event_gate import EventGate  # noqa: E402
from core.face_processor import FaceProcessor  # noqa: E402
from core.utils.image_id_utils import frame_meta  # noqa: E402


# ── helpers ──────────────────────────────────────────────────────────────────

IMAGE = np.arange(480 * 640 * 3, dtype=np.uint8).reshape(480, 640, 3)
TS = 1717000000.0
EVENT_TIME = datetime(2024, 5, 29, 16, 26, 40)
VMS_ID = f"VMS_T1_F2_P3_{TS}"
AMS_ENTRY_ID = f"AMS_A_01_entry_{TS}"
AMS_EXIT_ID = f"AMS_A_01_exit_{TS}"
ALIGNED = np.zeros((112, 112, 3), dtype=np.uint8)
BBOX = [100, 150, 80, 90]  # x_center, y_center, w, h → xyxy (60, 105, 140, 195)
# A frontal face's landmarks (eyes, nose, mouth corners) inside BBOX
LANDMARKS = np.array([[85, 140], [115, 140], [100, 155], [88, 170], [112, 170]], dtype=np.float32)


def _vms_match(visitor_id="aadhar123", score=0.92):
    return {"match_found": True, "id": "vec1", "score": score, "payload": {"visitor_id": visitor_id}}


def _ams_match(employee_id="emp456", score=0.88):
    return {"match_found": True, "id": "vec2", "score": score, "payload": {"employee_id": employee_id}}


def _with_ts(image_id, ts):
    return f"{image_id.rsplit('_', 1)[0]}_{ts}"


def _run(proc, image_id, bboxes, **meta):
    """process_faces with the frame metadata a legacy image_id implies; keyword args override it."""
    return proc.process_faces(image_id, IMAGE, bboxes, {**frame_meta({}, image_id), **meta})


@pytest.fixture
def fp():
    proc = FaceProcessor()
    proc.embedder = MagicMock()
    proc.embedder.get_embeddings.side_effect = lambda faces: np.zeros((len(faces), 512), dtype=np.float32)
    proc.aligner = MagicMock()
    proc.aligner.align_with_landmarks.return_value = (ALIGNED, LANDMARKS)
    # Record on the first match so most tests can check the record calls directly;
    # multi-frame voting is covered in TestVoting, track voting in TestTracking.
    proc.events = EventGate(min_hits=1, window=3, cooldown=30)
    proc.min_votes = 1
    proc.min_unknown_votes = 1
    # ALIGNED is a flat test image; sharpness is covered in test_face_recognizer_tracking.py
    proc.quality_limits = {**proc.quality_limits, "min_sharpness": 0}
    proc.anti_spoof = None
    # Send events at once (holding them for a better snapshot is covered in the tracking tests)
    proc.snapshot_hold = 0
    return proc


@pytest.fixture
def deps():
    """Patch every outbound call made by FaceProcessor. Searches default to 'no match'."""
    with patch.object(fp_module, "search_qdrant_batch", side_effect=lambda e, org=None: [None] * len(e)) as sq, \
         patch.object(fp_module, "search_qdrant_batch_AMS", side_effect=lambda e, org=None: [None] * len(e)) as sq_ams, \
         patch.object(fp_module.qdrant_client, "last_error", return_value=None) as last_error, \
         patch.object(fp_module, "record_visitor_alert") as rva, \
         patch.object(fp_module, "record_attendance_event") as rae, \
         patch.object(fp_module, "record_presence_event") as rpe:
        yield MagicMock(search=sq, search_ams=sq_ams, last_error=last_error,
                        record_visitor_alert=rva, record_attendance_event=rae, record_presence_event=rpe)


@pytest.fixture
def legacy():
    """The old routing: VMS cameras search visitors only, AMS cameras employees only."""
    with patch.object(fp_module, "SEARCH_ALL_PEOPLE", False):
        yield


def _matches(*items):
    """side_effect returning the given matches for a batch call."""
    return lambda embeddings, organization_id=None: list(items)


# ── basics ───────────────────────────────────────────────────────────────────

class TestProcessFaces:
    def test_empty_bboxes_returns_empty_list(self, fp, deps):
        assert _run(fp, VMS_ID, []) == []
        fp.embedder.get_embeddings.assert_not_called()

    def test_falsy_bboxes_yield_no_face_results(self, fp, deps):
        results = _run(fp, VMS_ID, [None, []])
        assert [r["status"] for r in results] == ["no_face", "no_face"]

    def test_unknown_project_skips_everything(self, fp, deps):
        results = _run(fp, f"ANPR_T1_F2_P3_{TS}", [BBOX])
        assert results[0]["status"] == "no_face"
        fp.aligner.align_with_landmarks.assert_not_called()

    def test_no_face_result_shape(self, fp):
        assert fp._create_no_face_result() == {
            "bbox": None, "status": "no_face", "aadhar": None, "visitor": None, "face_npy": None
        }


# ── crop, alignment, gating ──────────────────────────────────────────────────

class TestAlignmentAndGating:
    def test_aligner_receives_full_image_and_xyxy_box(self, fp, deps):
        _run(fp, VMS_ID, [BBOX])
        args = fp.aligner.align_with_landmarks.call_args[0]
        assert args[0] is IMAGE
        assert args[1] == (60, 105, 140, 195)

    def test_embedder_receives_aligned_faces(self, fp, deps):
        _run(fp, VMS_ID, [BBOX])
        faces = fp.embedder.get_embeddings.call_args[0][0]
        assert len(faces) == 1 and faces[0] is ALIGNED

    def test_result_keeps_original_bbox_and_crop(self, fp, deps):
        result = _run(fp, VMS_ID, [BBOX])[0]
        assert result["bbox"] == BBOX
        assert result["face_npy"].shape == (90, 80, 3)

    def test_face_below_min_size_is_skipped(self, fp, deps):
        result = _run(fp, VMS_ID, [[100, 150, 20, 90]])[0]
        assert result["status"] == "no_face"
        fp.aligner.align_with_landmarks.assert_not_called()
        deps.record_visitor_alert.assert_not_called()

    def test_face_without_landmarks_is_skipped(self, fp, deps):
        fp.aligner.align_with_landmarks.return_value = (None, None)
        result = _run(fp, VMS_ID, [BBOX])[0]
        assert result["status"] == "no_face"
        fp.embedder.get_embeddings.assert_not_called()
        deps.search.assert_not_called()
        deps.record_visitor_alert.assert_not_called()

    def test_failed_embedding_skips_all_faces(self, fp, deps):
        fp.embedder.get_embeddings.side_effect = None
        fp.embedder.get_embeddings.return_value = None
        results = _run(fp, VMS_ID, [BBOX, BBOX])
        assert [r["status"] for r in results] == ["no_face", "no_face"]
        deps.search.assert_not_called()
        deps.record_visitor_alert.assert_not_called()


# ── batching ─────────────────────────────────────────────────────────────────

class TestBatching:
    def test_all_faces_embedded_and_searched_in_one_call(self, fp, deps):
        _run(fp, VMS_ID, [BBOX, [300, 200, 80, 90], [500, 300, 60, 60]])
        assert fp.embedder.get_embeddings.call_count == 1
        assert len(fp.embedder.get_embeddings.call_args[0][0]) == 3
        assert deps.search.call_count == 1
        assert deps.search.call_args[0][0].shape == (3, 512)

    def test_results_map_back_to_bbox_positions(self, fp, deps):
        # bbox 1 is too small, so only bboxes 0 and 2 are searched
        deps.search.side_effect = _matches(_vms_match("v-a"), None)
        results = _run(fp, VMS_ID, [BBOX, [10, 10, 5, 5], [300, 200, 80, 90]])
        assert [r["status"] for r in results] == ["authorised", "no_face", "unknown"]
        assert results[0]["aadhar"] == "v-a"


# ── VMS ──────────────────────────────────────────────────────────────────────

class TestVMS:
    def test_legacy_searches_vms_collection_only(self, fp, deps, legacy):
        _run(fp, VMS_ID, [BBOX])
        deps.search.assert_called_once()
        deps.search_ams.assert_not_called()

    def test_searches_employees_and_visitors(self, fp, deps):
        _run(fp, VMS_ID, [BBOX])
        deps.search.assert_called_once()
        deps.search_ams.assert_called_once()

    def test_match_returns_authorised_and_records_alert(self, fp, deps):
        deps.search.side_effect = _matches(_vms_match("aadhar999"))
        result = _run(fp, VMS_ID, [BBOX])[0]

        assert result["status"] == "authorised"
        assert result["aadhar"] == "aadhar999"
        deps.record_visitor_alert.assert_called_once()
        kwargs = dict(deps.record_visitor_alert.call_args.kwargs)
        snapshot = kwargs.pop("snapshot")
        assert kwargs == dict(visitor_id="aadhar999", event_type="authorised", camera_floor="F2", ts=EVENT_TIME,
                              camera_id=None, organization_id=None)
        # The alert carries the person's photo for its preview
        assert base64.b64decode(snapshot)[:2] == b"\xff\xd8"

    def test_no_match_returns_unknown_and_records_unauthorized(self, fp, deps):
        result = _run(fp, VMS_ID, [BBOX])[0]

        assert result["status"] == "unknown"
        assert result["aadhar"] is None
        kwargs = deps.record_visitor_alert.call_args.kwargs
        assert kwargs["visitor_id"] == "unknown"
        assert kwargs["event_type"] == "unauthorized"
        assert base64.b64decode(kwargs["snapshot"])[:2] == b"\xff\xd8"


# ── AMS ──────────────────────────────────────────────────────────────────────

class TestAMS:
    def test_legacy_searches_ams_collection_only(self, fp, deps, legacy):
        _run(fp, AMS_ENTRY_ID, [BBOX])
        deps.search_ams.assert_called_once()
        deps.search.assert_not_called()

    def test_searches_employees_and_visitors(self, fp, deps):
        _run(fp, AMS_ENTRY_ID, [BBOX])
        deps.search_ams.assert_called_once()
        deps.search.assert_called_once()

    def test_entry_camera_records_check_in(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match("emp456", score=0.88))
        result = _run(fp, AMS_ENTRY_ID, [BBOX])[0]

        assert result["status"] == "recognized"
        assert result["employee_id"] == "emp456"
        deps.record_attendance_event.assert_called_once()
        kwargs = deps.record_attendance_event.call_args.kwargs
        snapshot = kwargs.pop("snapshot")
        assert kwargs == dict(
            employee_id="emp456", event_type="CHECK_IN", ts=EVENT_TIME, confidence=0.88,
            camera_id=None, organization_id=None, bbox=BBOX,
        )
        # The person's snapshot goes with the event, as a base64 JPEG
        assert base64.b64decode(snapshot)[:2] == b"\xff\xd8"

    def test_exit_camera_records_check_out(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match())
        _run(fp, AMS_EXIT_ID, [BBOX])
        assert deps.record_attendance_event.call_args.kwargs["event_type"] == "CHECK_OUT"

    def test_legacy_no_match_records_nothing(self, fp, deps, legacy):
        result = _run(fp, AMS_ENTRY_ID, [BBOX])[0]
        assert result["status"] == "no_face"
        deps.record_attendance_event.assert_not_called()
        deps.record_visitor_alert.assert_not_called()

    def test_stranger_at_attendance_gate_is_reported(self, fp, deps):
        result = _run(fp, AMS_ENTRY_ID, [BBOX])[0]
        assert result["status"] == "unknown"
        deps.record_attendance_event.assert_not_called()
        kwargs = deps.record_visitor_alert.call_args.kwargs
        assert kwargs["visitor_id"] == "unknown"
        assert kwargs["event_type"] == "unauthorized"


# ── one search for everyone (SEARCH_ALL_PEOPLE, the default) ─────────────────

class TestEveryoneSearched:
    def test_employee_at_visitor_camera_is_not_an_unknown_visitor(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match("emp1", score=0.8))
        result = _run(fp, VMS_ID, [BBOX], direction="NONE")[0]
        assert result["status"] == "recognized"
        assert result["employee_id"] == "emp1"
        deps.record_visitor_alert.assert_not_called()
        deps.record_attendance_event.assert_not_called()

    def test_employee_at_floor_camera_goes_to_floor_log(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match("emp1", score=0.8))
        _run(fp, VMS_ID, [BBOX], direction="NONE", camera_id="cam-1", organization_id="org-1")
        kwargs = dict(deps.record_presence_event.call_args.kwargs)
        snapshot = kwargs.pop("snapshot")
        assert kwargs == dict(person_type="employee", person_id="emp1", ts=EVENT_TIME, confidence=0.8,
                              camera_id="cam-1", organization_id="org-1", bbox=BBOX)
        assert base64.b64decode(snapshot)[:2] == b"\xff\xd8"

    def test_employee_at_attendance_gate_records_attendance_not_presence(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match("emp1"))
        _run(fp, AMS_ENTRY_ID, [BBOX], direction="CHECK_IN")
        deps.record_attendance_event.assert_called_once()
        deps.record_presence_event.assert_not_called()

    def test_visitor_camera_never_records_attendance(self, fp, deps):
        # A legacy VMS camera id implies a direction; it must not check employees in or out
        deps.search_ams.side_effect = _matches(_ams_match("emp1"))
        _run(fp, VMS_ID, [BBOX], direction="CHECK_IN")
        deps.record_attendance_event.assert_not_called()
        assert deps.record_presence_event.call_args.kwargs["person_id"] == "emp1"

    def test_visitor_at_attendance_camera_is_reported(self, fp, deps):
        deps.search.side_effect = _matches(_vms_match("v1"))
        result = _run(fp, AMS_ENTRY_ID, [BBOX])[0]
        assert result["status"] == "authorised"
        assert deps.record_visitor_alert.call_args.kwargs["visitor_id"] == "v1"
        deps.record_attendance_event.assert_not_called()

    def test_better_score_wins_when_both_match(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match("emp1", score=0.55))
        deps.search.side_effect = _matches(_vms_match("v1", score=0.9))
        assert _run(fp, VMS_ID, [BBOX])[0]["status"] == "authorised"
        deps.search_ams.side_effect = _matches(_ams_match("emp1", score=0.9))
        deps.search.side_effect = _matches(_vms_match("v1", score=0.55))
        assert _run(fp, _with_ts(VMS_ID, TS + 60), [BBOX])[0]["status"] == "recognized"

    def test_failed_lookup_never_reports_an_unknown_person(self, fp, deps):
        # Employee search down: "no match" can't be trusted, so no unauthorized alert
        deps.last_error.side_effect = ["face search failed: timeout", None]
        result = _run(fp, VMS_ID, [BBOX])[0]
        assert result["status"] == "no_face"
        deps.record_visitor_alert.assert_not_called()
        assert fp.last_error == "face search failed: timeout"

    def test_failed_lookup_keeps_real_matches(self, fp, deps):
        deps.last_error.side_effect = [None, "face search failed: timeout"]
        deps.search_ams.side_effect = _matches(_ams_match("emp1"), None)
        results = _run(fp, AMS_ENTRY_ID, [BBOX, [300, 200, 80, 90]])
        assert [r["status"] for r in results] == ["recognized", "no_face"]
        deps.record_attendance_event.assert_called_once()
        deps.record_visitor_alert.assert_not_called()

    def test_same_id_as_employee_and_visitor_are_separate_events(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match("same-id"))
        _run(fp, AMS_ENTRY_ID, [BBOX])
        deps.search_ams.side_effect = _matches(None)
        deps.search.side_effect = _matches(_vms_match("same-id"))
        # another face elsewhere in the frame (one track that flips identity is never trusted)
        _run(fp, _with_ts(AMS_ENTRY_ID, TS + 1), [[500, 300, 80, 90]])
        assert deps.record_attendance_event.call_count == 1
        assert deps.record_visitor_alert.call_count == 1


# ── event cooldown ───────────────────────────────────────────────────────────

class TestCooldown:
    def test_same_person_same_camera_recorded_once_within_cooldown(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match())
        for offset in (0.0, 0.2, 5.0):
            result = _run(fp, _with_ts(AMS_ENTRY_ID, TS + offset), [BBOX])[0]
            assert result["status"] == "recognized"  # still reported for annotation
        assert deps.record_attendance_event.call_count == 1

    def test_recorded_again_after_cooldown(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match())
        _run(fp, _with_ts(AMS_ENTRY_ID, TS), [BBOX])
        _run(fp, _with_ts(AMS_ENTRY_ID, TS + 31), [BBOX])
        assert deps.record_attendance_event.call_count == 2

    def test_different_cameras_recorded_separately(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match())
        _run(fp, AMS_ENTRY_ID, [BBOX])
        _run(fp, AMS_EXIT_ID, [BBOX])
        assert deps.record_attendance_event.call_count == 2

    def test_different_people_in_one_frame_recorded_separately(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match("emp1"), _ams_match("emp2"))
        _run(fp, AMS_ENTRY_ID, [BBOX, [300, 200, 80, 90]])
        assert deps.record_attendance_event.call_count == 2

    def test_unknown_visitor_alerts_rate_limited_per_camera(self, fp, deps):
        _run(fp, _with_ts(VMS_ID, TS), [BBOX])
        _run(fp, _with_ts(VMS_ID, TS + 1), [BBOX])
        assert deps.record_visitor_alert.call_count == 1


# ── multi-frame voting (default EVENT_MIN_HITS=2) ────────────────────────────

class TestVoting:
    @pytest.fixture
    def voting_fp(self, fp):
        fp.events = EventGate(min_hits=2, window=3, cooldown=30)
        return fp

    def test_single_matching_frame_records_nothing(self, voting_fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match())
        result = _run(voting_fp, AMS_ENTRY_ID, [BBOX])[0]
        assert result["status"] == "recognized"
        assert "event_recorded" not in result
        deps.record_attendance_event.assert_not_called()

    def test_second_frame_records_event_stamped_with_first_sighting(self, voting_fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match())
        _run(voting_fp, _with_ts(AMS_ENTRY_ID, TS), [BBOX])
        result = _run(voting_fp, _with_ts(AMS_ENTRY_ID, TS + 0.4), [BBOX])[0]
        assert result["event_recorded"] is True
        assert deps.record_attendance_event.call_args.kwargs["ts"] == EVENT_TIME

    def test_one_mismatched_frame_cannot_check_someone_in(self, voting_fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match("wrong-person"))
        _run(voting_fp, _with_ts(AMS_ENTRY_ID, TS), [BBOX])
        deps.search_ams.side_effect = _matches(_ams_match("emp1"))
        _run(voting_fp, _with_ts(AMS_ENTRY_ID, TS + 0.2), [BBOX])
        deps.record_attendance_event.assert_not_called()

    def test_two_strangers_in_one_frame_count_as_one_sighting(self, voting_fp, deps):
        _run(voting_fp, VMS_ID, [BBOX, [300, 200, 80, 90]])
        deps.record_visitor_alert.assert_not_called()

    def test_event_marked_on_best_scoring_face(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match("emp1", score=0.6), _ams_match("emp1", score=0.9))
        results = _run(fp, AMS_ENTRY_ID, [BBOX, [300, 200, 80, 90]])
        assert [r.get("event_recorded") for r in results] == [None, True]
        assert deps.record_attendance_event.call_args.kwargs["confidence"] == 0.9


# ── organization scoping (schema-2 frames) ───────────────────────────────────

class TestOrganizationScope:
    SCOPE = {"camera_key": "cam-uuid", "camera_id": "cam-uuid", "organization_id": "org-1"}

    def test_ams_search_limited_to_camera_organization(self, fp, deps):
        _run(fp, AMS_ENTRY_ID, [BBOX], **self.SCOPE)
        assert deps.search_ams.call_args[0][1] == "org-1"

    def test_vms_search_limited_to_camera_organization(self, fp, deps):
        _run(fp, VMS_ID, [BBOX], **self.SCOPE)
        assert deps.search.call_args[0][1] == "org-1"

    def test_legacy_frame_searches_without_organization(self, fp, deps):
        _run(fp, AMS_ENTRY_ID, [BBOX])
        assert deps.search_ams.call_args[0][1] is None

    def test_attendance_event_carries_camera_and_organization(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match("emp456"))
        _run(fp, AMS_ENTRY_ID, [BBOX], **self.SCOPE)
        kwargs = deps.record_attendance_event.call_args.kwargs
        assert kwargs["camera_id"] == "cam-uuid"
        assert kwargs["organization_id"] == "org-1"

    def test_visitor_alert_carries_camera_and_organization(self, fp, deps):
        deps.search.side_effect = _matches(_vms_match("v1"))
        _run(fp, VMS_ID, [BBOX], **self.SCOPE)
        kwargs = deps.record_visitor_alert.call_args.kwargs
        assert kwargs["camera_id"] == "cam-uuid"
        assert kwargs["organization_id"] == "org-1"

    def test_direction_comes_from_frame_metadata(self, fp, deps):
        # A registered camera's direction is its camera_type, not a name suffix
        deps.search_ams.side_effect = _matches(_ams_match())
        _run(fp, AMS_ENTRY_ID, [BBOX], direction="CHECK_OUT", **self.SCOPE)
        assert deps.record_attendance_event.call_args.kwargs["event_type"] == "CHECK_OUT"

    def test_camera_without_direction_records_no_attendance(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match())
        result = _run(fp, AMS_ENTRY_ID, [BBOX], direction="NONE", **self.SCOPE)[0]
        assert result["status"] == "recognized"
        deps.record_attendance_event.assert_not_called()

    def test_cooldown_keyed_by_camera_key(self, fp, deps):
        deps.search_ams.side_effect = _matches(_ams_match())
        _run(fp, AMS_ENTRY_ID, [BBOX], camera_key="cam-a")
        _run(fp, AMS_ENTRY_ID, [BBOX], camera_key="cam-b")
        assert deps.record_attendance_event.call_count == 2


class TestUnifiedPayloadFormat:
    def test_unified_employee_payload_person_id_and_type(self, fp, deps):
        match = {"match_found": True, "id": "vec-u1", "score": 0.90, "payload": {"person_id": "emp-u1", "person_type": "employee"}}
        deps.search_ams.side_effect = _matches(match)
        _run(fp, AMS_ENTRY_ID, [BBOX])
        deps.record_attendance_event.assert_called_once()
        assert deps.record_attendance_event.call_args.kwargs["employee_id"] == "emp-u1"

    def test_unified_visitor_payload_person_id_and_type(self, fp, deps):
        match = {"match_found": True, "id": "vec-u2", "score": 0.91, "payload": {"person_id": "vis-u2", "person_type": "visitor"}}
        deps.search.side_effect = _matches(match)
        _run(fp, VMS_ID, [BBOX])
        deps.record_visitor_alert.assert_called_once()
        assert deps.record_visitor_alert.call_args.kwargs["visitor_id"] == "vis-u2"

    def test_cross_type_ambiguity_respects_match_margin(self, fp, deps):
        fp.match_margin = 0.06
        deps.search_ams.side_effect = _matches(
            {"match_found": True, "id": "vec-e", "score": 0.62, "payload": {"person_id": "emp1", "person_type": "employee"}}
        )
        deps.search.side_effect = _matches(
            {"match_found": True, "id": "vec-v", "score": 0.60, "payload": {"person_id": "vis1", "person_type": "visitor"}}
        )
        result = _run(fp, AMS_ENTRY_ID, [BBOX])[0]
        assert result["status"] in ("unknown", "verifying", "no_face")
        deps.record_attendance_event.assert_not_called()
        deps.record_visitor_alert.assert_not_called()


# ── learning faces from the cameras, night (IR) faces ────────────────────────

COLOUR_FACE = np.zeros((112, 112, 3), dtype=np.uint8)
COLOUR_FACE[:] = (60, 110, 190)  # BGR skin tone: plenty of colour
IR_FACE = np.full((112, 112, 3), 130, dtype=np.uint8)
IR_FACE[..., 2] = 136  # a faint tint, as IR pictures often have
BBOX_NEXT_TO = [200, 150, 80, 90]  # one face width beside BBOX: crowded


class TestCameraLearning:
    @pytest.fixture
    def learner(self, fp):
        fp.learner = MagicMock(enabled=True)
        fp.learner.offer.return_value = True
        fp.learn_min_faces = 2
        fp.aligner.align_with_landmarks.return_value = (COLOUR_FACE, LANDMARKS)
        fp.embedder.get_embeddings.side_effect = lambda faces: np.ones((len(faces), 512), dtype=np.float32)
        return fp.learner

    @staticmethod
    def _frames(fp, n, bboxes=(BBOX,), **meta):
        """n more frames, 0.2 s apart, continuing after the frames already sent."""
        meta = {"camera_id": "cam-1", "organization_id": "org-1", **meta}
        start = getattr(fp, "_test_frames", 0)
        for k in range(start, start + n):
            _run(fp, _with_ts(AMS_ENTRY_ID, TS + 0.2 * k), list(bboxes), **meta)
        fp._test_frames = start + n

    def test_confirmed_track_is_offered_once(self, fp, deps, learner):
        deps.search_ams.side_effect = lambda e, org=None: [_ams_match()] * len(e)
        self._frames(fp, 5)
        assert learner.offer.call_count == 1
        org, camera, identity, vector, lighting = learner.offer.call_args[0]
        assert (org, camera, identity, lighting) == ("org-1", "cam-1", ("employee", "emp456"), "day")
        assert np.isclose(np.linalg.norm(vector), 1.0)

    def test_waits_for_enough_faces(self, fp, deps, learner):
        deps.search_ams.side_effect = lambda e, org=None: [_ams_match()] * len(e)
        self._frames(fp, 1)
        learner.offer.assert_not_called()
        self._frames(fp, 2)
        assert learner.offer.call_count == 1

    def test_stranger_is_not_offered(self, fp, deps, learner):
        self._frames(fp, 4)
        learner.offer.assert_not_called()

    def test_crowded_tracks_are_not_offered(self, fp, deps, learner):
        deps.search_ams.side_effect = lambda e, org=None: [_ams_match("emp1"), _ams_match("emp2")][:len(e)]
        self._frames(fp, 4, bboxes=(BBOX, BBOX_NEXT_TO))
        learner.offer.assert_not_called()

    def test_contradicted_track_is_not_offered(self, fp, deps, learner):
        fp.learn_min_faces = 4
        fp._recent_match = lambda *a, **k: None  # else short-term memory re-identifies the no-match face
        fp.recognized_skip_seconds = 0  # check every face, also after confirmation
        deps.search_ams.side_effect = lambda e, org=None: [_ams_match()] * len(e)
        self._frames(fp, 2)
        deps.search_ams.side_effect = lambda e, org=None: [None] * len(e)  # a clear face that matched nobody
        self._frames(fp, 1)
        deps.search_ams.side_effect = lambda e, org=None: [_ams_match()] * len(e)
        self._frames(fp, 6)
        learner.offer.assert_not_called()

    def test_track_where_another_person_matched_is_not_offered(self, fp, deps, learner):
        fp.min_votes, fp.min_agreement = 3, 0.6
        fp.strong_votes = 0
        fp.learn_min_faces = 3
        answers = iter(["emp456", "emp999", "emp456", "emp456", "emp456", "emp456", "emp456", "emp456"])
        deps.search_ams.side_effect = lambda e, org=None: [_ams_match(next(answers))] + [None] * (len(e) - 1)
        self._frames(fp, 8)
        learner.offer.assert_not_called()

    def test_control_same_frames_without_other_person_are_offered(self, fp, deps, learner):
        fp.min_votes, fp.min_agreement = 3, 0.6
        fp.strong_votes = 0
        fp.learn_min_faces = 3
        deps.search_ams.side_effect = lambda e, org=None: [_ams_match()] + [None] * (len(e) - 1)
        self._frames(fp, 8)
        assert learner.offer.call_count == 1

    def test_disabled_learner_is_never_called(self, fp, deps, learner):
        learner.enabled = False
        deps.search_ams.side_effect = lambda e, org=None: [_ams_match()] * len(e)
        self._frames(fp, 4)
        learner.offer.assert_not_called()

    def test_ir_track_is_learned_as_night(self, fp, deps, learner):
        fp.aligner.align_with_landmarks.return_value = (IR_FACE, LANDMARKS)
        deps.search_ams.side_effect = lambda e, org=None: [_ams_match()] * len(e)
        self._frames(fp, 3)
        assert learner.offer.call_args[0][4] == "night"


class TestNightFaces:
    def _embedded(self, fp):
        return [f for call in fp.embedder.get_embeddings.call_args_list for f in call[0][0]]

    def test_ir_face_is_embedded_in_grey_when_on(self, fp, deps):
        fp.night_gray = True
        fp.aligner.align_with_landmarks.return_value = (IR_FACE, LANDMARKS)
        _run(fp, AMS_ENTRY_ID, [BBOX])
        [face] = self._embedded(fp)
        assert (face[..., 0] == face[..., 1]).all() and (face[..., 1] == face[..., 2]).all()

    def test_ir_face_unchanged_when_off(self, fp, deps):
        fp.night_gray = False
        fp.aligner.align_with_landmarks.return_value = (IR_FACE, LANDMARKS)
        _run(fp, AMS_ENTRY_ID, [BBOX])
        [face] = self._embedded(fp)
        assert face is IR_FACE

    def test_colour_face_never_turned_grey(self, fp, deps):
        fp.night_gray = True
        fp.aligner.align_with_landmarks.return_value = (COLOUR_FACE, LANDMARKS)
        _run(fp, AMS_ENTRY_ID, [BBOX])
        [face] = self._embedded(fp)
        assert face is COLOUR_FACE
