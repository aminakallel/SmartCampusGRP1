
from uuid import uuid4

import pytest

from app.documents.search_schemas import DocumentSearchRequest
from app.documents.search_service import DocumentSearchService
from app.documents.embeddings import EmbeddingContractError
from app.rag.schemas import DocumentPassageProvenance, RAGPassage, WebPassageProvenance

class FakeEmbeddingProvider:
    def __init__(self):
        self.received_texts = []

    def embed_queries(self, texts):
        self.received_texts.append(texts)
        return [[0.1] * 768]


class FakeVectorRepository:
    def __init__(self, rows=None, error=None, fts_rows=None, fts_error=None):
        self.rows = rows or []
        self.error = error
        self.fts_rows = fts_rows or []
        self.fts_error = fts_error
        self.received_args = None
        self.fts_args = None

    def search(self, query_vector, **kwargs):
        self.received_args = {
            "query_vector": query_vector,
            **kwargs,
        }
        if self.error is not None:
            raise self.error
        return self.rows

    def search_fts(self, query, **kwargs):
        self.fts_args = {"query": query, **kwargs}
        if self.fts_error is not None:
            raise self.fts_error
        return self.fts_rows


class FakeWebRepository:
    def __init__(self, rows=None, error=None, fts_rows=None, fts_error=None):
        self.rows = rows or []
        self.error = error
        self.fts_rows = fts_rows or []
        self.fts_error = fts_error
        self.received_args = None
        self.fts_args = None

    def search(self, query_vector, **kwargs):
        self.received_args = {"query_vector": query_vector, **kwargs}
        if self.error is not None:
            raise self.error
        return self.rows

    def search_fts(self, query, **kwargs):
        self.fts_args = {"query": query, **kwargs}
        if self.fts_error is not None:
            raise self.fts_error
        return self.fts_rows


def _row():
    return {
        "chunk_id": uuid4(),
        "document_id": uuid4(),
        "document_title": "Guide officiel",
        "document_version": 2,
        "chunk_index": 3,
        "content": "Les conditions d'admission sont...",
        "page_start": 4,
        "page_end": 5,
        "section": "Admission",
        "cosine_distance": 0.15,
        "metadata": {"category": "admission"},
    }


def _web_row(*, institution="IIT", score=0.9, chunk_id="web-chunk-1"):
    domain = institution.lower() + ".tn"
    return {
        "chunk_id": chunk_id,
        "chunk_index": 1,
        "text": f"Source web {institution}",
        "score": score,
        "source": {
            "kind": "web",
            "source_id": uuid4(),
            "source_version": 2,
            "institution": institution,
            "domain": domain,
            "canonical_url": f"https://{domain}/admissions",
            "title": f"Admissions {institution}",
            "section": "Admission",
        },
        "metadata": {"language": "fr"},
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
    assert result.document_title == "Guide officiel"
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

    with pytest.raises(EmbeddingContractError, match="invalid result"):
        service.search(request)


def test_search_rag_embeds_once_and_shares_the_vector_between_repositories():
    provider = FakeEmbeddingProvider()
    document_repository = FakeVectorRepository([_row()])
    web_repository = FakeWebRepository([_web_row(score=0.95)])
    service = DocumentSearchService(
        session=None,
        embedding_provider=provider,
        repository=document_repository,
        web_repository=web_repository,
    )
    request = DocumentSearchRequest(question="Admission", top_k=5, threshold=0.7)

    results = service.search_rag(request)

    assert provider.received_texts == [["Admission"]]
    assert document_repository.received_args["query_vector"] is (
        web_repository.received_args["query_vector"]
    )
    assert len(results) == 2
    assert isinstance(results[0], RAGPassage)
    assert results[0].score == 0.85
    assert results[1].score == 0.95
    assert [result.source.kind for result in results] == ["document", "web"]


def test_search_rag_maps_document_provenance_and_preserves_document_filters():
    row = _row()
    document_repository = FakeVectorRepository([row])
    web_repository = FakeWebRepository()
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=document_repository,
        web_repository=web_repository,
    )
    document_id = row["document_id"]
    request = DocumentSearchRequest(
        question="Admission",
        top_k=4,
        threshold=0.7,
        document_id=document_id,
        metadata_filter={"category": "admission"},
    )

    result = service.search_rag(request, include_unpublished=True)[0]

    assert result.chunk_id == str(row["chunk_id"])
    assert result.chunk_index == row["chunk_index"]
    assert result.text == row["content"]
    assert result.score == 0.85
    assert result.source == DocumentPassageProvenance(
        kind="document",
        document_id=document_id,
        title=row["document_title"],
        document_version=row["document_version"],
        page_start=row["page_start"],
        page_end=row["page_end"],
        section=row["section"],
    )
    assert result.metadata == row["metadata"]
    assert document_repository.received_args["document_id"] == document_id
    assert document_repository.received_args["metadata_filter"] == {
        "category": "admission"
    }
    assert document_repository.received_args["min_similarity"] == 0.7
    assert document_repository.received_args["include_unpublished"] is True


def test_search_rag_maps_web_provenance_and_passes_institution_filter():
    web_row = _web_row(institution="ISB")
    web_repository = FakeWebRepository([web_row])
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=FakeVectorRepository(),
        web_repository=web_repository,
    )

    results = service.search_rag(
        DocumentSearchRequest(question="Admission"),
        institution="ISB",
    )

    assert len(results) == 1
    result = results[0]
    assert isinstance(result.source, WebPassageProvenance)
    assert result.source.institution == "ISB"
    assert result.source.canonical_url == "https://isb.tn/admissions"
    assert result.source.title == "Admissions ISB"
    assert web_repository.received_args["institution"] == "ISB"


def test_search_rag_applies_deterministic_rrf_order_and_top_k():
    document_rows = [
        {**_row(), "chunk_id": "document-higher", "cosine_distance": 0.1},
        {**_row(), "chunk_id": "document-lower", "cosine_distance": 0.2},
    ]
    web_rows = [
        _web_row(score=0.95, chunk_id="web-highest"),
        _web_row(score=0.8, chunk_id="web-tie"),
    ]
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=FakeVectorRepository(document_rows),
        web_repository=FakeWebRepository(web_rows),
    )

    results = service.search_rag(DocumentSearchRequest(question="Admission", top_k=3))

    assert [result.chunk_id for result in results] == [
        "document-higher",
        "web-highest",
        "document-lower",
    ]
    assert results[0].score == 0.9
    assert results[1].score == 0.95


def test_search_rag_fuses_same_chunk_and_keeps_original_vector_score():
    vector_row = {**_row(), "chunk_id": "same", "cosine_distance": 0.12}
    lexical_row = {
        **vector_row,
        "cosine_distance": None,
        "lexical_rank": 1,
    }
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=FakeVectorRepository([vector_row], fts_rows=[lexical_row]),
        web_repository=FakeWebRepository(),
    )

    results = service.search_rag(DocumentSearchRequest(question="formation"))

    assert len(results) == 1
    assert results[0].chunk_id == "same"
    assert results[0].score == pytest.approx(0.88)


def test_search_rag_keeps_lexical_only_results_beyond_vector_threshold():
    lexical_row = {
        **_row(),
        "chunk_id": "lexical-only",
        "lexical_rank": 1,
    }
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=FakeVectorRepository(fts_rows=[lexical_row]),
        web_repository=FakeWebRepository(),
    )

    results = service.search_rag(
        DocumentSearchRequest(question="inscription", threshold=0.95)
    )

    assert len(results) == 1
    assert results[0].score == 0.0
    assert results[0].chunk_id == "lexical-only"


def test_search_rag_does_not_merge_same_chunk_id_between_document_and_web():
    document_row = {**_row(), "chunk_id": "collision"}
    web_row = _web_row(chunk_id="collision")
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=FakeVectorRepository([document_row]),
        web_repository=FakeWebRepository([web_row]),
    )

    results = service.search_rag(DocumentSearchRequest(question="admission"))

    assert {(result.source.kind, result.chunk_id) for result in results} == {
        ("document", "collision"),
        ("web", "collision"),
    }


def test_search_rag_passes_all_existing_filters_to_lexical_repositories():
    document_repository = FakeVectorRepository()
    web_repository = FakeWebRepository()
    document_id = uuid4()
    metadata_filter = {"category": "admission"}
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=document_repository,
        web_repository=web_repository,
    )

    service.search_rag(
        DocumentSearchRequest(
            question="Chnowa chourout tasjil ?",
            top_k=7,
            document_id=document_id,
            metadata_filter=metadata_filter,
            threshold=0.8,
        ),
        institution="ISB",
        include_unpublished=True,
    )

    assert document_repository.fts_args == {
        "query": "Chnowa chourout tasjil ?",
        "limit": 7,
        "document_id": document_id,
        "metadata_filter": metadata_filter,
        "include_unpublished": True,
    }
    assert web_repository.fts_args == {
        "query": "Chnowa chourout tasjil ?",
        "limit": 7,
        "institution": "ISB",
    }


def test_search_rag_propagates_lexical_repository_errors():
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=FakeVectorRepository(fts_error=RuntimeError("FTS failed")),
        web_repository=FakeWebRepository(),
    )

    with pytest.raises(RuntimeError, match="FTS failed"):
        service.search_rag(DocumentSearchRequest(question="admission"))


@pytest.mark.parametrize("failing_repository", ["documents", "web"])
def test_search_rag_propagates_web_and_document_fts_errors(failing_repository):
    error = RuntimeError(f"{failing_repository} FTS failed")
    document_repository = FakeVectorRepository(
        fts_error=error if failing_repository == "documents" else None
    )
    web_repository = FakeWebRepository(
        fts_error=error if failing_repository == "web" else None
    )
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=document_repository,
        web_repository=web_repository,
    )

    with pytest.raises(RuntimeError, match=f"{failing_repository} FTS failed"):
        service.search_rag(DocumentSearchRequest(question="admission"))


def test_search_rag_returns_empty_when_all_four_rankings_are_empty():
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=FakeVectorRepository(),
        web_repository=FakeWebRepository(),
    )

    assert service.search_rag(DocumentSearchRequest(question="sans résultat")) == []


@pytest.mark.parametrize("empty_corpus", ["documents", "web"])
def test_search_rag_returns_results_when_the_other_corpus_is_empty(empty_corpus):
    document_rows = [] if empty_corpus == "documents" else [_row()]
    web_rows = [_web_row()] if empty_corpus == "documents" else []
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=FakeVectorRepository(document_rows),
        web_repository=FakeWebRepository(web_rows),
    )

    results = service.search_rag(DocumentSearchRequest(question="Admission"))

    assert len(results) == 1
    assert results[0].source.kind == ("web" if empty_corpus == "documents" else "document")


@pytest.mark.parametrize("failing_repository", ["documents", "web"])
def test_search_rag_propagates_repository_errors(failing_repository):
    error = RuntimeError(f"{failing_repository} repository failed")
    document_repository = FakeVectorRepository(
        error=error if failing_repository == "documents" else None
    )
    web_repository = FakeWebRepository(
        error=error if failing_repository == "web" else None
    )
    service = DocumentSearchService(
        session=None,
        embedding_provider=FakeEmbeddingProvider(),
        repository=document_repository,
        web_repository=web_repository,
    )

    with pytest.raises(RuntimeError, match=f"{failing_repository} repository failed"):
        service.search_rag(DocumentSearchRequest(question="Admission"))
