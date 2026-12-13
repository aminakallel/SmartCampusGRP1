"""Versioned Pydantic contracts for SA-45 document chunks."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.documents.extraction.models import ExtractionStatus


CHUNK_SCHEMA_VERSION = "1.0"
DEFAULT_CHUNKER_VERSION = "1"
ChunkBlockType = Literal["heading", "paragraph", "table"]


class ChunkingConfig(BaseModel):
    """Character-based chunking settings; values are part of chunk identity."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    target_chars: int = Field(default=1200, ge=1)
    overlap_chars: int = Field(default=120, ge=0)
    chunker_version: str = Field(default=DEFAULT_CHUNKER_VERSION, min_length=1, max_length=40)

    @model_validator(mode="after")
    def validate_overlap(self) -> "ChunkingConfig":
        if self.overlap_chars >= self.target_chars:
            raise ValueError("overlap_chars must be smaller than target_chars")
        return self


class ChunkMetadata(BaseModel):
    """Traceability back to SA-44 segments and any structured table rows."""

    model_config = ConfigDict(extra="forbid")

    source_block_indices: list[int] = Field(min_length=1)
    source_key: str | None = None
    source_page_numbers: list[int] = Field(default_factory=list)
    source_page_start: int | None = Field(default=None, ge=1)
    source_page_end: int | None = Field(default=None, ge=1)
    paragraph_group_char_start: int | None = Field(default=None, ge=0)
    paragraph_group_char_end: int | None = Field(default=None, ge=0)
    overlap_chars: int = Field(default=0, ge=0)
    table_rows: list[list[str]] | None = None
    table_row_start: int | None = Field(default=None, ge=0)
    table_row_end: int | None = Field(default=None, ge=0)
    oversized_table_row: bool = False
    extraction_schema_version: str
    extraction_status: ExtractionStatus
    extraction_warnings: list[str] = Field(default_factory=list)


class DocumentChunk(BaseModel):
    """One ordered, traceable text unit ready for embedding or retrieval."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = CHUNK_SCHEMA_VERSION
    chunker_version: str
    chunk_id: str
    document_id: str | None
    source_filename: str
    title: str | None
    page_number: int | None = Field(default=None, ge=1)
    section: str | None = None
    block_type: ChunkBlockType
    chunk_index: int = Field(ge=0)
    text: str = Field(min_length=1)
    metadata: ChunkMetadata


class ChunkingResult(BaseModel):
    """Chunk batch that preserves source status even when it yields no chunks."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = CHUNK_SCHEMA_VERSION
    chunker_version: str
    document_id: str | None
    source_key: str | None = None
    source_filename: str
    source_title: str | None
    source_status: ExtractionStatus
    source_warnings: list[str] = Field(default_factory=list)
    chunks: list[DocumentChunk] = Field(default_factory=list)
