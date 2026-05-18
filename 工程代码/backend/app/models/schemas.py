from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class QuoteCalculateRequest(BaseModel):
    systems: List[str] = Field(..., min_length=1)
    emp: int = Field(..., ge=1)
    risks: Dict[str, str]
    audit_type: str


class ChatMessageRequest(BaseModel):
    message: str = Field(..., min_length=1)
    session_id: Optional[str] = None


class ErrorResponse(BaseModel):
    detail: str
