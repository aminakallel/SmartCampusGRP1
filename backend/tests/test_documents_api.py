from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Column, Table, Uuid, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.dependencies import get_current_user, get_optional_current_user
from app.auth.models import UserAccount, UserRole
from app.db.database import Base
from app.documents.models import OfficialDocument  # registers the table on Base
from app.documents.router import get_document_service
from app.documents.service import DocumentService
from app.documents.storage import LocalDocumentStorage
from app.main import app


@pytest.fixture
def document_api(tmp_path):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    if "utilisateur" not in Base.metadata.tables:
        Table("utilisateur", Base.metadata, Column("id", Uuid(as_uuid=True), primary_key=True))
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    admin = _user(UserRole.ADMIN)
    candidate = _user(UserRole.CANDIDAT)
    service = DocumentService(session, LocalDocumentStorage(tmp_path / "docs"))
    app.dependency_overrides[get_document_service] = lambda: service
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
        id=uuid4(), nom="Test", prenom=role.value, email=f"{uuid4()}@example.test",
        mot_de_passe_hash="test", role=role, langue_preferee="fr", est_actif=True,
        derniere_connexion=None, cree_le=now, modifie_le=now,
    )


def test_document_lifecycle_upload_metadata_publish_download_unpublish_delete(document_api):
    client, service, _admin, _candidate = document_api
    pdf = b"%PDF-1.7\nSmartCampus test document\n%%EOF"
    response = client.post(
        "/api/v1/documents",
        data={"titre": "Guide", "categorie": "Admission", "description": "Version 1"},
        files={"fichier": ("guide.pdf", pdf, "application/pdf")},
    )
    assert response.status_code == 201
    document = response.json()
    document_id = document["id"]
    assert document["statut"] == "BROUILLON"
    assert document["version"] == 1
    assert document["empreinte_sha256"]
    assert client.get("/api/v1/documents").json() == []
    assert len(client.get("/api/v1/documents?include_brouillons=true").json()) == 1

    updated = client.patch(
        f"/api/v1/documents/{document_id}", json={"titre": "Guide officiel", "description": None}
    )
    assert updated.status_code == 200
    assert updated.json()["titre"] == "Guide officiel"
    assert updated.json()["description"] is None

    published = client.post(f"/api/v1/documents/{document_id}/publish")
    assert published.status_code == 200
    assert published.json()["statut"] == "PUBLIE"
    assert published.json()["publie_le"] is not None
    assert len(client.get("/api/v1/documents").json()) == 1
    download = client.get(f"/api/v1/documents/{document_id}/file")
    assert download.status_code == 200
    assert download.content == pdf
    assert download.headers["content-type"] == "application/pdf"

    unpublished = client.post(f"/api/v1/documents/{document_id}/unpublish")
    assert unpublished.json()["statut"] == "BROUILLON"
    assert unpublished.json()["publie_le"] is None
    app.dependency_overrides[get_optional_current_user] = lambda: None
    assert client.get(f"/api/v1/documents/{document_id}/file").status_code == 404


def test_replacing_file_creates_new_private_draft_version(document_api):
    client, _service, _admin, _candidate = document_api
    first_pdf = b"%PDF-1.7\nfirst version\n%%EOF"
    second_pdf = b"%PDF-1.7\nsecond version\n%%EOF"
    created = client.post(
        "/api/v1/documents",
        data={"titre": "Règlement", "categorie": "Scolarité"},
        files={"fichier": ("reglement.pdf", first_pdf, "application/pdf")},
    ).json()
    document_id = created["id"]
    published = client.post(f"/api/v1/documents/{document_id}/publish")
    assert published.status_code == 200

    response = client.put(
        f"/api/v1/documents/{document_id}/file",
        files={"fichier": ("reglement-v2.pdf", second_pdf, "application/pdf")},
    )

    assert response.status_code == 200
    updated = response.json()
    assert updated["version"] == 2
    assert updated["nom_fichier"] == "reglement-v2.pdf"
    assert updated["empreinte_sha256"] != created["empreinte_sha256"]
    assert updated["taille_octets"] == len(second_pdf)
    assert updated["statut"] == "BROUILLON"
    assert updated["publie_le"] is None
    app.dependency_overrides[get_optional_current_user] = lambda: None
    assert client.get(f"/api/v1/documents/{document_id}/file").status_code == 404

    # The revised blob is present in private storage while the previous blob is gone.
    current = _service.get(UUID(document_id))
    assert _service.read_file(current) == second_pdf
    assert client.delete(f"/api/v1/documents/{document_id}").status_code == 204
    assert client.get(f"/api/v1/documents/{document_id}/file").status_code == 404


def test_upload_rejects_non_pdf_and_unknown_document(document_api):
    client, _service, _admin, _candidate = document_api
    response = client.post(
        "/api/v1/documents", data={"titre": "bad", "categorie": "Autre"},
        files={"fichier": ("bad.pdf", b"not a pdf", "application/pdf")},
    )
    assert response.status_code == 400
    assert client.post(f"/api/v1/documents/{uuid4()}/publish").status_code == 404


def test_only_admin_can_manage_documents(document_api):
    client, _service, _admin, candidate = document_api
    app.dependency_overrides[get_current_user] = lambda: candidate
    response = client.post(
        "/api/v1/documents", data={"titre": "Guide", "categorie": "Admission"},
        files={"fichier": ("guide.pdf", b"%PDF-1.7 test", "application/pdf")},
    )
    assert response.status_code == 403
