import json

from app.conversation.schemas import ConversationResponse
from app.conversation_memory.service import TemporaryMemoryService
from app.llm.service import LLMService


class ConversationService:
    def __init__(
        self,
        memory_service: TemporaryMemoryService,
        llm_service: LLMService,
    ):
        self.memory_service = memory_service
        self.llm_service = llm_service

    def _build_prompt(self, session_id: str, message: str) -> str:
        memory = self.memory_service.get_memory(session_id)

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
        prompt = self._build_prompt(session_id, message)

        response = await self.llm_service.generate_response(prompt)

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