"""Unit tests for face-recognizer/core/camera_learning.py and core/night.py"""
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

from core.camera_learning import CameraLearner  # noqa: E402
from core.night import is_ir, to_gray3  # noqa: E402

ID = ("employee", "emp1")


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def learner(send=None, enabled=True, cooldown=600, **kw):
    clock = Clock()
    sent, done = [], threading.Event()

    def _send(body):
        sent.append(body)
        done.set()

    return CameraLearner(enabled, "http://qdrant_api:8000/embedding/camera", cooldown, send=send or _send,
                         clock=clock, **kw), clock, sent, done


class TestCameraLearner:
    def test_offer_is_sent_in_background_with_the_api_fields(self):
        cl, _, sent, done = learner()
        assert cl.offer("org-1", "cam-1", ID, np.ones(512, dtype=np.float32), "night")
        assert done.wait(5)
        [body] = sent
        assert {k: body[k] for k in ("person_id", "person_type", "organization_id", "camera_id", "lighting")} == {
            "person_id": "emp1", "person_type": "employee", "organization_id": "org-1",
            "camera_id": "cam-1", "lighting": "night"}
        assert len(body["embedding"]) == 512 and isinstance(body["embedding"][0], float)

    def test_cooldown_per_person_and_camera(self):
        cl, clock, _, _ = learner(send=lambda body: None, cooldown=600)
        v = np.ones(512)
        assert cl.offer("org-1", "cam-1", ID, v, "day")
        assert not cl.offer("org-1", "cam-1", ID, v, "day")
        assert cl.offer("org-1", "cam-2", ID, v, "day")
        assert cl.offer("org-1", "cam-1", ("employee", "emp2"), v, "day")
        clock.t += 601
        assert cl.offer("org-1", "cam-1", ID, v, "day")

    @pytest.mark.parametrize("org, camera, vector", [(None, "cam-1", np.ones(512)), ("org-1", None, np.ones(512)),
                                                     ("org-1", "cam-1", None)])
    def test_needs_organization_camera_and_vector(self, org, camera, vector):
        cl, _, _, _ = learner(send=lambda body: None)
        assert not cl.offer(org, camera, ID, vector, "day")

    def test_disabled(self):
        cl, _, sent, _ = learner(enabled=False)
        assert not cl.offer("org-1", "cam-1", ID, np.ones(512), "day")
        assert sent == []

    def test_full_queue_drops_without_blocking(self):
        gate = threading.Event()
        cl, _, _, _ = learner(send=lambda body: gate.wait(5), max_pending=1)
        try:
            results = [cl.offer("org-1", f"cam-{n}", ID, np.ones(512), "day") for n in range(5)]
            assert results[0] and not all(results)
        finally:
            gate.set()

    def test_failed_send_keeps_the_worker_alive(self):
        calls, done = [], threading.Event()

        def flaky(body):
            calls.append(body)
            if len(calls) == 1:
                raise RuntimeError("qdrant-api down")
            done.set()

        cl, _, _, _ = learner(send=flaky)
        cl.offer("org-1", "cam-1", ID, np.ones(512), "day")
        cl.offer("org-1", "cam-2", ID, np.ones(512), "day")
        assert done.wait(5) and len(calls) == 2


class TestNight:
    def test_grey_picture_is_ir(self):
        assert is_ir(np.full((112, 112, 3), 120, dtype=np.uint8), 20)

    def test_colour_face_is_not_ir(self):
        face = np.zeros((112, 112, 3), dtype=np.uint8)
        face[:] = (60, 110, 190)
        assert not is_ir(face, 20)

    def test_off_when_threshold_zero(self):
        assert not is_ir(np.full((112, 112, 3), 120, dtype=np.uint8), 0)

    def test_to_gray3_matches_the_backend_copy(self):
        backend = (Path(__file__).parents[3] / "access_hub/backend/app/utils/face_prototype.py").read_text(encoding="utf-8")
        assert "cv2.COLOR_BGR2GRAY" in backend and "cv2.COLOR_GRAY2BGR" in backend
        face = np.random.default_rng(1).integers(0, 255, (112, 112, 3), dtype=np.uint8)
        out = to_gray3(face)
        assert out.shape == face.shape and (out[..., 0] == out[..., 2]).all()
