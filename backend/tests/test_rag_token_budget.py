from typing import Any
from uuid import UUID

import pytest

from app.rag.schemas import DocumentPassageProvenance, RAGPassage, WebPassageProvenance
from app.rag.token_budget import (
    available_passage_tokens,
    estimate_passage_tokens,
    estimate_prompt_tokens,
    estimate_tokens,
    select_passages,
)


def _passage(
    *,
    chunk_id: str,
    text: str,
    chunk_index: int,
    document_id: UUID | None = None,
    document_version: int = 1,
    metadata: dict[str, Any] | None = None,
) -> RAGPassage:
    return RAGPassage(
        chunk_id=chunk_id,
        chunk_index=chunk_index,
        text=text,
        score=0.9 - chunk_index / 100,
        source=DocumentPassageProvenance(
            kind="document",
            document_id=document_id or UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
            document_version=document_version,
            page_start=chunk_index + 1,
            page_end=chunk_index + 1,
            section=f"Section {chunk_index}",
        ),
        metadata=metadata or {"category": "fictitious"},
    )


def _total_budget(
    question: str,
    passages: list[RAGPassage],
    reserved_tokens: int = 0,
) -> int:
    return estimate_prompt_tokens(question, passages) + reserved_tokens


def test_select_passages_handles_empty_input():
    assert select_passages([], "Question fictive?", max_context_tokens=2048) == []


def test_select_passages_keeps_one_passage_that_fits():
    question = "Question fictive?"
    passage = _passage(chunk_id="chunk-1", text="Short fictitious source.", chunk_index=0)

    selected = select_passages(
        [passage],
        question,
        max_context_tokens=_total_budget(question, [passage], 25),
        reserved_tokens=25,
    )

    assert [item.chunk_id for item in selected] == ["chunk-1"]
    assert selected[0].text == passage.text
    assert selected[0] is not passage
    assert estimate_prompt_tokens(question, selected) + 25 <= _total_budget(
        question,
        [passage],
        25,
    )


def test_select_passages_keeps_multiple_passages_in_retrieval_order():
    question = "Question fictive?"
    passages = [
        _passage(chunk_id="chunk-3", text="Third retrieved source.", chunk_index=2),
        _passage(chunk_id="chunk-1", text="First retrieved source.", chunk_index=0),
        _passage(chunk_id="chunk-2", text="Second retrieved source.", chunk_index=1),
    ]

    selected = select_passages(
        passages,
        question,
        max_context_tokens=_total_budget(question, passages),
        reserved_tokens=0,
    )

    assert [item.chunk_id for item in selected] == [
        "chunk-3",
        "chunk-1",
        "chunk-2",
    ]
    assert estimate_prompt_tokens(question, selected) <= _total_budget(
        question,
        passages,
    )


def test_select_passages_skips_non_fitting_passage_and_continues():
    question = "Question fictive?"
    first = _passage(chunk_id="chunk-1", text="Short source one.", chunk_index=0)
    oversized = _passage(
        chunk_id="chunk-2",
        text="A long fictitious passage. " * 120,
        chunk_index=1,
    )
    last = _passage(chunk_id="chunk-3", text="Short source three.", chunk_index=2)
    expected = [first, last]

    selected = select_passages(
        [first, oversized, last],
        question,
        max_context_tokens=_total_budget(question, expected),
        reserved_tokens=0,
    )

    assert [item.chunk_id for item in selected] == ["chunk-1", "chunk-3"]
    assert estimate_prompt_tokens(question, selected) <= _total_budget(
        question,
        expected,
    )


def test_select_passages_skips_a_single_passage_that_exceeds_budget():
    question = "Question fictive?"
    passage = _passage(
        chunk_id="chunk-1",
        text="Oversized fictitious passage. " * 100,
        chunk_index=0,
    )
    empty_prompt_budget = estimate_prompt_tokens(question, [])

    assert select_passages(
        [passage],
        question,
        max_context_tokens=empty_prompt_budget,
        reserved_tokens=0,
    ) == []


def test_select_passages_returns_empty_when_budget_is_too_small():
    assert select_passages(
        [_passage(chunk_id="chunk-1", text="Source.", chunk_index=0)],
        "Question?",
        max_context_tokens=1,
        reserved_tokens=0,
    ) == []
    assert available_passage_tokens(
        "Question?",
        max_context_tokens=1,
        reserved_tokens=0,
    ) == 0


def test_selected_passage_preserves_all_fields_and_metadata():
    question = "Question fictive?"
    passage = _passage(
        chunk_id="chunk-9",
        text="Complete fictitious source text.",
        chunk_index=8,
        document_id=UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"),
        document_version=4,
        metadata={"category": "fictitious", "nested": {"key": "value"}},
    )

    selected = select_passages(
        [passage],
        question,
        max_context_tokens=_total_budget(question, [passage]),
        reserved_tokens=0,
    )

    assert selected[0].model_dump(mode="json") == passage.model_dump(mode="json")
    assert selected[0].source.document_id == passage.source.document_id
    assert selected[0].source.document_version == passage.source.document_version
    assert selected[0].metadata == passage.metadata


def test_selection_does_not_mutate_original_passages_or_nested_metadata():
    question = "Question fictive?"
    passage = _passage(
        chunk_id="chunk-1",
        text="Original text.",
        chunk_index=0,
        metadata={"nested": {"value": "original"}},
    )
    original_data = passage.model_dump(mode="json")

    selected = select_passages(
        [passage],
        question,
        max_context_tokens=_total_budget(question, [passage]),
        reserved_tokens=0,
    )
    selected[0].metadata["nested"]["value"] = "changed"
    selected[0].text = "Changed copy."

    assert passage.model_dump(mode="json") == original_data


def test_empty_passage_text_still_counts_serialized_provenance():
    passage = _passage(chunk_id="chunk-1", text="", chunk_index=0)
    question = "Question?"

    selected = select_passages(
        [passage],
        question,
        max_context_tokens=_total_budget(question, [passage]),
        reserved_tokens=0,
    )

    assert [item.chunk_id for item in selected] == ["chunk-1"]
    assert estimate_passage_tokens(passage) > 0


def test_token_estimation_is_deterministic_for_multiple_languages():
    assert estimate_tokens("hello") == 2
    assert estimate_tokens("été") == 4
    assert estimate_tokens("مرحبا") == 8
    assert estimate_tokens("مرحبا") == estimate_tokens("مرحبا")
    assert estimate_tokens("") == 0


def test_available_budget_accounts_for_prompt_question_and_reserve():
    question = "Question avec des caractères accentués : où étudier ?"
    budget = 1800
    reserve = 240
    prompt_overhead = estimate_prompt_tokens(question, [])

    assert available_passage_tokens(
        question,
        max_context_tokens=budget,
        reserved_tokens=reserve,
    ) == max(0, budget - reserve - prompt_overhead)


@pytest.mark.parametrize("budget", [0, -1])
def test_select_passages_rejects_non_positive_budgets(budget):
    with pytest.raises(ValueError, match="max_context_tokens"):
        select_passages([], "Question?", max_context_tokens=budget)


@pytest.mark.parametrize("budget", [True, 1.5, "100"])
def test_select_passages_rejects_non_integer_budgets(budget):
    with pytest.raises(TypeError, match="max_context_tokens"):
        select_passages([], "Question?", max_context_tokens=budget)


@pytest.mark.parametrize("reserve", [-1])
def test_select_passages_rejects_negative_reserve(reserve):
    with pytest.raises(ValueError, match="reserved_tokens"):
        select_passages([], "Question?", reserved_tokens=reserve)


@pytest.mark.parametrize("reserve", [True, 1.5])
def test_select_passages_rejects_non_integer_reserve(reserve):
    with pytest.raises(TypeError, match="reserved_tokens"):
        select_passages([], "Question?", reserved_tokens=reserve)


@pytest.mark.parametrize("passages", [None, "not a passage sequence", [object()]])
def test_select_passages_rejects_invalid_passage_input(passages):
    with pytest.raises(TypeError, match="passages"):
        select_passages(passages, "Question?", max_context_tokens=2048)


def test_select_passages_rejects_passage_with_missing_text():
    passage = _passage(chunk_id="chunk-1", text="valid text", chunk_index=0)
    passage.text = None

    with pytest.raises(TypeError, match="passage text"):
        select_passages([passage], "Question?", max_context_tokens=2048)


def test_web_url_and_metadata_are_counted_in_complete_prompt_budget():
    passage = RAGPassage(
        chunk_id="web-chunk",
        chunk_index=0,
        text="Short passage.",
        score=0.8,
        source=WebPassageProvenance(
            kind="web",
            source_id=UUID("cccccccc-cccc-cccc-cccc-cccccccccccc"),
            source_version=1,
            institution="IIT",
            domain="iit.example",
            canonical_url="https://iit.example/" + "very-long-path/" * 30,
            title="Official page",
            section="Admissions",
        ),
        metadata={"description": "metadata-value-" * 30},
    )

    assert estimate_passage_tokens(passage) > estimate_tokens(passage.text)
    assert estimate_prompt_tokens("Question?", [passage]) > estimate_prompt_tokens(
        "Question?", []
    )
