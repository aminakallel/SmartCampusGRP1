"""Reusable components for retrieval-augmented generation."""

from app.rag.context_builder import build_context
from app.rag.prompt_template import build_rag_messages, build_rag_prompt
from app.rag.token_budget import (
    DEFAULT_MAX_CONTEXT_TOKENS,
    DEFAULT_RESERVED_TOKENS,
    available_passage_tokens,
    estimate_passage_tokens,
    estimate_prompt_tokens,
    estimate_tokens,
    select_passages,
)
from app.rag.rag_chain import RAGChain, RAGChainResult

__all__ = [
    "DEFAULT_MAX_CONTEXT_TOKENS",
    "DEFAULT_RESERVED_TOKENS",
    "RAGChain",
    "RAGChainResult",
    "available_passage_tokens",
    "build_context",
    "build_rag_messages",
    "build_rag_prompt",
    "estimate_passage_tokens",
    "estimate_prompt_tokens",
    "estimate_tokens",
    "select_passages",
]
