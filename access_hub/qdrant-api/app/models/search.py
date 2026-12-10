from pydantic import BaseModel, model_validator, Field
from typing import List, Optional


class _PersonEmbeddings(BaseModel):
    """
    One or more face embeddings for a person. Send "embedding" for a single photo
    or "embeddings" for several photos (e.g. frontal + left + right); either way
    they replace every vector previously stored for that person.
    """
    embedding: Optional[List[float]] = None
    embeddings: Optional[List[List[float]]] = None
    # Stored in the vector payload so searches can be limited to one organization.
    organization_id: Optional[str] = None

    @model_validator(mode="after")
    def _require_vectors(self):
        if not self.vectors():
            raise ValueError("Embedding is missing or empty.")
        if any(len(v) == 0 for v in self.vectors()):
            raise ValueError("Embedding is missing or empty.")
        return self

    def vectors(self) -> List[List[float]]:
        vectors = list(self.embeddings or [])
        if self.embedding:
            vectors.insert(0, self.embedding)
        return vectors


class Data(_PersonEmbeddings):
    """Unified embedding request - person_type determines visitor/employee"""
    visitor_id: str  # person_id field (visitor_id or employee_id)
    person_type: str = Field(pattern="^(visitor|employee)$")


class SearchRequest(BaseModel):
    embedding: List[float]
    # When set, only people enrolled in this organization can match.
    organization_id: Optional[str] = None
    # Filter by person_type: "visitor" (VMS) or "employee" (AMS)
    person_type: Optional[str] = Field(default=None, pattern="^(visitor|employee)$")