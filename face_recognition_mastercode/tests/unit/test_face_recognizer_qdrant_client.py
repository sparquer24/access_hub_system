"""Unit tests for face-recognizer/services/qdrant_client.py"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import requests

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

import services.qdrant_client as qc  # noqa: E402


def _response(json_body):
    resp = MagicMock()
    resp.json.return_value = json_body
    resp.raise_for_status.return_value = None
    return resp


MATCH = {"match_found": True, "id": "p1", "score": 0.71, "best_score": 0.71, "payload": {"employee_id": "e1"}}
NO_MATCH = {"match_found": False, "id": None, "score": None, "best_score": 0.22, "payload": None}


class TestSearch:
    def test_match_is_returned(self):
        with patch.object(qc._session, "post", return_value=_response(MATCH)):
            assert qc.search_qdrant_AMS(np.zeros(512, dtype=np.float32)) == MATCH

    def test_no_match_response_returns_none(self):
        # {"match_found": False, ...} is a non-empty dict; it must not be treated as a match
        with patch.object(qc._session, "post", return_value=_response(NO_MATCH)):
            assert qc.search_qdrant_AMS([0.0] * 512) is None

    def test_legacy_response_without_match_found_is_accepted(self):
        legacy = {"id": "p1", "score": 0.8, "payload": {"visitor_id": "v1"}}
        with patch.object(qc._session, "post", return_value=_response(legacy)):
            assert qc.search_qdrant([0.0] * 512) == legacy

    def test_http_error_returns_none(self):
        with patch.object(qc._session, "post", side_effect=requests.exceptions.ConnectionError("down")):
            assert qc.search_qdrant([0.0] * 512) is None

    def test_numpy_embedding_sent_as_list_with_timeout(self):
        with patch.object(qc._session, "post", return_value=_response(MATCH)) as post:
            qc.search_qdrant(np.ones(3, dtype=np.float32))
        _, kwargs = post.call_args
        assert kwargs["json"] == {"embedding": [1.0, 1.0, 1.0], "person_type": "visitor"}
        assert kwargs["timeout"] == 5

    def test_routes_to_correct_urls(self):
        with patch.object(qc._session, "post", return_value=_response(MATCH)) as post:
            qc.search_qdrant([0.0])
            qc.search_qdrant_AMS([0.0])
        assert [c.args[0] for c in post.call_args_list] == [qc.QDRANT_API_URL, qc.QDRANT_API_URL_AMS]


class TestSearchBatch:
    def test_one_request_with_all_embeddings(self):
        embs = np.ones((2, 3), dtype=np.float32)
        with patch.object(qc._session, "post", return_value=_response([MATCH, NO_MATCH])) as post:
            result = qc.search_qdrant_batch_AMS(embs)
        assert post.call_count == 1
        assert post.call_args.args[0] == qc.QDRANT_API_BATCH_URL_AMS
        assert post.call_args.kwargs["json"] == [{"embedding": [1.0, 1.0, 1.0], "person_type": "employee"}] * 2
        assert result == [MATCH, None]

    def test_vms_batch_url(self):
        with patch.object(qc._session, "post", return_value=_response([MATCH])) as post:
            qc.search_qdrant_batch(np.zeros((1, 3)))
        assert post.call_args.args[0] == qc.QDRANT_API_BATCH_URL

    def test_batch_urls_derived_from_single_urls(self):
        assert qc.QDRANT_API_BATCH_URL.endswith("/retrieval/batch")
        assert qc.QDRANT_API_BATCH_URL_AMS.endswith("/retrieval/batch_AMS")

    def test_empty_batch_makes_no_request(self):
        with patch.object(qc._session, "post") as post:
            assert qc.search_qdrant_batch_AMS(np.zeros((0, 512))) == []
        post.assert_not_called()

    def test_legacy_list_of_points_response(self):
        legacy = [[{"id": "p1", "score": 0.8, "payload": {"visitor_id": "v1"}}], []]
        with patch.object(qc._session, "post", return_value=_response(legacy)):
            result = qc.search_qdrant_batch(np.zeros((2, 3)))
        assert result == [legacy[0][0], None]

    def test_falls_back_to_single_requests_when_batch_endpoint_missing(self):
        missing = MagicMock(status_code=404)
        with patch.object(qc._session, "post", side_effect=[missing, _response(MATCH), _response(NO_MATCH)]) as post:
            result = qc.search_qdrant_batch_AMS(np.zeros((2, 3)))
        assert result == [MATCH, None]
        assert [c.args[0] for c in post.call_args_list] == [
            qc.QDRANT_API_BATCH_URL_AMS, qc.QDRANT_API_URL_AMS, qc.QDRANT_API_URL_AMS
        ]

    def test_http_error_returns_none_per_face(self):
        with patch.object(qc._session, "post", side_effect=requests.exceptions.Timeout("slow")):
            assert qc.search_qdrant_batch(np.zeros((3, 3))) == [None, None, None]

    def test_length_mismatch_returns_none_per_face(self):
        with patch.object(qc._session, "post", return_value=_response([MATCH])):
            assert qc.search_qdrant_batch(np.zeros((2, 3))) == [None, None]


class TestOrganizationScope:
    def test_single_search_sends_organization(self):
        with patch.object(qc._session, "post", return_value=_response(MATCH)) as post:
            qc.search_qdrant_AMS(np.ones(3, dtype=np.float32), "org-1")
        assert post.call_args.kwargs["json"] == {
            "embedding": [1.0, 1.0, 1.0],
            "organization_id": "org-1",
            "person_type": "employee",
        }

    def test_batch_search_sends_organization_with_every_query(self):
        with patch.object(qc._session, "post", return_value=_response([MATCH, NO_MATCH])) as post:
            qc.search_qdrant_batch_AMS(np.ones((2, 3), dtype=np.float32), "org-1")
        assert post.call_args.kwargs["json"] == [
            {"embedding": [1.0, 1.0, 1.0], "organization_id": "org-1", "person_type": "employee"}
        ] * 2

    def test_single_request_fallback_keeps_organization(self):
        missing = MagicMock(status_code=404)
        with patch.object(qc._session, "post", side_effect=[missing, _response(MATCH)]) as post:
            qc.search_qdrant_batch(np.ones((1, 3), dtype=np.float32), "org-1")
        assert post.call_args_list[1].kwargs["json"]["organization_id"] == "org-1"

    def test_no_organization_sends_no_key(self):
        with patch.object(qc._session, "post", return_value=_response([MATCH])) as post:
            qc.search_qdrant_batch(np.ones((1, 3), dtype=np.float32))
        assert "organization_id" not in post.call_args.kwargs["json"][0]
