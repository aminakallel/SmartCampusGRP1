
"""Semantic search service for official document passages."""

from typing import Literal, Protocol

from sqlalchemy.orm import Session
from app.db.database import SessionLocal
from app.documents.embeddings import EmbeddingContractError
from app.documents.e5_provider import E5EmbeddingProvider
from app.documents.search_schemas import (
    DocumentSearchRequest,
    DocumentSearchResponse,
    DocumentSearchResult,
)
from app.documents.vector_repository import VectorChunkRepository
from app.rag.rrf import DEFAULT_RRF_K, reciprocal_rank_fusion
from app.rag.schemas import DocumentPassageProvenance, RAGPassage
from app.web_sources.repository import WebSourceRepository


class QueryEmbeddingProvider(Protocol):
    """Provider capable of embedding search queries."""

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        ...


class DocumentSearchService:
    """Embeds questions and retrieves the most relevant document passages."""

    def __init__(
        self,
        session: Session,
        embedding_provider: QueryEmbeddingProvider | None = None,
        repository: VectorChunkRepository | None = None,
        web_repository: WebSourceRepository | None = None,
    ) -> None:
        self.embedding_provider = (
            embedding_provider
            if embedding_provider is not None
            else E5EmbeddingProvider()
        )

        self.repository = (
            repository
            if repository is not None
            else VectorChunkRepository(session)
        )
        self.web_repository = (
            web_repository
            if web_repository is not None
            else WebSourceRepository(session_factory=SessionLocal)
        )

    def search(
        self,
        request: DocumentSearchRequest,
        *,
        include_unpublished: bool = False,
    ) -> DocumentSearchResponse:
        """Return relevant passages without generating an LLM answer."""

        query_vector = self._embed_query(request.question)
        embedding_model = self._embedding_model_id()

        rows = self.repository.search(
            query_vector,
            limit=request.top_k,
            document_id=request.document_id,
            metadata_filter=request.metadata_filter,
            min_similarity=request.threshold,
            include_unpublished=include_unpublished,
            embedding_model=embedding_model,
        )

        results = [
            DocumentSearchResult(
                chunk_id=str(row["chunk_id"]),
                document_id=row["document_id"],
                document_title=row.get("document_title"),
                document_version=row["document_version"],
                chunk_index=row["chunk_index"],
                text=row["content"],
                page_start=row["page_start"],
                page_end=row["page_end"],
                section=row["section"],
                score=1.0 - float(row["cosine_distance"]),
                metadata=(
                    row["metadata"]
                    if isinstance(row["metadata"], dict)
                    else {}
                ),
            )
            for row in rows
        ]

        return DocumentSearchResponse(
            question=request.question,
            top_k=request.top_k,
            threshold=request.threshold,
            results=results,
        )

    def search_rag(
        self,
        request: DocumentSearchRequest,
        *,
        institution: Literal["IIT", "ISB"] | None = None,
        include_unpublished: bool = False,
    ) -> list[RAGPassage]:
        """Fuse document/web semantic and lexical rankings using RRF."""
        query_vector = self._embed_query(request.question)
        embedding_model = self._embedding_model_id()

        document_rows = self.repository.search(
            query_vector,
            limit=request.top_k,
            document_id=request.document_id,
            metadata_filter=request.metadata_filter,
            min_similarity=request.threshold,
            include_unpublished=include_unpublished,
            embedding_model=embedding_model,
        )
        web_rows = self.web_repository.search(
            query_vector,
            limit=request.top_k,
            institution=institution,
            embedding_model=embedding_model,
        )
        document_lexical_rows = self.repository.search_fts(
            request.question,
            limit=request.top_k,
            document_id=request.document_id,
            metadata_filter=request.metadata_filter,
            include_unpublished=include_unpublished,
        )
        web_lexical_rows = self.web_repository.search_fts(
            request.question,
            limit=request.top_k,
            institution=institution,
        )

        document_vector_passages = [
            RAGPassage(
                chunk_id=str(row["chunk_id"]),
                chunk_index=row["chunk_index"],
                text=row["content"],
                score=1.0 - float(row["cosine_distance"]),
                source=DocumentPassageProvenance(
                    kind="document",
                    document_id=row["document_id"],
                    title=row.get("document_title"),
                    document_version=row["document_version"],
                    page_start=row["page_start"],
                    page_end=row["page_end"],
                    section=row["section"],
                ),
                metadata=(
                    row["metadata"]
                    if isinstance(row["metadata"], dict)
                    else {}
                ),
            )
            for row in document_rows
        ]
        web_vector_passages = [
            RAGPassage.model_validate(row)
            for row in web_rows
            if float(row["score"]) >= request.threshold
        ]
        document_lexical_passages = [
            RAGPassage(
                chunk_id=str(row["chunk_id"]),
                chunk_index=row["chunk_index"],
                text=row["content"],
                score=0.0,
                source=DocumentPassageProvenance(
                    kind="document",
                    document_id=row["document_id"],
                    title=row.get("document_title"),
                    document_version=row["document_version"],
                    page_start=row["page_start"],
                    page_end=row["page_end"],
                    section=row["section"],
                ),
                metadata=(row["metadata"] if isinstance(row["metadata"], dict) else {}),
            )
            for row in document_lexical_rows
        ]
        web_lexical_passages = [
            RAGPassage.model_validate(
                {
                    **{
                        key: value
                        for key, value in row.items()
                        if key != "lexical_rank"
                    },
                    "score": 0.0,
                }
            )
            for row in web_lexical_rows
        ]

        fused = reciprocal_rank_fusion(
            (
                document_vector_passages,
                web_vector_passages,
                document_lexical_passages,
                web_lexical_passages,
            ),
            k=DEFAULT_RRF_K,
        )
        return [passage for passage, _rrf_score in fused[: request.top_k]]

    def _embed_query(self, question: str) -> list[float]:
        embeddings = self.embedding_provider.embed_queries([question])

        if not isinstance(embeddings, list) or len(embeddings) != 1:
            raise EmbeddingContractError("The embedding provider returned an invalid result.")

        query_vector = embeddings[0]

        if not isinstance(query_vector, list) or len(query_vector) != 768:
            raise EmbeddingContractError("The query embedding must contain exactly 768 values.")

        return query_vector

    def _embedding_model_id(self) -> str | None:
        model_id = getattr(self.embedding_provider, "model_id", None)
        return model_id.strip() if isinstance(model_id, str) and model_id.strip() else None
