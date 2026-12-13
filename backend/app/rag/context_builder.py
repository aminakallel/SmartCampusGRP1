"""Preparation of retrieved passages for RAG prompt construction."""

from __future__ import annotations

from collections.abc import Sequence

from app.documents.search_schemas import DocumentSearchResult


def build_context(
    passages: Sequence[DocumentSearchResult],
) -> list[DocumentSearchResult]:
    """Validate and copy passages while preserving their retrieval order."""
    if not isinstance(passages, Sequence) or isinstance(
        passages,
        (str, bytes, bytearray),
    ):
        raise TypeError("passages must be a sequence of DocumentSearchResult objects")

    prepared_passages: list[DocumentSearchResult] = []

    for passage in passages:
        if not isinstance(passage, DocumentSearchResult):
            raise TypeError(
                "passages must contain only DocumentSearchResult objects"
            )
        prepared_passages.append(passage.model_copy(deep=True))

    return prepared_passages
