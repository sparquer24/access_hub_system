"""Unit tests for face-recognizer/core/image_publisher.py and core/utils/image_utils.py"""
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

import core.image_publisher as ip  # noqa: E402
import core.utils.image_utils as image_utils  # noqa: E402
from core.image_publisher import ImagePublisher  # noqa: E402


IMAGE = np.zeros((480, 640, 3), dtype=np.uint8)
IMAGE_ID = "VMS_T1_F2_P3_1717000000.0"
CAM_ID = "VMS_T1_F2_P3"
TIMESTAMP = 1717000000.0


@pytest.fixture
def publisher():
    channel = MagicMock()
    return ImagePublisher(channel, "stream_q", "alert_q"), channel


def _res(status="authorised", aadhar="aadhar123", bbox=(100, 100, 50, 60), event=False):
    r = {"status": status, "aadhar": aadhar, "visitor": None, "bbox": list(bbox) if bbox else None}
    if event:
        r["event_recorded"] = True
    return r


# ── _normalize_results ────────────────────────────────────────────────────────

class TestNormalizeResults:
    def test_none_and_empty(self, publisher):
        pub, _ = publisher
        assert pub._normalize_results(None) == []
        assert pub._normalize_results([]) == []

    def test_dict_item_is_shallow_copied(self, publisher):
        pub, _ = publisher
        item = {"status": "authorised"}
        result = pub._normalize_results([item])
        result[0]["status"] = "mutated"
        assert item["status"] == "authorised"

    def test_non_dict_item_wrapped_in_raw_key(self, publisher):
        pub, _ = publisher
        assert pub._normalize_results(["not_a_dict"]) == [{"raw": "not_a_dict"}]

    def test_visitor_object_converted_to_dict(self, publisher):
        pub, _ = publisher
        v = MagicMock()
        v.id, v.name, v.aadharcard, v.tower, v.floor = 7, "Alice", "aadhar999", "T1", 6
        v.access_date, v.timestamp = "2024-01-01", "09:00:00"
        converted = pub._normalize_results([{"visitor": v}])[0]["visitor"]
        assert converted == {
            "id": 7, "name": "Alice", "aadhar": "aadhar999", "tower": "T1", "floor": 6,
            "access_date": "2024-01-01", "timestamp": "09:00:00",
        }

    def test_visitor_dict_left_alone(self, publisher):
        pub, _ = publisher
        assert pub._normalize_results([{"visitor": {"name": "A"}}])[0]["visitor"] == {"name": "A"}


# ── publish_results ───────────────────────────────────────────────────────────

class TestPublishResults:
    def _publish(self, pub, results):
        with patch.object(pub, "_save_image_locally") as save, \
             patch.object(ip, "draw_annotations", return_value=IMAGE) as draw:
            ok = pub.publish_results(IMAGE, results, IMAGE_ID, CAM_ID, TIMESTAMP)
        return ok, save, draw

    def test_saves_snapshot_when_event_recorded(self, publisher):
        pub, _ = publisher
        ok, save, draw = self._publish(pub, [_res(event=True), _res(status="no_face", bbox=None)])
        assert ok is True
        draw.assert_called_once()
        save.assert_called_once_with(IMAGE, IMAGE_ID)

    def test_no_snapshot_for_recognized_face_without_new_event(self, publisher):
        # The same person stays in view for many frames; only the event frame is kept.
        pub, _ = publisher
        ok, save, draw = self._publish(pub, [_res(status="authorised")])
        assert ok is True
        draw.assert_not_called()
        save.assert_not_called()

    def test_no_snapshot_when_no_faces(self, publisher):
        pub, _ = publisher
        ok, save, _ = self._publish(pub, [_res(status="no_face", bbox=None)])
        assert ok is True
        save.assert_not_called()

    def test_returns_false_when_saving_fails(self, publisher):
        pub, _ = publisher
        with patch.object(pub, "_save_image_locally", side_effect=OSError("disk full")), \
             patch.object(ip, "draw_annotations", return_value=IMAGE):
            assert pub.publish_results(IMAGE, [_res(event=True)], IMAGE_ID, CAM_ID, TIMESTAMP) is False


# ── saving and pruning ────────────────────────────────────────────────────────

class TestSaveAndPrune:
    def test_saves_jpeg_named_after_image_id(self, publisher, tmp_path):
        pub, _ = publisher
        with patch.object(ip, "OUTPUT_DIR", str(tmp_path)), patch.object(ip, "cv2") as cv2:
            pub._save_image_locally(IMAGE, IMAGE_ID)
        assert cv2.imwrite.call_args[0][0] == os.path.join(str(tmp_path), f"{IMAGE_ID}.jpg")

    def test_saves_at_the_configured_jpeg_quality(self, publisher, tmp_path):
        pub, _ = publisher
        with patch.object(ip, "OUTPUT_DIR", str(tmp_path)), patch.object(ip, "cv2") as cv2, \
             patch.object(ip, "ANNOTATED_JPEG_QUALITY", 80):
            pub._save_image_locally(IMAGE, IMAGE_ID)
        assert cv2.imwrite.call_args[0][2] == [cv2.IMWRITE_JPEG_QUALITY, 80]

    def test_prunes_files_older_than_the_age_limit(self, publisher, tmp_path):
        pub, _ = publisher
        now = 1_000_000_000
        for name, age_days in (("old.jpg", 10), ("recent.jpg", 1)):
            f = tmp_path / name
            f.write_bytes(b"x")
            os.utime(f, (now - age_days * 86400, now - age_days * 86400))
        with patch.object(ip, "OUTPUT_DIR", str(tmp_path)), patch.object(ip, "ANNOTATED_MAX_AGE_DAYS", 7), \
             patch.object(ip.time, "time", return_value=now):
            pub._prune()
        assert sorted(p.name for p in tmp_path.iterdir()) == ["recent.jpg"]

    def test_age_limit_off_keeps_old_files(self, publisher, tmp_path):
        pub, _ = publisher
        f = tmp_path / "old.jpg"
        f.write_bytes(b"x")
        os.utime(f, (1000, 1000))
        with patch.object(ip, "OUTPUT_DIR", str(tmp_path)), patch.object(ip, "ANNOTATED_MAX_AGE_DAYS", 0):
            pub._prune()
        assert [p.name for p in tmp_path.iterdir()] == ["old.jpg"]

    def test_prunes_oldest_beyond_limit(self, publisher, tmp_path):
        pub, _ = publisher
        for n in range(8):
            f = tmp_path / f"img{n}.jpg"
            f.write_bytes(b"x")
            os.utime(f, (1000 + n, 1000 + n))
        (tmp_path / "keep.txt").write_text("not a snapshot")

        with patch.object(ip, "OUTPUT_DIR", str(tmp_path)), patch.object(ip, "ANNOTATED_MAX_FILES", 5):
            pub._prune()

        remaining = sorted(p.name for p in tmp_path.iterdir())
        assert remaining == ["img3.jpg", "img4.jpg", "img5.jpg", "img6.jpg", "img7.jpg", "keep.txt"]

    def test_prune_runs_every_n_saves(self, publisher, tmp_path):
        pub, _ = publisher
        with patch.object(ip, "OUTPUT_DIR", str(tmp_path)), patch.object(ip, "cv2"), \
             patch.object(ip, "PRUNE_EVERY", 3), patch.object(pub, "_prune") as prune:
            for _ in range(7):
                pub._save_image_locally(IMAGE, IMAGE_ID)
        assert prune.call_count == 2

    def test_prune_ignores_missing_folder(self, publisher, tmp_path):
        pub, _ = publisher
        with patch.object(ip, "OUTPUT_DIR", str(tmp_path / "missing")):
            pub._prune()  # must not raise


# ── draw_annotations ──────────────────────────────────────────────────────────

class TestDrawAnnotations:
    def test_skips_results_without_bbox(self):
        results = [_res(event=True), _res(status="no_face", bbox=None), {"status": "no_face"}]
        with patch.object(image_utils, "cv2") as cv2:
            image_utils.draw_annotations(IMAGE, results)
        assert cv2.rectangle.call_count == 1

    def test_box_converted_from_center_format(self):
        with patch.object(image_utils, "cv2") as cv2:
            image_utils.draw_annotations(IMAGE, [_res(bbox=(100, 100, 50, 60))])
        _, p1, p2, *_ = cv2.rectangle.call_args[0]
        assert (p1, p2) == ((75, 70), (125, 130))
