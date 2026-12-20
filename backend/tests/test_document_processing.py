from __future__ import annotations

from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.documents.chunking.service import chunk_extraction
from app.documents.extraction.models import ExtractionResult, ExtractionSegment
from app.documents.processing_service import DocumentProcessingService
from app.documents.storage import LocalDocumentStorage
from app.documents.vector_repository import VECTOR_DIMENSION


class _Session:
    def __init__(self, document):
        self.document = document

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, _model, _document_id):
        return self.document

    def scalar(self, _statement):
        return self.document


class _Provider:
    provider_id = "unit-test"
    model_id = "unit-test-768"
    dimension = VECTOR_DIMENSION

    def __init__(self, calls, *, failure=None, dimension=VECTOR_DIMENSION):
        self.calls = calls
        self.failure = failure
        self.dimension = dimension

    def embed_documents(self, texts):
        self.calls.append("embeddings")
        if self.failure:
            raise self.failure
        return [[1.0] + [0.0] * (self.dimension - 1) for _ in texts]


class _Repository:
    def __init__(self, calls, rows_box, *, failure=None):
        self.calls = calls
        self.rows_box = rows_box
        self.failure = failure

    def replace_document(self, document_id, document_version, rows):
        self.calls.append("repository")
        if self.failure:
            raise self.failure
        self.rows_box.update(document_id=document_id, version=document_version, rows=rows)
        return len(rows)


def _extraction(*, status="complete", text="Contenu à indexer.", warnings=None):
    segments = [] if status == "invalid" else [
        ExtractionSegment(
            page_number=2,
            section="Admission",
            block_index=4,
            block_type="paragraph",
            text=text,
        )
    ]
    return ExtractionResult(
        filename="guide.pdf",
        title="Guide",
        mime_type="application/pdf",
        status=status,
        warnings=warnings or [],
        segments=segments,
    )


def _service(tmp_path, monkeypatch, *, extraction=None, provider=None, repository_failure=None):
    data = b"%PDF-1.7\nSA-49 document\n%%EOF"
    document_id = uuid4()
    storage_key = uuid4()
    document = SimpleNamespace(
        id=document_id,
        version=1,
        empreinte_sha256=sha256(data).hexdigest(),
        cle_stockage=str(storage_key),
        nom_fichier="guide.pdf",
        type_mime="application/pdf",
        titre="Guide",
        statut="PUBLIE",
        publie_le="publication-marker",
    )
    storage = LocalDocumentStorage(tmp_path / "documents")
    storage.save(storage_key, data)
    calls = []
    rows_box = {}
    state_updates = []
    selected_extraction = extraction or _extraction()

    def extractor(*_args, **_kwargs):
        calls.append("extraction")
        return selected_extraction

    def chunker(value):
        calls.append("chunking")
        return chunk_extraction(value)

    def repository_factory(_session):
        return _Repository(calls, rows_box, failure=repository_failure)

    service = DocumentProcessingService(
        session_factory=lambda: _Session(document),
        embedding_provider=provider or _Provider(calls),
        storage=storage,
        extractor=extractor,
        chunker=chunker,
        repository_factory=repository_factory,
    )
    monkeypatch.setattr(service, "_claim_processing_state", lambda _snapshot: (True, "processing"))
    monkeypatch.setattr(
        service,
        "_set_processing_state",
        lambda snapshot, **values: state_updates.append((snapshot, values)) or True,
    )

    def persist_index_and_state(snapshot, rows, *, extraction_status, warnings):
        repository = repository_factory(None)
        count = repository.replace_document(snapshot.document_id, snapshot.version, rows)
        state_updates.append((snapshot, {
            "status": "indexed",
            "extraction_status": extraction_status,
            "warnings": tuple(warnings),
            "error_code": None,
        }))
        return count

    monkeypatch.setattr(
        service,
        "_replace_vector_index_if_current",
        persist_index_and_state,
    )
    return service, document, calls, rows_box, state_updates


def test_pipeline_runs_in_order_and_maps_sa45_results_to_sa46_rows(tmp_path, monkeypatch):
    service, document, calls, rows_box, state_updates = _service(tmp_path, monkeypatch)

    outcome = service.process_document(
        document.id, document.version, document.empreinte_sha256
    )

    assert outcome.status == "indexed"
    assert outcome.started is True
    assert outcome.indexed_chunks == 1
    assert calls == ["extraction", "chunking", "embeddings", "repository"]
    assert rows_box["document_id"] == document.id
    assert rows_box["version"] == document.version
    row = rows_box["rows"][0]
    assert row["chunk_id"]
    assert row["chunk_index"] == 0
    assert row["content"] == "Contenu à indexer."
    assert row["page_start"] == row["page_end"] == 2
    assert row["section"] == "Admission"
    assert row["embedding_model"] == "unit-test-768"
    assert len(row["embedding"]) == VECTOR_DIMENSION
    assert row["metadata"]["source_block_indices"] == [4]
    assert state_updates[-1][1]["status"] == "indexed"


def test_invalid_extraction_is_failed_without_embeddings_or_repository(tmp_path, monkeypatch):
    service, document, calls, _rows_box, state_updates = _service(
        tmp_path, monkeypatch, extraction=_extraction(status="invalid", warnings=["invalid input"])
    )

    outcome = service.process_document(document.id, 1, document.empreinte_sha256)

    assert outcome.status == "failed"
    assert outcome.error_code == "invalid_extraction"
    assert outcome.extraction_status == "invalid"
    assert outcome.warnings == ("invalid input",)
    assert calls == ["extraction", "chunking"]
    assert state_updates[-1][1]["status"] == "failed"


def test_partial_extraction_without_chunks_is_failed_without_embedding(tmp_path, monkeypatch):
    service, document, calls, _rows_box, state_updates = _service(
        tmp_path, monkeypatch, extraction=_extraction(status="partial", text=" ")
    )

    outcome = service.process_document(document.id, 1, document.empreinte_sha256)

    assert outcome.status == "failed"
    assert outcome.error_code == "no_chunks"
    assert outcome.extraction_status == "partial"
    assert calls == ["extraction", "chunking"]
    assert state_updates[-1][1]["status"] == "failed"


def test_partial_extraction_keeps_warnings_and_indexes_available_chunks(tmp_path, monkeypatch):
    service, document, _calls, _rows_box, state_updates = _service(
        tmp_path,
        monkeypatch,
        extraction=_extraction(status="partial", warnings=["some pages unreadable"]),
    )

    outcome = service.process_document(document.id, 1, document.empreinte_sha256)

    assert outcome.status == "indexed"
    assert outcome.extraction_status == "partial"
    assert outcome.warnings == ("some pages unreadable",)
    assert state_updates[-1][1]["extraction_status"] == "partial"
    assert state_updates[-1][1]["warnings"] == ("some pages unreadable",)


def test_provider_failure_is_recorded_without_repository_write(tmp_path, monkeypatch):
    calls = []
    service, document, pipeline_calls, rows_box, state_updates = _service(
        tmp_path,
        monkeypatch,
        provider=_Provider(calls, failure=RuntimeError("private provider detail")),
    )

    outcome = service.process_document(document.id, 1, document.empreinte_sha256)

    assert outcome.status == "failed"
    assert outcome.error_code == "embedding_failed"
    assert state_updates[-1][1]["error_code"] == "embedding_failed"
    assert pipeline_calls == ["extraction", "chunking"]
    assert rows_box == {}
    assert document.statut == "PUBLIE"
    assert document.publie_le == "publication-marker"


def test_repository_failure_is_recorded_separately(tmp_path, monkeypatch):
    service, document, calls, _rows_box, state_updates = _service(
        tmp_path, monkeypatch, repository_failure=RuntimeError("private database detail")
    )

    outcome = service.process_document(document.id, 1, document.empreinte_sha256)

    assert outcome.status == "failed"
    assert outcome.error_code == "repository_failed"
    assert calls[-1] == "repository"
    assert state_updates[-1][1]["error_code"] == "repository_failed"


def test_wrong_dimension_is_failed_before_repository_write(tmp_path, monkeypatch):
    calls = []
    service, document, _calls, _rows_box, state_updates = _service(
        tmp_path, monkeypatch, provider=_Provider(calls, dimension=384)
    )

    outcome = service.process_document(document.id, 1, document.empreinte_sha256)

    assert outcome.status == "failed"
    assert outcome.error_code == "embedding_failed"
    assert state_updates[-1][1]["status"] == "failed"


def test_indexed_version_is_skipped_before_extraction(tmp_path, monkeypatch):
    service, document, calls, _rows_box, state_updates = _service(tmp_path, monkeypatch)
    monkeypatch.setattr(service, "_claim_processing_state", lambda _snapshot: (False, "indexed"))

    outcome = service.process_document(document.id, 1, document.empreinte_sha256)

    assert outcome.status == "indexed"
    assert outcome.started is False
    assert calls == []
    assert state_updates == []
