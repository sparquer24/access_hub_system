"""Unit tests for face-recognizer/core/camera_runtime.py (per-camera switches + counters)"""
import sys
from pathlib import Path
from unittest.mock import MagicMock

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

from core import camera_runtime  # noqa: E402
from core.camera_runtime import CameraRuntime  # noqa: E402

META = {"camera_id": "cam-1", "organization_id": "org-1", "recognition": True}


def _runtime(flags, log_sender=None):
    client = MagicMock()
    client.hmget.return_value = flags
    return CameraRuntime(redis_client=client, log_sender=log_sender), client


class TestAllowed:
    def test_enabled_camera_is_processed(self):
        rt, _ = _runtime([b"1", b"1", b"1", b"org-1"])
        assert rt.allowed(META) == (True, True)

    def test_disabled_camera_is_dropped(self):
        rt, _ = _runtime([b"0", b"0", b"0", b"org-1"])
        assert rt.allowed(META) == (False, False)

    def test_recognition_off_detects_only(self):
        rt, _ = _runtime([b"1", b"1", b"0", b"org-1"])
        assert rt.allowed(META) == (True, False)

    def test_header_can_switch_recognition_off(self):
        rt, _ = _runtime([b"1", b"1", b"1", b"org-1"])
        assert rt.allowed(dict(META, recognition=False)) == (True, False)

    def test_frame_claiming_another_organization_is_dropped(self):
        rt, _ = _runtime([b"1", b"1", b"1", b"org-2"])
        assert rt.allowed(META) == (False, False)

    def test_unknown_camera_fails_open(self):
        rt, _ = _runtime([None, None, None, None])
        assert rt.allowed(META) == (True, True)

    def test_legacy_frame_without_camera_id_is_processed(self):
        rt, client = _runtime([b"0", b"0", b"0", b"org-1"])
        assert rt.allowed({"camera_id": None, "recognition": True}) == (True, True)
        client.hmget.assert_not_called()

    def test_flags_are_cached(self):
        rt, client = _runtime([b"1", b"1", b"1", b"org-1"])
        for _ in range(50):
            rt.allowed(META)
        assert client.hmget.call_count == 1

    def test_redis_down_fails_open(self):
        rt, client = _runtime(None)
        client.hmget.side_effect = ConnectionError("down")
        assert rt.allowed(META) == (True, True)


class TestRecord:
    def test_counters_flushed_per_camera(self, monkeypatch):
        rt, client = _runtime([b"1", b"1", b"1", b"org-1"])
        rt.record(META, faces=2, recognized=1)
        rt.flush()
        pipe = client.pipeline.return_value
        incr = {(c.args[0], c.args[1]): c.args[2] for c in pipe.hincrby.call_args_list}
        assert incr[("cam:proc:cam-1", "frames_processed")] == 1
        assert incr[("cam:proc:cam-1", "faces_detected")] == 2
        assert incr[("cam:proc:cam-1", "faces_recognized")] == 1
        fields = pipe.hset.call_args.kwargs["mapping"]
        assert fields["organization_id"] == "org-1"
        assert "last_recognition_at" in fields

    def test_recognition_errors_logged_at_most_every_five_minutes(self):
        sent = []
        rt, _ = _runtime([b"1"] * 3 + [b"org-1"], log_sender=sent.extend)
        for _ in range(10):
            rt.record(META, faces=1, error="face search failed: timeout")
        assert len(sent) == 1
        assert sent[0]["event_type"] == "recognition_error" and sent[0]["camera_id"] == "cam-1"
