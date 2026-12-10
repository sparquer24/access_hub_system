"""
API tests for qdrant-api against an in-memory Qdrant (no server needed).

Run from access_hub/qdrant-api:
    pip install -r requirements.txt pytest httpx
    python -m pytest tests
"""
import sys
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from qdrant_client.http import models

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.services.qdrant_handler as handler  # noqa: E402
from app.config import COLLECTION_NAME, SCORE_THRESHOLD  # noqa: E402
from main import app  # noqa: E402

DIM = 512


def unit(seed):
    v = np.random.default_rng(seed).normal(size=DIM)
    return (v / np.linalg.norm(v)).tolist()


def near(vec, noise, seed):
    """A vector with cosine similarity ~ 1/sqrt(1+noise^2) to vec."""
    v = np.array(vec) + noise * np.array(unit(seed))
    return (v / np.linalg.norm(v)).tolist()


@pytest.fixture
def client(monkeypatch):
    memory = QdrantClient(":memory:")
    monkeypatch.setattr(handler, "client", memory)
    with TestClient(app) as c:  # runs startup hook, which creates the unified collection
        yield c


def count_person(person_type, person_id, organization_id=None):
    conditions = [
        models.FieldCondition(key="person_type", match=models.MatchValue(value=person_type)),
        models.FieldCondition(key="person_id", match=models.MatchValue(value=person_id)),
    ]
    if organization_id:
        conditions.append(
            models.FieldCondition(key="organization_id", match=models.MatchValue(value=organization_id))
        )
    return handler.client.count(
        collection_name=COLLECTION_NAME,
        count_filter=models.Filter(must=conditions),
        exact=True,
    ).count


class TestEnrollment:
    def test_single_employee_embedding(self, client):
        r = client.post(
            "/embedding",
            json={"visitor_id": "e1", "person_type": "employee", "embedding": unit(1), "organization_id": "org-1"},
        )
        assert r.status_code == 200
        assert len(r.json()["ids"]) == 1
        assert count_person("employee", "e1", "org-1") == 1

    def test_single_visitor_embedding(self, client):
        r = client.post(
            "/embedding",
            json={"visitor_id": "v1", "person_type": "visitor", "embedding": unit(2), "organization_id": "org-1"},
        )
        assert r.status_code == 200
        assert len(r.json()["ids"]) == 1
        assert count_person("visitor", "v1", "org-1") == 1

    def test_multiple_embeddings_one_per_photo(self, client):
        r = client.post(
            "/embedding",
            json={
                "visitor_id": "e1",
                "person_type": "employee",
                "embeddings": [unit(1), unit(2), unit(3), unit(4), unit(5)],
                "organization_id": "org-1",
            },
        )
        assert r.status_code == 200
        assert len(r.json()["ids"]) == 5
        assert count_person("employee", "e1", "org-1") == 5

    def test_reenrollment_replaces_previous_vectors(self, client):
        client.post(
            "/embedding",
            json={"visitor_id": "e1", "person_type": "employee", "embeddings": [unit(1), unit(2), unit(3)]},
        )
        client.post(
            "/embedding",
            json={"visitor_id": "e1", "person_type": "employee", "embedding": unit(4)},
        )
        assert count_person("employee", "e1") == 1

    def test_reenrollment_leaves_other_people_alone(self, client):
        client.post("/embedding", json={"visitor_id": "e1", "person_type": "employee", "embedding": unit(1)})
        client.post("/embedding", json={"visitor_id": "e2", "person_type": "employee", "embedding": unit(2)})
        client.post("/embedding", json={"visitor_id": "v1", "person_type": "visitor", "embedding": unit(3)})
        client.post("/embedding", json={"visitor_id": "e1", "person_type": "employee", "embedding": unit(4)})
        assert count_person("employee", "e1") == 1
        assert count_person("employee", "e2") == 1
        assert count_person("visitor", "v1") == 1

    def test_duplicate_face_across_types_in_same_org_returns_409(self, client):
        face = unit(10)
        r1 = client.post(
            "/embedding",
            json={"visitor_id": "e1", "person_type": "employee", "embedding": face, "organization_id": "org-1"},
        )
        assert r1.status_code == 200

        r2 = client.post(
            "/embedding",
            json={
                "visitor_id": "v1",
                "person_type": "visitor",
                "embedding": near(face, 0.05, 11),
                "organization_id": "org-1",
            },
        )
        assert r2.status_code == 409
        detail = r2.json()["detail"]
        assert detail["duplicate"] is True
        assert detail["existing_person_type"] == "employee"
        assert detail["existing_person_id"] == "e1"

    def test_same_face_in_different_orgs_is_allowed(self, client):
        face = unit(12)
        assert client.post(
            "/embedding",
            json={"visitor_id": "e1", "person_type": "employee", "embedding": face, "organization_id": "org-1"},
        ).status_code == 200
        assert client.post(
            "/embedding",
            json={"visitor_id": "v1", "person_type": "visitor", "embedding": face, "organization_id": "org-2"},
        ).status_code == 200

    @pytest.mark.parametrize(
        "body",
        [
            {"visitor_id": "e1", "person_type": "employee"},
            {"visitor_id": "e1", "person_type": "employee", "embeddings": []},
            {"visitor_id": "e1", "person_type": "invalid", "embedding": [0.0]},
        ],
    )
    def test_invalid_payload_rejected(self, client, body):
        assert client.post("/embedding", json=body).status_code == 422

    def test_storage_failure_returns_error_status(self, client, monkeypatch):
        def broken(*a, **k):
            raise RuntimeError("qdrant down")

        monkeypatch.setattr(handler.client, "upsert", broken)
        r = client.post("/embedding", json={"visitor_id": "e1", "person_type": "employee", "embedding": unit(1)})
        assert r.status_code == 500


class TestDelete:
    def test_delete_employee_removes_all_vectors(self, client):
        client.post(
            "/embedding",
            json={"visitor_id": "e1", "person_type": "employee", "embeddings": [unit(1), unit(2)]},
        )
        r = client.delete("/embedding/employee/e1")
        assert r.status_code == 200
        assert r.json() == {"deleted": 2}
        assert count_person("employee", "e1") == 0

    def test_delete_visitor_removes_all_vectors(self, client):
        client.post(
            "/embedding",
            json={"visitor_id": "v1", "person_type": "visitor", "embeddings": [unit(3), unit(4), unit(5)]},
        )
        r = client.delete("/embedding/visitor/v1")
        assert r.status_code == 200
        assert r.json() == {"deleted": 3}
        assert count_person("visitor", "v1") == 0

    def test_deleted_person_no_longer_matches(self, client):
        face = unit(7)
        client.post("/embedding", json={"visitor_id": "v1", "person_type": "visitor", "embedding": face})
        client.delete("/embedding/visitor/v1")
        r = client.post("/retrieval/single", json={"embedding": near(face, 0.3, 9), "person_type": "visitor"})
        assert r.status_code == 200
        assert r.json()["match_found"] is False

    def test_delete_unknown_person_is_ok(self, client):
        r = client.delete("/embedding/employee/nobody")
        assert r.status_code == 200
        assert r.json() == {"deleted": 0}

    def test_delete_invalid_person_type_returns_400(self, client):
        r = client.delete("/embedding/robot/x1")
        assert r.status_code == 400


class TestRetrieval:
    def test_match_above_threshold(self, client):
        face = unit(7)
        client.post("/embedding", json={"visitor_id": "e1", "person_type": "employee", "embedding": face})
        r = client.post("/retrieval/single", json={"embedding": near(face, 0.3, 9), "person_type": "employee"}).json()
        assert r["match_found"] is True
        assert r["payload"]["person_id"] == "e1"
        assert r["payload"]["person_type"] == "employee"
        assert r["score"] >= SCORE_THRESHOLD

    def test_stranger_below_threshold_reports_best_score(self, client):
        client.post("/embedding", json={"visitor_id": "e1", "person_type": "employee", "embedding": unit(1)})
        r = client.post("/retrieval/single", json={"embedding": unit(99), "person_type": "employee"}).json()
        assert r["match_found"] is False
        assert r["payload"] is None
        assert r["best_score"] is not None

    def test_empty_collection(self, client):
        r = client.post("/retrieval/single", json={"embedding": unit(1)}).json()
        assert r["match_found"] is False
        assert r["best_score"] is None

    def test_multi_photo_visitor_enrollment_matches_any_angle(self, client):
        frontal, left, right, up, down = unit(1), unit(2), unit(3), unit(4), unit(5)
        client.post(
            "/embedding",
            json={"visitor_id": "v1", "person_type": "visitor", "embeddings": [frontal, left, right, up, down]},
        )
        r = client.post("/retrieval/single", json={"embedding": near(down, 0.3, 9), "person_type": "visitor"}).json()
        assert r["match_found"] is True
        assert r["payload"]["person_id"] == "v1"
        assert r["payload"]["person_type"] == "visitor"

    def test_person_type_filter_isolates_employees_and_visitors(self, client):
        face_emp, face_vis = unit(21), unit(22)
        client.post("/embedding", json={"visitor_id": "e1", "person_type": "employee", "embedding": face_emp})
        client.post("/embedding", json={"visitor_id": "v1", "person_type": "visitor", "embedding": face_vis})

        emp_search = client.post(
            "/retrieval/single", json={"embedding": face_vis, "person_type": "employee"}
        ).json()
        assert emp_search["match_found"] is False

        vis_search = client.post(
            "/retrieval/single", json={"embedding": face_vis, "person_type": "visitor"}
        ).json()
        assert vis_search["match_found"] is True
        assert vis_search["payload"]["person_id"] == "v1"

    def test_organization_filter_scopes_search(self, client):
        face = unit(30)
        client.post(
            "/embedding",
            json={"visitor_id": "v1", "person_type": "visitor", "embedding": face, "organization_id": "org-a"},
        )
        wrong_org = client.post(
            "/retrieval/single",
            json={"embedding": face, "organization_id": "org-b", "person_type": "visitor"},
        ).json()
        assert wrong_org["match_found"] is False

        right_org = client.post(
            "/retrieval/single",
            json={"embedding": face, "organization_id": "org-a", "person_type": "visitor"},
        ).json()
        assert right_org["match_found"] is True
        assert right_org["payload"]["person_id"] == "v1"

    def test_batch_returns_one_result_per_face_and_respects_per_query_filters(self, client):
        emp_face, vis_face = unit(40), unit(50)
        client.post(
            "/embedding",
            json={"visitor_id": "e1", "person_type": "employee", "embedding": emp_face, "organization_id": "org-a"},
        )
        client.post(
            "/embedding",
            json={"visitor_id": "v1", "person_type": "visitor", "embedding": vis_face, "organization_id": "org-b"},
        )

        queries = [
            {"embedding": near(emp_face, 0.2, 61), "person_type": "employee", "organization_id": "org-a"},
            {"embedding": near(vis_face, 0.2, 62), "person_type": "employee", "organization_id": "org-a"},
            {"embedding": near(vis_face, 0.2, 63), "person_type": "visitor", "organization_id": "org-b"},
        ]
        results = client.post("/retrieval/batch", json=queries).json()
        assert len(results) == 3
        assert results[0]["match_found"] is True
        assert results[0]["payload"]["person_id"] == "e1"
        assert results[1]["match_found"] is False
        assert results[2]["match_found"] is True
        assert results[2]["payload"]["person_id"] == "v1"


class TestRunnerUp:
    def test_second_score_is_best_other_person(self, client):
        face = unit(10)
        client.post(
            "/embedding",
            json={"visitor_id": "e1", "person_type": "employee", "embeddings": [face, near(face, 0.1, 5)]},
        )
        client.post(
            "/embedding",
            json={"visitor_id": "e2", "person_type": "employee", "embedding": near(face, 0.5, 6)},
        )
        r = client.post("/retrieval/single", json={"embedding": face, "person_type": "employee"}).json()
        assert r["match_found"] is True
        assert r["payload"]["person_id"] == "e1"
        assert r["second_score"] is not None
        assert r["second_score"] < r["score"]

    def test_second_score_none_when_only_one_person_with_five_angles(self, client):
        face = unit(10)
        angles = [face, near(face, 0.05, 1), near(face, 0.08, 2), near(face, 0.1, 3), near(face, 0.12, 4)]
        client.post("/embedding", json={"visitor_id": "e1", "person_type": "employee", "embeddings": angles})
        [r] = client.post("/retrieval/batch", json=[{"embedding": face, "person_type": "employee"}]).json()
        assert r["match_found"] is True
        assert r["second_score"] is None

    def test_angle_enrollment_closest_view_wins(self, client):
        def person(seed):
            frontal = unit(seed)
            return [
                frontal,
                near(frontal, 0.3, seed + 100),
                near(frontal, 0.3, seed + 200),
                near(frontal, 0.3, seed + 300),
                near(frontal, 0.3, seed + 400),
            ]

        p1 = person(10)
        p2 = person(20)
        client.post("/embedding", json={"visitor_id": "v1", "person_type": "visitor", "embeddings": p1})
        client.post("/embedding", json={"visitor_id": "v2", "person_type": "visitor", "embeddings": p2})

        r = client.post("/retrieval/single", json={"embedding": near(p1[2], 0.25, 99), "person_type": "visitor"}).json()
        assert r["match_found"] is True
        assert r["payload"]["person_id"] == "v1"
        assert r["second_score"] is not None
        assert r["score"] > r["second_score"]
