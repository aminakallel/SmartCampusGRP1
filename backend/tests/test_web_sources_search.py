from uuid import uuid4
from unittest.mock import Mock

import pytest

from app.documents.vector_repository import VECTOR_DIMENSION
from app.rag.schemas import RAGPassage
from app.web_sources.repository import WebSourceRepository, WebSourceRepositoryError


def _search_row(*, institution: str, domain: str, cosine_distance: float) -> dict:
    return {
        "chunk_id": uuid4(),
        "source_id": uuid4(),
        "source_version": 2,
        "chunk_index": 3,
        "content": f"Passage officiel {institution}",
        "section_title": "Admissions",
        "metadata": {"language": "fr"},
        "cosine_distance": cosine_distance,
        "institution": institution,
        "domain": domain,
        "canonical_url": f"https://{domain}/admissions",
        "title": f"Admissions {institution}",
    }


def _repository(rows=None):
    session = Mock()
    session.execute.return_value.mappings.return_value.all.return_value = rows or []
    return WebSourceRepository(lambda: session), session


@pytest.mark.parametrize(
    ("institution", "domain"),
    [("IIT", "iit.tn"), ("ISB", "isb.tn")],
)
def test_search_maps_iit_and_isb_chunks_to_web_passages(institution, domain):
    row = _search_row(
        institution=institution,
        domain=domain,
        cosine_distance=0.21,
    )
    repository, session = _repository([row])

    results = repository.search([0.5] * VECTOR_DIMENSION, institution=institution)
    passage = RAGPassage.model_validate(results[0])

    assert passage.chunk_id == str(row["chunk_id"])
    assert passage.chunk_index == row["chunk_index"]
    assert passage.text == row["content"]
    assert passage.score == pytest.approx(0.79)
    assert passage.source.kind == "web"
    assert passage.source.source_id == row["source_id"]
    assert passage.source.source_version == row["source_version"]
    assert passage.source.institution == institution
    assert passage.source.domain == domain
    assert passage.source.canonical_url == row["canonical_url"]
    assert passage.source.title == row["title"]
    assert passage.source.section == row["section_title"]
    assert passage.metadata == row["metadata"]
    session.close.assert_called_once()


def test_search_sql_excludes_failed_sources_and_outdated_chunk_versions():
    repository, session = _repository()

    assert repository.search([0.5] * VECTOR_DIMENSION) == []

    statement = str(session.execute.call_args.args[0])
    assert "JOIN public.web_sources AS sources" in statement
    assert "sources.status = 'indexed'" in statement
    assert "chunks.source_version = sources.content_version" in statement
    assert statement.index("WHERE") < statement.index("ORDER BY") < statement.index("LIMIT")


def test_search_applies_optional_institution_filter_as_parameter():
    repository, session = _repository()

    repository.search([0.5] * VECTOR_DIMENSION, institution="ISB")

    statement, params = session.execute.call_args.args
    assert "sources.institution = :institution" in str(statement)
    assert params["institution"] == "ISB"


def test_search_orders_by_cosine_similarity_and_applies_limit():
    first = _search_row(
        institution="IIT",
        domain="iit.tn",
        cosine_distance=0.1,
    )
    second = _search_row(
        institution="ISB",
        domain="isb.tn",
        cosine_distance=0.4,
    )
    repository, session = _repository([first, second])

    results = repository.search([0.5] * VECTOR_DIMENSION, limit=2)

    statement, params = session.execute.call_args.args
    sql = str(statement)
    assert "ORDER BY chunks.embedding <=> CAST(:query_vector AS vector), chunks.chunk_id" in sql
    assert "LIMIT :limit" in sql
    assert params["limit"] == 2
    assert [item["chunk_id"] for item in results] == [
        str(first["chunk_id"]),
        str(second["chunk_id"]),
    ]
    assert [item["score"] for item in results] == pytest.approx([0.9, 0.6])


@pytest.mark.parametrize(
    ("query_vector", "options", "message"),
    [
        ([0.1], {}, "exactly 768"),
        ([float("nan")] * VECTOR_DIMENSION, {}, "finite numbers"),
        ([0.1] * VECTOR_DIMENSION, {"limit": 0}, "limit must be between"),
        ([0.1] * VECTOR_DIMENSION, {"institution": "OTHER"}, "institution must be"),
    ],
)
def test_search_rejects_invalid_parameters_without_opening_a_session(
    query_vector,
    options,
    message,
):
    repository = WebSourceRepository(lambda: pytest.fail("session must not be opened"))

    with pytest.raises(WebSourceRepositoryError, match=message):
        repository.search(query_vector, **options)
