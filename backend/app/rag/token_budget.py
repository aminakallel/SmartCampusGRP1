"""Approximate token budgeting for RAG prompts and retrieved passages.

The defaults match the current Ollama adapter. Callers using another provider
should pass its context limit and reserve explicitly.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.rag.context_builder import build_context
from app.rag.prompt_template import build_rag_prompt
from app.rag.schemas import RAGPassage


DEFAULT_MAX_CONTEXT_TOKENS = 2048
# Reserves about 632 tokens for the current Ollama prompt and output defaults,
# plus margin.
DEFAULT_RESERVED_TOKENS = 700
_BYTES_PER_ESTIMATED_TOKEN = 3


def estimate_tokens(text: str) -> int:
    """Estimate ceil(UTF-8 byte length / 3); this is not an exact tokenizer."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")

    encoded_length = len(text.encode("utf-8"))
    return (
        encoded_length + _BYTES_PER_ESTIMATED_TOKEN - 1
    ) // _BYTES_PER_ESTIMATED_TOKEN


def estimate_passage_tokens(passage: RAGPassage) -> int:
    """Estimate tokens in the full serialized passage, including provenance."""
    if not isinstance(passage, RAGPassage):
        raise TypeError("passage must be a RAGPassage")
    if not isinstance(passage.text, str):
        raise TypeError("passage text must be a string")
    serialized_passage = passage.model_dump_json()
    return estimate_tokens(serialized_passage)


def estimate_prompt_tokens(
    question: str,
    passages: Sequence[RAGPassage],
    *,
    conversation_context: str | None = None,
) -> int:
    """Estimate the complete rendered RAG prompt, including serialized sources."""
    _validate_question(question)
    prepared_passages = build_context(passages)
    _validate_passage_texts(prepared_passages)
    return _estimate_prompt_tokens(
        question,
        prepared_passages,
        conversation_context=conversation_context,
    )


def available_passage_tokens(
    question: str,
    *,
    max_context_tokens: int = DEFAULT_MAX_CONTEXT_TOKENS,
    reserved_tokens: int = DEFAULT_RESERVED_TOKENS,
    conversation_context: str | None = None,
) -> int:
    """Return remaining source-payload capacity after prompt and reserve costs."""
    _validate_question(question)
    _validate_budgets(max_context_tokens, reserved_tokens)

    prompt_overhead = _estimate_prompt_tokens(
        question,
        [],
        conversation_context=conversation_context,
    )
    return max(0, max_context_tokens - reserved_tokens - prompt_overhead)


def select_passages(
    passages: Sequence[RAGPassage],
    question: str,
    *,
    max_context_tokens: int = DEFAULT_MAX_CONTEXT_TOKENS,
    reserved_tokens: int = DEFAULT_RESERVED_TOKENS,
    conversation_context: str | None = None,
) -> list[RAGPassage]:
    """Select complete passages in retrieval order within the estimated budget.

    Each candidate is checked against the full rendered prompt plus the reserved
    tokens. A passage that does not fit is skipped, and later passages are still
    considered. Selected passages are copied by ``build_context`` and never
    truncated.
    """
    _validate_question(question)
    _validate_budgets(max_context_tokens, reserved_tokens)
    prepared_passages = build_context(passages)
    _validate_passage_texts(prepared_passages)

    selected: list[RAGPassage] = []
    
    for passage in prepared_passages:
        candidate = [*selected, passage]
        if (
            _estimate_prompt_tokens(
                question,
                candidate,
                conversation_context=conversation_context,
            )
            + reserved_tokens
            <= max_context_tokens
        ):
            selected.append(passage)

    return selected


def _estimate_prompt_tokens(
    question: str,
    passages: Sequence[RAGPassage],
    *,
    conversation_context: str | None = None,
) -> int:
    return estimate_tokens(
        build_rag_prompt(
            question,
            passages,
            conversation_context=conversation_context,
        )
    )


def _validate_question(question: str) -> None:
    if not isinstance(question, str):
        raise TypeError("question must be a string")


def _validate_budgets(max_context_tokens: int, reserved_tokens: int) -> None:
    if isinstance(max_context_tokens, bool) or not isinstance(max_context_tokens, int):
        raise TypeError("max_context_tokens must be an integer")
    if max_context_tokens <= 0:
        raise ValueError("max_context_tokens must be positive")

    if isinstance(reserved_tokens, bool) or not isinstance(reserved_tokens, int):
        raise TypeError("reserved_tokens must be an integer")
    if reserved_tokens < 0:
        raise ValueError("reserved_tokens must not be negative")


def _validate_passage_texts(passages: Sequence[RAGPassage]) -> None:
    for passage in passages:
        if not isinstance(passage.text, str):
            raise TypeError("passage text must be a string")
