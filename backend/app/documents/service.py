import hashlib
import re
from pathlib import PurePosixPath, PureWindowsPath
from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import UserAccount
from app.documents.models import OfficialDocument
from app.documents.storage import LocalDocumentStorage


MAX_DOCUMENT_SIZE = 20 * 1024 * 1024


class DocumentNotFound(Exception):
    pass


class InvalidDocument(Exception):
    pass


class DocumentService:
    def __init__(self, session: Session, storage: LocalDocumentStorage | None = None) -> None:
        self.session = session
        self.storage = storage or LocalDocumentStorage()

    def list(self, *, include_drafts: bool = False) -> list[OfficialDocument]:
        statement = select(OfficialDocument).order_by(OfficialDocument.cree_le.desc())
        if not include_drafts:
            statement = statement.where(OfficialDocument.statut == "PUBLIE")
        return list(self.session.scalars(statement))

    def get(self, document_id: UUID) -> OfficialDocument:
        document = self.session.get(OfficialDocument, document_id)
        if document is None:
            raise DocumentNotFound
        return document

    def upload(
        self,
        *,
        titre: str,
        categorie: str,
        filename: str,
        data: bytes,
        creator: UserAccount,
        description: str | None = None,
    ) -> OfficialDocument:
        if not data or len(data) > MAX_DOCUMENT_SIZE:
            raise InvalidDocument("Le fichier doit peser entre 1 octet et 20 Mio.")
        if not filename.lower().endswith(".pdf") or not data.startswith(b"%PDF-"):
            raise InvalidDocument("Seuls les fichiers PDF valides sont acceptés.")
        key = uuid4()
        self.storage.save(key, data)
        document = OfficialDocument(
            id=uuid4(), titre=titre, description=description, categorie=categorie,
            nom_fichier=(re.sub(
                r"[^A-Za-z0-9_.-]",
                "_",
                PureWindowsPath(PurePosixPath(filename).name).name,
            ) or "document.pdf")[:255],
            cle_stockage=str(key),
            type_mime="application/pdf", taille_octets=len(data),
            empreinte_sha256=hashlib.sha256(data).hexdigest(), statut="BROUILLON",
            cree_par=creator.id,
        )
        try:
            self.session.add(document)
            self.session.commit()
            self.session.refresh(document)
        except Exception:
            self.session.rollback()
            self.storage.delete(key)
            raise
        return document

    def update(self, document_id: UUID, changes: dict) -> OfficialDocument:
        document = self.get(document_id)
        for field, value in changes.items():
            setattr(document, field, value)
        self.session.commit()
        self.session.refresh(document)
        return document

    def set_publication(self, document_id: UUID, published: bool) -> OfficialDocument:
        document = self.get(document_id)
        document.statut = "PUBLIE" if published else "BROUILLON"
        document.publie_le = datetime.now(timezone.utc) if published else None
        self.session.commit()
        self.session.refresh(document)
        return document

    def read_file(self, document: OfficialDocument) -> bytes:
        try:
            return self.storage.read(UUID(document.cle_stockage))
        except FileNotFoundError as exc:
            raise InvalidDocument("Le fichier associé est indisponible.") from exc

    def delete(self, document_id: UUID) -> None:
        document = self.get(document_id)
        key = UUID(document.cle_stockage)
        self.session.delete(document)
        self.session.commit()
        self.storage.delete(key)
