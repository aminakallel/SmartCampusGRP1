"""Preparation of retrieved passages for RAG prompt construction."""

from __future__ import annotations

from collections.abc import Sequence

from app.rag.schemas import RAGPassage


def build_context(
    passages: Sequence[RAGPassage],
) -> list[RAGPassage]:
    """Validate and copy passages while preserving their retrieval order."""
    if not isinstance(passages, Sequence) or isinstance(
        passages,
        (str, bytes, bytearray),
    ):
        raise TypeError("passages must be a sequence of RAGPassage objects")

    prepared_passages: list[RAGPassage] = []

    for passage in passages:
        if not isinstance(passage, RAGPassage):
            raise TypeError("passages must contain only RAGPassage objects")
        prepared_passages.append(passage.model_copy(deep=True))

    return prepared_passages
