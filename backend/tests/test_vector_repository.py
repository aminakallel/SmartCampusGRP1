from uuid import UUID

import pytest

from app.documents.vector_repository import (
    VECTOR_DIMENSION,
    VectorChunkRepository,
    VectorRepositoryError,
)


class _Result:
    rowcount = 2

    def mappings(self):
        return self

    def all(self):
        return [{"cosine_distance": 0.125}]


class _Session:
    def __init__(self, fail=False):
        self.calls = []
        self.commits = 0
        self.rollbacks = 0
        self.fail = fail

    def execute(self, statement, params=None):
        self.calls.append((str(statement), params))
        if self.fail and len(self.calls) > 1:
            raise RuntimeError("database failure")
        return _Result()

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def _chunk():
    return {
        "chunk_id": "12345678-1234-5678-1234-567812345678",
        "chunk_index": 0,
        "content": "Passage de test",
        "page_start": 1,
        "page_end": 2,
        "section": "Admission",
        "embedding_model": "intfloat/multilingual-e5-base",
        "metadata": {"language": "fr"},
        "embedding": [0.25] * VECTOR_DIMENSION,
    }


def test_replace_document_writes_versioned_chunk_with_parameters():
    session = _Session()
    document_id = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")

    count = VectorChunkRepository(session).replace_document(document_id, 3, [_chunk()])

    assert count == 1
    assert session.commits == 1
    assert "DELETE FROM public.document_chunks" in session.calls[0][0]
    insert, params = session.calls[1]
    assert "CAST(:embedding AS vector)" in insert
    assert params[0]["document_id"] == document_id
    assert params[0]["document_version"] == 3
    assert params[0]["metadata"] == '{"language": "fr"}'


def test_failed_replace_rolls_back():
    session = _Session(fail=True)
    with pytest.raises(RuntimeError, match="database failure"):
        VectorChunkRepository(session).replace_document(
            UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"), 1, [_chunk()]
        )
    assert session.commits == 0
    assert session.rollbacks == 1


def test_search_uses_exact_cosine_distance_and_parameterized_filters():
    session = _Session()
    document_id = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
    result = VectorChunkRepository(session).search(
        [0.5] * VECTOR_DIMENSION,
        document_id=document_id,
        metadata_filter={"language": "fr"},
    )

    statement, params = session.calls[0]
    assert "ORDER BY chunks.embedding <=>" in statement
    assert "JOIN public.documents_officiels AS documents" in statement
    assert "documents.version = chunks.document_version" in statement
    assert "documents.titre AS document_title" in statement
    assert "LEFT JOIN public.document_processing_states AS processing" in statement
    assert "processing.status IS NULL OR processing.status = 'indexed'" in statement
    assert "metadata @> CAST(:metadata_filter AS jsonb)" in statement
    assert params["document_id"] == document_id
    assert params["metadata_filter"] == '{"language": "fr"}'
    assert result == [{"cosine_distance": 0.125}]


def test_repository_rejects_wrong_dimension_and_non_finite_values():
    repository = VectorChunkRepository(_Session())
    with pytest.raises(VectorRepositoryError, match="exactly 768"):
        repository.search([0.1])
    with pytest.raises(VectorRepositoryError, match="finite"):
        repository.search([float("nan")] * VECTOR_DIMENSION)


def test_delete_and_old_version_cleanup_are_parameterized():
    session = _Session()
    repository = VectorChunkRepository(session)
    document_id = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
    assert repository.delete_document(document_id) == 2
    assert repository.delete_older_versions(document_id, 4) == 2
    assert session.commits == 2
    assert session.calls[1][1] == {"document_id": document_id, "current_version": 4}

def test_search_filters_published_documents_by_default():
    session = _Session()

    VectorChunkRepository(session).search([0.5] * VECTOR_DIMENSION)

    statement, params = session.calls[0]
    assert "documents.statut = 'PUBLIE'" in statement
    assert "documents.statut IN" not in statement
    assert params["limit"] == 10


def test_search_admin_can_include_unpublished_documents():
    session = _Session()

    VectorChunkRepository(session).search(
        [0.5] * VECTOR_DIMENSION,
        include_unpublished=True,
    )

    statement, _ = session.calls[0]
    assert "documents.statut IN ('PUBLIE', 'BROUILLON')" in statement


def test_lexical_search_keeps_current_published_processing_state_and_title():
    session = _Session()

    VectorChunkRepository(session).search_fts(
        "admission requirements",
        document_id=UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
        metadata_filter={"category": "admission"},
    )

    statement, params = session.calls[0]
    assert "LEFT JOIN public.document_processing_states AS processing" in statement
    assert "processing.status IS NULL OR processing.status = 'indexed'" in statement
    assert "documents.titre AS document_title" in statement
    assert "documents.version = chunks.document_version" in statement
    assert "documents.statut = 'PUBLIE'" in statement
    assert "metadata @> CAST(:metadata_filter AS jsonb)" in statement
    assert params["document_id"] == UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")


def test_search_applies_similarity_threshold_before_limit():
    session = _Session()

    VectorChunkRepository(session).search(
        [0.5] * VECTOR_DIMENSION,
        limit=5,
        min_similarity=0.65,
    )

    statement, params = session.calls[0]
    assert "(1 - (chunks.embedding <=> CAST(:query_vector AS vector))) >= :min_similarity" in statement
    assert params["min_similarity"] == 0.65
    assert params["limit"] == 5


@pytest.mark.parametrize("threshold", [-1.1, 1.1, float("nan"), float("inf"), True])
def test_search_rejects_invalid_similarity_threshold(threshold):
    repository = VectorChunkRepository(_Session())

    with pytest.raises(VectorRepositoryError, match="between -1 and 1"):
        repository.search(
            [0.5] * VECTOR_DIMENSION,
            min_similarity=threshold,
        )


def test_search_rejects_non_boolean_publication_option():
    repository = VectorChunkRepository(_Session())

    with pytest.raises(VectorRepositoryError, match="must be a boolean"):
        repository.search(
            [0.5] * VECTOR_DIMENSION,
            include_unpublished=1,
        )
