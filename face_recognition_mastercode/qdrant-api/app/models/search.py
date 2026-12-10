from pydantic import BaseModel
from typing import List, Optional

class Data(BaseModel):
    visitor_id: str
    embedding: List[float]
    organization_id: Optional[str] = None

class SearchRequest(BaseModel):
    embedding: List[float]
    organization_id: Optional[str] = None
