from datetime import datetime, timedelta, timezone
import json

from app.conversation.schemas import ConversationResponse
from app.conversation_memory.service import TemporaryMemoryService
from app.core.errors import AppError
from app.llm.service import LLMService


class ConversationService:
    def __init__(
        self,
        memory_service: TemporaryMemoryService,
        llm_service: LLMService,
    ):
        self.memory_service = memory_service
        self.llm_service = llm_service

    def _get_memory_safe(self, session_id: str):
        try:
            return self.memory_service.get_memory(session_id)
        except ValueError as exc:
            raise AppError(422, "VALIDATION_ERROR", str(exc)) from exc

    def _build_prompt(self, memory, message: str) -> str:
        prompt_parts = []

        if memory is not None:
            if memory.temporary_info:
                prompt_parts.append("Informations temporaires :")
                prompt_parts.append(
                    json.dumps(
                        memory.temporary_info,
                        ensure_ascii=False,
                    )
                )

            if memory.messages:
                prompt_parts.append("Historique de la conversation :")

                for item in memory.messages:
                    prompt_parts.append(
                        f"{item.role} : {item.content}"
                    )

        prompt_parts.append(f"user : {message}")
        prompt_parts.append("assistant :")

        return "\n".join(prompt_parts)

    async def send_message(
        self,
        session_id: str,
        message: str,
    ) -> ConversationResponse:
        memory = self._get_memory_safe(session_id)
        prompt = self._build_prompt(memory, message)

        response = await self.llm_service.generate_response(prompt)

        if memory is None and hasattr(self.memory_service, "create_session"):
            self.memory_service.create_session(
                session_id=session_id,
                conversation_id=f"conv_{session_id}",
                expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
            )

        self.memory_service.add_message(
            session_id=session_id,
            role="user",
            content=message,
        )

        self.memory_service.add_message(
            session_id=session_id,
            role="assistant",
            content=response,
        )

        return ConversationResponse(
            session_id=session_id,
            response=response,
        )
