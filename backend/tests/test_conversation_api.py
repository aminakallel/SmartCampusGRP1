
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.conversation_memory.router import get_memory_service
from app.conversation_memory.repository import InMemoryMemoryRepository
from app.conversation_memory.service import TemporaryMemoryService
from app.llm.router import get_llm_service
from app.llm.providers import LLMProvider
from app.llm.service import LLMService


class FakeLLMProvider(LLMProvider):
    def __init__(self, should_fail=False):
        self.prompts = []
        self.should_fail = should_fail

    async def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)

        if self.should_fail:
            raise RuntimeError("Erreur simulee du LLM")

        return "Reponse simulee par le LLM"


@pytest.fixture
def client():
    memory_service = TemporaryMemoryService(
        repository=InMemoryMemoryRepository()
    )

    llm_provider = FakeLLMProvider()
    llm_service = LLMService(provider=llm_provider)

    app.dependency_overrides[get_memory_service] = lambda: memory_service
    app.dependency_overrides[get_llm_service] = lambda: llm_service

    with TestClient(app) as test_client:
        yield test_client, memory_service, llm_provider

    app.dependency_overrides.clear()


def test_api_first_message(client):
    test_client, memory_service, llm_provider = client

    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": "api_session_001",
            "message": "Je cherche une formation en informatique",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "session_id": "api_session_001",
        "response": "Reponse simulee par le LLM",
    }

    memory = memory_service.get_memory("api_session_001")

    assert memory is not None
    assert len(memory.messages) == 2

    assert memory.messages[0].role == "user"
    assert memory.messages[0].content == (
        "Je cherche une formation en informatique"
    )

    assert memory.messages[1].role == "assistant"
    assert memory.messages[1].content == "Reponse simulee par le LLM"

    assert len(llm_provider.prompts) == 1
    assert "Je cherche une formation en informatique" in llm_provider.prompts[0]


def test_api_multi_turn_context(client):
    test_client, memory_service, llm_provider = client

    first_response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": "api_session_002",
            "message": "Je cherche une formation en informatique",
        },
    )

    second_response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": "api_session_002",
            "message": "Je prefere l'intelligence artificielle",
        },
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    assert len(llm_provider.prompts) == 2

    second_prompt = llm_provider.prompts[1]

    assert "Je cherche une formation en informatique" in second_prompt
    assert "Je prefere l'intelligence artificielle" in second_prompt
    assert "Reponse simulee par le LLM" in second_prompt

    memory = memory_service.get_memory("api_session_002")

    assert memory is not None
    assert len(memory.messages) == 4


def test_api_sessions_are_isolated(client):
    test_client, memory_service, llm_provider = client

    test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": "user_session_A",
            "message": "Je cherche une formation en informatique",
        },
    )

    test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": "user_session_B",
            "message": "Je cherche une formation en gestion",
        },
    )

    assert len(llm_provider.prompts) == 2

    prompt_A = llm_provider.prompts[0]
    prompt_B = llm_provider.prompts[1]

    assert "Je cherche une formation en informatique" in prompt_A
    assert "Je cherche une formation en gestion" not in prompt_A

    assert "Je cherche une formation en gestion" in prompt_B
    assert "Je cherche une formation en informatique" not in prompt_B

    memory_A = memory_service.get_memory("user_session_A")
    memory_B = memory_service.get_memory("user_session_B")

    assert memory_A is not None
    assert memory_B is not None

    assert len(memory_A.messages) == 2
    assert len(memory_B.messages) == 2


def test_api_rejects_empty_session_id(client):
    test_client, _, _ = client

    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": "",
            "message": "Bonjour",
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_api_rejects_empty_message(client):
    test_client, _, _ = client

    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": "validation_session",
            "message": "",
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_api_rejects_message_over_4000_characters(client):
    test_client, _, _ = client

    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": "validation_session",
            "message": "A" * 4001,
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_api_llm_error_does_not_save_exchange():
    memory_service = TemporaryMemoryService(
        repository=InMemoryMemoryRepository()
    )

    llm_provider = FakeLLMProvider(should_fail=True)
    llm_service = LLMService(provider=llm_provider)

    app.dependency_overrides[get_memory_service] = lambda: memory_service
    app.dependency_overrides[get_llm_service] = lambda: llm_service

    try:
        with TestClient(app) as test_client:
            response = test_client.post(
                "/api/v1/conversation/message",
                json={
                    "session_id": "error_session",
                    "message": "Je cherche une formation",
                },
            )

        assert response.status_code == 502

        memory = memory_service.get_memory("error_session")
        assert memory is None

    finally:
        app.dependency_overrides.clear()
