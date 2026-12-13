from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.conversation_memory.repository import InMemoryMemoryRepository
from app.conversation_memory.router import get_memory_service
from app.conversation_memory.service import TemporaryMemoryService
from app.llm.providers import LLMProvider
from app.llm.router import get_llm_service
from app.llm.service import LLMService
from app.main import app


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


def test_api_answers_catalogue_question_without_waiting_for_llm(client):
    test_client, memory_service, llm_provider = client
    session_id = str(uuid4())

    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": session_id,
            "message": "Je cherche une formation en informatique",
        },
    )

    assert response.status_code == 200
    assert response.json()["session_id"] == session_id
    assert "formations publiées" in response.json()["response"]
    assert "Génie Informatique" in response.json()["response"]
    assert llm_provider.prompts == []

    memory = memory_service.get_memory(session_id)

    assert memory is not None
    assert len(memory.messages) == 2
    assert memory.messages[0].role == "user"
    assert memory.messages[0].content == "Je cherche une formation en informatique"
    assert memory.messages[1].role == "assistant"
    assert memory.messages[1].content == response.json()["response"]


def test_api_multi_turn_context(client):
    test_client, memory_service, llm_provider = client
    session_id = str(uuid4())

    first_response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": session_id,
            "message": "Je traverse une période difficile.",
        },
    )

    second_response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": session_id,
            "message": "Je voudrais ajouter quelques détails personnels.",
        },
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert len(llm_provider.prompts) == 2

    second_prompt = llm_provider.prompts[1]
    assert "Je traverse une période difficile." in second_prompt
    assert "Je voudrais ajouter quelques détails personnels." in second_prompt
    assert "Reponse simulee par le LLM" in second_prompt

    memory = memory_service.get_memory(session_id)
    assert memory is not None
    assert len(memory.messages) == 4


def test_api_accepts_ephemeral_context_without_creating_a_session(client):
    test_client, memory_service, llm_provider = client
    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "message": "Je voudrais ajouter quelques détails personnels.",
            "history": [
                {"role": "user", "content": "Je traverse une période difficile."},
                {"role": "assistant", "content": "Je vous écoute."},
            ],
        },
    )

    assert response.status_code == 200
    assert response.json()["session_id"] is None
    assert len(llm_provider.prompts) == 1
    assert "user : Je traverse une période difficile." in llm_provider.prompts[0]
    assert "assistant : Je vous écoute." in llm_provider.prompts[0]
    assert memory_service.repository._sessions == {}


def test_api_does_not_reuse_mock_echoes_as_assistant_context(client):
    test_client, memory_service, llm_provider = client
    session_id = str(uuid4())
    memory_service.create_session(
        session_id=session_id,
        conversation_id=f"conv_{session_id}",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    memory_service.add_message(session_id, "user", "bonjour")
    memory_service.add_message(
        session_id,
        "assistant",
        "Mock response: Historique de la conversation : user : bonjour",
    )

    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": session_id,
            "message": "Je traverse un moment difficile.",
        },
    )

    assert response.status_code == 200
    assert len(llm_provider.prompts) == 1
    assert "Mock response:" not in llm_provider.prompts[0]
    assert "user : bonjour" in llm_provider.prompts[0]
    assert "user : Je traverse un moment difficile." in llm_provider.prompts[0]


def test_api_adds_only_published_catalogue_entries_for_requested_institution(client):
    test_client, _memory_service, llm_provider = client
    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": str(uuid4()),
            "message": "Quelles formations propose l'IIT ?",
        },
    )

    assert response.status_code == 200
    answer = response.json()["response"]
    assert "formations publiées pour l'IIT" in answer
    assert "Cycle Préparatoire MP" in answer
    assert "Licence nationale en Gestion" not in answer
    assert llm_provider.prompts == []


def test_api_does_not_invent_unpublished_admission_requirements(client):
    test_client, _memory_service, llm_provider = client
    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": str(uuid4()),
            "message": "Quels sont les prérequis d'admission à l'IIT ?",
        },
    )

    assert response.status_code == 200
    assert "ne précise pas les prérequis" in response.json()["response"]
    assert llm_provider.prompts == []


def test_api_asks_for_profile_before_recommending_a_programme(client):
    test_client, _memory_service, llm_provider = client
    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": str(uuid4()),
            "message": "Quelle formation choisir ?",
        },
    )

    assert response.status_code == 200
    assert "bac ou spécialité" in response.json()["response"]
    assert llm_provider.prompts == []


def test_api_suggests_post_licence_levels_after_a_completed_licence(client):
    test_client, _memory_service, llm_provider = client
    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": str(uuid4()),
            "message": "J'ai eu mon diplôme licence",
        },
    )

    assert response.status_code == 200
    answer = response.json()["response"]
    assert "Masters :" in answer
    assert "Cycles ingénieur :" in answer
    assert "Mastère" in answer
    assert "Cycle Ingénieur" in answer
    assert "Licence en Informatique" not in answer
    assert "Licence nationale en Gestion" not in answer
    assert llm_provider.prompts == []


def test_api_filters_post_licence_options_by_speciality(client):
    test_client, _memory_service, llm_provider = client
    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": str(uuid4()),
            "message": "J'ai obtenu une licence en finance",
        },
    )

    assert response.status_code == 200
    answer = response.json()["response"]
    assert "Finance d’Entreprise" in answer
    assert "in Finance" in answer
    assert "Marketing" not in answer
    assert "Licence nationale" not in answer
    assert llm_provider.prompts == []


def test_api_compares_licence_and_preparatory_options_without_listing_every_licence(client):
    test_client, _memory_service, llm_provider = client
    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": str(uuid4()),
            "message": "licence ou prepa",
        },
    )

    assert response.status_code == 200
    answer = response.json()["response"]
    assert "Cycle Préparatoire MP (IIT)" in answer
    assert "6 à IIT" in answer
    assert "12 à ISB" in answer
    assert "Licence en Informatique" not in answer
    assert "quel est votre bac ou votre spécialité" in answer
    assert llm_provider.prompts == []


def test_api_understands_arabizi_comparison_and_uses_mentioned_speciality(client):
    test_client, _memory_service, llm_provider = client
    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": str(uuid4()),
            "message": (
                "Aslema, nheb naamel génie logiciel ama ma naarech ken nemchi "
                "prépa wala licence f IIT."
            ),
        },
    )

    assert response.status_code == 200
    answer = response.json()["response"]
    assert "Cycle Préparatoire MP" in answer
    assert "Licence en Informatique : Génie Logiciel" in answer
    assert "Licence en Informatique : Réseaux" not in answer
    assert "votre moyenne" in answer
    assert llm_provider.prompts == []


def test_api_understands_arabizi_profile_and_recommends_closest_catalogue_entry(client):
    test_client, _memory_service, llm_provider = client
    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": str(uuid4()),
            "message": (
                "Slm, ena 3andi bac info w moyenni 13.8, nheb domaine fih "
                "intelligence artificielle w data science f Sfax. Chnowa tansa7ni ?"
            ),
        },
    )

    assert response.status_code == 200
    answer = response.json()["response"]
    assert "bac informatique" in answer
    assert "13,8/20" in answer
    assert "IA et la data science" in answer
    assert "Licence en Informatique : Big Data et Analyse de Données" in answer
    assert "Cycle Ingénieur en Génie Civil" not in answer
    assert "ne confirme pas les conditions d'admission" in answer
    assert llm_provider.prompts == []


def test_api_understands_arabizi_duration_question_without_inventing_missing_data(client):
    test_client, _memory_service, llm_provider = client
    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": str(uuid4()),
            "message": (
                "Kadeh men 3am el licence f ISB w chnowa les débouchés mte3ha ?"
            ),
        },
    )

    assert response.status_code == 200
    answer = response.json()["response"]
    assert "durée de cette formation n'est pas renseignée" in answer
    assert "débouchés ne sont pas renseignés" in answer
    assert "3 ans" not in answer
    assert llm_provider.prompts == []


def test_api_answers_greeting_and_check_in_without_prompt_echo(client):
    test_client, _memory_service, llm_provider = client
    session_id = str(uuid4())

    greeting = test_client.post(
        "/api/v1/conversation/message",
        json={"session_id": session_id, "message": "bonjour"},
    )
    check_in = test_client.post(
        "/api/v1/conversation/message",
        json={"session_id": session_id, "message": "cv?"},
    )
    arabizi_greeting = test_client.post(
        "/api/v1/conversation/message",
        json={"session_id": session_id, "message": "slm"},
    )

    assert greeting.status_code == check_in.status_code == arabizi_greeting.status_code == 200
    assert greeting.json()["response"].startswith("Bonjour !")
    assert check_in.json()["response"].startswith("Ça va bien")
    assert arabizi_greeting.json()["response"].startswith("Bonjour !")
    assert llm_provider.prompts == []


def test_api_adds_arabizi_interpretation_for_open_ended_llm_questions(client):
    test_client, _memory_service, llm_provider = client
    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": str(uuid4()),
            "message": "Chnowa a7sen wa9t ?",
        },
    )

    assert response.status_code == 200
    assert len(llm_provider.prompts) == 1
    assert "Aide de compréhension Arabizi/code-switching" in llm_provider.prompts[0]
    assert "quelle a7sen wa9t" in llm_provider.prompts[0]


def test_api_sessions_are_isolated(client):
    test_client, memory_service, llm_provider = client
    session_a = str(uuid4())
    session_b = str(uuid4())

    test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": session_a,
            "message": "Je traverse une période difficile.",
        },
    )

    test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": session_b,
            "message": "Je viens de déménager dans une nouvelle ville.",
        },
    )

    assert len(llm_provider.prompts) == 2
    assert "Je traverse une période difficile." in llm_provider.prompts[0]
    assert "Je viens de déménager dans une nouvelle ville." not in llm_provider.prompts[0]
    assert "Je viens de déménager dans une nouvelle ville." in llm_provider.prompts[1]
    assert "Je traverse une période difficile." not in llm_provider.prompts[1]

    memory_a = memory_service.get_memory(session_a)
    memory_b = memory_service.get_memory(session_b)
    assert memory_a is not None and len(memory_a.messages) == 2
    assert memory_b is not None and len(memory_b.messages) == 2


def test_api_rejects_empty_session_id(client):
    test_client, _, _ = client

    response = test_client.post(
        "/api/v1/conversation/message",
        json={"session_id": "", "message": "Bonjour"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_api_rejects_non_uuid_session_id(client):
    test_client, _, _ = client

    response = test_client.post(
        "/api/v1/conversation/message",
        json={"session_id": "not-a-uuid", "message": "Bonjour"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_api_rejects_empty_message(client):
    test_client, _, _ = client

    response = test_client.post(
        "/api/v1/conversation/message",
        json={"session_id": str(uuid4()), "message": ""},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_api_rejects_message_over_4000_characters(client):
    test_client, _, _ = client

    response = test_client.post(
        "/api/v1/conversation/message",
        json={"session_id": str(uuid4()), "message": "A" * 4001},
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
    session_id = str(uuid4())

    try:
        with TestClient(app) as test_client:
            response = test_client.post(
                "/api/v1/conversation/message",
                json={"session_id": session_id, "message": "Quel temps fait-il aujourd'hui ?"},
            )

        assert response.status_code == 502
        assert response.json()["error"]["code"] == "LLM_PROVIDER_ERROR"
        assert memory_service.get_memory(session_id) is None

    finally:
        app.dependency_overrides.clear()


def test_api_answers_tariffs_preinscription_and_thanks_without_waiting_for_llm(client):
    test_client, _memory_service, llm_provider = client
    session_id = str(uuid4())

    tariff_res = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": session_id,
            "message": "Quels sont les tarifs en informatique à l'IIT ?",
        },
    )
    assert tariff_res.status_code == 200
    assert "tarifs officiels" in tariff_res.json()["response"]
    assert "DT" in tariff_res.json()["response"]

    pre_res = test_client.post(
        "/api/v1/conversation/message",
        json={
            "session_id": session_id,
            "message": "Comment faire ma préinscription ?",
        },
    )
    assert pre_res.status_code == 200
    assert "Se préinscrire" in pre_res.json()["response"]

    thanks_res = test_client.post(
        "/api/v1/conversation/message",
        json={"session_id": session_id, "message": "chokran"},
    )
    assert thanks_res.status_code == 200
    assert "Avec plaisir" in thanks_res.json()["response"]
    assert llm_provider.prompts == []


def test_api_limits_llm_history_to_recent_turns(client):
    test_client, _memory_service, llm_provider = client
    history = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"Message {i}"}
        for i in range(12)
    ]

    response = test_client.post(
        "/api/v1/conversation/message",
        json={
            "message": "Quel temps fait-il ?",
            "history": history,
        },
    )
    assert response.status_code == 200
    assert len(llm_provider.prompts) == 1
    assert "Message 0" not in llm_provider.prompts[0]
    assert "Message 11" in llm_provider.prompts[0]
