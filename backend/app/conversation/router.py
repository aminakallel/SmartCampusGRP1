from functools import lru_cache

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.catalogue_consultation.postgres_repository import PostgresCatalogueRepository
from app.catalogue_consultation.repository import (
    CatalogueRepository,
    MockCatalogueRepository,
)
from app.conversation.schemas import (
    ConversationRequest,
    ConversationResponse,
)
from app.conversation.service import ConversationService
from app.conversation_memory.router import get_memory_service
from app.llm.router import get_llm_service
from app.conversation_memory.service import TemporaryMemoryService
from app.llm.service import LLMService
from app.core.config import Settings, get_settings
from app.db.database import get_db
from app.documents.router import get_document_search_service
from app.documents.search_service import DocumentSearchService
from app.rag.rag_chain import RAGChain


router = APIRouter(
    prefix="/conversation",
    tags=["Conversation"],
)


@lru_cache
def _get_local_catalogue_repository() -> MockCatalogueRepository:
    return MockCatalogueRepository()


def get_chat_catalogue_repository(
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> CatalogueRepository:
    if settings.environment.lower() == "development":
        return _get_local_catalogue_repository()
    return PostgresCatalogueRepository(db)


def get_conversation_rag_chain(
    search_service: DocumentSearchService = Depends(get_document_search_service),
    llm_service: LLMService = Depends(get_llm_service),
) -> RAGChain:
    return RAGChain(
        search_service=search_service,
        llm_service=llm_service,
        max_context_tokens=llm_service.context_window_tokens,
    )


def get_conversation_service(
    memory_service: TemporaryMemoryService = Depends(get_memory_service),
    llm_service: LLMService = Depends(get_llm_service),
    catalogue_repository: CatalogueRepository = Depends(get_chat_catalogue_repository),
    rag_chain: RAGChain = Depends(get_conversation_rag_chain),
) -> ConversationService:
    return ConversationService(
        memory_service=memory_service,
        llm_service=llm_service,
        catalogue_repository=catalogue_repository,
        rag_chain=rag_chain,
    )


@router.post("/message", response_model=ConversationResponse)
async def send_message(
    request: ConversationRequest,
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationResponse:
    return await service.send_message(
        session_id=str(request.session_id) if request.session_id else None,
        message=request.message,
        history=request.history,
    )
