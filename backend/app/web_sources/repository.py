"""Transactional persistence for the dedicated web-source tables."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
import json
import math
import re
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
from sqlalchemy.orm import Session

from app.documents.embeddings import ChunkEmbedding
from app.documents.lexical import normalize_arabizi_query
from app.documents.vector_repository import VECTOR_DIMENSION
from app.web_sources.extraction import ExtractedPage
from app.web_sources.lease import WebSourceLease, WebSourceLeaseLost, require_lease_ownership
from app.web_sources.models import WebChunk, WebSource


_ERROR_CODE_PATTERN = re.compile(r"^[a-z0-9_]{1,100}$")


class WebSourceRepositoryError(RuntimeError):
    """Persistence or repository input validation failed."""


class ConcurrentWebSourceUpdate(WebSourceRepositoryError):
    """Another run changed the canonical source while this run was processing it."""


class WebSourceDatabaseUnavailable(WebSourceRepositoryError):
    """PostgreSQL connection failure prevents safe web-source persistence."""


def _is_database_unavailable(error: BaseException) -> bool:
    current: BaseException | None = error
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, (OperationalError, InterfaceError)):
            return True
        if isinstance(current, DBAPIError) and current.connection_invalidated:
            return True
        current = current.__cause__
    return False


@dataclass(frozen=True, slots=True)
class WebSourceSnapshot:
    """Optimistic concurrency token captured before chunking and embedding."""

    source_id: UUID
    content_version: int
    content_sha256: str | None
    status: str


@dataclass(frozen=True, slots=True)
class WebChunkWrite:
    """Validated chunk data and embedding to persist atomically."""

    chunk_id: UUID
    chunk_index: int
    content: str
    section_title: str | None
    metadata: Mapping[str, Any]
    embedding_model: str
    provider_id: str
    dimension: int
    embedding: Sequence[float]


@dataclass(frozen=True, slots=True)
class ReplaceResult:
    """Committed result of a page replacement or a same-content no-op."""

    status: Literal["indexed", "unchanged"]
    source_id: UUID
    content_version: int
    chunks_written: int


@dataclass(frozen=True, slots=True)
class WebSourceRecord:
    """Safe source metadata for administrative read endpoints."""

    id: UUID
    canonical_url: str
    domain: str
    institution: str
    title: str | None
    content_type: str
    content_version: int
    status: str
    last_crawled_at: datetime | None
    last_indexed_at: datetime | None
    error_code: str | None
    created_at: datetime
    updated_at: datetime
    chunk_count: int


class WebSourceRepository:
    """Stores web pages separately from the existing PDF document tables."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def get_snapshot(self, canonical_url: str) -> WebSourceSnapshot | None:
        session = self._session_factory()
        try:
            source = session.scalar(
                select(WebSource).where(WebSource.canonical_url == canonical_url)
            )
            if source is None:
                return None
            return self._snapshot(source)
        except Exception as error:
            if _is_database_unavailable(error):
                raise WebSourceDatabaseUnavailable(
                    "could not read web source state because PostgreSQL is unavailable"
                ) from error
            raise WebSourceRepositoryError("could not read web source state") from error
        finally:
            session.close()

    def list_sources(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[WebSourceRecord], int]:
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 100
            or isinstance(offset, bool)
            or not isinstance(offset, int)
            or offset < 0
        ):
            raise WebSourceRepositoryError("source pagination is invalid")

        session = self._session_factory()
        try:
            total = session.scalar(select(func.count()).select_from(WebSource)) or 0
            chunk_counts = (
                select(
                    WebChunk.source_id.label("source_id"),
                    func.count(WebChunk.chunk_id).label("chunk_count"),
                )
                .group_by(WebChunk.source_id)
                .subquery()
            )
            rows = session.execute(
                select(
                    WebSource,
                    func.coalesce(chunk_counts.c.chunk_count, 0),
                )
                .outerjoin(chunk_counts, chunk_counts.c.source_id == WebSource.id)
                .order_by(WebSource.created_at.desc(), WebSource.id)
                .limit(limit)
                .offset(offset)
            ).all()
            return [self._source_record(source, chunk_count) for source, chunk_count in rows], total
        except Exception as error:
            if _is_database_unavailable(error):
                raise WebSourceDatabaseUnavailable(
                    "could not list web sources because PostgreSQL is unavailable"
                ) from error
            raise WebSourceRepositoryError("could not list web sources") from error
        finally:
            session.close()

    def get_source(self, source_id: UUID) -> WebSourceRecord | None:
        session = self._session_factory()
        try:
            chunk_counts = (
                select(
                    WebChunk.source_id.label("source_id"),
                    func.count(WebChunk.chunk_id).label("chunk_count"),
                )
                .where(WebChunk.source_id == source_id)
                .group_by(WebChunk.source_id)
                .subquery()
            )
            row = session.execute(
                select(
                    WebSource,
                    func.coalesce(chunk_counts.c.chunk_count, 0),
                )
                .outerjoin(chunk_counts, chunk_counts.c.source_id == WebSource.id)
                .where(WebSource.id == source_id)
            ).one_or_none()
            if row is None:
                return None
            source, chunk_count = row
            return self._source_record(source, chunk_count)
        except Exception as error:
            if _is_database_unavailable(error):
                raise WebSourceDatabaseUnavailable(
                    "could not read web source because PostgreSQL is unavailable"
                ) from error
            raise WebSourceRepositoryError("could not read web source") from error
        finally:
            session.close()

    def search(
        self,
        query_vector: Sequence[float],
        *,
        limit: int = 10,
        institution: Literal["IIT", "ISB"] | None = None,
    ) -> list[dict[str, Any]]:
        """Return current, indexed web chunks ordered by cosine similarity."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise WebSourceRepositoryError("search limit must be between 1 and 100")
        if institution is not None and institution not in {"IIT", "ISB"}:
            raise WebSourceRepositoryError("institution must be IIT or ISB")
        if (
            isinstance(query_vector, (str, bytes))
            or not isinstance(query_vector, Sequence)
            or len(query_vector) != VECTOR_DIMENSION
        ):
            raise WebSourceRepositoryError(
                f"query embedding must contain exactly {VECTOR_DIMENSION} values"
            )

        vector: list[float] = []
        for value in query_vector:
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise WebSourceRepositoryError(
                    "query embedding values must be finite numbers"
                )
            vector.append(float(value))

        clauses = [
            "sources.status = 'indexed'",
            "chunks.source_version = sources.content_version",
        ]
        params: dict[str, Any] = {
            "query_vector": "[" + ",".join(repr(value) for value in vector) + "]",
            "limit": limit,
        }
        if institution is not None:
            clauses.append("sources.institution = :institution")
            params["institution"] = institution

        where = " AND ".join(clauses)
        statement = text(
            f"""
            SELECT chunks.chunk_id, chunks.source_id, chunks.source_version,
                   chunks.chunk_index, chunks.content, chunks.section_title,
                   chunks.metadata, sources.institution, sources.domain,
                   sources.canonical_url, sources.title,
                   chunks.embedding <=> CAST(:query_vector AS vector) AS cosine_distance
            FROM public.web_chunks AS chunks
            JOIN public.web_sources AS sources
              ON sources.id = chunks.source_id
            WHERE {where}
            ORDER BY chunks.embedding <=> CAST(:query_vector AS vector), chunks.chunk_id
            LIMIT :limit
            """
        )

        session = self._session_factory()
        try:
            rows = session.execute(statement, params).mappings().all()
            return [
                {
                    "chunk_id": str(row["chunk_id"]),
                    "chunk_index": row["chunk_index"],
                    "text": row["content"],
                    "score": 1.0 - float(row["cosine_distance"]),
                    "source": {
                        "kind": "web",
                        "source_id": row["source_id"],
                        "source_version": row["source_version"],
                        "institution": row["institution"],
                        "domain": row["domain"],
                        "canonical_url": row["canonical_url"],
                        "title": row["title"],
                        "section": row["section_title"],
                    },
                    "metadata": (
                        row["metadata"]
                        if isinstance(row["metadata"], dict)
                        else {}
                    ),
                }
                for row in rows
            ]
        except Exception as error:
            if _is_database_unavailable(error):
                raise WebSourceDatabaseUnavailable(
                    "could not search web chunks because PostgreSQL is unavailable"
                ) from error
            raise WebSourceRepositoryError("could not search web chunks") from error
        finally:
            session.close()

    def search_fts(
        self,
        query: str,
        *,
        limit: int = 10,
        institution: Literal["IIT", "ISB"] | None = None,
    ) -> list[dict[str, Any]]:
        """Return current web chunks, using broad simple FTS only as fallback."""
        if not isinstance(query, str) or not query.strip():
            raise WebSourceRepositoryError("search query must not be empty")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise WebSourceRepositoryError("search limit must be between 1 and 100")
        if institution is not None and institution not in {"IIT", "ISB"}:
            raise WebSourceRepositoryError("institution must be IIT or ISB")

        clauses = [
            "sources.status = 'indexed'",
            "chunks.source_version = sources.content_version",
        ]
        normalized_query = normalize_arabizi_query(query)
        if not normalized_query:
            return []
        params: dict[str, Any] = {
            "normalized_query": normalized_query,
            "simple_or_query": " | ".join(normalized_query.split()),
            "limit": limit,
        }
        if institution is not None:
            clauses.append("sources.institution = :institution")
            params["institution"] = institution
        query_filters = " AND ".join(clauses)

        branches = []
        query_variants = (
            ("french", "french", "websearch_to_tsquery('french', :normalized_query)"),
            ("english", "english", "websearch_to_tsquery('english', :normalized_query)"),
            ("simple", "simple", "websearch_to_tsquery('simple', :normalized_query)"),
        )
        for language, config, tsquery in query_variants:
            vector = (
                "(setweight(to_tsvector("
                f"'{config}'::regconfig, public.hybrid_unaccent(chunks.content)"
                "), 'A') || setweight(to_tsvector("
                f"'{config}'::regconfig, "
                "public.hybrid_unaccent(coalesce(chunks.section_title, ''))"
                "), 'B'))"
            )
            branches.append(f"""
                SELECT chunks.chunk_id, chunks.source_id,
                       chunks.source_version, chunks.chunk_index,
                       chunks.content, chunks.section_title, chunks.metadata,
                       sources.institution, sources.domain,
                       sources.canonical_url, sources.title,
                       '{language}' AS language,
                       ts_rank_cd({vector}, {tsquery}, 32) AS lexical_score
                FROM public.web_chunks AS chunks
                JOIN public.web_sources AS sources
                  ON sources.id = chunks.source_id
                WHERE numnode({tsquery}) > 0
                  AND {vector} @@ {tsquery}
                  AND {query_filters}
            """)

        fallback_vector = (
            "(setweight(to_tsvector('simple'::regconfig, "
            "public.hybrid_unaccent(chunks.content)), 'A') || "
            "setweight(to_tsvector('simple'::regconfig, "
            "public.hybrid_unaccent(coalesce(chunks.section_title, ''))), 'B'))"
        )
        fallback_query = "to_tsquery('simple', :simple_or_query)"
        fallback_branch = f"""
            SELECT chunks.chunk_id, chunks.source_id,
                   chunks.source_version, chunks.chunk_index,
                   chunks.content, chunks.section_title, chunks.metadata,
                   sources.institution, sources.domain,
                   sources.canonical_url, sources.title,
                   'simple_any' AS language,
                   ts_rank_cd({fallback_vector}, {fallback_query}, 32)
                       AS lexical_score
            FROM public.web_chunks AS chunks
            JOIN public.web_sources AS sources
              ON sources.id = chunks.source_id
            WHERE numnode({fallback_query}) > 0
              AND {fallback_vector} @@ {fallback_query}
              AND {query_filters}
              AND NOT EXISTS (SELECT 1 FROM strict_matches)
        """

        statement = text(f"""
            WITH strict_matches AS ({' UNION ALL '.join(branches)}),
            fallback_matches AS ({fallback_branch}),
            matched AS (
                SELECT * FROM strict_matches
                UNION ALL
                SELECT * FROM fallback_matches
            ), ranked AS (
                SELECT matched.*,
                       row_number() OVER (
                           PARTITION BY language
                           ORDER BY lexical_score DESC, chunk_id
                       ) AS language_rank
                FROM matched
            )
            SELECT chunk_id, source_id, source_version, chunk_index, content,
                   section_title, metadata, institution, domain, canonical_url,
                   title, min(language_rank) AS lexical_rank
            FROM ranked
            GROUP BY chunk_id, source_id, source_version, chunk_index, content,
                     section_title, metadata, institution, domain, canonical_url,
                     title
            ORDER BY lexical_rank, chunk_id
            LIMIT :limit
        """)

        session = self._session_factory()
        try:
            rows = session.execute(statement, params).mappings().all()
            return [
                {
                    "chunk_id": str(row["chunk_id"]),
                    "chunk_index": row["chunk_index"],
                    "text": row["content"],
                    # No vector score exists on lexical-only results. The
                    # service maps this to the documented neutral sentinel 0.
                    "score": None,
                    "source": {
                        "kind": "web",
                        "source_id": row["source_id"],
                        "source_version": row["source_version"],
                        "institution": row["institution"],
                        "domain": row["domain"],
                        "canonical_url": row["canonical_url"],
                        "title": row["title"],
                        "section": row["section_title"],
                    },
                    "metadata": (
                        row["metadata"]
                        if isinstance(row["metadata"], dict)
                        else {}
                    ),
                    "lexical_rank": int(row["lexical_rank"]),
                }
                for row in rows
            ]
        except Exception as error:
            if _is_database_unavailable(error):
                raise WebSourceDatabaseUnavailable(
                    "could not search web chunks lexically because PostgreSQL is unavailable"
                ) from error
            raise WebSourceRepositoryError("could not search web chunks lexically") from error
        finally:
            session.close()

    @staticmethod
    def _source_record(source: WebSource, chunk_count: int) -> WebSourceRecord:
        return WebSourceRecord(
            id=source.id,
            canonical_url=source.canonical_url,
            domain=source.domain,
            institution=source.institution,
            title=source.title,
            content_type=source.content_type,
            content_version=source.content_version,
            status=source.status,
            last_crawled_at=source.last_crawled_at,
            last_indexed_at=source.last_indexed_at,
            error_code=source.error_code,
            created_at=source.created_at,
            updated_at=source.updated_at,
            chunk_count=chunk_count,
        )

    def mark_unchanged(
        self,
        *,
        lease: WebSourceLease,
        canonical_url: str,
        content_sha256: str,
        expected_snapshot: WebSourceSnapshot,
        crawled_at: datetime,
    ) -> bool:
        """Update crawl time only if the indexed content still matches the snapshot."""
        session = self._session_factory()
        try:
            with session.begin():
                require_lease_ownership(session, lease)
                source = session.scalar(
                    select(WebSource)
                    .where(WebSource.canonical_url == canonical_url)
                    .with_for_update()
                )
                if (
                    source is None
                    or self._snapshot(source) != expected_snapshot
                    or not self._same_indexed_content(source, content_sha256)
                ):
                    return False
                source.last_crawled_at = crawled_at
                source.error_code = None
                session.flush()
                return True
        except WebSourceLeaseLost:
            session.rollback()
            raise
        except Exception as error:
            session.rollback()
            if _is_database_unavailable(error):
                raise WebSourceDatabaseUnavailable(
                    "could not update web source because PostgreSQL is unavailable"
                ) from error
            raise WebSourceRepositoryError(
                "could not mark web source as unchanged"
            ) from error
        finally:
            session.close()

    def replace_indexed_source(
        self,
        *,
        lease: WebSourceLease,
        page: ExtractedPage,
        domain: str,
        institution: str,
        content_sha256: str,
        chunks: Sequence[WebChunkWrite],
        expected_snapshot: WebSourceSnapshot | None,
        crawled_at: datetime,
        indexed_at: datetime,
    ) -> ReplaceResult:
        if not chunks:
            raise WebSourceRepositoryError("an indexed web page must contain chunks")
        prepared_chunks = self._prepare_chunks(chunks)
        self._validate_source_fields(page, domain, institution, content_sha256)

        session = self._session_factory()
        try:
            with session.begin():
                require_lease_ownership(session, lease)
                inserted_new_source = False
                if expected_snapshot is None:
                    insert_result = session.execute(
                        pg_insert(WebSource)
                        .values(
                            id=uuid4(),
                            canonical_url=page.canonical_url,
                            domain=domain,
                            institution=institution,
                            title=page.title,
                            content_type="html",
                            content_sha256=None,
                            content_version=1,
                            status="pending",
                            last_crawled_at=crawled_at,
                        )
                        .on_conflict_do_nothing(
                            index_elements=[WebSource.canonical_url]
                        )
                    )
                    inserted_new_source = insert_result.rowcount == 1

                source = session.scalar(
                    select(WebSource)
                    .where(WebSource.canonical_url == page.canonical_url)
                    .with_for_update()
                )
                if source is None:
                    raise WebSourceRepositoryError("web source row disappeared")

                current_snapshot = self._snapshot(source)
                if expected_snapshot is None:
                    if not inserted_new_source:
                        if self._same_indexed_content(source, content_sha256):
                            source.last_crawled_at = crawled_at
                            source.error_code = None
                            session.flush()
                            return ReplaceResult(
                                status="unchanged",
                                source_id=source.id,
                                content_version=source.content_version,
                                chunks_written=0,
                            )
                        raise ConcurrentWebSourceUpdate(
                            "a competing run created this canonical source"
                        )
                elif current_snapshot != expected_snapshot:
                    if self._same_indexed_content(source, content_sha256):
                        source.last_crawled_at = crawled_at
                        source.error_code = None
                        session.flush()
                        return ReplaceResult(
                            status="unchanged",
                            source_id=source.id,
                            content_version=source.content_version,
                            chunks_written=0,
                        )
                    raise ConcurrentWebSourceUpdate(
                        "web source changed while its replacement was being prepared"
                    )

                if source.content_type != "html":
                    raise WebSourceRepositoryError(
                        "canonical URL is already registered as a non-HTML source"
                    )

                if self._same_indexed_content(source, content_sha256):
                    source.last_crawled_at = crawled_at
                    source.error_code = None
                    session.flush()
                    return ReplaceResult(
                        status="unchanged",
                        source_id=source.id,
                        content_version=source.content_version,
                        chunks_written=0,
                    )

                version = source.content_version
                if (
                    source.content_sha256 is not None
                    and source.content_sha256 != content_sha256
                ):
                    version += 1

                source.domain = domain
                source.institution = institution
                source.title = page.title
                source.content_type = "html"
                source.content_sha256 = content_sha256
                source.content_version = version
                source.status = "indexed"
                source.last_crawled_at = crawled_at
                source.last_indexed_at = indexed_at
                source.error_code = None
                session.flush()

                session.execute(
                    delete(WebChunk).where(WebChunk.source_id == source.id)
                )
                session.execute(
                    text(
                        """
                        INSERT INTO public.web_chunks
                            (chunk_id, source_id, source_version, chunk_index, content,
                             section_title, page_start, page_end, metadata,
                             embedding_model, embedding)
                        VALUES
                            (:chunk_id, :source_id, :source_version, :chunk_index,
                             :content, :section_title, NULL, NULL,
                             CAST(:metadata AS jsonb), :embedding_model,
                             CAST(:embedding AS vector))
                        """
                    ),
                    [
                        {
                            **prepared,
                            "source_id": source.id,
                            "source_version": version,
                        }
                        for prepared in prepared_chunks
                    ],
                )
                return ReplaceResult(
                    status="indexed",
                    source_id=source.id,
                    content_version=version,
                    chunks_written=len(prepared_chunks),
                )
        except (
            ConcurrentWebSourceUpdate,
            WebSourceRepositoryError,
            WebSourceLeaseLost,
        ):
            session.rollback()
            raise
        except Exception as error:
            session.rollback()
            if _is_database_unavailable(error):
                raise WebSourceDatabaseUnavailable(
                    "could not replace web source because PostgreSQL is unavailable"
                ) from error
            raise WebSourceRepositoryError(
                "atomic web source replacement failed"
            ) from error
        finally:
            session.close()

    def record_failure(
        self,
        *,
        lease: WebSourceLease,
        canonical_url: str,
        domain: str,
        institution: str,
        title: str | None,
        error_code: str,
        expected_snapshot: WebSourceSnapshot | None,
        crawled_at: datetime,
    ) -> bool:
        """Persist a safe failure code without hiding a previously indexed version."""
        self._validate_failure_fields(
            canonical_url,
            domain,
            institution,
            title,
            error_code,
        )
        session = self._session_factory()
        try:
            with session.begin():
                require_lease_ownership(session, lease)
                inserted_new_source = False
                if expected_snapshot is None:
                    insert_result = session.execute(
                        pg_insert(WebSource)
                        .values(
                            id=uuid4(),
                            canonical_url=canonical_url,
                            domain=domain,
                            institution=institution,
                            title=title,
                            content_type="html",
                            content_sha256=None,
                            content_version=1,
                            status="failed",
                            last_crawled_at=crawled_at,
                            error_code=error_code,
                        )
                        .on_conflict_do_nothing(
                            index_elements=[WebSource.canonical_url]
                        )
                    )
                    inserted_new_source = insert_result.rowcount == 1

                source = session.scalar(
                    select(WebSource)
                    .where(WebSource.canonical_url == canonical_url)
                    .with_for_update()
                )
                if source is None:
                    return False
                if expected_snapshot is None:
                    return inserted_new_source
                if self._snapshot(source) != expected_snapshot:
                    return False

                source.error_code = error_code
                source.last_crawled_at = crawled_at
                if source.status != "indexed":
                    source.status = "failed"
                session.flush()
                return True
        except (WebSourceRepositoryError, WebSourceLeaseLost):
            session.rollback()
            raise
        except Exception as error:
            session.rollback()
            if _is_database_unavailable(error):
                raise WebSourceDatabaseUnavailable(
                    "could not record web source failure because PostgreSQL is unavailable"
                ) from error
            raise WebSourceRepositoryError(
                "could not record web source failure"
            ) from error
        finally:
            session.close()

    @staticmethod
    def _snapshot(source: WebSource) -> WebSourceSnapshot:
        return WebSourceSnapshot(
            source_id=source.id,
            content_version=source.content_version,
            content_sha256=source.content_sha256,
            status=source.status,
        )

    @staticmethod
    def _same_indexed_content(source: WebSource, content_sha256: str) -> bool:
        return (
            source.status == "indexed"
            and source.content_sha256 == content_sha256
            and source.content_type == "html"
        )

    @staticmethod
    def _validate_source_fields(
        page: ExtractedPage,
        domain: str,
        institution: str,
        content_sha256: str,
    ) -> None:
        if (domain, institution) not in {("iit.tn", "IIT"), ("isb.tn", "ISB")}:
            raise WebSourceRepositoryError("web source institution is not allowlisted")
        if page.title is not None and (
            not isinstance(page.title, str) or not page.title.strip()
        ):
            raise WebSourceRepositoryError("page title must be non-empty or null")
        if not WebSourceRepository._is_canonical_url_for_domain(
            page.canonical_url,
            domain,
        ):
            raise WebSourceRepositoryError("canonical URL does not match the official domain")
        if not re.fullmatch(r"[0-9a-f]{64}", content_sha256):
            raise WebSourceRepositoryError("content hash is invalid")

    @staticmethod
    def _validate_failure_fields(
        canonical_url: str,
        domain: str,
        institution: str,
        title: str | None,
        error_code: str,
    ) -> None:
        if (domain, institution) not in {("iit.tn", "IIT"), ("isb.tn", "ISB")}:
            raise WebSourceRepositoryError("web source institution is not allowlisted")
        if title is not None and (not isinstance(title, str) or not title.strip()):
            raise WebSourceRepositoryError("page title must be non-empty or null")
        if not WebSourceRepository._is_canonical_url_for_domain(canonical_url, domain):
            raise WebSourceRepositoryError("canonical URL does not match the official domain")
        if not _ERROR_CODE_PATTERN.fullmatch(error_code):
            raise WebSourceRepositoryError("error code is invalid")

    @staticmethod
    def _is_canonical_url_for_domain(canonical_url: str, domain: str) -> bool:
        if not isinstance(canonical_url, str) or len(canonical_url) > 2048:
            return False
        try:
            parsed = urlsplit(canonical_url)
            port = parsed.port
        except ValueError:
            return False
        return (
            parsed.scheme == "https"
            and parsed.hostname in {domain, f"www.{domain}"}
            and parsed.username is None
            and parsed.password is None
            and port in (None, 443)
            and not parsed.query
            and not parsed.fragment
        )

    @staticmethod
    def _prepare_chunks(chunks: Sequence[WebChunkWrite]) -> list[dict[str, Any]]:
        prepared: list[dict[str, Any]] = []
        seen_ids: set[UUID] = set()
        seen_indexes: set[int] = set()
        for chunk in chunks:
            if not isinstance(chunk, WebChunkWrite):
                raise WebSourceRepositoryError("chunk data has an invalid type")
            if (
                isinstance(chunk.chunk_index, bool)
                or not isinstance(chunk.chunk_index, int)
                or chunk.chunk_index < 0
            ):
                raise WebSourceRepositoryError("chunk index must be non-negative")
            if not isinstance(chunk.chunk_id, UUID):
                raise WebSourceRepositoryError("chunk ID must be a UUID")
            if chunk.chunk_id in seen_ids or chunk.chunk_index in seen_indexes:
                raise WebSourceRepositoryError("chunk IDs and indexes must be unique")
            if not isinstance(chunk.content, str) or not chunk.content.strip():
                raise WebSourceRepositoryError("chunk content must not be empty")
            if chunk.section_title is not None and not isinstance(
                chunk.section_title, str
            ):
                raise WebSourceRepositoryError("section title must be a string or null")
            if not isinstance(chunk.metadata, Mapping):
                raise WebSourceRepositoryError("chunk metadata must be an object")
            if not isinstance(chunk.embedding_model, str) or not chunk.embedding_model.strip():
                raise WebSourceRepositoryError("embedding model must not be empty")
            if not isinstance(chunk.provider_id, str) or not chunk.provider_id.strip():
                raise WebSourceRepositoryError("embedding provider must not be empty")
            if (
                isinstance(chunk.dimension, bool)
                or not isinstance(chunk.dimension, int)
                or chunk.dimension != VECTOR_DIMENSION
            ):
                raise WebSourceRepositoryError(
                    f"embedding dimension must be {VECTOR_DIMENSION}"
                )

            try:
                record = ChunkEmbedding(
                    chunk_id=str(chunk.chunk_id),
                    provider_id=chunk.provider_id,
                    model_id=chunk.embedding_model,
                    dimension=chunk.dimension,
                    vector=list(chunk.embedding),
                )
                metadata = json.dumps(
                    dict(chunk.metadata),
                    ensure_ascii=False,
                    allow_nan=False,
                    separators=(",", ":"),
                )
            except Exception as error:
                raise WebSourceRepositoryError(
                    "chunk embedding or metadata is invalid"
                ) from error
            if any(not math.isfinite(value) for value in record.vector):
                raise WebSourceRepositoryError("embedding values must be finite")

            seen_ids.add(chunk.chunk_id)
            seen_indexes.add(chunk.chunk_index)
            prepared.append(
                {
                    "chunk_id": chunk.chunk_id,
                    "chunk_index": chunk.chunk_index,
                    "content": chunk.content,
                    "section_title": chunk.section_title,
                    "metadata": metadata,
                    "embedding_model": chunk.embedding_model,
                    "embedding": "[" + ",".join(repr(value) for value in record.vector) + "]",
                }
            )
        return prepared
