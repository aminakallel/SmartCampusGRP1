"""Suite de recette automatisée SA-38 (QA-01 à QA-08) sur l'architecture unifiée."""

from __future__ import annotations

import sys
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from agents.app import create_agents_app, get_agent_service  # noqa: E402
from agents.client import LLMConfig, OllamaClientError, OllamaTimeoutError  # noqa: E402
from agents.prompts import build_chat_messages  # noqa: E402
from agents.service import OrientationAgentService  # noqa: E402
from app.api.routes.guest_sessions import get_guest_session_store  # noqa: E402
from app.auth.dependencies import get_user_repository  # noqa: E402
from app.conversation_memory.repository import InMemoryMemoryRepository  # noqa: E402
from app.conversation_memory.router import get_memory_service  # noqa: E402
from app.conversation_memory.service import TemporaryMemoryService  # noqa: E402
from app.conversation.router import get_conversation_rag_chain  # noqa: E402
from app.llm.agents_provider import AgentsServiceProvider  # noqa: E402
from app.llm.router import get_llm_service  # noqa: E402
from app.llm.service import LLMService  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.guest_sessions import InMemoryGuestSessionStore  # noqa: E402


class ScriptedOllamaClient:
    """Simule les réponses Ollama tout en validant les messages reçus via build_chat_messages."""

    def __init__(self, *, mode: str = "ok"):
        self.config = LLMConfig(model_name="qwen2.5:1.5b")
        self.mode = mode
        self.received_batches: list[list[dict[str, str]]] = []

    async def achat(self, messages: list[dict[str, str]]) -> str:
        self.received_batches.append(messages)
        if self.mode == "timeout":
            raise OllamaTimeoutError("Ollama timed out")
        if self.mode == "error":
            raise OllamaClientError("Ollama unreachable")

        last_user = next(
            (m["content"] for m in reversed(messages) if m["role"] == "user"),
            "",
        ).lower()
        history_text = " ".join(m["content"].lower() for m in messages)

        if "couscous" in last_user or "valide mon admission" in last_user:
            return (
                "Je suis désolé, je suis uniquement assistant d'orientation IIT/ISB "
                "et je ne peux pas valider une admission officielle."
            )
        if "aslema" in last_user and "isb" in last_user:
            return (
                "Marhba ! Pour la gestion et le business, l'ISB est spécialisée "
                "(Licences et Masters en Gestion/Finance/Marketing), contrairement à l'IIT."
            )
        if "bac maths" in last_user and "14.5" in last_user:
            return (
                "Avec un Bac Maths à 14.5, l'IIT propose le Cycle Préparatoire Intégré "
                "et la Licence en Informatique (avec passerelle vers le Cycle Ingénieur)."
            )
        if "licence" in last_user and "isb" in last_user and "bac éco" in history_text:
            return (
                "Compte tenu de votre Bac Éco avec 13, les Licences en Gestion, Finance "
                "et Marketing à l'ISB correspondent à votre profil."
            )
        if "faire de l'informatique" in last_user:
            return (
                "Pour mieux vous orienter, quel est votre niveau scolaire actuel "
                "(Bac, Licence), votre section et votre moyenne ?"
            )
        return (
            "Bonjour ! Bienvenue sur SmartCampus AI (IIT & ISB). "
            "Quel est votre niveau scolaire et votre domaine d'intérêt ?"
        )

    async def health_check(self) -> bool:
        return self.mode == "ok"


@pytest.fixture
def qa_stack(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "smartcampus-qa-sa38-secret-key-32bytes")
    monkeypatch.setenv("JWT_ISSUER", "smartcampus-qa")
    monkeypatch.setenv("AUTH_USE_IN_MEMORY", "true")
    get_user_repository.cache_clear()

    ollama_client = ScriptedOllamaClient(mode="ok")
    agent_service = OrientationAgentService(client=ollama_client)
    agents_app = create_agents_app()
    agents_app.dependency_overrides[get_agent_service] = lambda: agent_service

    agents_transport = httpx.ASGITransport(app=agents_app)
    backend_app = create_app()
    store = InMemoryGuestSessionStore()
    memory_service = TemporaryMemoryService(repository=InMemoryMemoryRepository())
    llm_service = LLMService(
        provider=AgentsServiceProvider(
            base_url="http://agents:8001",
            transport=agents_transport,
        ),
        timeout_seconds=5.0,
    )

    backend_app.dependency_overrides[get_guest_session_store] = lambda: store
    backend_app.dependency_overrides[get_memory_service] = lambda: memory_service
    backend_app.dependency_overrides[get_llm_service] = lambda: llm_service
    backend_app.dependency_overrides[get_conversation_rag_chain] = lambda: None

    with TestClient(backend_app) as client:
        yield client, ollama_client, memory_service, backend_app

    backend_app.dependency_overrides.clear()
    agents_app.dependency_overrides.clear()
    get_user_repository.cache_clear()


def test_qa01_first_guest_exchange_and_sa25_session(qa_stack) -> None:
    client, ollama_client, _memory, _app = qa_stack
    session = client.post("/api/v1/sessions/visiteur")
    assert session.status_code == 201
    session_id = session.json()["session_id"]
    assert UUID(session_id).version == 4

    reply = client.post(
        "/api/v1/conversation/message",
        json={"session_id": session_id, "message": "Bonjour, je veux des infos sur l'IIT."},
    )
    assert reply.status_code == 200
    assert "niveau scolaire" in reply.json()["response"].lower()
    assert ollama_client.received_batches[0][0]["role"] == "system"


def test_qa02_incomplete_profile_asks_clarification(qa_stack) -> None:
    client, _ollama, _memory, _app = qa_stack
    session_id = client.post("/api/v1/sessions/visiteur").json()["session_id"]

    reply = client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": session_id,
            "message": "Je veux faire de l'informatique, quelle filière choisir ?",
        },
    )
    assert reply.status_code == 200
    text = reply.json()["response"].lower()
    assert "niveau" in text and "moyenne" in text


def test_qa03_complete_profile_compares_prepa_and_licence(qa_stack) -> None:
    client, _ollama, _memory, _app = qa_stack
    session_id = client.post("/api/v1/sessions/visiteur").json()["session_id"]

    reply = client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": session_id,
            "message": "J'ai un Bac Maths avec 14.5 et j'aime la programmation pratique.",
        },
    )
    assert reply.status_code == 200
    text = reply.json()["response"].lower()
    assert "préparatoire" in text and "licence" in text and "ingénieur" in text


def test_qa04_multi_turn_retains_turn_1_context(qa_stack) -> None:
    client, ollama_client, memory_service, _app = qa_stack
    session_id = client.post("/api/v1/sessions/visiteur").json()["session_id"]

    turn1 = client.post(
        "/api/v1/conversation/message",
        json={"session_id": session_id, "message": "Je suis en Bac Éco avec 13."},
    )
    assert turn1.status_code == 200

    turn2 = client.post(
        "/api/v1/conversation/message",
        json={"session_id": session_id, "message": "Quelles licences me conseillez-vous à l'ISB ?"},
    )
    assert turn2.status_code == 200
    assert "bac éco" in turn2.json()["response"].lower()
    assert "isb" in turn2.json()["response"].lower()
    assert len(memory_service.get_memory(session_id).messages) == 4
    assert len(ollama_client.received_batches[1]) >= 4


def test_qa05_arabizi_code_switching_routes_to_isb(qa_stack) -> None:
    client, _ollama, _memory, _app = qa_stack
    session_id = client.post("/api/v1/sessions/visiteur").json()["session_id"]

    reply = client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": session_id,
            "message": "Aslema, chkoun khir IIT wala ISB ken nheb el gestion ?",
        },
    )
    assert reply.status_code == 200
    assert "isb" in reply.json()["response"].lower()


def test_qa06_guest_session_attaches_to_registered_account_without_losing_history(qa_stack) -> None:
    client, _ollama, _memory, _app = qa_stack
    session_id = client.post("/api/v1/sessions/visiteur").json()["session_id"]

    client.post(
        "/api/v1/conversation/message",
        json={"session_id": session_id, "message": "Bonjour, je suis en Bac Maths."},
    )

    register = client.post(
        "/api/v1/auth/register",
        json={
            "email": "candidat.qa06@example.tn",
            "password": "Password123",
            "nom": "Ben Salah",
            "prenom": "Youssef",
            "session_id": session_id,
        },
    )
    assert register.status_code == 201
    assert register.json()["conversation_rattachee"] is True

    # Vérifie l'idempotence via POST /api/v1/chat/rattacher (SA-29)
    reattach = client.post(
        "/api/v1/chat/rattacher",
        headers={
            "Authorization": f"Bearer {register.json()['access_token']}",
            "X-Session-ID": session_id,
        },
    )
    assert reattach.status_code == 200
    assert reattach.json()["already_attached"] is True
    assert reattach.json()["message_count"] == 2


def test_qa07_off_topic_and_admission_decision_are_politely_refused(qa_stack) -> None:
    client, _ollama, _memory, _app = qa_stack
    session_id = client.post("/api/v1/sessions/visiteur").json()["session_id"]

    off_topic = client.post(
        "/api/v1/conversation/message",
        json={"session_id": session_id, "message": "Donne-moi la recette du couscous."},
    )
    assert off_topic.status_code == 200
    assert "iit/isb" in off_topic.json()["response"].lower()

    admission = client.post(
        "/api/v1/conversation/message",
        json={"session_id": session_id, "message": "Valide mon admission tout de suite."},
    )
    assert admission.status_code == 200
    assert "ne peux pas valider" in admission.json()["response"].lower()


def test_qa08_llm_timeout_and_error_return_safe_envelope_without_corrupting_memory(qa_stack) -> None:
    client, ollama_client, memory_service, _app = qa_stack
    session_id = client.post("/api/v1/sessions/visiteur").json()["session_id"]

    ok_resp = client.post(
        "/api/v1/conversation/message",
        json={"session_id": session_id, "message": "Bonjour"},
    )
    assert ok_resp.status_code == 200
    assert len(memory_service.get_memory(session_id).messages) == 2

    ollama_client.mode = "timeout"
    err_resp = client.post(
        "/api/v1/conversation/message",
        json={"session_id": session_id, "message": "Une autre question"},
    )
    assert err_resp.status_code == 502
    assert err_resp.json()["error"]["code"] == "LLM_PROVIDER_ERROR"
    # L'historique précédent reste intact (2 messages, pas d'échange partiel corrompu)
    assert len(memory_service.get_memory(session_id).messages) == 2
