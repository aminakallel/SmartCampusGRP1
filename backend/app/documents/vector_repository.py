"""Parameterized PostgreSQL repository for SA-46 vector chunks."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.documents.lexical import normalize_arabizi_query


VECTOR_DIMENSION = 768


class VectorRepositoryError(ValueError):
    """Invalid chunk or embedding data supplied to the vector repository."""


def _checked_vector(values: Sequence[float]) -> list[float]:
    if isinstance(values, (str, bytes)) or len(values) != VECTOR_DIMENSION:
        raise VectorRepositoryError("embedding must contain exactly 768 values")
    vector: list[float] = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise VectorRepositoryError("embedding values must be finite numbers")
        vector.append(float(value))
    return vector


class VectorChunkRepository:
    """Stores versioned chunks and performs exact cosine-distance search."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def replace_document(
        self,
        document_id: UUID,
        document_version: int,
        chunks: Sequence[Mapping[str, Any]],
        *,
        commit: bool = True,
    ) -> int:
        """Atomically replace all indexed versions of a document."""
        if isinstance(document_version, bool) or document_version < 1:
            raise VectorRepositoryError("document version must be at least 1")
        prepared = []
        seen_ids: set[UUID] = set()
        seen_indexes: set[int] = set()
        for chunk in chunks:
            chunk_id = UUID(str(chunk["chunk_id"]))
            chunk_index = chunk["chunk_index"]
            if isinstance(chunk_index, bool) or not isinstance(chunk_index, int) or chunk_index < 0:
                raise VectorRepositoryError("chunk index must be a non-negative integer")
            if chunk_id in seen_ids or chunk_index in seen_indexes:
                raise VectorRepositoryError("chunk IDs and indexes must be unique in a document batch")
            seen_ids.add(chunk_id)
            seen_indexes.add(chunk_index)
            vector = _checked_vector(chunk["embedding"])
            metadata = chunk.get("metadata", {})
            if not isinstance(metadata, Mapping):
                raise VectorRepositoryError("chunk metadata must be an object")
            prepared.append({
                "chunk_id": chunk_id, "document_id": document_id,
                "document_version": document_version, "chunk_index": chunk_index,
                "content": chunk["content"], "page_start": chunk.get("page_start"),
                "page_end": chunk.get("page_end"), "section": chunk.get("section"),
                "embedding_model": chunk["embedding_model"],
                "metadata": json.dumps(dict(metadata), ensure_ascii=False),
                "embedding": "[" + ",".join(repr(value) for value in vector) + "]",
            })
        try:
            self.session.execute(
                text("DELETE FROM public.document_chunks WHERE document_id = :document_id"),
                {"document_id": document_id},
            )
            if prepared:
                self.session.execute(text("""
                    INSERT INTO public.document_chunks
                        (chunk_id, document_id, document_version, chunk_index, content,
                         page_start, page_end, section, embedding_model, metadata, embedding)
                    VALUES
                        (:chunk_id, :document_id, :document_version, :chunk_index, :content,
                         :page_start, :page_end, :section, :embedding_model,
                         CAST(:metadata AS jsonb), CAST(:embedding AS vector))
                """), prepared)
            if commit:
                self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        return len(prepared)

    def delete_document(self, document_id: UUID) -> int:
        try:
            result = self.session.execute(
                text("DELETE FROM public.document_chunks WHERE document_id = :document_id"),
                {"document_id": document_id},
            )
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        return result.rowcount or 0

    def delete_older_versions(self, document_id: UUID, current_version: int) -> int:
        if isinstance(current_version, bool) or current_version < 1:
            raise VectorRepositoryError("document version must be at least 1")
        try:
            result = self.session.execute(text("""
                DELETE FROM public.document_chunks
                WHERE document_id = :document_id AND document_version < :current_version
            """), {"document_id": document_id, "current_version": current_version})
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        return result.rowcount or 0
    def search(
        self,
        query_vector: Sequence[float],
        *,
        limit: int = 10,
        document_id: UUID | None = None,
        metadata_filter: Mapping[str, Any] | None = None,
        min_similarity: float | None = None,
        include_unpublished: bool = False,
        embedding_model: str | None = None,
    ) -> list[dict[str, Any]]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise VectorRepositoryError("search limit must be between 1 and 100")

        if min_similarity is not None and (
            isinstance(min_similarity, bool)
            or not isinstance(min_similarity, (int, float))
            or not math.isfinite(min_similarity)
            or not -1.0 <= min_similarity <= 1.0
        ):
            raise VectorRepositoryError("minimum similarity must be between -1 and 1")

        if not isinstance(include_unpublished, bool):
            raise VectorRepositoryError("include_unpublished must be a boolean")
        if embedding_model is not None and (
            not isinstance(embedding_model, str) or not embedding_model.strip()
        ):
            raise VectorRepositoryError("embedding model must not be blank")

        vector = _checked_vector(query_vector)
        clauses = ["documents.statut IN ('PUBLIE', 'BROUILLON')"] if include_unpublished else [
            "documents.statut = 'PUBLIE'"
        ]
        clauses.append(
            "(processing.status IS NULL OR processing.status = 'indexed')"
        )
        if embedding_model is not None:
            clauses.append("chunks.embedding_model = :embedding_model")

        params: dict[str, Any] = {
            "query_vector": "[" + ",".join(repr(value) for value in vector) + "]",
            "limit": limit,
        }
        if embedding_model is not None:
            params["embedding_model"] = embedding_model

        if document_id is not None:
            clauses.append("chunks.document_id = :document_id")
            params["document_id"] = document_id

        if metadata_filter is not None:
            if not isinstance(metadata_filter, Mapping):
                raise VectorRepositoryError("metadata filter must be an object")
            clauses.append("chunks.metadata @> CAST(:metadata_filter AS jsonb)")
            params["metadata_filter"] = json.dumps(
                dict(metadata_filter), ensure_ascii=False
            )

        if min_similarity is not None:
            clauses.append(
                "(1 - (chunks.embedding <=> CAST(:query_vector AS vector))) >= :min_similarity"
            )
            params["min_similarity"] = float(min_similarity)

        where = "WHERE " + " AND ".join(clauses)

        rows = self.session.execute(text(f"""
        SELECT chunks.chunk_id, chunks.document_id, chunks.document_version,
               chunks.chunk_index, chunks.content,
               documents.titre AS document_title,
               chunks.page_start, chunks.page_end, chunks.section,
               chunks.embedding_model, chunks.metadata,
               chunks.embedding <=> CAST(:query_vector AS vector) AS cosine_distance
            FROM public.document_chunks AS chunks
            JOIN public.documents_officiels AS documents
              ON documents.id = chunks.document_id
             AND documents.version = chunks.document_version
            LEFT JOIN public.document_processing_states AS processing
              ON processing.document_id = chunks.document_id
             AND processing.document_version = chunks.document_version
            {where}
            ORDER BY chunks.embedding <=> CAST(:query_vector AS vector), chunks.chunk_id
            LIMIT :limit
        """), params).mappings().all()
        return [dict(row) for row in rows]

    def search_fts(
        self,
        query: str,
        *,
        limit: int = 10,
        document_id: UUID | None = None,
        metadata_filter: Mapping[str, Any] | None = None,
        include_unpublished: bool = False,
    ) -> list[dict[str, Any]]:
        """Return current document chunks ordered by language-fused FTS rank.

        French, English, and accent-folded ``simple`` queries are ranked
        independently, then merged by each passage's best rank. The broad
        ``simple_any`` query is used only when all strict variants return no
        matches, so a one-term fallback cannot outrank a complete match.
        """
        if not isinstance(query, str) or not query.strip():
            raise VectorRepositoryError("search query must not be empty")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise VectorRepositoryError("search limit must be between 1 and 100")
        if not isinstance(include_unpublished, bool):
            raise VectorRepositoryError("include_unpublished must be a boolean")
        if metadata_filter is not None and not isinstance(metadata_filter, Mapping):
            raise VectorRepositoryError("metadata filter must be an object")

        clauses = ["documents.statut IN ('PUBLIE', 'BROUILLON')"] if include_unpublished else [
            "documents.statut = 'PUBLIE'"
        ]
        clauses.append(
            "(processing.status IS NULL OR processing.status = 'indexed')"
        )
        normalized_query = normalize_arabizi_query(query)
        if not normalized_query:
            return []
        params: dict[str, Any] = {
            "normalized_query": normalized_query,
            "simple_or_query": " | ".join(normalized_query.split()),
            "limit": limit,
        }
        if document_id is not None:
            clauses.append("chunks.document_id = :document_id")
            params["document_id"] = document_id
        if metadata_filter is not None:
            clauses.append("chunks.metadata @> CAST(:metadata_filter AS jsonb)")
            params["metadata_filter"] = json.dumps(
                dict(metadata_filter), ensure_ascii=False
            )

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
                "public.hybrid_unaccent(coalesce(chunks.section, ''))"
                "), 'B'))"
            )
            branches.append(f"""
                SELECT chunks.chunk_id, chunks.document_id,
                       documents.titre AS document_title,
                       chunks.document_version, chunks.chunk_index,
                       chunks.content, chunks.page_start, chunks.page_end,
                       chunks.section, chunks.embedding_model, chunks.metadata,
                       '{language}' AS language,
                       ts_rank_cd({vector}, {tsquery}, 32) AS lexical_score
                FROM public.document_chunks AS chunks
                JOIN public.documents_officiels AS documents
                  ON documents.id = chunks.document_id
                 AND documents.version = chunks.document_version
                LEFT JOIN public.document_processing_states AS processing
                  ON processing.document_id = chunks.document_id
                 AND processing.document_version = chunks.document_version
                WHERE numnode({tsquery}) > 0
                  AND {vector} @@ {tsquery}
                  AND {query_filters}
            """)

        fallback_vector = (
            "(setweight(to_tsvector('simple'::regconfig, "
            "public.hybrid_unaccent(chunks.content)), 'A') || "
            "setweight(to_tsvector('simple'::regconfig, "
            "public.hybrid_unaccent(coalesce(chunks.section, ''))), 'B'))"
        )
        fallback_query = "to_tsquery('simple', :simple_or_query)"
        fallback_branch = f"""
            SELECT chunks.chunk_id, chunks.document_id,
                   documents.titre AS document_title,
                   chunks.document_version, chunks.chunk_index,
                   chunks.content, chunks.page_start, chunks.page_end,
                   chunks.section, chunks.embedding_model, chunks.metadata,
                   'simple_any' AS language,
                   ts_rank_cd({fallback_vector}, {fallback_query}, 32)
                       AS lexical_score
            FROM public.document_chunks AS chunks
            JOIN public.documents_officiels AS documents
              ON documents.id = chunks.document_id
             AND documents.version = chunks.document_version
            LEFT JOIN public.document_processing_states AS processing
              ON processing.document_id = chunks.document_id
             AND processing.document_version = chunks.document_version
            WHERE numnode({fallback_query}) > 0
              AND {fallback_vector} @@ {fallback_query}
              AND {query_filters}
              AND NOT EXISTS (SELECT 1 FROM strict_matches)
        """

        rows = self.session.execute(text(f"""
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
            SELECT chunk_id, document_id, document_title, document_version, chunk_index,
                   content, page_start, page_end, section, embedding_model,
                   metadata, min(language_rank) AS lexical_rank
            FROM ranked
            GROUP BY chunk_id, document_id, document_title, document_version, chunk_index,
                     content, page_start, page_end, section, embedding_model,
                     metadata
            ORDER BY lexical_rank, chunk_id
            LIMIT :limit
        """), params).mappings().all()
        return [dict(row) for row in rows]
