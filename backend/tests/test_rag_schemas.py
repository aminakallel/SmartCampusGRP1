import json
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.rag.schemas import (
    DocumentPassageProvenance,
    RAGPassage,
    WebPassageProvenance,
)


DOCUMENT_ID = UUID("5a14aee0-5865-4a62-a267-49bfdab9db10")
WEB_SOURCE_ID = UUID("eaefc0a7-c85d-43c1-b37e-5ed39db95713")


def _document_passage(**overrides) -> dict:
    return {
        "chunk_id": "4fc8e531-ae6f-4c1d-bf3c-ea5ea0f0a219",
        "chunk_index": 2,
        "text": "Les candidatures sont ouvertes aux titulaires d'une licence.",
        "score": 0.82,
        "source": {
            "kind": "document",
            "document_id": DOCUMENT_ID,
            "document_version": 3,
            "page_start": 4,
            "page_end": 5,
            "section": "Conditions d'admission",
        },
        "metadata": {"category": "admission"},
        **overrides,
    }


def _web_passage(institution: str, domain: str) -> dict:
    return {
        "chunk_id": "4d451643-3194-4e2a-87b4-df22532b4ccc",
        "chunk_index": 1,
        "text": "Le programme prépare les étudiants aux métiers de la finance.",
        "score": 0.79,
        "source": {
            "kind": "web",
            "source_id": WEB_SOURCE_ID,
            "source_version": 2,
            "institution": institution,
            "domain": domain,
            "canonical_url": f"https://{domain}/formations/programme",
            "title": "Présentation du programme",
            "section": "Débouchés",
        },
        "metadata": {"content_sha256": "a" * 64},
    }


def test_accepts_valid_document_passage():
    passage = RAGPassage.model_validate(_document_passage())

    assert passage.chunk_id == "4fc8e531-ae6f-4c1d-bf3c-ea5ea0f0a219"
    assert passage.source == DocumentPassageProvenance(
        kind="document",
        document_id=DOCUMENT_ID,
        document_version=3,
        page_start=4,
        page_end=5,
        section="Conditions d'admission",
    )


@pytest.mark.parametrize(
    ("institution", "domain"),
    [("IIT", "iit.tn"), ("ISB", "isb.tn")],
)
def test_accepts_valid_web_passage_for_each_institution(institution, domain):
    passage = RAGPassage.model_validate(_web_passage(institution, domain))

    assert isinstance(passage.source, WebPassageProvenance)
    assert passage.source.institution == institution
    assert passage.source.domain == domain
    assert passage.source.canonical_url == f"https://{domain}/formations/programme"


def test_rejects_unknown_provenance_kind():
    payload = _document_passage()
    payload["source"] = {**payload["source"], "kind": "catalogue"}

    with pytest.raises(ValidationError):
        RAGPassage.model_validate(payload)


def test_serializes_uuids_and_metadata_as_json_values():
    passage = RAGPassage.model_validate(
        _document_passage(
            metadata={"labels": ["admission", "IIT"], "details": {"verified": True}}
        )
    )

    serialized = passage.model_dump(mode="json")
    parsed = json.loads(passage.model_dump_json())

    assert serialized["source"]["document_id"] == str(DOCUMENT_ID)
    assert parsed["source"]["document_id"] == str(DOCUMENT_ID)
    assert parsed["metadata"] == {
        "labels": ["admission", "IIT"],
        "details": {"verified": True},
    }


@pytest.mark.parametrize("missing_field", ["chunk_id", "chunk_index", "text", "score", "source"])
def test_rejects_missing_required_passage_fields(missing_field):
    payload = _document_passage()
    del payload[missing_field]

    with pytest.raises(ValidationError):
        RAGPassage.model_validate(payload)


@pytest.mark.parametrize(
    ("source_kind", "missing_field"),
    [
        ("document", "document_id"),
        ("document", "document_version"),
        ("web", "source_id"),
        ("web", "source_version"),
        ("web", "institution"),
        ("web", "domain"),
        ("web", "canonical_url"),
        ("web", "title"),
    ],
)
def test_rejects_missing_required_provenance_fields(source_kind, missing_field):
    payload = _document_passage()
    source_payload = (
        payload["source"]
        if source_kind == "document"
        else _web_passage("IIT", "iit.tn")["source"]
    )
    del source_payload[missing_field]
    payload["source"] = source_payload

    with pytest.raises(ValidationError):
        RAGPassage.model_validate(payload)
