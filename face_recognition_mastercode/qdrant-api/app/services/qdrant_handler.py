import uuid
from typing import List, Optional
from qdrant_client import QdrantClient
from qdrant_client.http import models
from qdrant_client.models import PointStruct
from fastapi import status
from app.config import QDRANT_HOST, QDRANT_PORT, VECTOR_SIZE, COLLECTION_NAME
from app.utils.logger import setup_logger

logger = setup_logger("QdrantHandler")

client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)


# Every search filters on these. Without a payload index Qdrant checks the filter point by point,
# which slows down and loses recall once many organizations share the one collection.
INDEXED_FIELDS = ("organization_id", "person_type", "person_id")


def _ensure_payload_indexes():
    """Create the filter indexes (a no-op when they exist; also fixes collections made before them)."""
    for field in INDEXED_FIELDS:
        try:
            client.create_payload_index(
                collection_name=COLLECTION_NAME, field_name=field,
                field_schema=models.PayloadSchemaType.KEYWORD,
            )
        except Exception as e:
            logger.warning(f"Could not index '{field}': {e}")


def create_collection() -> bool:
    """
    Ensure the unified collection exists; create if not.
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
            logger.info(f"Collection '{COLLECTION_NAME}' already exists.")
        _ensure_payload_indexes()
        return True
    except Exception as e:
        logger.error(f"Failed to create/check collection: {e}")
        return False


def check_duplicate_face(embedding: List[float], organization_id: str, threshold: float = 0.45) -> Optional[dict]:
    """
    Check if a face with similar embedding already exists in the organization.
    Returns the existing person info if found, None otherwise.
    """
    try:
        query_filter = models.Filter(
            must=[models.FieldCondition(key="organization_id", match=models.MatchValue(value=organization_id))]
        )

        results = client.query_points(
            collection_name=COLLECTION_NAME,
            query=embedding,
            limit=1,
            score_threshold=threshold,
            query_filter=query_filter,
            with_payload=True
        ).points

        if results:
            point = results[0]
            logger.info(f"Duplicate face found: {point.payload.get('person_type')} {point.payload.get('person_id')} (score: {point.score:.3f})")
            return {
                "match_found": True,
                "id": point.id,
                "score": point.score,
                "payload": point.payload
            }
        return None
    except Exception as e:
        logger.error(f"Duplicate check failed: {e}")
        return None


def add_embedding(person_id: str, person_type: str, vector: List[float], timestamp: str,
                  organization_id: Optional[str] = None) -> dict:
    """
    Add embedding vector with person_id, person_type (visitor/employee), timestamp, and organization_id.

    person_type: "visitor" or "employee"
    """
    try:
        # Check for duplicate face in the same organization
        if organization_id:
            existing = check_duplicate_face(vector, organization_id)
            if existing:
                existing_type = existing["payload"].get("person_type")
                existing_id = existing["payload"].get("person_id")
                return {
                    "error": f"Face already registered as {existing_type} (ID: {existing_id}) in this organization",
                    "status_code": status.HTTP_409_CONFLICT,
                    "duplicate": True,
                    "existing_person_type": existing_type,
                    "existing_person_id": existing_id,
                    "similarity_score": existing["score"]
                }

        point_id = str(uuid.uuid4())
        payload = {
            "person_id": person_id,
            "person_type": person_type,  # "visitor" or "employee"
            "timestamp": timestamp,
        }
        if organization_id:
            payload["organization_id"] = organization_id

        point = PointStruct(id=point_id, vector=vector, payload=payload)

        client.upsert(collection_name=COLLECTION_NAME, points=[point])
        logger.info(f"Vector added with ID {point_id} for {person_type} {person_id} (org: {organization_id})")
        return {
            "message": f"Vector added with ID {point_id}",
            "status_code": status.HTTP_200_OK,
            "point_id": point_id
        }

    except Exception as e:
        logger.error(f"Failed to add embedding: {e}")
        return {
            "error": str(e),
            "status_code": status.HTTP_500_INTERNAL_SERVER_ERROR
        }


def single_retrieval(query_vector: List[float], organization_id: Optional[str] = None,
                     person_type: Optional[str] = None) -> dict:
    """
    Retrieve the most similar vector from the unified collection.
    Optionally filtered by organization_id and/or person_type.
    """
    try:
        must_conditions = []
        if organization_id:
            must_conditions.append(models.FieldCondition(key="organization_id", match=models.MatchValue(value=organization_id)))
        if person_type:
            must_conditions.append(models.FieldCondition(key="person_type", match=models.MatchValue(value=person_type)))

        query_filter = models.Filter(must=must_conditions) if must_conditions else None

        results = client.query_points(
            collection_name=COLLECTION_NAME,
            query=query_vector,
            limit=1,
            score_threshold=0.45,
            query_filter=query_filter,
            with_payload=True
        ).points

        logger.info(f"Retrieved {len(results)} points for single retrieval (org: {organization_id}, type: {person_type})")
        if not results:
            return {"match_found": False, "id": None, "score": None, "payload": None}
        point = results[0]
        return {
            "match_found": True,
            "id": point.id,
            "score": point.score,
            "payload": point.payload
        }

    except Exception as e:
        logger.error(f"Single retrieval failed: {e}")
        raise


def batch_retrieval(query_vectors: List[List[float]], organization_id: Optional[str] = None,
                    person_type: Optional[str] = None) -> List[List[dict]]:
    """
    Perform batch retrieval (top-1 for each vector), optionally filtered by organization_id and/or person_type.
    """
    try:
        must_conditions = []
        if organization_id:
            must_conditions.append(models.FieldCondition(key="organization_id", match=models.MatchValue(value=organization_id)))
        if person_type:
            must_conditions.append(models.FieldCondition(key="person_type", match=models.MatchValue(value=person_type)))

        query_filter = models.Filter(must=must_conditions) if must_conditions else None

        batch_queries = [
            models.QueryRequest(query=vector, limit=1, score_threshold=0.45, query_filter=query_filter, with_payload=True)
            for vector in query_vectors
        ]
        results = client.query_batch_points(collection_name=COLLECTION_NAME, requests=batch_queries)

        parsed = []
        for result in results:
            points = [
                {
                    "id": point.id,
                    "score": point.score,
                    "payload": point.payload
                } for point in result.points
            ]
            parsed.append(points)

        return parsed

    except Exception as e:
        logger.error(f"Batch retrieval failed: {e}")
        raise


def delete_person_vectors(person_id: str, person_type: str, organization_id: Optional[str] = None) -> dict:
    """
    Delete all vectors for a specific person (when deactivating/deleting).
    """
    try:
        must_conditions = [
            models.FieldCondition(key="person_id", match=models.MatchValue(value=person_id)),
            models.FieldCondition(key="person_type", match=models.MatchValue(value=person_type))
        ]
        if organization_id:
            must_conditions.append(models.FieldCondition(key="organization_id", match=models.MatchValue(value=organization_id)))

        query_filter = models.Filter(must=must_conditions)

        # First, find the points to delete
        results = client.scroll(
            collection_name=COLLECTION_NAME,
            scroll_filter=query_filter,
            limit=100,
            with_payload=True,
            with_vectors=False
        )[0]

        point_ids = [point.id for point in results]

        if point_ids:
            client.delete(
                collection_name=COLLECTION_NAME,
                points_selector=models.PointIdsList(points=point_ids)
            )
            logger.info(f"Deleted {len(point_ids)} vectors for {person_type} {person_id} (org: {organization_id})")
            return {"deleted": len(point_ids), "status_code": status.HTTP_200_OK}
        else:
            logger.info(f"No vectors found to delete for {person_type} {person_id}")
            return {"deleted": 0, "status_code": status.HTTP_200_OK}

    except Exception as e:
        logger.error(f"Failed to delete vectors: {e}")
        return {
            "error": str(e),
            "status_code": status.HTTP_500_INTERNAL_SERVER_ERROR
        }