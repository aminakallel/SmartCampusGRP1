"""Request and response models for administrator web-source endpoints."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Institution(str, Enum):
    IIT = "IIT"
    ISB = "ISB"


class WebIndexRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institutions: list[Institution] = Field(min_length=1, max_length=2)

    @model_validator(mode="after")
    def require_unique_institutions(self) -> "WebIndexRequest":
        if len(set(self.institutions)) != len(self.institutions):
            raise ValueError("institutions must not contain duplicates")
        return self


class ErrorCodeCount(BaseModel):
    code: str
    count: int = Field(ge=1)


class InstitutionIndexSummary(BaseModel):
    institution: Institution
    domain: str
    status: Literal["completed", "partial_failure", "failed"]
    pages_discovered: int = Field(ge=0)
    pages_indexed: int = Field(ge=0)
    pages_unchanged: int = Field(ge=0)
    pages_duplicated: int = Field(ge=0)
    pages_failed: int = Field(ge=0)
    chunks_written: int = Field(ge=0)
    pdf_urls_discovered: int = Field(ge=0)
    site_error_code: str | None = None
    error_codes: list[ErrorCodeCount]


class WebIndexResponse(BaseModel):
    status: Literal["completed", "partial_failure", "failed"]
    pages_discovered: int = Field(ge=0)
    pages_indexed: int = Field(ge=0)
    pages_unchanged: int = Field(ge=0)
    pages_duplicated: int = Field(ge=0)
    pages_failed: int = Field(ge=0)
    chunks_written: int = Field(ge=0)
    pdf_urls_discovered: int = Field(ge=0)
    institutions: list[InstitutionIndexSummary]


class WebSourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    canonical_url: str
    domain: str
    institution: Institution
    title: str | None
    content_type: Literal["html", "pdf"]
    content_version: int
    status: Literal["pending", "indexed", "failed"]
    last_crawled_at: datetime | None
    last_indexed_at: datetime | None
    error_code: str | None
    created_at: datetime
    updated_at: datetime
    chunk_count: int = Field(ge=0)


class WebSourceListResponse(BaseModel):
    items: list[WebSourceOut]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
