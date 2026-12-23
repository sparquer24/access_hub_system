from fastapi import APIRouter, HTTPException
from app.models.search import CameraVector, Data, SearchRequest
from app.services.qdrant_handler import (
    add_embedding, delete_person_vectors, single_retrieval, batch_retrieval, learn_camera_vector
)
from app.utils.logger import setup_logger
from datetime import datetime, timezone
from typing import Optional

router = APIRouter()
logger = setup_logger("Qdrant-FastAPI")

# Startup: ensure collection exists
@router.on_event("startup")
async def startup_event():
    from app.services.qdrant_handler import create_collection
    create_collection()


@router.post("/embedding")
def add_embedding_endpoint(data: Data):
    """
    Stores a person's face embedding(s), replacing any stored before for this person_type.
    Payload format (one photo or several):
    {
        "visitor_id": UUID format (person_id),
        "person_type": "visitor" or "employee",
        "embedding": [0.1, -0.2, ..., 0.4],
        // or "embeddings": [[...], [...]]
        "organization_id": "..."   // scopes later searches to this organization
    }
    Returns 409 if same face already registered as the OTHER type in same organization.
    """
    try:
        timestamp = datetime.now(timezone.utc).isoformat()
        return add_embedding(
            person_id=data.visitor_id,
            person_type=data.person_type,
            vectors=data.vectors(),
            timestamp=timestamp,
            organization_id=data.organization_id,
            variants=data.vector_variants(),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error adding embedding: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/embedding/camera")
def add_camera_vector(data: CameraVector):
    """
    Offer a face a camera confirmed as this person; kept as an extra vector of theirs only
    if it clearly matches their enrolled photos (see learn_camera_vector). Always 200:
    {"stored": bool, "reason": "stored" | "refreshed" | "weak" | "ambiguous" | "disabled", ...}
    """
    try:
        return learn_camera_vector(data.person_id, data.person_type, data.organization_id, data.camera_id,
                                   data.lighting, data.embedding)
    except Exception as e:
        logger.error(f"Error storing camera vector for {data.person_type} {data.person_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/embedding/{person_type}/{person_id}")
def delete_embedding(person_type: str, person_id: str, organization_id: Optional[str] = None):
    """
    Removes every stored face vector for a person (they can no longer be recognized).
    person_type: "visitor" or "employee"
    organization_id: optional, scopes deletion to this organization
    """
    try:
        if person_type not in ("visitor", "employee"):
            raise HTTPException(status_code=400, detail="person_type must be 'visitor' or 'employee'")
        return {"deleted": delete_person_vectors(person_type, person_id, organization_id)}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting embeddings for {person_type} {person_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/retrieval/single")
def search_single(req: SearchRequest):
    """
    Returns the most similar vector match from Qdrant.
    Payload format:
    {
        "embedding": [0.1, -0.2, ..., 0.4],
        "organization_id": "..."   // optional: only match people of this organization
        "person_type": "visitor" or "employee"  // optional: filter by type
    }
    """
    try:
        return single_retrieval(req.embedding, req.organization_id, req.person_type)
    except Exception as e:
        logger.error(f"Error retrieving match: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/retrieval/batch")
def search_batch(req: list[SearchRequest]):
    """
    Returns the closest matches for multiple embeddings.
    Payload format:
    [
        {"embedding": [...], "organization_id": "...", "person_type": "visitor"},
        {"embedding": [...], "organization_id": "...", "person_type": "visitor"}
    ]
    """
    try:
        embeddings = [r.embedding for r in req]
        return batch_retrieval(
            embeddings,
            [r.organization_id for r in req],
            person_types=[r.person_type for r in req],
        )
    except Exception as e:
        logger.error(f"Error in batch retrieval: {e}")
        raise HTTPException(status_code=500, detail=str(e))