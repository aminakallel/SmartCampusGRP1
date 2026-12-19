from uuid import uuid4

import pytest

from app.documents.vector_repository import VectorChunkRepository, VectorRepositoryError
from app.web_sources.repository import WebSourceRepository, WebSourceRepositoryError


class _Mappings:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _Result:
    def __init__(self, rows=()):
        self._rows = rows

    def mappings(self):
        return _Mappings(self._rows)


class _Session:
    def __init__(self, rows=()):
        self.rows = rows
        self.statement = None
        self.params = None
        self.closed = False

    def execute(self, statement, params):
        self.statement = statement
        self.params = params
        return _Result(self.rows)

    def close(self):
        self.closed = True


def test_document_fts_uses_three_language_configs_and_preserves_document_filters():
    session = _Session()
    document_id = uuid4()
    filters = {"topic": "admission"}
    repository = VectorChunkRepository(session)

    assert repository.search_fts(
        "Chnowa chourout tasjil ?",
        limit=8,
        document_id=document_id,
        metadata_filter=filters,
        include_unpublished=True,
    ) == []

    sql = str(session.statement)
    assert "websearch_to_tsquery(" in sql
    assert "websearch_to_tsquery('french', :normalized_query)" in sql
    assert "websearch_to_tsquery('english', :normalized_query)" in sql
    assert "websearch_to_tsquery('simple', :normalized_query)" in sql
    assert "to_tsquery('simple', :simple_or_query)" in sql
    assert "WITH strict_matches AS" in sql
    assert "AND NOT EXISTS (SELECT 1 FROM strict_matches)" in sql
    assert sql.count("'simple_any' AS language") == 1
    assert "public.hybrid_unaccent(chunks.content)" in sql
    assert "public.hybrid_unaccent(coalesce(chunks.section, ''))" in sql
    assert "documents.version = chunks.document_version" in sql
    assert sql.count("documents.statut IN ('PUBLIE', 'BROUILLON')") == 4
    assert sql.count("chunks.document_id = :document_id") == 4
    assert sql.count("chunks.metadata @> CAST(:metadata_filter AS jsonb)") == 4
    assert "LIMIT :limit" in sql
    assert session.params["normalized_query"] == "chnowa chourout tasjil"
    assert session.params["simple_or_query"] == "chnowa | chourout | tasjil"
    assert session.params["document_id"] == document_id
    assert session.params["metadata_filter"] == '{"topic": "admission"}'


def test_document_fts_defaults_to_published_and_current_version_only():
    session = _Session()

    VectorChunkRepository(session).search_fts("admission")

    sql = str(session.statement)
    assert "documents.statut = 'PUBLIE'" in sql
    assert "documents.version = chunks.document_version" in sql


def test_web_fts_applies_indexed_current_version_and_institution_filters():
    session = _Session(
        [
            {
                "chunk_id": uuid4(),
                "source_id": uuid4(),
                "source_version": 2,
                "chunk_index": 3,
                "content": "Conditions d'inscription",
                "section_title": "Admission",
                "metadata": {"test": True},
                "institution": "ISB",
                "domain": "isb.tn",
                "canonical_url": "https://isb.tn/admission",
                "title": "ISB admissions",
                "lexical_rank": 1,
            }
        ]
    )
    repository = WebSourceRepository(session_factory=lambda: session)

    rows = repository.search_fts("chourout inscription", institution="ISB")

    sql = str(session.statement)
    assert sql.count("sources.status = 'indexed'") == 4
    assert sql.count("chunks.source_version = sources.content_version") == 4
    assert sql.count("sources.institution = :institution") == 4
    assert "public.hybrid_unaccent(coalesce(chunks.section_title, ''))" in sql
    assert "WITH strict_matches AS" in sql
    assert "AND NOT EXISTS (SELECT 1 FROM strict_matches)" in sql
    assert sql.count("'simple_any' AS language") == 1
    assert session.params["institution"] == "ISB"
    assert rows[0]["score"] is None
    assert rows[0]["source"]["canonical_url"] == "https://isb.tn/admission"
    assert rows[0]["source"]["institution"] == "ISB"
    assert rows[0]["source"]["source_version"] == 2
    assert rows[0]["source"]["domain"] == "isb.tn"
    assert rows[0]["source"]["title"] == "ISB admissions"
    assert rows[0]["source"]["section"] == "Admission"
    assert rows[0]["lexical_rank"] == 1
    assert session.closed


@pytest.mark.parametrize(
    ("repository", "call"),
    [
        ("document", lambda repo: repo.search_fts(" ")),
        ("document", lambda repo: repo.search_fts("x", limit=0)),
        ("web", lambda repo: repo.search_fts(" ")),
        ("web", lambda repo: repo.search_fts("x", institution="OTHER")),
    ],
)
def test_fts_repositories_validate_query_and_filters(repository, call):
    if repository == "document":
        instance = VectorChunkRepository(_Session())
        expected = VectorRepositoryError
    else:
        instance = WebSourceRepository(session_factory=lambda: _Session())
        expected = WebSourceRepositoryError

    with pytest.raises(expected):
        call(instance)
