"""Request and response schemas for semantic document search."""

from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


SearchQuestion = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=4000),
]


class DocumentSearchRequest(BaseModel):
    """Validated parameters for a semantic search request."""

    model_config = ConfigDict(extra="forbid")

    question: SearchQuestion
    top_k: int = Field(default=5, ge=1, le=100)
    threshold: float = Field(default=0.0, ge=-1.0, le=1.0)
    document_id: UUID | None = None
    metadata_filter: dict[str, Any] | None = None


class DocumentSearchResult(BaseModel):
    """A retrieved document passage with its source metadata."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    document_id: UUID
    document_title: str | None = None
    document_version: int = Field(ge=1)
    chunk_index: int = Field(ge=0)
    text: str
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    section: str | None = None
    score: float = Field(ge=-1.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentSearchResponse(BaseModel):
    """Semantic search response."""

    model_config = ConfigDict(extra="forbid")

    question: str
    top_k: int
    threshold: float
    results: list[DocumentSearchResult]
