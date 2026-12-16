import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.conversation.service import ConversationService
from app.catalogue_consultation.schemas import Programme
from app.catalogue_consultation.repository import MockCatalogueRepository
from app.conversation_memory.schemas import (
    MessageSchema,
    SessionMemorySchema,
)
from app.rag.rag_chain import RAGChain
from app.rag.schemas import (
    DocumentPassageProvenance,
    RAGPassage,
    WebPassageProvenance,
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


class FakeRAGSearcher:
    def __init__(self, passages):
        self.passages = passages
        self.requests = []

    def search_rag(self, request):
        self.requests.append(request)
        return self.passages


def _document_passage():
    return RAGPassage(
        chunk_id="document-chunk-1",
        chunk_index=0,
        text="Les conditions sont précisées dans le document officiel.",
        score=0.91,
        source=DocumentPassageProvenance(
            kind="document",
            document_id=uuid4(),
            document_version=2,
            page_start=3,
            page_end=3,
            section="Admission",
        ),
        metadata={"category": "admission"},
    )


def _web_passage(institution):
    domain = f"{institution.lower()}.example"
    return RAGPassage(
        chunk_id=f"{institution.lower()}-web-chunk",
        chunk_index=1,
        text=f"Informations officielles de {institution}.",
        score=0.89,
        source=WebPassageProvenance(
            kind="web",
            source_id=uuid4(),
            source_version=3,
            institution=institution,
            domain=domain,
            canonical_url=f"https://{domain}/admissions",
            title=f"Admissions {institution}",
            section="Admission",
        ),
        metadata={"language": "fr"},
    )


def _service_with_rag(passages, *, catalogue_repository=None):
    memory = FakeMemory()
    llm = FakeLLMService()
    rag_chain = RAGChain(FakeRAGSearcher(passages), llm)
    service = ConversationService(
        memory_service=memory,
        llm_service=llm,
        catalogue_repository=catalogue_repository,
        rag_chain=rag_chain,
    )
    return service, memory, llm, rag_chain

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


@pytest.mark.parametrize(
    "passages, expected_source",
    [
        ([_document_passage()], '"kind": "document"'),
        ([_web_passage("IIT")], '"institution": "IIT"'),
        ([_web_passage("ISB")], '"institution": "ISB"'),
        (
            [_document_passage(), _web_passage("IIT"), _web_passage("ISB")],
            '"canonical_url": "https://iit.example/admissions"',
        ),
    ],
)
def test_message_uses_rag_for_document_and_web_passages(passages, expected_source):
    service, memory, llm, rag_chain = _service_with_rag(passages)
    session_id = str(uuid4())

    result = asyncio.run(
        service.send_message(session_id, "Quels sont les critères d'admission ?")
    )

    assert result.response == llm.response
    assert expected_source in llm.prompts[0]
    assert len(rag_chain.search_service.requests) == 1
    assert len(memory.get_memory(session_id).messages) == 2


def test_message_without_relevant_passages_returns_explicit_no_source_response():
    service, memory, llm, rag_chain = _service_with_rag([])
    session_id = str(uuid4())

    result = asyncio.run(service.send_message(session_id, "Question sans réponse ?"))

    assert "pas trouvé de passage pertinent" in result.response
    assert llm.prompts == []
    assert len(rag_chain.search_service.requests) == 1
    assert len(memory.get_memory(session_id).messages) == 2


def test_direct_response_skips_rag_and_llm():
    service, _memory, llm, rag_chain = _service_with_rag([])

    result = asyncio.run(service.send_message(None, "bonjour"))

    assert result.response.startswith("Bonjour !")
    assert rag_chain.search_service.requests == []
    assert llm.prompts == []


def test_catalogue_response_skips_rag_and_llm():
    service, _memory, llm, rag_chain = _service_with_rag(
        [], catalogue_repository=MockCatalogueRepository()
    )

    result = asyncio.run(
        service.send_message(None, "Je cherche une formation en informatique")
    )

    assert "formations publiées" in result.response
    assert rag_chain.search_service.requests == []
    assert llm.prompts == []


def test_open_ended_rag_prompt_retains_matching_catalogue_context():
    class Catalogue:
        def find_all(self, _institution, _level, _query):
            return [
                Programme(
                    id="genie-logiciel",
                    slug="genie-logiciel",
                    nom="Génie Logiciel",
                    etablissement="IIT",
                    niveau="Ingénierie",
                    duree="3 ans",
                    description="Formation en développement logiciel.",
                    motsCles=["logiciel", "informatique"],
                    lien="https://iit.example/genie-logiciel",
                )
            ]

        def find_by_slug(self, _slug):
            return None

    service, _memory, llm, rag_chain = _service_with_rag(
        [_document_passage()], catalogue_repository=Catalogue()
    )

    result = asyncio.run(service.send_message(None, "Parle-moi de Génie Logiciel"))

    assert result.response == llm.response
    assert "Catalogue publié" in llm.prompts[0]
    assert "https://iit.example/genie-logiciel" in llm.prompts[0]
    assert len(rag_chain.search_service.requests) == 1


def test_rag_prompt_keeps_conversation_history():
    service, _memory, llm, _rag_chain = _service_with_rag([_web_passage("ISB")])
    session_id = str(uuid4())

    asyncio.run(service.send_message(session_id, "Je m'intéresse à l'ISB."))
    asyncio.run(service.send_message(session_id, "Et pour l'admission ?"))

    second_prompt = llm.prompts[1]
    assert "Je m'intéresse à l'ISB." in second_prompt
    assert "Réponse simulée par le LLM" in second_prompt
    assert "Et pour l'admission ?" in second_prompt
