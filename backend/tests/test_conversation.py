import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.conversation.service import ConversationService
from app.conversation_memory.schemas import (
    MessageSchema,
    SessionMemorySchema,
)


class FakeMemory:
    def __init__(self):
        self.sessions = {}

    def get_memory(self, session_id: str):
        return self.sessions.get(str(session_id))

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        metadata: dict | None = None,
    ):
        key = str(session_id)
        memory = self.get_memory(key)

        if memory is None:
            memory = SessionMemorySchema(
                session_id=key,
                conversation_id=f"conv_{key}",
                expires_at=datetime.now(timezone.utc)
                + timedelta(minutes=30),
            )
            self.sessions[key] = memory

        message = MessageSchema(
            role=role,
            content=content,
            metadata=metadata or {},
        )

        memory.messages.append(message)
        return memory


class FakeLLMService:
    def __init__(self):
        self.prompts = []
        self.response = "Réponse simulée par le LLM"
        self.should_fail = False

    async def generate_response(self, prompt: str) -> str:
        self.prompts.append(prompt)

        if self.should_fail:
            raise RuntimeError("Erreur simulée du LLM")

        return self.response

def test_first_message():
    memory = FakeMemory()
    llm = FakeLLMService()
    session_id = str(uuid4())

    service = ConversationService(
        memory_service=memory,
        llm_service=llm,
    )

    result = asyncio.run(
        service.send_message(
            session_id=session_id,
            message="Je cherche une formation en informatique",
        )
    )

    assert result.session_id == session_id
    assert result.response == "Réponse simulée par le LLM"

    assert len(llm.prompts) == 1
    assert "Je cherche une formation en informatique" in llm.prompts[0]

    messages = memory.get_memory(session_id).messages

    assert len(messages) == 2
    assert messages[0].role == "user"
    assert messages[0].content == "Je cherche une formation en informatique"
    assert messages[1].role == "assistant"
    assert messages[1].content == "Réponse simulée par le LLM"

def test_multi_turn_context():
    memory = FakeMemory()
    llm = FakeLLMService()
    session_id = str(uuid4())

    service = ConversationService(
        memory_service=memory,
        llm_service=llm,
    )

    async def conversation():
        await service.send_message(
            session_id=session_id,
            message="Je cherche une formation en informatique",
        )

        await service.send_message(
            session_id=session_id,
            message="Je préfère l'intelligence artificielle",
        )

    asyncio.run(conversation())

    assert len(llm.prompts) == 2

    second_prompt = llm.prompts[1]

    assert "Je cherche une formation en informatique" in second_prompt
    assert "Réponse simulée par le LLM" in second_prompt
    assert "Je préfère l'intelligence artificielle" in second_prompt

    messages = memory.get_memory(session_id).messages
    assert len(messages) == 4

def test_llm_error_does_not_save_exchange():
    memory = FakeMemory()
    llm = FakeLLMService()
    llm.should_fail = True
    session_id = str(uuid4())

    service = ConversationService(
        memory_service=memory,
        llm_service=llm,
    )

    with pytest.raises(RuntimeError):
        asyncio.run(
            service.send_message(
                session_id=session_id,
                message="Je cherche une formation",
            )
        )

    assert memory.get_memory(session_id) is None

def test_sessions_are_isolated():
    memory = FakeMemory()
    llm = FakeLLMService()
    session_a = str(uuid4())
    session_b = str(uuid4())

    service = ConversationService(
        memory_service=memory,
        llm_service=llm,
    )

    async def conversations():
        await service.send_message(
            session_id=session_a,
            message="Je cherche une formation en informatique",
        )

        await service.send_message(
            session_id=session_b,
            message="Je cherche une formation en gestion",
        )

    asyncio.run(conversations())

    memory_A = memory.get_memory(session_a)
    memory_B = memory.get_memory(session_b)

    assert len(memory_A.messages) == 2
    assert len(memory_B.messages) == 2

    assert memory_A.messages[0].content == (
        "Je cherche une formation en informatique"
    )
    assert memory_B.messages[0].content == (
        "Je cherche une formation en gestion"
    )

    assert "informatique" not in llm.prompts[1]
    assert "gestion" in llm.prompts[1]