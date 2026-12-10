import uuid
from typing import List, Dict, Any, Optional
from qdrant_client import QdrantClient
from qdrant_client.http import models
from qdrant_client.models import PointStruct
from fastapi import status, HTTPException
from app.config import QDRANT_HOST, QDRANT_PORT, VECTOR_SIZE, SCORE_THRESHOLD, COLLECTION_NAME, DUPLICATE_THRESHOLD
from app.utils.logger import setup_logger

logger = setup_logger("QdrantHandler")

client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)


def create_collection() -> bool:
    """
    Ensure unified collection exists; create if not.
    """
    try:
        if not client.collection_exists(collection_name=COLLECTION_NAME):
            client.create_collection(
                collection_name=COLLECTION_NAME,
                hnsw_config=models.HnswConfigDiff(ef_construct=50),
                vectors_config=models.VectorParams(size=VECTOR_SIZE, distance=models.Distance.COSINE)
            )
            logger.info(f"Created unified collection '{COLLECTION_NAME}'")
        else:
            logger.info(f"Unified collection '{COLLECTION_NAME}' already exists.")
        # Searches filter on organization_id AND person_type; deletes filter on person_id too. Idempotent.
        for field in ("organization_id", "person_type", "person_id"):
            client.create_payload_index(
                collection_name=COLLECTION_NAME,
                field_name=field,
                field_schema=models.PayloadSchemaType.KEYWORD,
            )
        return True
    except Exception as e:
        logger.error(f"Failed to create/check collection: {e}")
        return False


def _person_filter(key: str, value: str) -> models.Filter:
    return models.Filter(must=[models.FieldCondition(key=key, match=models.MatchValue(value=value))])


def _org_filter(organization_id: Optional[str]) -> Optional[models.Filter]:
    """Limit a search to one organization's people; None searches everyone (legacy cameras)."""
    return _person_filter("organization_id", organization_id) if organization_id else None


def _person_type_filter(person_type: str) -> models.Filter:
    """Filter by person_type: visitor or employee"""
    return _person_filter("person_type", person_type)


def _combined_filter(organization_id: Optional[str], person_type: Optional[str] = None) -> Optional[models.Filter]:
    """Combine organization_id and person_type filters"""
    filters = []
    if organization_id:
        filters.append(models.FieldCondition(key="organization_id", match=models.MatchValue(value=organization_id)))
    if person_type:
        filters.append(models.FieldCondition(key="person_type", match=models.MatchValue(value=person_type)))
    return models.Filter(must=filters) if filters else None


def delete_person_vectors(person_type: str, person_id: str, organization_id: Optional[str] = None) -> int:
    """
    Remove every vector stored for this person.
    person_type: "visitor" or "employee"
    Returns how many vectors were removed.
    """
    filter_conditions = [
        models.FieldCondition(key="person_type", match=models.MatchValue(value=person_type)),
        models.FieldCondition(key="person_id", match=models.MatchValue(value=person_id))
    ]
    if organization_id:
        filter_conditions.append(models.FieldCondition(key="organization_id", match=models.MatchValue(value=organization_id)))

    combined_filter = models.Filter(must=filter_conditions)

    count = client.count(collection_name=COLLECTION_NAME, count_filter=combined_filter, exact=True).count
    client.delete(
        collection_name=COLLECTION_NAME,
        points_selector=models.FilterSelector(filter=combined_filter),
    )
    logger.info(f"Deleted {count} vector(s) for {person_type} {person_id} from '{COLLECTION_NAME}'")
    return count


def check_duplicate_face(embedding: List[float], organization_id: str, exclude_person_type: str, exclude_person_id: str) -> Optional[Dict[str, Any]]:
    """
    Check if a face embedding matches an existing person of a DIFFERENT type in the same organization.
    Returns duplicate info if found (similarity >= DUPLICATE_THRESHOLD), else None.
    """
    # Search for matches in the OTHER person_type
    other_person_type = "employee" if exclude_person_type == "visitor" else "visitor"

    filter_conditions = [
        models.FieldCondition(key="person_type", match=models.MatchValue(value=other_person_type)),
    ]
    if organization_id:
        filter_conditions.append(models.FieldCondition(key="organization_id", match=models.MatchValue(value=organization_id)))

    combined_filter = models.Filter(must=filter_conditions)

    try:
        results = client.query_points(
            collection_name=COLLECTION_NAME,
            query=embedding,
            query_filter=combined_filter,
            limit=1,
            with_payload=True
        ).points

        if results and results[0].score >= DUPLICATE_THRESHOLD:
            payload = results[0].payload or {}
            return {
                "existing_person_type": other_person_type,
                "existing_person_id": payload.get("person_id"),
                "similarity_score": results[0].score
            }
    except Exception as e:
        logger.error(f"Duplicate check failed: {e}")

    return None


def add_embedding(person_id: str, person_type: str, vectors: List[List[float]], timestamp: str,
                  organization_id: Optional[str] = None) -> dict:
    """
    Store a person's face vectors (one per enrollment photo), replacing whatever was
    stored before for THIS person_type. Also checks for duplicate face in the OTHER type.
    Raises HTTPException 409 if duplicate face detected across types.
    """
    # Check for duplicate face in the OTHER person_type (same org)
    if organization_id and vectors:
        # Check each vector for duplicates
        for vector in vectors:
            duplicate = check_duplicate_face(vector, organization_id, person_type, person_id)
            if duplicate:
                logger.warning(f"DUPLICATE FACE: {person_type} {person_id} matches {duplicate['existing_person_type']} {duplicate['existing_person_id']} (score={duplicate['similarity_score']:.3f})")
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "error": f"Face already registered as {duplicate['existing_person_type']} (ID: {duplicate['existing_person_id']}) in this organization",
                        "duplicate": True,
                        "existing_person_type": duplicate["existing_person_type"],
                        "existing_person_id": duplicate["existing_person_id"],
                        "similarity_score": duplicate["similarity_score"]
                    }
                )

    payload = {"person_id": person_id, "person_type": person_type, "timestamp": timestamp}
    if organization_id:
        payload["organization_id"] = organization_id
    else:
        logger.warning(f"Storing {person_type} {person_id} without organization_id; org-scoped searches won't match it")

    # First, delete existing vectors for THIS person_type + person_id + org
    filter_conditions = [
        models.FieldCondition(key="person_type", match=models.MatchValue(value=person_type)),
        models.FieldCondition(key="person_id", match=models.MatchValue(value=person_id))
    ]
    if organization_id:
        filter_conditions.append(models.FieldCondition(key="organization_id", match=models.MatchValue(value=organization_id)))

    combined_filter = models.Filter(must=filter_conditions)

    client.delete(
        collection_name=COLLECTION_NAME,
        points_selector=models.FilterSelector(filter=combined_filter),
    )

    # Insert new vectors
    points = [
        PointStruct(id=str(uuid.uuid4()), vector=vector, payload=payload)
        for vector in vectors
    ]
    client.upsert(collection_name=COLLECTION_NAME, points=points)
    ids = [p.id for p in points]
    logger.info(f"Stored {len(points)} vector(s) for {person_type} {person_id} in '{COLLECTION_NAME}'")
    return {
        "message": f"Stored {len(points)} vector(s)",
        "ids": ids,
        "status_code": status.HTTP_200_OK
    }


# Points fetched per search, so the best match of a *different* person can be reported too
SEARCH_LIMIT = 15


def _person(point):
    payload = point.payload or {}
    person_id = payload.get("person_id")
    person_type = payload.get("person_type")
    if person_id and person_type:
        return f"{person_type}:{person_id}", payload
    return None, payload


def _runner_up_score(points) -> Optional[float]:
    """Score of the best point that belongs to someone other than the top match, or None."""
    if not points:
        return None
    best_person = _person(points[0])
    for point in points[1:]:
        if _person(point)[0] != best_person[0]:
            return point.score
    return None


def _to_match(collection_name: str, points) -> Dict[str, Any]:
    """
    Turn the search results (best first) into a match response. A match requires the
    best score to clear SCORE_THRESHOLD; best_score is always reported so the
    threshold can be calibrated from logs. second_score is the best score of another
    person: when it is close to score, the face is ambiguous (two look-alikes, or a
    poor-quality face that resembles several people) and the caller should not trust it.
    """
    best = points[0] if points else None
    best_score = best.score if best else None
    second_score = _runner_up_score(points)

    if best is None or best.score < SCORE_THRESHOLD:
        logger.info(f"No match in '{collection_name}' (best_score={best_score}, threshold={SCORE_THRESHOLD})")
        return {
            "match_found": False,
            "id": None,
            "score": None,
            "best_score": best_score,
            "second_score": second_score,
            "payload": None
        }

    logger.info(f"Match in '{collection_name}' score={best.score:.3f}")
    return {
        "match_found": True,
        "id": best.id,
        "score": best.score,
        "best_score": best_score,
        "second_score": second_score,
        "payload": best.payload
    }


def single_retrieval(query_vector: List[float],
                     organization_id: Optional[str] = None,
                     person_type: Optional[str] = None) -> Dict[str, Any]:
    """
    Return the closest vector if it clears SCORE_THRESHOLD.
    With organization_id, only that organization's people are considered.
    With person_type, only that type (visitor/employee) is considered.
    """
    try:
        results = client.query_points(
            collection_name=COLLECTION_NAME,
            query=query_vector,
            query_filter=_combined_filter(organization_id, person_type),
            limit=SEARCH_LIMIT,
            with_payload=True
        ).points
        return _to_match(COLLECTION_NAME, results)

    except Exception:
        logger.exception("Single retrieval failed")
        raise


def batch_retrieval(query_vectors: List[List[float]],
                    organization_ids: Optional[List[Optional[str]]] = None,
                    person_type: Optional[str] = None,
                    person_types: Optional[List[Optional[str]]] = None) -> List[Dict[str, Any]]:
    """
    Best-match lookup for several vectors in one Qdrant request (e.g. every face in a
    frame). Returns one single_retrieval-style response per vector, in order.
    organization_ids (aligned with query_vectors) scopes each query to one organization.
    person_types / person_type filters queries to visitor or employee.
    """
    try:
        organization_ids = organization_ids or [None] * len(query_vectors)
        person_types = person_types or [person_type] * len(query_vectors)
        batch_queries = [
            models.QueryRequest(query=vector, filter=_combined_filter(org_id, ptype), limit=SEARCH_LIMIT, with_payload=True)
            for vector, org_id, ptype in zip(query_vectors, organization_ids, person_types)
        ]
        results = client.query_batch_points(collection_name=COLLECTION_NAME, requests=batch_queries)
        return [_to_match(COLLECTION_NAME, result.points) for result in results]

    except Exception as e:
        logger.error(f"Batch retrieval failed: {e}")
        raise


def delete_collection():
    """
    Delete the unified Qdrant collection (for dev/debug).
    """
    try:
        client.delete_collection(collection_name=COLLECTION_NAME)
        logger.warning(f"Deleted collection '{COLLECTION_NAME}'")
    except Exception as e:
        logger.error(f"Failed to delete collection: {e}")
        raise