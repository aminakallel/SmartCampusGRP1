"""Orchestration for document-grounded RAG responses."""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.errors import AppError
from app.documents.search_schemas import (
    DocumentSearchRequest,
    DocumentSearchResponse,
    DocumentSearchResult,
)
from app.llm.service import LLMService
from app.rag.context_builder import build_context
from app.rag.prompt_template import build_rag_prompt
from app.rag.token_budget import (
    DEFAULT_MAX_CONTEXT_TOKENS,
    DEFAULT_RESERVED_TOKENS,
    estimate_tokens,
    select_passages,
)


class DocumentSearcher(Protocol):
    """The search interface required by the RAG chain."""

    def search(
        self,
        request: DocumentSearchRequest,
        *,
        include_unpublished: bool = False,
    ) -> DocumentSearchResponse:
        ...


class RAGChainResult(BaseModel):
    """Generated answer and the exact source passages used to produce it."""

    model_config = ConfigDict(extra="forbid")

    question: str
    answer: str | None
    sources: list[DocumentSearchResult]
    retrieved_count: int = Field(ge=0)
    selected_count: int = Field(ge=0)
    estimated_prompt_tokens: int = Field(ge=0)
    max_context_tokens: int = Field(gt=0)
    reserved_tokens: int = Field(ge=0)


class RAGChain:
    """Coordinate retrieval, context preparation, budgeting, prompting, and LLM."""

    def __init__(
        self,
        search_service: DocumentSearcher,
        llm_service: LLMService,
        *,
        max_context_tokens: int = DEFAULT_MAX_CONTEXT_TOKENS,
        reserved_tokens: int = DEFAULT_RESERVED_TOKENS,
    ) -> None:
        self.search_service = search_service
        self.llm_service = llm_service
        self.max_context_tokens = max_context_tokens
        self.reserved_tokens = reserved_tokens

    async def run(
        self,
        question: str,
        *,
        top_k: int = 5,
        threshold: float = 0.0,
        document_id: UUID | None = None,
        metadata_filter: dict[str, Any] | None = None,
    ) -> RAGChainResult:
        """Return a grounded answer, or no answer when no source fits."""
        if not isinstance(question, str) or not question.strip():
            raise AppError(
                422,
                "RAG_INVALID_QUESTION",
                "La question ne peut pas être vide.",
            )

        original_question = question
        try:
            request = DocumentSearchRequest(
                question=question,
                top_k=top_k,
                threshold=threshold,
                document_id=document_id,
                metadata_filter=metadata_filter,
            )
        except ValidationError as exc:
            raise AppError(
                422,
                "RAG_INVALID_REQUEST",
                "La question ou les filtres de recherche sont invalides.",
            ) from exc

        # Validate budget settings before retrieval; the fixed prompt cost is
        # included again with each candidate passage during selection.
        select_passages(
            [],
            request.question,
            max_context_tokens=self.max_context_tokens,
            reserved_tokens=self.reserved_tokens,
        )

        search_response = self.search_service.search(request)
        if not isinstance(search_response, DocumentSearchResponse):
            raise TypeError("search service must return a DocumentSearchResponse")

        retrieved_passages = build_context(search_response.results)
        selected_passages = select_passages(
            retrieved_passages,
            request.question,
            max_context_tokens=self.max_context_tokens,
            reserved_tokens=self.reserved_tokens,
        )
        prompt = build_rag_prompt(request.question, selected_passages)
        estimated_prompt_tokens = estimate_tokens(prompt)

        if (
            selected_passages
            and estimated_prompt_tokens + self.reserved_tokens
            > self.max_context_tokens
        ):
            raise AppError(
                500,
                "RAG_CONTEXT_BUDGET_EXCEEDED",
                "Le contexte préparé dépasse le budget configuré.",
            )

        answer: str | None = None
        if selected_passages:
            generated_answer = await self.llm_service.generate_response(prompt)
            if not isinstance(generated_answer, str) or not generated_answer.strip():
                raise AppError(
                    502,
                    "LLM_INVALID_RESPONSE",
                    "Le fournisseur LLM a retourné une réponse invalide.",
                )
            answer = generated_answer

        return RAGChainResult(
            question=original_question,
            answer=answer,
            sources=selected_passages,
            retrieved_count=len(search_response.results),
            selected_count=len(selected_passages),
            estimated_prompt_tokens=estimated_prompt_tokens,
            max_context_tokens=self.max_context_tokens,
            reserved_tokens=self.reserved_tokens,
        )
