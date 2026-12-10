"""Unit tests for face-recognizer/core/message_parser.py"""
import json
import sys
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

from core.message_parser import MessageParser


@pytest.fixture
def parser():
    return MessageParser()


def _make_frame_body():
    buf = BytesIO()
    np.save(buf, np.zeros((480, 640, 3), dtype=np.uint8))
    return buf.getvalue()


def _make_props(headers):
    props = MagicMock()
    props.headers = headers
    return props


class TestParseMessage:
    def test_valid_message_returns_all_fields(self, parser):
        bboxes = [[10.0, 20.0, 30.0, 40.0]]
        image_id = "VMS_T1_F2_P3_1717000000.5"
        props = _make_props({"image_id": image_id, "bboxes": json.dumps(bboxes)})
        body = _make_frame_body()

        result = parser.parse_message(props, body)

        assert len(result) == 6
        r_image_id, r_cam_id, r_timestamp, r_bboxes, r_image, r_meta = result
        assert r_image_id == image_id
        assert r_bboxes == bboxes
        assert isinstance(r_image, np.ndarray)

    def test_raises_when_image_id_header_missing(self, parser):
        props = _make_props({"bboxes": "[]"})
        with pytest.raises(ValueError, match="Missing required headers"):
            parser.parse_message(props, _make_frame_body())

    def test_raises_when_bboxes_header_missing(self, parser):
        props = _make_props({"image_id": "VMS_T1_F2_P3_1717000000.0"})
        with pytest.raises(ValueError, match="Missing required headers"):
            parser.parse_message(props, _make_frame_body())

    def test_raises_when_both_headers_missing(self, parser):
        props = _make_props({})
        with pytest.raises(ValueError, match="Missing required headers"):
            parser.parse_message(props, _make_frame_body())

    def test_none_headers_treated_as_empty(self, parser):
        props = _make_props(None)
        with pytest.raises(ValueError, match="Missing required headers"):
            parser.parse_message(props, _make_frame_body())

    def test_bboxes_parsed_from_json(self, parser):
        bboxes = [[1.0, 2.0, 3.0, 4.0], [5.0, 6.0, 7.0, 8.0]]
        props = _make_props({
            "image_id": "VMS_T1_F2_P3_1717000000.0",
            "bboxes": json.dumps(bboxes),
        })
        _, _, _, r_bboxes, _, _ = parser.parse_message(props, _make_frame_body())
        assert r_bboxes == bboxes

    def test_empty_bboxes_list_parsed_correctly(self, parser):
        props = _make_props({
            "image_id": "VMS_T1_F2_P3_1717000000.0",
            "bboxes": "[]",
        })
        _, _, _, r_bboxes, _, _ = parser.parse_message(props, _make_frame_body())
        assert r_bboxes == []

    def test_image_body_loaded_as_numpy_array(self, parser):
        frame = np.ones((100, 100, 3), dtype=np.uint8) * 128
        buf = BytesIO()
        np.save(buf, frame)
        props = _make_props({
            "image_id": "VMS_T1_F2_P3_1717000000.0",
            "bboxes": "[]",
        })
        _, _, _, _, r_image, _ = parser.parse_message(props, buf.getvalue())
        np.testing.assert_array_equal(r_image, frame)

    def test_encoding_header_passed_to_decoder(self, parser):
        import core.message_parser as mp
        props = _make_props({
            "image_id": "VMS_T1_F2_P3_1717000000.0",
            "bboxes": "[]",
            "encoding": "jpeg",
        })
        with patch.object(mp, "decode_frame", return_value="decoded") as dec:
            *_, r_image, _ = parser.parse_message(props, b"jpeg-bytes")
        dec.assert_called_once_with(b"jpeg-bytes", "jpeg")
        assert r_image == "decoded"

    def test_missing_encoding_header_defaults_to_npy(self, parser):
        import core.message_parser as mp
        props = _make_props({"image_id": "VMS_T1_F2_P3_1717000000.0", "bboxes": "[]"})
        with patch.object(mp, "decode_frame") as dec:
            parser.parse_message(props, b"body")
        dec.assert_called_once_with(b"body", "npy")

    def test_cam_id_extracted_from_image_id(self, parser):
        props = _make_props({
            "image_id": "VMS_T1_F2_P3_1717000000.0",
            "bboxes": "[]",
        })
        _, cam_id, _, _, _, _ = parser.parse_message(props, _make_frame_body())
        assert cam_id == "VMS_T1_F2_P3"

    def test_timestamp_extracted_from_image_id(self, parser):
        props = _make_props({
            "image_id": "VMS_T1_F2_P3_1717000000.5",
            "bboxes": "[]",
        })
        _, _, timestamp, _, _, _ = parser.parse_message(props, _make_frame_body())
        assert timestamp == pytest.approx(1717000000.5)


class TestSchema2Headers:
    """Frames from current extractors carry camera/organization info in headers."""

    HEADERS = {
        "image_id": "3f1c-cam-uuid_1717000000.5",
        "bboxes": "[]",
        "schema": 2,
        "camera_key": "3f1c-cam-uuid",
        "camera_id": "3f1c-cam-uuid",
        "organization_id": "org-1",
        "project": "AMS",
        "direction": "CHECK_OUT",
        "floor": "Ground Floor",
        "ts": 1717000000.5,
    }

    def test_meta_read_from_headers(self, parser):
        *_, meta = parser.parse_message(_make_props(dict(self.HEADERS)), _make_frame_body())
        assert meta == {
            "project_name": "AMS",
            "camera_key": "3f1c-cam-uuid",
            "camera_id": "3f1c-cam-uuid",
            "organization_id": "org-1",
            "direction": "CHECK_OUT",
            "camera_floor": "Ground Floor",
            "timestamp": pytest.approx(1717000000.5),
            "recognition": True,
        }

    def test_uuid_camera_id_is_not_parsed(self, parser):
        # A cameras-table UUID has no PROJECT_TOWER_FLOOR_POSITION parts; it must not raise
        _, cam_id, timestamp, *_ = parser.parse_message(_make_props(dict(self.HEADERS)), _make_frame_body())
        assert cam_id == "3f1c-cam-uuid"
        assert timestamp == pytest.approx(1717000000.5)

    def test_empty_ids_become_none(self, parser):
        headers = dict(self.HEADERS, camera_id="", organization_id="")
        *_, meta = parser.parse_message(_make_props(headers), _make_frame_body())
        assert meta["camera_id"] is None
        assert meta["organization_id"] is None


class TestLegacyImageId:
    """Older frames only encode camera info in image_id and carry no organization."""

    def _meta(self, parser, image_id):
        *_, meta = parser.parse_message(_make_props({"image_id": image_id, "bboxes": "[]"}), _make_frame_body())
        return meta

    def test_entry_position_is_check_in(self, parser):
        meta = self._meta(parser, "AMS_A_01_entry_1717000000.0")
        assert meta["project_name"] == "AMS"
        assert meta["direction"] == "CHECK_IN"
        assert meta["camera_floor"] == "01"

    def test_other_position_is_check_out(self, parser):
        assert self._meta(parser, "AMS_A_01_exit_1717000000.0")["direction"] == "CHECK_OUT"

    def test_no_organization_or_camera_row(self, parser):
        meta = self._meta(parser, "AMS_A_01_entry_1717000000.0")
        assert meta["organization_id"] is None
        assert meta["camera_id"] is None
        assert meta["camera_key"] == "AMS_A_01_entry"

    def test_malformed_legacy_id_raises(self, parser):
        with pytest.raises(ValueError):
            self._meta(parser, "not-a-camera-id_1717000000.0")
