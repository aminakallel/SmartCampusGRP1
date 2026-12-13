
from uuid import uuid4

from app.documents.search_schemas import DocumentSearchRequest
from app.documents.search_service import DocumentSearchService
from app.documents.embeddings import EmbeddingContractError

class FakeEmbeddingProvider:
    def __init__(self):
        self.received_texts = []

    def embed_queries(self, texts):
        self.received_texts.append(texts)
        return [[0.1] * 768]


class FakeVectorRepository:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.received_args = None

    def search(self, query_vector, **kwargs):
        self.received_args = {
            "query_vector": query_vector,
            **kwargs,
        }
        return self.rows


def _row():
    return {
        "chunk_id": uuid4(),
        "document_id": uuid4(),
        "document_version": 2,
        "chunk_index": 3,
        "content": "Les conditions d'admission sont...",
        "page_start": 4,
        "page_end": 5,
        "section": "Admission",
        "cosine_distance": 0.15,
        "metadata": {"category": "admission"},
    }


def test_search_embeds_question_and_returns_passages():
    provider = FakeEmbeddingProvider()
    repository = FakeVectorRepository([_row()])
    service = DocumentSearchService(
        session=None,
        embedding_provider=provider,
        repository=repository,
    )

    request = DocumentSearchRequest(
        question="Quelles sont les conditions d'admission ?",
        top_k=5,
        threshold=0.7,
    )

    response = service.search(request)

    assert provider.received_texts == [
        ["Quelles sont les conditions d'admission ?"]
    ]
    assert repository.received_args["query_vector"] == [0.1] * 768
    assert repository.received_args["limit"] == 5
    assert repository.received_args["min_similarity"] == 0.7
    assert repository.received_args["include_unpublished"] is False

    assert len(response.results) == 1
    result = response.results[0]
    assert result.text == "Les conditions d'admission sont..."
    assert result.score == 0.85
    assert result.page_start == 4
    assert result.page_end == 5
    assert result.section == "Admission"
    assert result.metadata == {"category": "admission"}


def test_search_passes_document_and_metadata_filters():
    provider = FakeEmbeddingProvider()
    repository = FakeVectorRepository()
    service = DocumentSearchService(
        session=None,
        embedding_provider=provider,
        repository=repository,
    )

    document_id = uuid4()
    request = DocumentSearchRequest(
        question="Admission",
        document_id=document_id,
        metadata_filter={"category": "admission"},
    )

    service.search(request)

    assert repository.received_args["document_id"] == document_id
    assert repository.received_args["metadata_filter"] == {
        "category": "admission"
    }


def test_search_can_include_unpublished_documents_for_admin():
    provider = FakeEmbeddingProvider()
    repository = FakeVectorRepository()
    service = DocumentSearchService(
        session=None,
        embedding_provider=provider,
        repository=repository,
    )

    request = DocumentSearchRequest(question="Document brouillon")

    service.search(request, include_unpublished=True)

    assert repository.received_args["include_unpublished"] is True


def test_search_returns_empty_results_when_no_passage_matches():
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=FakeVectorRepository(),
    )

    response = service.search(
        DocumentSearchRequest(question="Question sans résultat")
    )

    assert response.results == []


def test_search_rejects_invalid_embedding_count():
    class InvalidEmbeddingProvider:
        def embed_queries(self, texts):
            return []

    service = DocumentSearchService(
        session=None,
        embedding_provider=InvalidEmbeddingProvider(),
        repository=FakeVectorRepository(),
    )

    request = DocumentSearchRequest(question="Question test")

    import pytest

    with pytest.raises(EmbeddingContractError, match="invalid result"):
        service.search(request)
