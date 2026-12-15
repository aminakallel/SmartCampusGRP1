"""SQLAlchemy models for indexed public web pages and their vector chunks."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import UserDefinedType

from app.db.database import Base
from app.documents.vector_repository import VECTOR_DIMENSION


class PgVector(UserDefinedType):
    """Declare pgvector's fixed-size column without an extra Python dependency."""

    cache_ok = True

    def __init__(self, dimensions: int) -> None:
        if (
            isinstance(dimensions, bool)
            or not isinstance(dimensions, int)
            or dimensions < 1
        ):
            raise ValueError("vector dimensions must be a positive integer")
        self.dimensions = dimensions

    def get_col_spec(self, **_kwargs: Any) -> str:
        return f"vector({self.dimensions})"


class WebSource(Base):
    """One canonical public page or PDF discovered on an official website."""

    __tablename__ = "web_sources"
    __table_args__ = (
        CheckConstraint(
            "(domain = 'iit.tn' AND institution = 'IIT' "
            "AND canonical_url ~ '^https://(www[.])?iit[.]tn(/.*)?$') OR "
            "(domain = 'isb.tn' AND institution = 'ISB' "
            "AND canonical_url ~ '^https://(www[.])?isb[.]tn(/.*)?$')",
            name="ck_web_sources_official_domain",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "title IS NULL OR length(trim(title)) > 0",
            name="ck_web_sources_title",
        ),
        CheckConstraint(
            "content_type IN ('html', 'pdf')",
            name="ck_web_sources_content_type",
        ),
        CheckConstraint(
            "content_sha256 IS NULL OR content_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_web_sources_content_sha256",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "content_version >= 1",
            name="ck_web_sources_content_version",
        ),
        CheckConstraint(
            "status IN ('pending', 'indexed', 'failed')",
            name="ck_web_sources_status",
        ),
        CheckConstraint(
            "error_code IS NULL OR error_code ~ '^[a-z0-9_]{1,100}$'",
            name="ck_web_sources_error_code",
        ).ddl_if(dialect="postgresql"),
        UniqueConstraint("canonical_url", name="uq_web_sources_canonical_url"),
        Index("ix_web_sources_domain_status", "domain", "status"),
        Index("ix_web_sources_content_sha256", "content_sha256"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    canonical_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    domain: Mapped[str] = mapped_column(String(253), nullable=False)
    institution: Mapped[str] = mapped_column(String(8), nullable=False)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_type: Mapped[str] = mapped_column(String(8), nullable=False)
    content_sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    content_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="pending",
        server_default=text("'pending'"),
    )
    last_crawled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_indexed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    chunks: Mapped[list[WebChunk]] = relationship(
        back_populates="source",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class WebChunk(Base):
    """A versioned web-source passage with its E5 vector and provenance data."""

    __tablename__ = "web_chunks"
    __table_args__ = (
        CheckConstraint(
            "source_version >= 1",
            name="ck_web_chunks_source_version",
        ),
        CheckConstraint(
            "chunk_index >= 0",
            name="ck_web_chunks_chunk_index",
        ),
        CheckConstraint(
            "length(trim(content)) > 0",
            name="ck_web_chunks_content",
        ),
        CheckConstraint(
            "page_start IS NULL OR page_start >= 1",
            name="ck_web_chunks_page_start",
        ),
        CheckConstraint(
            "page_end IS NULL OR page_end >= 1",
            name="ck_web_chunks_page_end",
        ),
        CheckConstraint(
            "page_start IS NULL OR page_end IS NULL OR page_end >= page_start",
            name="ck_web_chunks_page_range",
        ),
        CheckConstraint(
            "jsonb_typeof(metadata) = 'object'",
            name="ck_web_chunks_metadata_object",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "length(trim(embedding_model)) > 0",
            name="ck_web_chunks_embedding_model",
        ),
        UniqueConstraint(
            "source_id",
            "source_version",
            "chunk_index",
            name="uq_web_chunks_source_version_index",
        ),
        Index("ix_web_chunks_source_version", "source_id", "source_version"),
        Index(
            "ix_web_chunks_metadata",
            "metadata",
            postgresql_using="gin",
            postgresql_ops={"metadata": "jsonb_path_ops"},
        ),
    )

    chunk_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    source_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("web_sources.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_version: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    section_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=dict,
        server_default=text("'{}'"),
    )
    embedding_model: Mapped[str] = mapped_column(String(200), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(
        PgVector(VECTOR_DIMENSION),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    source: Mapped[WebSource] = relationship(back_populates="chunks")
