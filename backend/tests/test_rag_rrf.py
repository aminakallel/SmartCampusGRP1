from uuid import UUID, uuid4

import pytest

from app.documents.lexical import normalize_arabizi_query
from app.rag.rrf import reciprocal_rank_fusion
from app.rag.schemas import DocumentPassageProvenance, RAGPassage, WebPassageProvenance


def _document_passage(chunk_id: str, *, score: float = 0.0) -> RAGPassage:
    return RAGPassage(
        chunk_id=chunk_id,
        chunk_index=0,
        text=f"document {chunk_id}",
        score=score,
        source=DocumentPassageProvenance(
            kind="document",
            document_id=UUID(int=1),
            document_version=1,
        ),
    )


def _web_passage(chunk_id: str) -> RAGPassage:
    return RAGPassage(
        chunk_id=chunk_id,
        chunk_index=0,
        text=f"web {chunk_id}",
        score=0.0,
        source=WebPassageProvenance(
            kind="web",
            source_id=uuid4(),
            source_version=1,
            institution="IIT",
            domain="iit.tn",
            canonical_url="https://iit.tn/",
            title="IIT",
        ),
    )


def test_rrf_combines_vector_and_lexical_contributions_and_keeps_vector_score():
    vector_match = _document_passage("match", score=0.83)
    lexical_duplicate = _document_passage("match", score=0.0)
    vector_only = _document_passage("vector-only", score=0.72)
    lexical_only = _document_passage("lexical-only")

    results = reciprocal_rank_fusion(
        ([vector_match, vector_only], [lexical_duplicate, lexical_only])
    )

    assert results[0][0].chunk_id == "match"
    assert results[0][1] == pytest.approx(1 / 61 + 1 / 61)
    assert results[0][0].score == 0.83
    assert {passage.chunk_id for passage, _ in results} == {
        "match",
        "vector-only",
        "lexical-only",
    }
    assert next(passage for passage, _ in results if passage.chunk_id == "lexical-only").score == 0.0


def test_rrf_does_not_merge_equal_chunk_ids_from_different_corpora():
    document = _document_passage("same-id")
    web = _web_passage("same-id")

    results = reciprocal_rank_fusion(([document, web],))

    assert len(results) == 2
    assert {(passage.source.kind, passage.chunk_id) for passage, _ in results} == {
        ("document", "same-id"),
        ("web", "same-id"),
    }


def test_rrf_ties_have_stable_source_and_chunk_order():
    first = _document_passage("b")
    second = _document_passage("a")

    first_order = reciprocal_rank_fusion(([first], [second]))
    second_order = reciprocal_rank_fusion(([second], [first]))

    assert [passage.chunk_id for passage, _ in first_order] == ["a", "b"]
    assert [passage.chunk_id for passage, _ in second_order] == ["a", "b"]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Chnowa chourout tasjil ?", "chnowa chourout tasjil"),
        ("CHOURout, INSCRIPTION!", "chourout inscription"),
        ("kifésh na3mel inscription", "kifesh na3mel inscription"),
        ("cœur æcole", "coeur aecole"),
        ("9bal 7atta 3", "9bal 7atta 3"),
    ],
)
def test_arabizi_normalization_folds_case_accents_and_punctuation_only(query, expected):
    assert normalize_arabizi_query(query) == expected


def test_arabizi_normalization_rejects_non_text_input():
    with pytest.raises((AttributeError, TypeError)):
        normalize_arabizi_query(None)


def test_normalizer_does_not_enable_arabic_script_search():
    assert normalize_arabizi_query("شروط التسجيل") == ""
