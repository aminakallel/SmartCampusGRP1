import hashlib
import logging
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
logger = logging.getLogger(__name__)


class DocumentNotFound(Exception):
    pass


class InvalidDocument(Exception):
    pass


def _safe_filename(filename: str) -> str:
    return (re.sub(
        r"[^A-Za-z0-9_.-]",
        "_",
        PureWindowsPath(PurePosixPath(filename).name).name,
    ) or "document.pdf")[:255]


def _validate_pdf(filename: str, data: bytes) -> None:
    if not data or len(data) > MAX_DOCUMENT_SIZE:
        raise InvalidDocument("Le fichier doit peser entre 1 octet et 20 Mio.")
    if not filename.lower().endswith(".pdf") or not data.startswith(b"%PDF-"):
        raise InvalidDocument("Seuls les fichiers PDF valides sont acceptés.")


class DocumentService:
    def __init__(self, session: Session, storage: LocalDocumentStorage | None = None) -> None:
        self.session = session
        self.storage = storage or LocalDocumentStorage()
        self.last_file_replacement_changed = False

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
        _validate_pdf(filename, data)
        key = uuid4()
        self.storage.save(key, data)
        document = OfficialDocument(
            id=uuid4(), titre=titre, description=description, categorie=categorie,
            nom_fichier=_safe_filename(filename),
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

    def replace_file(
        self,
        document_id: UUID,
        *,
        filename: str,
        data: bytes,
    ) -> OfficialDocument:
        """Store a new file revision; it must be published again for public access."""
        document = self.session.scalar(
            select(OfficialDocument)
            .where(OfficialDocument.id == document_id)
            .execution_options(populate_existing=True)
            .with_for_update()
        )
        if document is None:
            raise DocumentNotFound
        _validate_pdf(filename, data)
        new_fingerprint = hashlib.sha256(data).hexdigest()
        if new_fingerprint == document.empreinte_sha256:
            self.last_file_replacement_changed = False
            return document

        new_key = uuid4()
        old_key = UUID(document.cle_stockage)
        safe_filename = _safe_filename(filename)
        self.storage.save(new_key, data)
        try:
            document.cle_stockage = str(new_key)
            document.nom_fichier = safe_filename
            document.type_mime = "application/pdf"
            document.taille_octets = len(data)
            document.empreinte_sha256 = new_fingerprint
            document.version += 1
            document.statut = "BROUILLON"
            document.publie_le = None
            self.session.commit()
            self.session.refresh(document)
        except Exception:
            self.session.rollback()
            self.storage.delete(new_key)
            raise
        self.last_file_replacement_changed = True
        try:
            self.storage.delete(old_key)
        except OSError:
            logger.exception(
                "Document replacement committed, but previous local blob cleanup failed "
                "for storage key %s.",
                old_key,
            )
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
        try:
            self.storage.delete(key)
        except OSError:
            logger.exception(
                "Document row and vector cascade committed, but local blob cleanup failed "
                "for storage key %s.",
                key,
            )
