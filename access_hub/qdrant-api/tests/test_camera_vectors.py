"""
Camera-look enrollment variants (cctv / night) and camera vectors learned from confirmed faces.
In-memory Qdrant, like test_api.py.
"""
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from qdrant_client.http import models

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.services.qdrant_handler as handler  # noqa: E402
from app.config import COLLECTION_NAME  # noqa: E402
from main import app  # noqa: E402

DIM = 512
ORG = "org-1"


def unit(seed):
    v = np.random.default_rng(seed).normal(size=DIM)
    return (v / np.linalg.norm(v)).tolist()


def near(vec, noise, seed):
    """A vector with cosine similarity ~ 1/sqrt(1+noise^2) to vec."""
    v = np.array(vec) + noise * np.array(unit(seed))
    return (v / np.linalg.norm(v)).tolist()


def mix(a, b, wa):
    v = wa * np.array(a) + (1 - wa) * np.array(b)
    return (v / np.linalg.norm(v)).tolist()


@pytest.fixture
def client(monkeypatch):
    memory = QdrantClient(":memory:")
    monkeypatch.setattr(handler, "client", memory)
    monkeypatch.setattr(handler, "CAMERA_LEARN_ENABLED", True)  # off by default
    with TestClient(app) as c:
        yield c


def enroll(client, person_id, vectors, variants=None, person_type="employee", org=ORG):
    body = {"visitor_id": person_id, "person_type": person_type, "embeddings": vectors, "organization_id": org}
    if variants is not None:
        body["variants"] = variants
    return client.post("/embedding", json=body)


def points(person_id, variant=None):
    must = [models.FieldCondition(key="person_id", match=models.MatchValue(value=person_id))]
    if variant:
        must.append(models.FieldCondition(key="variant", match=models.MatchValue(value=variant)))
    found, _ = handler.client.scroll(collection_name=COLLECTION_NAME, scroll_filter=models.Filter(must=must),
                                     limit=1000, with_payload=True)
    return found


def learn(client, person_id, vector, camera="cam-1", lighting="day", person_type="employee", org=ORG):
    return client.post("/embedding/camera", json={
        "person_id": person_id, "person_type": person_type, "organization_id": org,
        "camera_id": camera, "lighting": lighting, "embedding": vector,
    })


class TestEnrollmentVariants:
    def test_variants_are_stored_on_each_vector(self, client):
        p = unit(1)
        r = enroll(client, "e1", [p, near(p, 0.5, 2), near(p, 0.6, 3)], ["photo", "cctv", "night"])
        assert r.status_code == 200
        assert sorted(pt.payload["variant"] for pt in points("e1")) == ["cctv", "night", "photo"]

    def test_without_variants_every_vector_is_a_photo(self, client):
        p = unit(1)
        assert enroll(client, "e1", [p, near(p, 0.3, 2)]).status_code == 200
        assert {pt.payload["variant"] for pt in points("e1")} == {"photo"}

    @pytest.mark.parametrize("variants", [["photo"], ["photo", "blurry"]])
    def test_bad_variants_rejected(self, client, variants):
        p = unit(1)
        assert enroll(client, "e1", [p, near(p, 0.3, 2)], variants).status_code == 422

    def test_duplicate_check_ignores_camera_look_copies(self, client):
        # An employee's cctv copy happens to resemble a visitor's photo: not the same face
        employee_photo, visitor_photo = unit(1), unit(2)
        assert enroll(client, "e1", [employee_photo, near(visitor_photo, 0.3, 3)],
                      ["photo", "cctv"]).status_code == 200
        r = enroll(client, "v1", [visitor_photo], person_type="visitor")
        assert r.status_code == 200
        # ... and a visitor's night copy resembling the employee's photo is not checked either
        r = enroll(client, "v2", [unit(4), near(employee_photo, 0.3, 5)], ["photo", "night"], person_type="visitor")
        assert r.status_code == 200

    def test_duplicate_photo_still_rejected(self, client):
        p = unit(1)
        assert enroll(client, "e1", [p, near(p, 0.5, 2)], ["photo", "cctv"]).status_code == 200
        r = enroll(client, "v1", [near(p, 0.2, 3), unit(9)], ["photo", "cctv"], person_type="visitor")
        assert r.status_code == 409

    def test_second_person_found_when_one_person_has_many_vectors(self, client):
        # 5 photos x 3 variants + camera vectors: more than the old 15-point search window
        a = unit(1)
        vecs = [near(a, 0.25, s) for s in range(10, 30)]
        assert enroll(client, "e1", vecs).status_code == 200
        b = unit(2)
        assert enroll(client, "e2", [mix(a, b, 0.55)]).status_code == 200
        r = client.post("/retrieval/single", json={"embedding": a, "organization_id": ORG}).json()
        assert r["payload"]["person_id"] == "e1"
        assert r["second_score"] is not None


class TestCameraVectors:
    def test_confirmed_face_is_stored_and_then_matches(self, client):
        photo = unit(1)
        enroll(client, "e1", [photo])
        cam_face = near(photo, 1.2, 2)  # ~0.64 to the photo
        r = learn(client, "e1", cam_face, lighting="night").json()
        assert r["stored"] is True
        [pt] = points("e1", "camera")
        assert pt.payload["camera_id"] == "cam-1" and pt.payload["lighting"] == "night"
        assert pt.payload["organization_id"] == ORG
        # The next pass looks like the camera face, not like the photo
        probe = near(cam_face, 0.4, 3)
        m = client.post("/retrieval/single", json={"embedding": probe, "organization_id": ORG}).json()
        assert m["match_found"] and m["payload"]["person_id"] == "e1"
        assert m["score"] > 0.85

    def test_weak_face_is_not_stored(self, client):
        enroll(client, "e1", [unit(1)])
        r = learn(client, "e1", near(unit(1), 3.0, 2)).json()  # ~0.32
        assert r == {**r, "stored": False, "reason": "weak"}
        assert points("e1", "camera") == []

    def test_face_close_to_another_person_is_not_stored(self, client):
        a, b = unit(1), unit(2)
        enroll(client, "e1", [a])
        enroll(client, "e2", [b])
        r = learn(client, "e1", mix(a, b, 0.53)).json()
        assert r["reason"] == "ambiguous"
        assert points("e1", "camera") == []

    def test_unknown_person_is_not_stored(self, client):
        enroll(client, "e1", [unit(1)])
        assert learn(client, "nobody", unit(1)).json()["stored"] is False
        assert points("nobody") == []

    def test_other_organization_photos_do_not_count(self, client):
        p = unit(1)
        enroll(client, "e1", [p], org="org-2")
        assert learn(client, "e1", near(p, 0.5, 2), org=ORG).json()["stored"] is False

    def test_camera_vectors_never_vouch_for_new_ones(self, client):
        # Only enrolled vectors decide: a chain of camera faces can't drift away from the person
        photo = unit(1)
        enroll(client, "e1", [photo])
        first = near(photo, 1.4, 2)  # ~0.58 to the photo
        assert learn(client, "e1", first).json()["stored"] is True
        # `first` with most of its photo component taken out: still close to `first`, far from the photo
        f, p = np.array(first), np.array(photo)
        drifted = f - 0.8 * float(f @ p) * p
        drifted = (drifted / np.linalg.norm(drifted)).tolist()
        assert float(np.dot(drifted, first)) > 0.8 and float(np.dot(drifted, photo)) < 0.3
        assert learn(client, "e1", drifted).json()["reason"] == "weak"

    def test_near_copy_refreshes_instead_of_adding(self, client):
        photo = unit(1)
        enroll(client, "e1", [photo])
        face = near(photo, 1.0, 2)
        assert learn(client, "e1", face).json()["stored"] is True
        [before] = points("e1", "camera")
        r = learn(client, "e1", near(face, 0.1, 3)).json()
        assert r["reason"] == "refreshed"
        [after] = points("e1", "camera")
        assert after.id == before.id and after.payload["ts"] >= before.payload["ts"]

    def test_cap_per_camera_and_lighting_drops_the_oldest(self, client, monkeypatch):
        monkeypatch.setattr(handler, "CAMERA_LEARN_MAX_PER_CAMERA", 2)
        photo = unit(1)
        enroll(client, "e1", [photo])
        ids = []
        for s in range(3):
            r = learn(client, "e1", near(photo, 1.0, 100 + s)).json()
            assert r["stored"], r
            ids.append(r["id"])
        kept = {pt.id for pt in points("e1", "camera")}
        assert kept == set(ids[1:])
        # Another camera has its own slots
        assert learn(client, "e1", near(photo, 1.0, 200), camera="cam-2").json()["stored"]
        assert len(points("e1", "camera")) == 3

    def test_cap_per_person(self, client, monkeypatch):
        monkeypatch.setattr(handler, "CAMERA_LEARN_MAX_PER_PERSON", 3)
        photo = unit(1)
        enroll(client, "e1", [photo])
        for s in range(5):
            assert learn(client, "e1", near(photo, 1.0, 300 + s), camera=f"cam-{s}").json()["stored"]
        assert len(points("e1", "camera")) == 3

    def test_reenrollment_and_delete_remove_camera_vectors(self, client):
        photo = unit(1)
        enroll(client, "e1", [photo])
        learn(client, "e1", near(photo, 1.0, 2))
        enroll(client, "e1", [photo])
        assert points("e1", "camera") == []
        learn(client, "e1", near(photo, 1.0, 3))
        assert client.delete("/embedding/employee/e1").json()["deleted"] == 2
        assert points("e1") == []

    def test_old_camera_vectors_expire(self, client):
        photo = unit(1)
        enroll(client, "e1", [photo])
        old = time.time() - (handler.CAMERA_LEARN_MAX_AGE_DAYS + 1) * 86400
        handler.learn_camera_vector("e1", "employee", ORG, "cam-1", "day", near(photo, 1.0, 2), now=old)
        learn(client, "e1", near(photo, 1.0, 3), camera="cam-2")
        handler.expire_camera_vectors()
        [left] = points("e1", "camera")
        assert left.payload["camera_id"] == "cam-2"
        assert len(points("e1", "photo")) == 1

    def test_disabled(self, client, monkeypatch):
        monkeypatch.setattr(handler, "CAMERA_LEARN_ENABLED", False)
        enroll(client, "e1", [unit(1)])
        assert learn(client, "e1", unit(1)).json() == {"stored": False, "reason": "disabled"}

    @pytest.mark.parametrize("change", [{"lighting": "dusk"}, {"organization_id": ""}, {"embedding": []},
                                        {"person_type": "guest"}])
    def test_invalid_request(self, client, change):
        body = {"person_id": "e1", "person_type": "employee", "organization_id": ORG, "camera_id": "c",
                "lighting": "day", "embedding": unit(1), **change}
        assert client.post("/embedding/camera", json=body).status_code == 422
