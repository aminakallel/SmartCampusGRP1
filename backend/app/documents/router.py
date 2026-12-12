import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth.dependencies import get_optional_current_user, require_admin
from app.auth.models import UserAccount
from app.db.database import SessionLocal, get_db
from app.documents.schemas import DocumentMetadataUpdate, DocumentOut
from app.documents.e5_provider import E5EmbeddingProvider
from app.documents.processing_service import DocumentProcessingService
from app.documents.service import DocumentNotFound, DocumentService, InvalidDocument
from app.documents.storage import LocalDocumentStorage


router = APIRouter(prefix="/documents", tags=["documents officiels"])
logger = logging.getLogger(__name__)
_embedding_provider = E5EmbeddingProvider()


def get_document_service(db: Session = Depends(get_db)) -> DocumentService:
    return DocumentService(db, LocalDocumentStorage())


def get_document_processing_service() -> DocumentProcessingService:
    return DocumentProcessingService(
        session_factory=SessionLocal,
        embedding_provider=_embedding_provider,
        storage=LocalDocumentStorage(),
    )


ServiceDependency = Annotated[DocumentService, Depends(get_document_service)]
ProcessingDependency = Annotated[
    DocumentProcessingService,
    Depends(get_document_processing_service),
]
AdminDependency = Annotated[UserAccount, Depends(require_admin)]


@router.post("", response_model=DocumentOut, status_code=status.HTTP_201_CREATED,
             summary="Téléverser un document officiel (administrateur)")
async def upload_document(
    service: ServiceDependency,
    processing_service: ProcessingDependency,
    admin: AdminDependency,
    fichier: UploadFile = File(..., description="Fichier PDF, 20 Mio maximum"),
    titre: str = Form(..., min_length=1, max_length=200),
    categorie: str = Form(..., min_length=1, max_length=80),
    description: str | None = Form(default=None, max_length=4000),
) -> DocumentOut:
    data = await fichier.read(20 * 1024 * 1024 + 1)
    if not titre.strip() or not categorie.strip():
        raise HTTPException(status_code=422, detail="Le titre et la catégorie sont obligatoires.")
    try:
        document = service.upload(
            titre=titre.strip(), categorie=categorie.strip(), filename=fichier.filename or "",
            data=data, creator=admin, description=description,
        )
    except InvalidDocument as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        outcome = processing_service.process_document(
            document.id,
            document.version,
            document.empreinte_sha256,
        )
        if outcome.status == "failed":
            logger.error(
                "Document processing failed after upload commit for document %s version %s "
                "(code=%s).",
                document.id,
                document.version,
                outcome.error_code,
            )
    except Exception:
        # The document and blob are already committed; processing state is
        # handled independently and must not turn a successful upload into a 500.
        logger.error("Document processing failed after upload commit.")
    return document


@router.put("/{document_id}/file", response_model=DocumentOut,
            summary="Créer une nouvelle version du fichier (administrateur)")
async def replace_document_file(
    document_id: UUID,
    service: ServiceDependency,
    processing_service: ProcessingDependency,
    _admin: AdminDependency,
    fichier: UploadFile = File(..., description="Nouvelle version PDF, 20 Mio maximum"),
) -> DocumentOut:
    data = await fichier.read(20 * 1024 * 1024 + 1)
    try:
        document = service.replace_file(document_id, filename=fichier.filename or "", data=data)
    except DocumentNotFound as exc:
        raise HTTPException(status_code=404, detail="Document introuvable.") from exc
    except InvalidDocument as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if service.last_file_replacement_changed:
        try:
            outcome = processing_service.process_document(
                document.id,
                document.version,
                document.empreinte_sha256,
            )
            if outcome.status == "failed":
                logger.error(
                    "Document processing failed after replacement commit for document %s "
                    "version %s (code=%s).",
                    document.id,
                    document.version,
                    outcome.error_code,
                )
        except Exception:
            logger.exception(
                "Document processing raised after replacement commit for document %s version %s.",
                document.id,
                document.version,
            )
    return document


@router.get("", response_model=list[DocumentOut], summary="Lister les documents publiés")
def list_documents(
    service: ServiceDependency,
    include_brouillons: bool = Query(default=False, description="Réservé à l'administration"),
    user: UserAccount | None = Depends(get_optional_current_user),
) -> list[DocumentOut]:
    if include_brouillons and (user is None or user.role.value != "admin"):
        raise HTTPException(status_code=403, detail="Réservé aux administrateurs.")
    return service.list(include_drafts=include_brouillons)


@router.patch("/{document_id}", response_model=DocumentOut,
              summary="Modifier les métadonnées (administrateur)")
def update_document(
    document_id: UUID, changes: DocumentMetadataUpdate,
    service: ServiceDependency, _admin: AdminDependency,
) -> DocumentOut:
    values = changes.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(status_code=422, detail="Au moins une métadonnée est requise.")
    if any(values.get(key) is None for key in ("titre", "categorie") if key in values):
        raise HTTPException(status_code=422, detail="Le titre et la catégorie ne peuvent pas être nuls.")
    try:
        return service.update(document_id, values)
    except DocumentNotFound as exc:
        raise HTTPException(status_code=404, detail="Document introuvable.") from exc


@router.post("/{document_id}/publish", response_model=DocumentOut,
             summary="Publier un document (administrateur)")
def publish_document(document_id: UUID, service: ServiceDependency, _admin: AdminDependency) -> DocumentOut:
    try:
        return service.set_publication(document_id, True)
    except DocumentNotFound as exc:
        raise HTTPException(status_code=404, detail="Document introuvable.") from exc


@router.post("/{document_id}/unpublish", response_model=DocumentOut,
             summary="Dépublier un document (administrateur)")
def unpublish_document(document_id: UUID, service: ServiceDependency, _admin: AdminDependency) -> DocumentOut:
    try:
        return service.set_publication(document_id, False)
    except DocumentNotFound as exc:
        raise HTTPException(status_code=404, detail="Document introuvable.") from exc


@router.get("/{document_id}/file", summary="Télécharger un document publié")
def download_document(
    document_id: UUID,
    service: ServiceDependency,
    user: UserAccount | None = Depends(get_optional_current_user),
) -> Response:
    try:
        document = service.get(document_id)
        if document.statut != "PUBLIE" and (user is None or user.role.value != "admin"):
            raise HTTPException(status_code=404, detail="Document introuvable.")
        return Response(service.read_file(document), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{document.nom_fichier}"'})
    except DocumentNotFound as exc:
        raise HTTPException(status_code=404, detail="Document introuvable.") from exc
    except InvalidDocument as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT,
               summary="Supprimer un document (administrateur)")
def delete_document(document_id: UUID, service: ServiceDependency, _admin: AdminDependency) -> Response:
    try:
        service.delete(document_id)
    except DocumentNotFound as exc:
        raise HTTPException(status_code=404, detail="Document introuvable.") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
