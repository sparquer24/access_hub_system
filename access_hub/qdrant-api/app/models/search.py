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


ENROLL_VARIANTS = ("photo", "cctv", "night")


class Data(_PersonEmbeddings):
    """Unified embedding request - person_type determines visitor/employee"""
    visitor_id: str  # person_id field (visitor_id or employee_id)
    person_type: str = Field(pattern="^(visitor|employee)$")
    # variants[i] names vectors()[i]: "photo" (the photo itself) or a camera-look copy
    # ("cctv", "night"). Missing = all "photo". Only photo vectors are checked for duplicates.
    variants: Optional[List[str]] = None

    @model_validator(mode="after")
    def _check_variants(self):
        if self.variants is not None:
            if len(self.variants) != len(self.vectors()):
                raise ValueError("variants must name every embedding.")
            if any(v not in ENROLL_VARIANTS for v in self.variants):
                raise ValueError(f"variants must be one of {ENROLL_VARIANTS}.")
        return self

    def vector_variants(self) -> List[str]:
        return list(self.variants) if self.variants is not None else ["photo"] * len(self.vectors())


class CameraVector(BaseModel):
    """A face a camera confirmed as this person, offered as an extra vector of theirs."""
    person_id: str
    person_type: str = Field(pattern="^(visitor|employee)$")
    organization_id: str = Field(min_length=1)
    camera_id: str = Field(min_length=1)
    lighting: str = Field(default="day", pattern="^(day|night)$")
    embedding: List[float] = Field(min_length=1)


class SearchRequest(BaseModel):
    embedding: List[float]
    # When set, only people enrolled in this organization can match.
    organization_id: Optional[str] = None
    # Filter by person_type: "visitor" (VMS) or "employee" (AMS)
    person_type: Optional[str] = Field(default=None, pattern="^(visitor|employee)$")