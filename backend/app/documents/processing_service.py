"""Orchestrate extraction, chunking, embeddings and vector persistence."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.documents.chunking.models import ChunkingResult, DocumentChunk
from app.documents.chunking.service import chunk_extraction
from app.documents.e5_provider import E5EmbeddingProvider
from app.documents.embeddings import ChunkEmbedding, EmbeddingProvider, embed_chunks
from app.documents.extraction.models import ExtractionResult
from app.documents.extraction.service import extract_document
from app.documents.models import DocumentProcessingState, OfficialDocument
from app.documents.service import DocumentNotFound, DocumentService, InvalidDocument
from app.documents.storage import LocalDocumentStorage
from app.documents.vector_repository import VECTOR_DIMENSION, VectorChunkRepository


ProcessingStatus = Literal["pending", "processing", "indexed", "failed"]
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class DocumentProcessingError(RuntimeError):
    """The document or durable processing state could not be handled safely."""


class ObsoleteDocumentVersion(DocumentProcessingError):
    """The requested document version is no longer current or was deleted."""


class ProcessingStateUpdateError(DocumentProcessingError):
    """The vector replacement could not transition atomically to indexed."""


@dataclass(frozen=True)
class ProcessingOutcome:
    status: ProcessingStatus
    started: bool
    indexed_chunks: int = 0
    extraction_status: str | None = None
    warnings: tuple[str, ...] = ()
    error_code: str | None = None


@dataclass(frozen=True)
class _DocumentSnapshot:
    document_id: UUID
    version: int
    sha256: str
    filename: str
    mime_type: str
    title: str


class DocumentProcessingService:
    """Process one committed document version with isolated SQLAlchemy sessions.

    ``session_factory`` must create a fresh SQLAlchemy session on every call.
    It is used separately for document reads, state transitions and vector
    persistence so a repository commit cannot commit or roll back document or
    processing-state changes.
    """

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session],
        embedding_provider: EmbeddingProvider | None = None,
        storage: LocalDocumentStorage | None = None,
        extractor: Callable[..., ExtractionResult] = extract_document,
        chunker: Callable[..., ChunkingResult] = chunk_extraction,
        repository_factory: Callable[[Session], VectorChunkRepository] = VectorChunkRepository,
    ) -> None:
        self.session_factory = session_factory
        self.embedding_provider = (
            embedding_provider if embedding_provider is not None else E5EmbeddingProvider()
        )
        self.storage = storage or LocalDocumentStorage()
        self.extractor = extractor
        self.chunker = chunker
        self.repository_factory = repository_factory

    def process_document(
        self,
        document_id: UUID,
        document_version: int,
        source_sha256: str,
    ) -> ProcessingOutcome:
        """Index an uploaded document version, skipping already claimed work."""
        if (
            isinstance(document_version, bool)
            or not isinstance(document_version, int)
            or document_version < 1
            or not isinstance(source_sha256, str)
            or not _SHA256_RE.fullmatch(source_sha256)
        ):
            raise ValueError("document version or SHA-256 is invalid")

        snapshot = self._load_snapshot(document_id, document_version, source_sha256)
        acquired, existing_status = self._claim_processing_state(snapshot)
        if not acquired:
            return ProcessingOutcome(status=existing_status, started=False)

        stage = "file_read"
        extraction_status: str | None = None
        warnings: tuple[str, ...] = ()
        try:
            data = self._read_source(snapshot)
            stage = "extraction"
            extraction = self.extractor(
                data,
                filename=snapshot.filename,
                mime_type=snapshot.mime_type,
                document_id=str(snapshot.document_id),
                title=snapshot.title,
            )
            extraction_status = extraction.status
            warnings = tuple(extraction.warnings)
            stage = "chunking"
            chunk_result = self.chunker(extraction)
            extraction_status = chunk_result.source_status
            warnings = tuple(chunk_result.source_warnings)

            if extraction_status == "invalid" or not chunk_result.chunks:
                error_code = "invalid_extraction" if extraction_status == "invalid" else "no_chunks"
                self._set_processing_state(
                    snapshot,
                    status="failed",
                    extraction_status=extraction_status,
                    warnings=warnings,
                    error_code=error_code,
                )
                return ProcessingOutcome(
                    status="failed",
                    started=True,
                    extraction_status=extraction_status,
                    warnings=warnings,
                    error_code=error_code,
                )

            stage = "embedding"
            embeddings = embed_chunks(chunk_result.chunks, self.embedding_provider)
            repository_rows = self._repository_rows(chunk_result.chunks, embeddings)

            stage = "repository"
            indexed_count = self._replace_vector_index_if_current(
                snapshot,
                repository_rows,
                extraction_status=extraction_status,
                warnings=warnings,
            )
            return ProcessingOutcome(
                status="indexed",
                started=True,
                indexed_chunks=indexed_count,
                extraction_status=extraction_status,
                warnings=warnings,
            )
        except ObsoleteDocumentVersion:
            self._set_processing_state(
                snapshot,
                status="failed",
                extraction_status=extraction_status,
                warnings=warnings,
                error_code="document_deleted_or_superseded",
            )
            return ProcessingOutcome(
                status="failed",
                started=True,
                extraction_status=extraction_status,
                warnings=warnings,
                error_code="document_deleted_or_superseded",
            )
        except ProcessingStateUpdateError:
            self._set_processing_state(
                snapshot,
                status="failed",
                extraction_status=extraction_status,
                warnings=warnings,
                error_code="state_update_failed",
            )
            return ProcessingOutcome(
                status="failed",
                started=True,
                extraction_status=extraction_status,
                warnings=warnings,
                error_code="state_update_failed",
            )
        except Exception:
            error_code = {
                "file_read": "file_read_failed",
                "extraction": "extraction_failed",
                "chunking": "chunking_failed",
                "embedding": "embedding_failed",
                "repository": "repository_failed",
                "indexed_state": "state_update_failed",
            }.get(stage, "processing_failed")
            self._set_processing_state(
                snapshot,
                status="failed",
                extraction_status=extraction_status,
                warnings=warnings,
                error_code=error_code,
            )
            return ProcessingOutcome(
                status="failed",
                started=True,
                extraction_status=extraction_status,
                warnings=warnings,
                error_code=error_code,
            )

    def _load_snapshot(
        self,
        document_id: UUID,
        document_version: int,
        source_sha256: str,
    ) -> _DocumentSnapshot:
        with self.session_factory() as session:
            document = session.get(OfficialDocument, document_id)
            if document is None:
                raise DocumentNotFound
            if document.version != document_version or document.empreinte_sha256 != source_sha256:
                raise DocumentProcessingError("document version or content changed before processing")
            return _DocumentSnapshot(
                document_id=document.id,
                version=document.version,
                sha256=document.empreinte_sha256,
                filename=document.nom_fichier,
                mime_type=document.type_mime,
                title=document.titre,
            )

    def _read_source(self, snapshot: _DocumentSnapshot) -> bytes:
        with self.session_factory() as session:
            document = session.get(OfficialDocument, snapshot.document_id)
            if document is None:
                raise DocumentNotFound
            if document.version != snapshot.version or document.empreinte_sha256 != snapshot.sha256:
                raise DocumentProcessingError("document version or content changed before reading")
            data = DocumentService(session, self.storage).read_file(document)
        if hashlib.sha256(data).hexdigest() != snapshot.sha256:
            raise InvalidDocument("Stored file does not match the committed document fingerprint.")
        return data

    def _claim_processing_state(self, snapshot: _DocumentSnapshot) -> tuple[bool, ProcessingStatus]:
        """Persist pending, then atomically claim and commit before processing."""
        with self.session_factory() as session:
            with session.begin():
                session.execute(
                    pg_insert(DocumentProcessingState)
                    .values(
                        document_id=snapshot.document_id,
                        document_version=snapshot.version,
                        source_sha256=snapshot.sha256,
                        status="pending",
                        attempt_count=0,
                        warnings=[],
                    )
                    .on_conflict_do_nothing(
                        index_elements=[
                            DocumentProcessingState.document_id,
                            DocumentProcessingState.document_version,
                        ]
                    )
                )

        with self.session_factory() as session:
            with session.begin():
                claim = session.execute(
                    update(DocumentProcessingState)
                    .where(
                        DocumentProcessingState.document_id == snapshot.document_id,
                        DocumentProcessingState.document_version == snapshot.version,
                        DocumentProcessingState.source_sha256 == snapshot.sha256,
                        DocumentProcessingState.status.in_(("pending", "failed")),
                    )
                    .values(
                        status="processing",
                        attempt_count=DocumentProcessingState.attempt_count + 1,
                        extraction_status=None,
                        warnings=[],
                        error_code=None,
                        started_at=func.now(),
                        finished_at=None,
                        updated_at=func.now(),
                    )
                    .returning(DocumentProcessingState.status)
                )
                claimed_row = claim.one_or_none()
                # RETURNING yields one row for the unique claim, or none when
                # another caller owns it or the state is already terminal.
                if claimed_row is not None:
                    return True, "processing"

                state = session.get(
                    DocumentProcessingState,
                    (snapshot.document_id, snapshot.version),
                )
                if state is None:
                    raise DocumentProcessingError("processing state could not be claimed")
                if state.source_sha256 != snapshot.sha256:
                    raise DocumentProcessingError("processing state fingerprint mismatch")
                return False, state.status

    def _set_processing_state(
        self,
        snapshot: _DocumentSnapshot,
        *,
        status: Literal["indexed", "failed"],
        extraction_status: str | None,
        warnings: Sequence[str],
        error_code: str | None,
    ) -> bool:
        with self.session_factory() as session:
            with session.begin():
                if status == "indexed":
                    current_document = session.scalar(
                        select(OfficialDocument)
                        .where(OfficialDocument.id == snapshot.document_id)
                        .with_for_update()
                    )
                    if (
                        current_document is None
                        or current_document.version != snapshot.version
                        or current_document.empreinte_sha256 != snapshot.sha256
                    ):
                        stale_result = session.execute(
                            update(DocumentProcessingState)
                            .where(
                                DocumentProcessingState.document_id == snapshot.document_id,
                                DocumentProcessingState.document_version == snapshot.version,
                                DocumentProcessingState.source_sha256 == snapshot.sha256,
                                DocumentProcessingState.status == "processing",
                            )
                            .values(
                                status="failed",
                                error_code="document_deleted_or_superseded",
                                finished_at=func.now(),
                                updated_at=func.now(),
                            )
                            .returning(DocumentProcessingState.status)
                        )
                        stale_result.one_or_none()
                        return False

                result = session.execute(
                    update(DocumentProcessingState)
                    .where(
                        DocumentProcessingState.document_id == snapshot.document_id,
                        DocumentProcessingState.document_version == snapshot.version,
                        DocumentProcessingState.source_sha256 == snapshot.sha256,
                        DocumentProcessingState.status == "processing",
                    )
                    .values(
                        status=status,
                        extraction_status=extraction_status,
                        warnings=list(warnings),
                        error_code=error_code,
                        finished_at=func.now(),
                        updated_at=func.now(),
                    )
                    .returning(DocumentProcessingState.status)
                )
                return result.one_or_none() is not None

    def _replace_vector_index_if_current(
        self,
        snapshot: _DocumentSnapshot,
        repository_rows: Sequence[Mapping[str, Any]],
        *,
        extraction_status: str | None,
        warnings: Sequence[str],
    ) -> int:
        """Commit vector rows and the indexed state atomically for one version."""
        with self.session_factory() as repository_session:
            with repository_session.begin():
                document = repository_session.scalar(
                    select(OfficialDocument)
                    .where(OfficialDocument.id == snapshot.document_id)
                    .with_for_update()
                )
                if (
                    document is None
                    or document.version != snapshot.version
                    or document.empreinte_sha256 != snapshot.sha256
                ):
                    raise ObsoleteDocumentVersion("document version is no longer current")
                repository = self.repository_factory(repository_session)
                indexed_count = repository.replace_document(
                    snapshot.document_id,
                    snapshot.version,
                    repository_rows,
                    commit=False,
                )
                try:
                    state_result = repository_session.execute(
                        update(DocumentProcessingState)
                        .where(
                            DocumentProcessingState.document_id == snapshot.document_id,
                            DocumentProcessingState.document_version == snapshot.version,
                            DocumentProcessingState.source_sha256 == snapshot.sha256,
                            DocumentProcessingState.status == "processing",
                        )
                        .values(
                            status="indexed",
                            extraction_status=extraction_status,
                            warnings=list(warnings),
                            error_code=None,
                            finished_at=func.now(),
                            updated_at=func.now(),
                        )
                        .returning(DocumentProcessingState.status)
                    )
                except Exception as exc:
                    raise ProcessingStateUpdateError(
                        "document processing state could not be updated"
                    ) from exc
                if state_result.one_or_none() is None:
                    raise ProcessingStateUpdateError(
                        "document processing state changed before indexing completed"
                    )
                return indexed_count

    @staticmethod
    def _repository_rows(
        chunks: Sequence[DocumentChunk],
        embeddings: Sequence[ChunkEmbedding],
    ) -> list[dict[str, Any]]:
        chunk_by_id = {chunk.chunk_id: chunk for chunk in chunks}
        embedding_by_id = {embedding.chunk_id: embedding for embedding in embeddings}
        if len(chunk_by_id) != len(chunks) or len(embedding_by_id) != len(embeddings):
            raise ValueError("chunk IDs must be unique")
        if chunk_by_id.keys() != embedding_by_id.keys():
            raise ValueError("embedding chunk IDs do not match the chunk batch")

        rows: list[dict[str, Any]] = []
        for chunk in chunks:
            embedding = embedding_by_id[chunk.chunk_id]
            if embedding.dimension != VECTOR_DIMENSION or len(embedding.vector) != VECTOR_DIMENSION:
                raise ValueError("E5 embeddings must have exactly 768 dimensions")
            rows.append({
                "chunk_id": chunk.chunk_id,
                "chunk_index": chunk.chunk_index,
                "content": chunk.text,
                "page_start": chunk.metadata.source_page_start,
                "page_end": chunk.metadata.source_page_end,
                "section": chunk.section,
                "embedding_model": embedding.model_id,
                "metadata": chunk.metadata.model_dump(mode="json"),
                "embedding": embedding.vector,
            })
        return rows
