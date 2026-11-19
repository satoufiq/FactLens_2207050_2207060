"""Request and response contracts for a user's saved evidence."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

ItemType = Literal["CLAIM_EVIDENCE", "SCAM_SIGNAL", "IMAGE_SIGNAL"]


def _http_url_or_none(value: Optional[str]) -> Optional[str]:
    """Only http(s) links: the page renders this as a clickable link."""
    if value is None or value == "":
        return None
    if not value.lower().startswith(("http://", "https://")):
        raise ValueError("url must start with http:// or https://")
    return value


class SavedEvidenceCreate(BaseModel):
    client_key: str = Field(..., min_length=1, max_length=160)
    scan_id: Optional[str] = Field(None, max_length=64)
    item_type: ItemType = "CLAIM_EVIDENCE"
    title: str = Field(..., min_length=1, max_length=500)
    title_bn: Optional[str] = Field(None, max_length=500)
    description: Optional[str] = Field(None, max_length=10_000)
    description_bn: Optional[str] = Field(None, max_length=10_000)
    relationship: Optional[str] = Field(None, max_length=32)
    source_name: Optional[str] = Field(None, max_length=255)
    source_type: Optional[str] = Field(None, max_length=64)
    url: Optional[str] = Field(None, max_length=2048)
    confidence: Optional[float] = Field(None, ge=0, le=100)
    collection: Optional[str] = Field(None, max_length=100)

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: Optional[str]) -> Optional[str]:
        return _http_url_or_none(value)


class SavedEvidenceUpdate(BaseModel):
    """Only the collection can change; the saved text is a snapshot."""

    collection: Optional[str] = Field(None, max_length=100)


class SavedEvidenceResponse(BaseModel):
    id: str
    client_key: str
    scan_id: Optional[str] = None
    item_type: str
    title: str
    title_bn: Optional[str] = None
    description: Optional[str] = None
    description_bn: Optional[str] = None
    relationship: Optional[str] = None
    source_name: Optional[str] = None
    source_type: Optional[str] = None
    url: Optional[str] = None
    confidence: Optional[float] = None
    collection: Optional[str] = None
    created_at: datetime


class CollectionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class CollectionResponse(BaseModel):
    id: str
    name: str
    count: int
    created_at: datetime
