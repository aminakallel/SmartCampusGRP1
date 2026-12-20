"""Internal source-aware passage contracts for retrieval-augmented generation."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DocumentPassageProvenance(BaseModel):
    """Provenance for a passage retrieved from an official document."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["document"]
    document_id: UUID
    title: str | None = None
    document_version: int = Field(ge=1)
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    section: str | None = None


class WebPassageProvenance(BaseModel):
    """Provenance for a passage retrieved from an official website page."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["web"]
    source_id: UUID
    source_version: int = Field(ge=1)
    institution: Literal["IIT", "ISB"]
    domain: str
    canonical_url: str
    title: str | None
    section: str | None = None


PassageProvenance = Annotated[
    DocumentPassageProvenance | WebPassageProvenance,
    Field(discriminator="kind"),
]


class RAGPassage(BaseModel):
    """Source-aware passage shared internally by document and web retrieval."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    chunk_index: int = Field(ge=0)
    text: str
    score: float = Field(ge=-1.0, le=1.0)
    source: PassageProvenance
    metadata: dict[str, Any] = Field(default_factory=dict)
