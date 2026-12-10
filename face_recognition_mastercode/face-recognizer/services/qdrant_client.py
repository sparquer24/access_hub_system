import requests  # type: ignore
from config import QDRANT_API_URL, QDRANT_API_URL_AMS, QDRANT_API_BATCH_URL, QDRANT_API_BATCH_URL_AMS  # type: ignore
import numpy as np
from utils.logger import setup_logger  # type: ignore

logger = setup_logger("QdrantClient")

# Reuse one HTTP connection instead of opening a new one for every request.
_session = requests.Session()
# Error of the most recent search (None after a successful one), so a failed lookup isn't
# mistaken for "no match" in the camera's status.
_last_error = None


def last_error():
    return _last_error


def _set_error(error):
    global _last_error
    _last_error = error


def _to_list(embedding):
    return embedding.tolist() if isinstance(embedding, np.ndarray) else embedding


def _normalize(data):
    """
    Returns the match dict ({"id", "score", "payload", ...}) when the API reports
    a match, otherwise None.
    """
    # Older batch responses are a list of points per query; take the top one.
    if isinstance(data, list):
        data = data[0] if data else None
    # The API answers {"match_found": False, "payload": None, ...} when nothing clears
    # the threshold; that dict is truthy, so it must be checked explicitly.
    if not data or not data.get("match_found", True) or not data.get("payload"):
        logger.info(f"No match (best_score={data.get('best_score') if data else None})")
        return None
    return data


def _query(embedding, organization_id):
    """One search request; organization_id limits matches to that organization's people."""
    query = {"embedding": _to_list(embedding)}
    if organization_id:
        query["organization_id"] = organization_id
    return query


def _search(url, embedding, organization_id=None, person_type=None):
    try:
        query = _query(embedding, organization_id)
        if person_type:
            query["person_type"] = person_type
        response = _session.post(url, json=query, timeout=5)
        response.raise_for_status()
        result = _normalize(response.json())
        _set_error(None)
        return result
    except (requests.exceptions.RequestException, ValueError) as e:
        logger.error(f"Error calling qdrant search API {url}: {e}")
        _set_error(f"face search failed: {e}")
        return None


def _search_batch(batch_url, single_url, embeddings, organization_id=None, person_type=None):
    """One request for all faces in a frame. Returns a list aligned with embeddings."""
    if len(embeddings) == 0:
        return []
    try:
        queries = [_query(e, organization_id) for e in embeddings]
        if person_type:
            for q in queries:
                q["person_type"] = person_type

        response = _session.post(batch_url, json=queries, timeout=5)
        if response.status_code in (404, 405):
            # qdrant-api not upgraded yet: fall back to one request per face.
            return [_search(single_url, e, organization_id, person_type) for e in embeddings]
        response.raise_for_status()
        items = response.json()
        if not isinstance(items, list) or len(items) != len(embeddings):
            raise ValueError(f"unexpected batch response length for {len(embeddings)} queries")
        _set_error(None)
        return [_normalize(item) for item in items]
    except (requests.exceptions.RequestException, ValueError) as e:
        logger.error(f"Error calling qdrant batch search API {batch_url}: {e}")
        _set_error(f"face search failed: {e}")
        return [None] * len(embeddings)


def search_qdrant(embedding, organization_id=None):
    """Search visitors (VMS)"""
    return _search(QDRANT_API_URL, embedding, organization_id, person_type="visitor")


def search_qdrant_AMS(embedding, organization_id=None):
    """Search employees (AMS)"""
    return _search(QDRANT_API_URL_AMS, embedding, organization_id, person_type="employee")


def search_qdrant_batch(embeddings, organization_id=None):
    """Batch search visitors (VMS)"""
    return _search_batch(QDRANT_API_BATCH_URL, QDRANT_API_URL, embeddings, organization_id, person_type="visitor")


def search_qdrant_batch_AMS(embeddings, organization_id=None):
    """Batch search employees (AMS)"""
    return _search_batch(QDRANT_API_BATCH_URL_AMS, QDRANT_API_URL_AMS, embeddings, organization_id, person_type="employee")