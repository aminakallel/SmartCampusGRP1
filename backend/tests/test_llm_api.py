
import asyncio
import json

import pytest
import httpx
from fastapi.testclient import TestClient

from app.main import app
from app.llm.providers import LLMProvider
from app.llm.router import get_llm_service
from app.llm.service import LLMService
from app.llm.agents_provider import AgentsServiceProvider
from app.llm.mock_provider import MockLLMProvider
from app.core.config import get_settings


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    get_settings.cache_clear()
    get_llm_service.cache_clear()

    with TestClient(app) as test_client:
        yield test_client

    get_llm_service.cache_clear()
    get_settings.cache_clear()


class SlowProvider(LLMProvider):
    """Provider simulÃ© qui prend trop de temps pour rÃ©pondre."""

    async def generate(self, prompt: str) -> str:
        await asyncio.sleep(0.1)
        return "RÃ©ponse tardive"


class FailingProvider(LLMProvider):
    """Provider simulÃ© qui retourne une erreur."""

    async def generate(self, prompt: str) -> str:
        raise RuntimeError("Provider connection failed")


def test_generate_response_success(client):
    response = client.post(
        "/api/v1/llm/generate",
        json={"prompt": "Bonjour SmartCampus"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "response": "Mock response: Bonjour SmartCampus"
    }


def test_generate_response_rejects_empty_prompt(client):
    response = client.post(
        "/api/v1/llm/generate",
        json={"prompt": ""},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_generate_response_rejects_long_prompt(client):
    response = client.post(
        "/api/v1/llm/generate",
        json={"prompt": "A" * 4001},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_generate_response_timeout(client):
    app.dependency_overrides[get_llm_service] = lambda: LLMService(
        provider=SlowProvider(),
        timeout_seconds=0.01,
    )

    try:
        response = client.post(
            "/api/v1/llm/generate",
            json={"prompt": "Bonjour"},
        )

        assert response.status_code == 504
        assert response.json()["error"]["code"] == "LLM_TIMEOUT"

    finally:
        app.dependency_overrides.pop(get_llm_service, None)


def test_generate_response_provider_error(client):
    app.dependency_overrides[get_llm_service] = lambda: LLMService(
        provider=FailingProvider(),
        timeout_seconds=1,
    )

    try:
        response = client.post(
            "/api/v1/llm/generate",
            json={"prompt": "Bonjour"},
        )

        assert response.status_code == 502
        assert response.json()["error"]["code"] == "LLM_PROVIDER_ERROR"

    finally:
        app.dependency_overrides.pop(get_llm_service, None)


def test_agents_provider_success():
    def mock_response(request):
        assert request.method == "POST"
        assert request.url.path == "/agent/chat"
        assert json.loads(request.read()) == {"prompt": "Bonjour"}

        return httpx.Response(
            200,
            json={"response": "Bienvenue Ã  SmartCampus"},
        )

    transport = httpx.MockTransport(mock_response)

    provider = AgentsServiceProvider(
        base_url="http://agents:8001",
        transport=transport,
    )

    result = asyncio.run(provider.generate("Bonjour"))

    assert result == "Bienvenue Ã  SmartCampus"


def test_agents_provider_http_error():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(500)
    )

    provider = AgentsServiceProvider(
        base_url="http://agents:8001",
        transport=transport,
    )

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(provider.generate("Bonjour"))


def test_agents_provider_invalid_response():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"message": "Invalid format"},
        )
    )

    provider = AgentsServiceProvider(
        base_url="http://agents:8001",
        transport=transport,
    )

    with pytest.raises(ValueError, match="Invalid response"):
        asyncio.run(provider.generate("Bonjour"))
def test_agents_provider_error_through_llm_service():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(500)
    )

    provider = AgentsServiceProvider(
        base_url="http://agents:8001",
        transport=transport,
    )

    service = LLMService(
        provider=provider,
        timeout_seconds=5,
    )

    with pytest.raises(Exception) as error:
        asyncio.run(service.generate_response("Bonjour"))

    assert getattr(error.value, "status_code", None) == 502
    assert getattr(error.value, "code", None) == "LLM_PROVIDER_ERROR"


def test_ollama_provider_success():
    import json
    from app.llm.ollama_provider import OllamaLLMProvider

    def mock_response(request):
        assert request.method == "POST"
        assert request.url.path == "/api/chat"
        body = json.loads(request.read())
        assert body["model"] == "qwen2.5:1.5b"
        assert body["stream"] is False
        assert "nheb = je veux" in body["messages"][0]["content"]
        assert body["messages"][-1] == {"role": "user", "content": "Bonjour"}
        return httpx.Response(
            200,
            json={"message": {"role": "assistant", "content": "Marhba bik à l'IIT/ISB !"}},
        )

    provider = OllamaLLMProvider(
        base_url="http://127.0.0.1:11434",
        model="qwen2.5:1.5b",
        transport=httpx.MockTransport(mock_response),
    )

    result = asyncio.run(provider.generate("Bonjour"))
    assert result == "Marhba bik à l'IIT/ISB !"


def test_ollama_provider_invalid_payload():
    from app.llm.ollama_provider import OllamaLLMProvider

    provider = OllamaLLMProvider(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, json={"message": {}}))
    )

    with pytest.raises(ValueError, match="Invalid response from Ollama"):
        asyncio.run(provider.generate("Bonjour"))


def test_ollama_provider_preserves_structured_rag_roles():
    import json
    from app.llm.ollama_provider import OllamaLLMProvider

    def mock_response(request):
        body = json.loads(request.read())
        assert body["messages"][0]["role"] == "system"
        assert "RAG SYSTEM POLICY" in body["messages"][0]["content"]
        assert body["messages"][-1] == {
            "role": "user",
            "content": "Question and evidence",
        }
        return httpx.Response(
            200,
            json={"message": {"role": "assistant", "content": "Grounded answer"}},
        )

    provider = OllamaLLMProvider(transport=httpx.MockTransport(mock_response))
    result = asyncio.run(provider.generate_messages([
        {"role": "system", "content": "RAG SYSTEM POLICY"},
        {"role": "user", "content": "Question and evidence"},
    ]))
    assert result == "Grounded answer"


def test_agents_provider_sends_structured_messages_to_supported_endpoint():
    import json

    def mock_response(request):
        body = json.loads(request.read())
        assert body["messages"] == [
            {"role": "system", "content": "Grounding policy"},
            {"role": "user", "content": "Question and evidence"},
        ]
        return httpx.Response(200, json={"response": "Grounded answer"})

    provider = AgentsServiceProvider(
        base_url="http://agents:8001",
        transport=httpx.MockTransport(mock_response),
    )
    result = asyncio.run(provider.generate_messages([
        {"role": "system", "content": "Grounding policy"},
        {"role": "user", "content": "Question and evidence"},
    ]))
    assert result == "Grounded answer"


def test_legacy_llm_provider_receives_explicitly_delimited_role_fallback():
    class RecordingProvider(LLMProvider):
        def __init__(self):
            self.prompt = None

        async def generate(self, prompt):
            self.prompt = prompt
            return "answer"

    provider = RecordingProvider()
    service = LLMService(provider)
    answer = asyncio.run(service.generate_messages([
        {"role": "system", "content": "Grounding rules"},
        {"role": "user", "content": "Question"},
    ]))

    assert answer == "answer"
    assert "[SYSTEM]\nGrounding rules" in provider.prompt
    assert "[USER]\nQuestion" in provider.prompt


def test_llm_service_uses_configured_local_chat_tokenizer():
    class RecordingTokenizer:
        def apply_chat_template(self, messages, *, tokenize, add_generation_prompt):
            assert tokenize is True
            assert add_generation_prompt is True
            assert [message["role"] for message in messages] == ["system", "user"]
            return [1, 2, 3, 4]

    service = LLMService(
        provider=MockLLMProvider(),
        tokenizer_name="local-tokenizer",
    )
    service._tokenizer_attempted = True
    service._tokenizer = RecordingTokenizer()

    assert service.count_message_tokens([
        {"role": "system", "content": "Grounding"},
        {"role": "user", "content": "Question"},
    ]) == 4
