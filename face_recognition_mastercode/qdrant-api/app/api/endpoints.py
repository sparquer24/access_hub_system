from fastapi import APIRouter, HTTPException
from app.models.search import Data, SearchRequest
from app.services.qdrant_handler import (
    add_embedding, single_retrieval, batch_retrieval,
    delete_person_vectors, create_collection
)
from app.config import COLLECTION_NAME
from app.utils.logger import setup_logger
from datetime import datetime, timezone

router = APIRouter()
logger = setup_logger("Qdrant-FastAPI")

# Initialize collection on startup
create_collection()


@router.post("/embedding")
def add_embedding_endpoint(data: Data):
    """
    Adds a new embedding to the unified Qdrant collection (VMS - visitors).
    Payload format:
    {
        "visitor_id": UUID format,
        "embedding": [0.1, -0.2, ..., 0.4],
        "organization_id": "optional org UUID"
    }
    """
    try:
        if not hasattr(data, "embedding") or len(data.embedding) == 0:
            raise ValueError("Embedding is missing or empty.")

        timestamp = datetime.now(timezone.utc).isoformat()
        response = add_embedding(
            person_id=data.visitor_id,
            person_type="visitor",
            vector=data.embedding,
            timestamp=timestamp,
            organization_id=data.organization_id
        )

        if response.get("status_code") == 409:
            raise HTTPException(status_code=409, detail=response)

        return response
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error adding embedding: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/embedding_AMS")
def add_embedding_ams(data: Data):
    """
    Adds a new embedding to the unified Qdrant collection (AMS - employees).
    Payload format:
    {
        "visitor_id": UUID format (employee_id),
        "embedding": [0.1, -0.2, ..., 0.4],
        "organization_id": "optional org UUID"
    }
    """
    try:
        if not hasattr(data, "embedding") or len(data.embedding) == 0:
            raise ValueError("Embedding is missing or empty.")

        timestamp = datetime.now(timezone.utc).isoformat()
        response = add_embedding(
            person_id=data.visitor_id,
            person_type="employee",
            vector=data.embedding,
            timestamp=timestamp,
            organization_id=data.organization_id
        )

        if response.get("status_code") == 409:
            raise HTTPException(status_code=409, detail=response)

        return response
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error adding AMS embedding: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/retrieval/single")
def search_single(req: SearchRequest):
    """
    Returns the most similar vector match from Qdrant (VMS - visitors).
    Payload format:
    {
        "embedding": [0.1, -0.2, ..., 0.4],
        "organization_id": "optional org UUID"
    }
    """
    try:
        return single_retrieval(
            query_vector=req.embedding,
            organization_id=req.organization_id,
            person_type="visitor"
        )
    except Exception as e:
        logger.error(f"Error retrieving match: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/retrieval/single_AMS")
def search_single_ams(req: SearchRequest):
    """
    Returns the most similar vector match from Qdrant (AMS - employees).
    Payload format:
    {
        "embedding": [0.1, -0.2, ..., 0.4],
        "organization_id": "optional org UUID"
    }
    """
    try:
        return single_retrieval(
            query_vector=req.embedding,
            organization_id=req.organization_id,
            person_type="employee"
        )
    except Exception as e:
        logger.error(f"Error retrieving match: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/retrieval/batch")
def search_batch(req: list[SearchRequest]):
    """
    Returns the closest matches for multiple embeddings (VMS - visitors).
    Payload format:
    [
        {"embedding": [...], "organization_id": "optional org UUID"},
        {"embedding": [...], "organization_id": "optional org UUID"}
    ]
    """
    try:
        embeddings = [r.embedding for r in req]
        org_id = req[0].organization_id if req else None
        return batch_retrieval(
            query_vectors=embeddings,
            organization_id=org_id,
            person_type="visitor"
        )
    except Exception as e:
        logger.error(f"Error in batch retrieval: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/retrieval/batch_AMS")
def search_batch_ams(req: list[SearchRequest]):
    """
    Returns the closest matches for multiple embeddings (AMS - employees).
    Payload format:
    [
        {"embedding": [...], "organization_id": "optional org UUID"},
        {"embedding": [...], "organization_id": "optional org UUID"}
    ]
    """
    try:
        embeddings = [r.embedding for r in req]
        org_id = req[0].organization_id if req else None
        return batch_retrieval(
            query_vectors=embeddings,
            organization_id=org_id,
            person_type="employee"
        )
    except Exception as e:
        logger.error(f"Error in batch_AMS retrieval: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/embedding/{person_type}/{person_id}")
def delete_embedding(person_type: str, person_id: str, organization_id: str = None):
    """
    Delete all vectors for a person (when deactivating/deleting).
    person_type: "visitor" or "employee"
    """
    try:
        if person_type not in ("visitor", "employee"):
            raise HTTPException(status_code=400, detail="person_type must be 'visitor' or 'employee'")

        response = delete_person_vectors(
            person_id=person_id,
            person_type=person_type,
            organization_id=organization_id
        )
        return response
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting embedding: {e}")
        raise HTTPException(status_code=500, detail=str(e))