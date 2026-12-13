
"""Semantic search service for official document passages."""

from typing import Protocol

from sqlalchemy.orm import Session
from app.documents.embeddings import EmbeddingContractError
from app.documents.e5_provider import E5EmbeddingProvider
from app.documents.search_schemas import (
    DocumentSearchRequest,
    DocumentSearchResponse,
    DocumentSearchResult,
)
from app.documents.vector_repository import VectorChunkRepository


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

    def search(
        self,
        request: DocumentSearchRequest,
        *,
        include_unpublished: bool = False,
    ) -> DocumentSearchResponse:
        """Return relevant passages without generating an LLM answer."""

        embeddings = self.embedding_provider.embed_queries([request.question])

        if not isinstance(embeddings, list) or len(embeddings) != 1:
            raise EmbeddingContractError("The embedding provider returned an invalid result.")

        query_vector = embeddings[0]

        if not isinstance(query_vector, list) or len(query_vector) != 768:
            raise EmbeddingContractError("The query embedding must contain exactly 768 values.")

        rows = self.repository.search(
            query_vector,
            limit=request.top_k,
            document_id=request.document_id,
            metadata_filter=request.metadata_filter,
            min_similarity=request.threshold,
            include_unpublished=include_unpublished,
        )

        results = [
            DocumentSearchResult(
                chunk_id=str(row["chunk_id"]),
                document_id=row["document_id"],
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
