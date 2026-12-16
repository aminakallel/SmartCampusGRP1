from typing import Any
from uuid import UUID

import pytest

from app.rag.schemas import DocumentPassageProvenance, RAGPassage, WebPassageProvenance
from app.rag.context_builder import build_context
from app.rag.prompt_template import build_rag_prompt


def _passage(
    *,
    chunk_id: str,
    text: str,
    chunk_index: int,
    document_id: UUID,
    document_version: int,
    page_start: int | None,
    page_end: int | None,
    section: str | None,
    score: float,
    metadata: dict[str, Any],
) -> RAGPassage:
    return RAGPassage(
        chunk_id=chunk_id,
        chunk_index=chunk_index,
        text=text,
        score=score,
        source=DocumentPassageProvenance(
            kind="document",
            document_id=document_id,
            document_version=document_version,
            page_start=page_start,
            page_end=page_end,
            section=section,
        ),
        metadata=metadata,
    )


def test_build_context_returns_empty_list_for_empty_sequence():
    assert build_context([]) == []


def test_build_context_preserves_passage_fields_and_prompt_compatibility():
    passage = _passage(
        chunk_id="chunk-1",
        text="Fictitious admission passage.",
        chunk_index=2,
        document_id=UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
        document_version=3,
        page_start=4,
        page_end=5,
        section="Admission",
        score=0.87,
        metadata={"category": "admission", "labels": ["fictitious"]},
    )
    original_data = passage.model_dump(mode="json")

    prepared_passages = build_context([passage])

    assert len(prepared_passages) == 1
    assert prepared_passages[0].model_dump(mode="json") == original_data
    assert prepared_passages[0] is not passage

    prompt = build_rag_prompt("Fictitious question?", prepared_passages)
    assert '"chunk_id": "chunk-1"' in prompt
    assert '"document_version": 3' in prompt
    assert '"category": "admission"' in prompt


def test_build_context_preserves_order_and_document_provenance():
    first_passage = _passage(
        chunk_id="chunk-2",
        text="Second item in the returned list.",
        chunk_index=5,
        document_id=UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
        document_version=2,
        page_start=None,
        page_end=None,
        section=None,
        score=0.91,
        metadata={"source": "first-document"},
    )
    second_passage = _passage(
        chunk_id="chunk-1",
        text="First item in the returned list.",
        chunk_index=1,
        document_id=UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"),
        document_version=4,
        page_start=7,
        page_end=8,
        section="Registration",
        score=0.72,
        metadata={"source": "second-document"},
    )

    prepared_passages = build_context([first_passage, second_passage])

    assert [passage.chunk_id for passage in prepared_passages] == [
        "chunk-2",
        "chunk-1",
    ]
    assert [passage.source.document_id for passage in prepared_passages] == [
        first_passage.source.document_id,
        second_passage.source.document_id,
    ]
    assert [passage.source.document_version for passage in prepared_passages] == [2, 4]
    assert [passage.metadata for passage in prepared_passages] == [
        {"source": "first-document"},
        {"source": "second-document"},
    ]
    assert [passage.text for passage in prepared_passages] == [
        first_passage.text,
        second_passage.text,
    ]


def test_build_context_copies_metadata_without_mutating_input():
    passage = _passage(
        chunk_id="chunk-1",
        text="Fictitious passage.",
        chunk_index=0,
        document_id=UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
        document_version=1,
        page_start=None,
        page_end=None,
        section=None,
        score=0.5,
        metadata={"nested": {"value": "original"}},
    )
    original_data = passage.model_dump(mode="json")

    prepared_passage = build_context((passage,))[0]
    prepared_passage.metadata["nested"]["value"] = "changed"

    assert passage.model_dump(mode="json") == original_data


@pytest.mark.parametrize("institution,domain", [("IIT", "iit.example"), ("ISB", "isb.example")])
def test_build_context_preserves_web_provenance(institution, domain):
    passage = RAGPassage(
        chunk_id="web-chunk",
        chunk_index=3,
        text="Official website passage.",
        score=0.91,
        source=WebPassageProvenance(
            kind="web",
            source_id=UUID("cccccccc-cccc-cccc-cccc-cccccccccccc"),
            source_version=4,
            institution=institution,
            domain=domain,
            canonical_url=f"https://{domain}/admissions",
            title=f"Admissions {institution}",
            section="Admissions",
        ),
        metadata={"language": "fr"},
    )

    prepared = build_context([passage])

    assert prepared[0].model_dump(mode="json") == passage.model_dump(mode="json")
    assert prepared[0].source.canonical_url == f"https://{domain}/admissions"


@pytest.mark.parametrize(
    "passages",
    [None, "not a passage sequence", [object()]],
)
def test_build_context_rejects_invalid_input(passages):
    with pytest.raises(TypeError, match="passages"):
        build_context(passages)
