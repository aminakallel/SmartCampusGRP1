from fastapi import APIRouter, Depends

from app.conversation.schemas import (
    ConversationRequest,
    ConversationResponse,
)
from app.conversation.service import ConversationService
from app.conversation_memory.router import get_memory_service
from app.llm.router import get_llm_service
from app.conversation_memory.service import TemporaryMemoryService
from app.llm.service import LLMService


router = APIRouter(
    prefix="/conversation",
    tags=["Conversation"],
)


def get_conversation_service(
    memory_service: TemporaryMemoryService = Depends(get_memory_service),
    llm_service: LLMService = Depends(get_llm_service),
) -> ConversationService:
    return ConversationService(
        memory_service=memory_service,
        llm_service=llm_service,
    )


@router.post("/message", response_model=ConversationResponse)
async def send_message(
    request: ConversationRequest,
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationResponse:
    return await service.send_message(
        session_id=request.session_id,
        message=request.message,
    )