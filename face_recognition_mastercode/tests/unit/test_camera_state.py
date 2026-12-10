"""Unit tests for frame-extractor/core/camera_state.py (live state + preview thumbnails)"""
import sys
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

if isinstance(sys.modules.get("cv2"), MagicMock):
    del sys.modules["cv2"]
cv2 = pytest.importorskip("cv2")

_fe_path = str(Path(__file__).parents[2] / "frame-extractor")
if _fe_path not in sys.path:
    sys.path.insert(0, _fe_path)

from core import camera_state  # noqa: E402
from core.camera_state import CameraStateReporter, make_thumbnail  # noqa: E402

FRAME = np.full((1080, 1920, 3), 90, dtype=np.uint8)


def _reporter(watched=False, **kw):
    client = MagicMock()
    client.exists.return_value = 1 if watched else 0
    pipe = client.pipeline.return_value
    rep = CameraStateReporter("cam-1", "org-1", redis_client=client, **kw)
    return rep, pipe


def _writes(pipe):
    return {c.args[0]: c.kwargs["mapping"] for c in pipe.hset.call_args_list}


class TestThumbnail:
    def test_scaled_down_keeping_aspect_ratio(self):
        jpeg = make_thumbnail(FRAME, 320, 70)
        img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        assert img.shape[:2] == (180, 320)
        assert len(jpeg) < 30_000

    def test_small_frame_not_scaled_up(self):
        jpeg = make_thumbnail(np.zeros((120, 160, 3), np.uint8), 320, 70)
        assert cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR).shape[:2] == (120, 160)


class TestReporter:
    def test_state_and_preview_are_stamped_with_camera_and_organization(self):
        rep, pipe = _reporter()
        rep.on_frame(FRAME, published=True)
        writes = _writes(pipe)
        assert set(writes) == {"cam:state:cam-1", "cam:preview:cam-1"}
        assert writes["cam:state:cam-1"]["organization_id"] == "org-1"
        assert writes["cam:preview:cam-1"]["organization_id"] == "org-1"
        assert writes["cam:state:cam-1"]["width"] == 1920
        assert writes["cam:preview:cam-1"]["jpeg"][:2] == b"\xff\xd8"

    def test_writes_are_throttled(self):
        rep, pipe = _reporter(state_interval=2, preview_interval=5)
        for _ in range(20):
            rep.on_frame(FRAME, published=True)
        assert pipe.execute.call_count == 1
        assert rep.frames == 20 and rep.published == 20

    def test_keys_expire(self):
        rep, pipe = _reporter()
        rep.on_frame(FRAME, published=False)
        expired = {c.args[0] for c in pipe.expire.call_args_list}
        assert expired == {"cam:state:cam-1", "cam:preview:cam-1"}

    def test_redis_failure_never_raises_and_backs_off(self):
        rep, pipe = _reporter(state_interval=0, preview_interval=0)
        pipe.execute.side_effect = ConnectionError("down")
        rep.on_frame(FRAME, published=True)
        rep.on_frame(FRAME, published=True)  # within backoff: not attempted
        assert pipe.execute.call_count == 1

    def test_connected_event_once(self, monkeypatch):
        emitted = []
        monkeypatch.setattr(camera_state.events, "emit", lambda t, *a, **k: emitted.append(t))
        rep, _ = _reporter()
        for _ in range(3):
            rep.on_frame(FRAME, published=True)
        assert emitted == ["detection_started", "stream_connected"]

    def test_detection_off_never_reports_detection_started(self, monkeypatch):
        emitted = []
        monkeypatch.setattr(camera_state.events, "emit", lambda t, *a, **k: emitted.append(t))
        rep, _ = _reporter(detection_enabled=False)
        rep.on_frame(FRAME, published=False)
        assert emitted == ["stream_connected"]

    def test_legacy_camera_without_id_writes_nothing(self):
        client = MagicMock()
        rep = CameraStateReporter("", "org-1", redis_client=client)
        rep.on_frame(FRAME, published=True)
        client.pipeline.assert_not_called()


class TestLiveViewFallback:
    def test_nothing_written_for_live_view_while_nobody_watches(self):
        rep, pipe = _reporter()
        rep.on_frame(FRAME, published=True)
        assert "cam:live:cam-1" not in _writes(pipe)

    def test_every_frame_published_while_watched(self):
        rep, pipe = _reporter(watched=True)
        for _ in range(5):
            rep.on_frame(FRAME, published=True)
        live = [c for c in pipe.hset.call_args_list if c.args[0] == "cam:live:cam-1"]
        assert len(live) == 5
        frame = live[-1].kwargs["mapping"]
        assert frame["organization_id"] == "org-1"
        img = cv2.imdecode(np.frombuffer(frame["jpeg"], np.uint8), cv2.IMREAD_COLOR)
        assert img.shape[:2] == (540, 960)

    def test_watch_key_checked_at_most_once_a_second(self):
        rep, _ = _reporter(watched=True)
        for _ in range(20):
            rep.on_frame(FRAME, published=True)
        assert rep.redis.exists.call_count == 1

    def test_live_frames_expire_quickly(self):
        rep, pipe = _reporter(watched=True)
        rep.on_frame(FRAME, published=True)
        assert ("cam:live:cam-1", camera_state.LIVE_TTL) in [c.args for c in pipe.expire.call_args_list]
