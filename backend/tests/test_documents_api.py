
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Column, Table, Uuid, create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.dependencies import get_current_user, get_optional_current_user
from app.auth.models import UserAccount, UserRole
from app.db.database import Base
from app.documents.models import OfficialDocument
from app.documents.router import (
    get_document_processing_service,
    get_document_search_service,
    get_document_service,
)
from app.documents.search_schemas import (
    DocumentSearchResponse,
    DocumentSearchResult,
)
from app.documents.service import DocumentNotFound, DocumentService
from app.documents.storage import LocalDocumentStorage
from app.main import app


class _CommittedUploadProcessor:
    def __init__(self, document_service):
        self.document_service = document_service
        self.calls = []
        self.fail_after_commit = False

    def process_document(self, document_id, document_version, source_sha256):
        document = self.document_service.get(UUID(str(document_id)))
        assert document.version == document_version
        assert document.empreinte_sha256 == source_sha256
        assert self.document_service.read_file(document)
        self.calls.append((document_id, document_version, source_sha256))
        if self.fail_after_commit:
            raise RuntimeError("processing test failure")


class _FakeDocumentSearchService:
    def __init__(self):
        self.received_request = None
        self.include_unpublished = None

    def search(self, request, *, include_unpublished=False):
        self.received_request = request
        self.include_unpublished = include_unpublished

        return DocumentSearchResponse(
            question=request.question,
            top_k=request.top_k,
            threshold=request.threshold,
            results=[
                DocumentSearchResult(
                    chunk_id="chunk-test-1",
                    document_id=uuid4(),
                    document_version=1,
                    chunk_index=0,
                    text="Les conditions d'admission sont...",
                    page_start=1,
                    page_end=2,
                    section="Admission",
                    score=0.91,
                    metadata={"category": "admission"},
                )
            ],
        )


@pytest.fixture
def document_api(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    if "utilisateur" not in Base.metadata.tables:
        Table(
            "utilisateur",
            Base.metadata,
            Column("id", Uuid(as_uuid=True), primary_key=True),
        )

    Base.metadata.create_all(engine)

    session = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )()

    admin = _user(UserRole.ADMIN)
    candidate = _user(UserRole.CANDIDAT)

    service = DocumentService(
        session,
        LocalDocumentStorage(tmp_path / "docs"),
    )

    processor = _CommittedUploadProcessor(service)
    service.processing_service = processor

    app.dependency_overrides[get_document_service] = lambda: service
    app.dependency_overrides[get_document_processing_service] = lambda: processor
    app.dependency_overrides[get_current_user] = lambda: admin
    app.dependency_overrides[get_optional_current_user] = lambda: admin

    with TestClient(app) as client:
        yield client, service, admin, candidate

    app.dependency_overrides.clear()
    session.close()
    Base.metadata.drop_all(engine)
    engine.dispose()


def _user(role: UserRole) -> UserAccount:
    now = datetime.now(timezone.utc)

    return UserAccount(
        id=uuid4(),
        nom="Test",
        prenom=role.value,
        email=f"{uuid4()}@example.test",
        mot_de_passe_hash="test",
        role=role,
        langue_preferee="fr",
        est_actif=True,
        derniere_connexion=None,
        cree_le=now,
        modifie_le=now,
    )


def test_document_lifecycle_upload_metadata_publish_download_unpublish_delete(
    document_api,
):
    client, service, _admin, _candidate = document_api

    pdf = b"%PDF-1.7\nSmartCampus test document\n%%EOF"

    response = client.post(
        "/api/v1/documents",
        data={
            "titre": "Guide",
            "categorie": "Admission",
            "description": "Version 1",
        },
        files={"fichier": ("guide.pdf", pdf, "application/pdf")},
    )

    assert response.status_code == 201

    document = response.json()
    document_id = document["id"]

    assert document["statut"] == "BROUILLON"
    assert document["version"] == 1
    assert document["empreinte_sha256"]

    assert client.get("/api/v1/documents").json() == []
    assert len(
        client.get("/api/v1/documents?include_brouillons=true").json()
    ) == 1

    updated = client.patch(
        f"/api/v1/documents/{document_id}",
        json={"titre": "Guide officiel", "description": None},
    )

    assert updated.status_code == 200
    assert updated.json()["titre"] == "Guide officiel"
    assert updated.json()["description"] is None

    published = client.post(
        f"/api/v1/documents/{document_id}/publish"
    )

    assert published.status_code == 200
    assert published.json()["statut"] == "PUBLIE"
    assert published.json()["publie_le"] is not None

    assert len(client.get("/api/v1/documents").json()) == 1

    download = client.get(
        f"/api/v1/documents/{document_id}/file"
    )

    assert download.status_code == 200
    assert download.content == pdf
    assert download.headers["content-type"] == "application/pdf"

    unpublished = client.post(
        f"/api/v1/documents/{document_id}/unpublish"
    )

    assert unpublished.json()["statut"] == "BROUILLON"
    assert unpublished.json()["publie_le"] is None

    app.dependency_overrides[get_optional_current_user] = lambda: None

    assert client.get(
        f"/api/v1/documents/{document_id}/file"
    ).status_code == 404


def test_replacing_file_creates_new_private_draft_version(document_api):
    client, _service, _admin, _candidate = document_api

    first_pdf = b"%PDF-1.7\nfirst version\n%%EOF"
    second_pdf = b"%PDF-1.7\nsecond version\n%%EOF"

    created = client.post(
        "/api/v1/documents",
        data={
            "titre": "Règlement",
            "categorie": "Scolarité",
        },
        files={"fichier": ("reglement.pdf", first_pdf, "application/pdf")},
    ).json()

    document_id = created["id"]
    processor = _service.processing_service

    assert len(processor.calls) == 1

    published = client.post(
        f"/api/v1/documents/{document_id}/publish"
    )

    assert published.status_code == 200

    response = client.put(
        f"/api/v1/documents/{document_id}/file",
        files={
            "fichier": (
                "reglement-v2.pdf",
                second_pdf,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 200

    updated = response.json()

    assert len(processor.calls) == 2
    assert processor.calls[-1] == (
        UUID(document_id),
        updated["version"],
        updated["empreinte_sha256"],
    )

    assert updated["version"] == 2
    assert updated["nom_fichier"] == "reglement-v2.pdf"
    assert updated["empreinte_sha256"] != created["empreinte_sha256"]
    assert updated["taille_octets"] == len(second_pdf)
    assert updated["statut"] == "BROUILLON"
    assert updated["publie_le"] is None

    app.dependency_overrides[get_optional_current_user] = lambda: None

    assert client.get(
        f"/api/v1/documents/{document_id}/file"
    ).status_code == 404

    current = _service.get(UUID(document_id))

    assert _service.read_file(current) == second_pdf

    assert client.delete(
        f"/api/v1/documents/{document_id}"
    ).status_code == 204

    assert client.delete(
        f"/api/v1/documents/{document_id}"
    ).status_code == 404

    assert client.get(
        f"/api/v1/documents/{document_id}/file"
    ).status_code == 404


def test_replacing_file_with_identical_content_keeps_current_version(
    document_api,
):
    client, service, _admin, _candidate = document_api

    pdf = b"%PDF-1.7\nunchanged document content\n%%EOF"

    created = client.post(
        "/api/v1/documents",
        data={
            "titre": "Guide",
            "categorie": "Admission",
        },
        files={"fichier": ("guide.pdf", pdf, "application/pdf")},
    )

    assert created.status_code == 201

    document_id = created.json()["id"]
    processor = service.processing_service

    assert len(processor.calls) == 1

    published = client.post(
        f"/api/v1/documents/{document_id}/publish"
    )

    assert published.status_code == 200

    published_at = published.json()["publie_le"]

    before = service.get(UUID(document_id))

    before_version = before.version
    before_status = before.statut
    before_fingerprint = before.empreinte_sha256
    before_storage_key = before.cle_stockage
    before_published_at = before.publie_le
    before_file = service.read_file(before)
    before_blobs = set(service.storage.root.glob("*.pdf"))

    response = client.put(
        f"/api/v1/documents/{document_id}/file",
        files={"fichier": ("guide.pdf", pdf, "application/pdf")},
    )

    assert response.status_code == 200
    assert len(processor.calls) == 1

    result = response.json()

    assert result["version"] == before_version
    assert result["statut"] == before_status
    assert result["empreinte_sha256"] == before_fingerprint
    assert result["publie_le"] == published_at
    assert before_published_at is not None

    after = service.get(UUID(document_id))

    assert after.cle_stockage == before_storage_key
    assert service.read_file(after) == before_file == pdf
    assert set(service.storage.root.glob("*.pdf")) == before_blobs


def test_upload_rejects_non_pdf_and_unknown_document(document_api):
    client, _service, _admin, _candidate = document_api

    response = client.post(
        "/api/v1/documents",
        data={
            "titre": "bad",
            "categorie": "Autre",
        },
        files={"fichier": ("bad.pdf", b"not a pdf", "application/pdf")},
    )

    assert response.status_code == 400

    assert client.post(
        f"/api/v1/documents/{uuid4()}/publish"
    ).status_code == 404


def test_upload_starts_processing_only_after_document_and_blob_are_committed(
    document_api,
):
    client, service, _admin, _candidate = document_api

    pdf = b"%PDF-1.7\ncommitted before processing\n%%EOF"

    response = client.post(
        "/api/v1/documents",
        data={
            "titre": "Guide",
            "categorie": "Admission",
        },
        files={"fichier": ("guide.pdf", pdf, "application/pdf")},
    )

    assert response.status_code == 201

    document_id = UUID(response.json()["id"])
    document = service.get(document_id)

    assert service.read_file(document) == pdf

    assert service.processing_service.calls == [
        (
            document_id,
            document.version,
            document.empreinte_sha256,
        )
    ]


def test_processing_failure_does_not_undo_committed_upload(document_api):
    client, service, _admin, _candidate = document_api

    service.processing_service.fail_after_commit = True

    pdf = b"%PDF-1.7\nprocessing failure leaves document\n%%EOF"

    response = client.post(
        "/api/v1/documents",
        data={
            "titre": "Guide",
            "categorie": "Admission",
        },
        files={"fichier": ("guide.pdf", pdf, "application/pdf")},
    )

    assert response.status_code == 201

    document = service.get(UUID(response.json()["id"]))

    assert service.read_file(document) == pdf
    assert document.statut == "BROUILLON"


def test_delete_blob_failure_is_logged_after_database_commit(
    document_api,
    monkeypatch,
    caplog,
):
    client, service, _admin, _candidate = document_api

    pdf = b"%PDF-1.7\nblob cleanup failure\n%%EOF"

    created = client.post(
        "/api/v1/documents",
        data={
            "titre": "Guide",
            "categorie": "Admission",
        },
        files={"fichier": ("guide.pdf", pdf, "application/pdf")},
    )

    document_id = UUID(created.json()["id"])
    document = service.get(document_id)
    key = UUID(document.cle_stockage)

    def fail_delete(_key):
        raise OSError("disk unavailable")

    monkeypatch.setattr(service.storage, "delete", fail_delete)

    response = client.delete(
        f"/api/v1/documents/{document_id}"
    )

    assert response.status_code == 204

    with pytest.raises(DocumentNotFound):
        service.get(document_id)

    assert str(key) in caplog.text
    assert "blob cleanup failed" in caplog.text


def test_only_admin_can_manage_documents(document_api):
    client, _service, _admin, candidate = document_api

    app.dependency_overrides[get_current_user] = lambda: candidate

    response = client.post(
        "/api/v1/documents",
        data={
            "titre": "Guide",
            "categorie": "Admission",
        },
        files={"fichier": ("guide.pdf", b"%PDF-1.7 test", "application/pdf")},
    )

    assert response.status_code == 403


def test_search_api_admin_can_include_unpublished_documents(document_api):
    client, _service, _admin, _candidate = document_api

    fake_search = _FakeDocumentSearchService()

    app.dependency_overrides[get_document_search_service] = (
        lambda: fake_search
    )

    response = client.post(
        "/api/v1/documents/search",
        json={
            "question": "Quelles sont les conditions d'admission ?",
            "top_k": 5,
            "threshold": 0.7,
        },
    )

    assert response.status_code == 200
    assert fake_search.include_unpublished is True

    data = response.json()

    assert len(data["results"]) == 1
    assert data["results"][0]["score"] == 0.91
    assert data["results"][0]["text"] == (
        "Les conditions d'admission sont..."
    )


def test_search_api_candidate_cannot_include_unpublished_documents(
    document_api,
):
    client, _service, _admin, candidate = document_api

    fake_search = _FakeDocumentSearchService()

    app.dependency_overrides[get_document_search_service] = (
        lambda: fake_search
    )

    app.dependency_overrides[get_optional_current_user] = (
        lambda: candidate
    )

    response = client.post(
        "/api/v1/documents/search",
        json={
            "question": "Quelles sont les conditions d'admission ?",
        },
    )

    assert response.status_code == 200
    assert fake_search.include_unpublished is False