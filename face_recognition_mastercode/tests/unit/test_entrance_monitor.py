"""Unit tests for face-recognizer/core/entrance_monitor.py and its use in FaceProcessor."""
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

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

from core import crossing_geometry as geo  # noqa: E402
from core.entrance_monitor import EntranceMonitor, ENTRANCE_KEY  # noqa: E402

W, H = 640, 480
IMAGE = np.zeros((H, W, 3), dtype=np.uint8)
TS = 1717000000.0
ORG = "org-a"
CAM = "cam-1"
# Door line down the middle; inside = left half of the image
LINE = {"id": "door", "p1": [0.5, 0.1], "p2": [0.5, 0.9], "inside": 1, "kind": "BOTH"}


def _cfg(role="BOTH", **extra):
    return {"role": role, "lines": [LINE], "sensitivity": 0.5, "min_track_confidence": 0.5, **extra}


class FakeRedis:
    def __init__(self, data=None):
        self.data = data or {}

    def get(self, key):
        value = self.data.get(key)
        return json.dumps(value).encode() if value is not None else None


class FakeTrack:
    def __init__(self, track_id):
        self.id = track_id

    def snapshot_for(self, identity):
        return None


def _monitor(active=_cfg(), test=None, org=ORG, clock=None):
    payload = {"organization_id": org, "entrance_id": "ent-1",
               "active": {"version": 3, "config": active} if active else None,
               "test": {"version": 4, "config": test} if test else None}
    sender = MagicMock()
    mon = EntranceMonitor(redis_client=FakeRedis({ENTRANCE_KEY.format(CAM): payload}), sender=sender,
                          clock=clock or (lambda: TS + 100))
    return mon, sender


def _meta(ts):
    return {"camera_id": CAM, "organization_id": ORG, "timestamp": ts, "camera_key": CAM}


def _bbox(x_norm, y_norm=0.5):
    return [x_norm * W, y_norm * H, 60, 70]


RECOGNIZED = {"status": "recognized", "employee_id": "emp-1", "score": 0.9}
VERIFYING = {"status": "verifying"}


def _walk(mon, xs, results, track=None, t0=TS, step=0.25, y=0.5):
    track = track or FakeTrack(1)
    for n, x in enumerate(xs):
        result = results(n) if callable(results) else results
        mon.process(_meta(t0 + n * step), IMAGE, [_bbox(x, y)], [track], [result])
    return track


ENTER = [0.9, 0.8, 0.7, 0.6, 0.4, 0.3, 0.2]
LEAVE = list(reversed(ENTER))


class TestMonitor:
    def test_entry_is_sent_once_with_the_capture_time_of_the_crossing(self):
        mon, sender = _monitor()
        _walk(mon, ENTER, RECOGNIZED)
        sender.assert_called_once()
        kw = sender.call_args.kwargs
        assert kw["direction"] == "ENTRY" and kw["employee_id"] == "emp-1"
        assert kw["capture_ts"] == TS + 4 * 0.25  # first frame on the inside side
        assert kw["config_version"] == 3 and kw["test"] is False
        assert kw["camera_id"] == CAM and kw["organization_id"] == ORG
        # age of the frame that confirmed the crossing (the 2nd inside frame at this sensitivity)
        assert kw["frame_age_seconds"] == pytest.approx(100 - 5 * 0.25, abs=0.01)

    def test_exit(self):
        mon, sender = _monitor()
        _walk(mon, LEAVE, RECOGNIZED)
        assert [c.kwargs["direction"] for c in sender.call_args_list] == ["EXIT"]

    def test_standing_near_the_entrance_sends_nothing(self):
        mon, sender = _monitor()
        _walk(mon, [0.52, 0.48, 0.51, 0.49, 0.52, 0.5] * 4, RECOGNIZED)
        sender.assert_not_called()

    def test_walking_inside_sends_nothing(self):
        mon, sender = _monitor()
        _walk(mon, [0.3, 0.2, 0.35, 0.1, 0.25, 0.4, 0.2], RECOGNIZED)
        sender.assert_not_called()

    def test_crossing_before_identification_is_sent_once_identified(self):
        mon, sender = _monitor()
        _walk(mon, ENTER + [0.15, 0.1], lambda n: RECOGNIZED if n >= 7 else VERIFYING)
        sender.assert_called_once()
        assert sender.call_args.kwargs["capture_ts"] == TS + 1.0

    def test_crossing_never_identified_in_time_is_dropped(self):
        mon, sender = _monitor()
        mon.identify_window = 1.0
        _walk(mon, ENTER + [0.15] * 8, lambda n: RECOGNIZED if n >= 14 else VERIFYING)
        sender.assert_not_called()

    def test_no_event_result_never_records(self):
        # The track carries a name but no face matched lately (someone else may be in the spot)
        mon, sender = _monitor()
        _walk(mon, ENTER, {**RECOGNIZED, "no_event": True})
        sender.assert_not_called()

    def test_clothing_only_identity_never_records(self):
        mon, sender = _monitor()
        _walk(mon, ENTER, {**RECOGNIZED, "body_only": True, "no_event": True})
        sender.assert_not_called()

    def test_low_confidence_is_not_enough(self):
        mon, sender = _monitor(active=_cfg(min_track_confidence=0.95))
        _walk(mon, ENTER, RECOGNIZED)
        sender.assert_not_called()

    def test_role_filters_direction(self):
        mon, sender = _monitor(active=_cfg("ENTRY"))
        _walk(mon, LEAVE, RECOGNIZED)
        sender.assert_not_called()

    def test_two_people_crossing_together_are_two_events(self):
        mon, sender = _monitor()
        a, b = FakeTrack(1), FakeTrack(2)
        for n, x in enumerate(ENTER):
            mon.process(_meta(TS + n * 0.25), IMAGE, [_bbox(x, 0.3), _bbox(x, 0.7)], [a, b],
                        [RECOGNIZED, {**RECOGNIZED, "employee_id": "emp-2"}])
        assert sorted(c.kwargs["employee_id"] for c in sender.call_args_list) == ["emp-1", "emp-2"]

    def test_test_mode_reports_unidentified_crossings_as_tests(self):
        mon, sender = _monitor(active=None, test=_cfg())
        _walk(mon, ENTER, VERIFYING)
        sender.assert_called_once()
        kw = sender.call_args.kwargs
        assert kw["test"] is True and kw["employee_id"] is None and kw["config_version"] == 4
        assert not mon.is_active(_meta(TS))

    def test_configuration_of_another_organization_is_ignored(self):
        mon, sender = _monitor(org="org-b")
        _walk(mon, ENTER, RECOGNIZED)
        sender.assert_not_called()
        assert not mon.is_active(_meta(TS))

    def test_invalid_configuration_is_ignored(self):
        mon, sender = _monitor(active={"role": "BOTH", "lines": []})
        assert not mon.is_active(_meta(TS))

    def test_no_redis_means_no_configuration(self):
        mon = EntranceMonitor(redis_client=None, sender=MagicMock())
        mon.redis = None
        assert mon.configs(_meta(TS)) == {}

    def test_redis_error_keeps_last_known_configuration(self):
        mon, _ = _monitor()
        assert mon.is_active(_meta(TS))
        mon.redis = MagicMock()
        mon.redis.get.side_effect = ConnectionError("down")
        mon.cache_seconds = 0
        assert mon.is_active(_meta(TS))

    def test_old_track_state_is_forgotten(self):
        mon, sender = _monitor()
        mon.state_ttl = 5
        _walk(mon, [0.9, 0.8, 0.7], VERIFYING)
        mon.process(_meta(TS + 60), IMAGE, [_bbox(0.5)], [FakeTrack(9)], [VERIFYING])
        assert all(k[3] == 9 for k in mon._states)


# ── FaceProcessor: an active camera records attendance from crossings only ──

class TestFaceProcessorIntegration:
    @pytest.fixture
    def setup(self):
        from unittest.mock import patch
        import core.face_processor as fp_module
        from core.event_gate import EventGate
        from core.face_processor import FaceProcessor

        landmarks = np.array([[85, 140], [115, 140], [100, 155], [88, 170], [112, 170]], dtype=np.float32)
        proc = FaceProcessor()
        proc.embedder = MagicMock()
        proc.embedder.get_embeddings.side_effect = lambda faces: np.zeros((len(faces), 512), dtype=np.float32)
        proc.aligner = MagicMock()
        proc.aligner.align_with_landmarks.return_value = (np.zeros((112, 112, 3), dtype=np.uint8), landmarks)
        proc.events = EventGate(min_hits=1, window=3, cooldown=30)
        proc.min_votes = 1
        proc.min_unknown_votes = 1
        proc.quality_limits = {**proc.quality_limits, "min_sharpness": 0}
        proc.anti_spoof = None
        proc.snapshot_hold = 0
        match = {"match_found": True, "id": "v", "score": 0.88, "payload": {"employee_id": "emp456"}}
        with patch.object(fp_module, "search_qdrant_batch", side_effect=lambda e, org=None: [None] * len(e)), \
             patch.object(fp_module, "search_qdrant_batch_AMS", side_effect=lambda e, org=None: [match] * len(e)), \
             patch.object(fp_module.qdrant_client, "last_error", return_value=None), \
             patch.object(fp_module, "record_visitor_alert"), \
             patch.object(fp_module, "record_attendance_event") as rae, \
             patch.object(fp_module, "record_presence_event") as rpe:
            yield proc, rae, rpe

    def _frames(self, proc, xs, step=0.2):
        out = []
        for n, x in enumerate(xs):
            meta = {"project_name": "AMS", "camera_key": CAM, "camera_id": CAM, "organization_id": ORG,
                    "direction": "CHECK_IN", "camera_floor": "G", "timestamp": TS + n * step, "recognition": True}
            out.append(proc.process_faces(f"x_{n}", IMAGE, [[x * W, 240, 80, 90]], meta)[0])
        return out

    def test_active_camera_records_crossing_not_label(self, setup):
        proc, rae, rpe = setup
        proc.entrance, sender = _monitor(clock=lambda: TS + 2)
        results = self._frames(proc, [0.85, 0.77, 0.69, 0.61, 0.43, 0.35, 0.27, 0.2])
        assert results[0]["status"] == "recognized"
        rae.assert_not_called()  # the CHECK_IN label records nothing
        rpe.assert_called_once()  # being seen is a sighting
        sender.assert_called_once()
        assert sender.call_args.kwargs["direction"] == "ENTRY"
        assert sender.call_args.kwargs["employee_id"] == "emp456"

    def test_active_camera_without_crossing_records_nothing(self, setup):
        proc, rae, rpe = setup
        proc.entrance, sender = _monitor(clock=lambda: TS + 2)
        self._frames(proc, [0.3, 0.32, 0.3, 0.28, 0.3])  # stands inside, in front of the camera
        rae.assert_not_called()
        sender.assert_not_called()

    def test_unconfigured_camera_keeps_label_attendance(self, setup):
        proc, rae, rpe = setup
        proc.entrance, sender = _monitor(active=None)
        self._frames(proc, [0.3, 0.32])
        rae.assert_called_once()
        assert rae.call_args.kwargs["event_type"] == "CHECK_IN"
        sender.assert_not_called()


def test_geometry_copy_matches_backend():
    here = Path(__file__).resolve()
    recognizer = here.parents[2] / "face-recognizer" / "core" / "crossing_geometry.py"
    backend = here.parents[3] / "access_hub" / "backend" / "app" / "utils" / "crossing_geometry.py"
    if not backend.exists():
        pytest.skip("backend sources not present")
    assert recognizer.read_bytes().replace(b"\r\n", b"\n") == backend.read_bytes().replace(b"\r\n", b"\n")


def test_geometry_band_and_frames_follow_sensitivity():
    low = geo.normalize_config(_cfg(sensitivity=0.0))
    high = geo.normalize_config(_cfg(sensitivity=1.0))
    assert geo.band(low) > geo.band(high)
    assert geo.min_frames(low) > geo.min_frames(high)
