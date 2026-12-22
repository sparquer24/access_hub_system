"""Unit tests for face-recognizer/core/live_view.py"""
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

if "cv2" not in sys.modules:
    sys.modules["cv2"] = MagicMock()

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

from core import live_view  # noqa: E402
from core.live_view import LiveViewPublisher, build_faces  # noqa: E402

IMAGE = np.zeros((480, 640, 3), dtype=np.uint8)
META = {"camera_id": "cam-uuid", "timestamp": 1700000000.5}
BBOXES = [[100, 100, 40, 60], [300, 200, 80, 80], None]


def _results():
    return [
        {"bbox": [100, 100, 40, 60], "status": "recognized", "employee_id": "emp-1",
         "score": 0.71234, "event_recorded": True},
        {"bbox": None, "status": "no_face"},   # AMS face with no match
        {"bbox": None, "status": "no_face"},
    ]


class FakeRedis:
    def __init__(self, watched=True):
        self.store = {}
        self.watched = watched
        self.exists_calls = 0

    def exists(self, key):
        self.exists_calls += 1
        return 1 if self.watched else 0

    def pipeline(self, transaction=True):
        fake = self

        class Pipe:
            def set(self, key, value, ex=None):
                fake.store[key] = (value, ex)

            def execute(self):
                pass
        return Pipe()


class TestBuildFaces:
    def test_spoof_and_verifying_faces_keep_their_status(self):
        faces = build_faces([[100, 100, 40, 60], [200, 100, 40, 60], [300, 100, 40, 60]],
                            [{"status": "spoof"}, {"status": "verifying"}, {"status": "no_face"}])
        assert [f["status"] for f in faces] == ["spoof", "verifying", "unknown"]
        assert all(f["person_id"] is None for f in faces)

    def test_converts_center_boxes_and_marks_unmatched_faces_unknown(self):
        faces = build_faces(BBOXES, _results())
        assert faces == [
            {"box": [80, 70, 120, 130], "status": "known", "person_type": "employee",
             "person_id": "emp-1", "score": 0.712, "event": True},
            {"box": [260, 160, 340, 240], "status": "unknown", "person_type": None,
             "person_id": None, "score": None, "event": False},
        ]

    def test_authorised_visitor_is_known(self):
        faces = build_faces([[50, 50, 20, 20]], [{"status": "authorised", "aadhar": "vis-9", "score": 0.5}])
        assert faces[0]["person_type"] == "visitor"
        assert faces[0]["person_id"] == "vis-9"

    def test_includes_body_box_and_track_id_when_available(self):
        faces = build_faces(
            [[300, 120, 60, 60]],
            [{"status": "recognized", "employee_id": "emp-1", "score": 0.8, "track_id": 7}],
            image_shape=IMAGE.shape,
        )
        assert faces[0]["track_id"] == 7
        assert "body_box" in faces[0]
        bx1, by1, bx2, by2 = faces[0]["body_box"]
        assert bx2 > bx1 and by2 > by1 and by1 > 120

    def test_not_a_face_results_are_omitted_from_live_view(self):
        faces = build_faces(
            [[100, 100, 40, 60], [300, 200, 60, 60]],
            [{"status": "no_face", "not_a_face": True}, {"status": "unknown"}],
        )
        assert len(faces) == 1
        assert faces[0]["box"] == [270, 170, 330, 230]
        assert faces[0]["status"] == "unknown"


class TestLiveViewPublisher:
    def test_publishes_jpeg_body_and_faces_while_watched(self):
        r = FakeRedis()
        LiveViewPublisher(r).publish(META, b"jpeg-bytes", "jpeg", IMAGE, BBOXES, _results())

        frame, ttl = r.store["live:frame:cam-uuid"]
        assert frame == b"jpeg-bytes"
        assert ttl == live_view.LIVE_VIEW_FRAME_TTL
        meta = json.loads(r.store["live:meta:cam-uuid"][0])
        assert meta["ts"] == META["timestamp"]
        assert meta["capture_time"] == META["timestamp"]
        assert "age_seconds" in meta
        assert (meta["width"], meta["height"]) == (640, 480)
        assert len(meta["faces"]) == 2

    def test_large_frame_is_shrunk_and_boxes_scale_with_it(self):
        r = FakeRedis()
        big = np.zeros((1080, 1920, 3), dtype=np.uint8)
        bboxes = [[960, 540, 200, 300]]  # centre x, centre y, w, h
        results = [{"bbox": bboxes[0], "status": "recognized", "employee_id": "emp-1", "body_box": [800, 300, 1100, 1000]}]
        fake_cv2 = MagicMock()
        fake_cv2.resize.side_effect = lambda img, size, **kw: np.zeros((size[1], size[0], 3), dtype=np.uint8)
        fake_cv2.imencode.return_value = (True, np.frombuffer(b"small-jpeg", dtype=np.uint8))
        with patch.object(live_view, "cv2", fake_cv2), patch.object(live_view, "LIVE_VIEW_MAX_WIDTH", 960):
            LiveViewPublisher(r).publish(META, b"original-1080p", "jpeg", big, bboxes, results)

        assert r.store["live:frame:cam-uuid"][0] == b"small-jpeg"
        meta = json.loads(r.store["live:meta:cam-uuid"][0])
        assert (meta["width"], meta["height"]) == (960, 540)
        face = meta["faces"][0]
        assert face["box"] == [430, 195, 530, 345]       # (860,390,1060,690) / 2
        assert face["body_box"] == [400, 150, 550, 500]  # (800,300,1100,1000) / 2

    def test_frame_within_the_limit_is_passed_through_untouched(self):
        r = FakeRedis()
        with patch.object(live_view, "LIVE_VIEW_MAX_WIDTH", 960):
            LiveViewPublisher(r).publish(META, b"jpeg-bytes", "jpeg", IMAGE, BBOXES, _results())
        assert r.store["live:frame:cam-uuid"][0] == b"jpeg-bytes"

    def test_nothing_published_when_nobody_watches(self):
        r = FakeRedis(watched=False)
        LiveViewPublisher(r).publish(META, b"jpeg", "jpeg", IMAGE, BBOXES, _results())
        assert r.store == {}

    def test_is_watched_reports_true_and_caches(self):
        r = FakeRedis(watched=True)
        pub = LiveViewPublisher(r)
        assert pub.is_watched("cam-uuid") is True
        assert pub.is_watched("cam-uuid") is True
        assert r.exists_calls == 1

    def test_is_watched_reports_false_when_unwatched(self):
        r = FakeRedis(watched=False)
        pub = LiveViewPublisher(r)
        assert pub.is_watched("cam-uuid") is False

    def test_is_watched_false_without_id_or_when_disabled(self):
        pub = LiveViewPublisher(FakeRedis())
        assert pub.is_watched("") is False
        assert pub.is_watched(None) is False
        with patch.object(live_view, "LIVE_VIEW_REDIS_URL", ""):
            disabled = LiveViewPublisher()
            assert disabled.is_watched("cam-uuid") is False

    def test_is_watched_backs_off_on_redis_error(self):
        r = FakeRedis()
        r.exists = MagicMock(side_effect=ConnectionError("down"))
        pub = LiveViewPublisher(r)
        assert pub.is_watched("cam-uuid") is False
        assert pub.is_watched("cam-uuid") is False
        assert r.exists.call_count == 1

    def test_watch_check_is_cached_between_frames(self):
        r = FakeRedis()
        pub = LiveViewPublisher(r)
        for _ in range(5):
            pub.publish(META, b"jpeg", "jpeg", IMAGE, BBOXES, _results())
        assert r.exists_calls == 1

    def test_legacy_camera_without_id_is_skipped(self):
        r = FakeRedis()
        LiveViewPublisher(r).publish({"camera_id": None, "timestamp": 1.0}, b"jpeg", "jpeg", IMAGE, [], [])
        assert r.exists_calls == 0

    def test_disabled_without_redis(self):
        with patch.object(live_view, "LIVE_VIEW_REDIS_URL", ""):
            pub = LiveViewPublisher()
        assert not pub.enabled
        pub.publish(META, b"jpeg", "jpeg", IMAGE, BBOXES, _results())  # must not raise

    def test_redis_error_is_swallowed_and_backs_off(self):
        r = FakeRedis()
        r.exists = MagicMock(side_effect=ConnectionError("down"))
        pub = LiveViewPublisher(r)
        pub.publish(META, b"jpeg", "jpeg", IMAGE, BBOXES, _results())
        pub.publish(META, b"jpeg", "jpeg", IMAGE, BBOXES, _results())
        assert r.exists.call_count == 1  # second frame skipped during the back-off
