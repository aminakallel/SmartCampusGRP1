from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class OfficialDocument(Base):
    __tablename__ = "documents_officiels"
    __table_args__ = (
        CheckConstraint("length(trim(titre)) > 0", name="ck_documents_officiels_titre"),
        CheckConstraint("taille_octets BETWEEN 1 AND 20971520", name="ck_documents_officiels_taille"),
        CheckConstraint("statut IN ('BROUILLON', 'PUBLIE')", name="ck_documents_officiels_statut"),
        CheckConstraint("version >= 1", name="ck_documents_officiels_version"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    titre: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=True)
    categorie: Mapped[str] = mapped_column(String(80), nullable=False)
    nom_fichier: Mapped[str] = mapped_column(String(255), nullable=False)
    cle_stockage: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    type_mime: Mapped[str] = mapped_column(String(100), nullable=False, default="application/pdf")
    version: Mapped[int] = mapped_column(nullable=False, default=1, server_default=text("1"))
    taille_octets: Mapped[int] = mapped_column(BigInteger, nullable=False)
    empreinte_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    statut: Mapped[str] = mapped_column(String(20), nullable=False, default="BROUILLON")
    # The SQL migration enforces this FK; the user table is not mapped in this ORM metadata.
    cree_par: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False
    )
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modifie_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    publie_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)


class DocumentProcessingState(Base):
    """Durable processing state, independent from document publication status."""

    __tablename__ = "document_processing_states"
    __table_args__ = (
        CheckConstraint("document_version >= 1", name="ck_document_processing_version"),
        CheckConstraint(
            "status IN ('pending', 'processing', 'indexed', 'failed')",
            name="ck_document_processing_status",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_document_processing_attempts"),
        CheckConstraint("length(source_sha256) = 64", name="ck_document_processing_sha_length"),
        CheckConstraint(
            "extraction_status IS NULL OR extraction_status IN ('complete', 'partial', 'invalid')",
            name="ck_document_processing_extraction_status",
        ),
        CheckConstraint(
            "source_sha256 ~ '^[0-9a-fA-F]{64}$'",
            name="ck_document_processing_sha_hex",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "jsonb_typeof(warnings) = 'array'",
            name="ck_document_processing_warnings_array",
        ).ddl_if(dialect="postgresql"),
    )

    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("documents_officiels.id", ondelete="CASCADE"),
        primary_key=True,
    )
    document_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extraction_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    warnings: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
