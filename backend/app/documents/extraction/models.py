"""Validated output models for document text extraction."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


EXTRACTION_SCHEMA_VERSION = "1.0"
ExtractionStatus = Literal["complete", "partial", "invalid"]
SegmentType = Literal["heading", "paragraph", "table"]


class ExtractionSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_number: int | None = Field(default=None, ge=1)
    section: str | None = None
    block_index: int = Field(ge=0)
    block_type: SegmentType
    text: str
    table_rows: list[list[str]] | None = None


class ExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = EXTRACTION_SCHEMA_VERSION
    document_id: str | None = None
    filename: str
    title: str | None
    mime_type: str
    status: ExtractionStatus
    warnings: list[str] = Field(default_factory=list)
    segments: list[ExtractionSegment] = Field(default_factory=list)