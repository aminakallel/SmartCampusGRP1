"""Rank fusion helpers for independently ordered retrieval result lists."""

from __future__ import annotations

from collections.abc import Sequence

from app.rag.schemas import DocumentPassageProvenance, RAGPassage


DEFAULT_RRF_K = 60


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[RAGPassage]],
    *,
    k: int = DEFAULT_RRF_K,
) -> list[tuple[RAGPassage, float]]:
    """Fuse ranked passage lists, deduplicating by source kind and chunk ID.

    The first occurrence supplies the retained passage object, which preserves
    its original vector similarity when the passage is also found lexically.
    Lexical-only passages use the neutral similarity sentinel (0.0).
    """
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise ValueError("RRF k must be a positive integer")

    passages: dict[tuple[str, str], RAGPassage] = {}
    scores: dict[tuple[str, str], float] = {}
    for ranking in rankings:
        seen_in_ranking: set[tuple[str, str]] = set()
        for rank, passage in enumerate(ranking, start=1):
            key = (passage.source.kind, passage.chunk_id)
            if key in seen_in_ranking:
                continue
            seen_in_ranking.add(key)
            passages.setdefault(key, passage)
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)

    def tie_breaker(item: tuple[tuple[str, str], float]):
        (kind, chunk_id), score = item
        passage = passages[(kind, chunk_id)]
        source_id = (
            passage.source.document_id
            if isinstance(passage.source, DocumentPassageProvenance)
            else passage.source.source_id
        )
        return (-score, kind, str(source_id), chunk_id)

    return [
        (passages[key], score)
        for key, score in sorted(scores.items(), key=tie_breaker)
    ]
