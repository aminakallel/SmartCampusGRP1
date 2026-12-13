from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.conversation_memory.schemas import MessageSchema, SessionMemorySchema
from app.services.postgres_guest_conversations import (
    PostgresGuestConversationPersistence,
)


class FakeResult:
    def __init__(self, *, rows=None, scalar=None):
        self.rows = rows or []
        self.scalar = scalar

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def scalar_one_or_none(self):
        return self.scalar


class FakeConnection:
    def __init__(self, results):
        self.results = iter(results)
        self.executions = []

    def execute(self, statement, parameters=None):
        self.executions.append((statement, parameters))
        return next(self.results)


class FakeEngine:
    def __init__(self, connection):
        self.connection = connection

    @contextmanager
    def begin(self):
        yield self.connection


def test_get_memory_loads_session_and_messages_with_one_query():
    session_id = uuid4()
    conversation_id = f"conv_{uuid4()}"
    created_at = datetime.now(timezone.utc)
    expires_at = created_at + timedelta(hours=1)
    message_id = uuid4()
    rows = [
        {
            "session_id": session_id,
            "conversation_id": conversation_id,
            "cree_le": created_at,
            "expire_le": expires_at,
            "utilisateur_id": None,
            "rattachee_le": None,
            "informations_temporaires": {},
            "message_id": message_id,
            "message_role": "user",
            "message_content": "Bonjour",
            "message_metadata": {},
            "message_created_at": created_at,
        }
    ]
    connection = FakeConnection([FakeResult(rows=rows)])
    persistence = PostgresGuestConversationPersistence(FakeEngine(connection))

    memory = persistence.get_memory(session_id)

    assert memory is not None
    assert [message.content for message in memory.messages] == ["Bonjour"]
    assert len(connection.executions) == 1


def test_save_batches_all_messages_into_one_insert_execution():
    session_id = uuid4()
    created_at = datetime.now(timezone.utc)
    memory = SessionMemorySchema(
        session_id=session_id,
        conversation_id=f"conv_{uuid4()}",
        created_at=created_at,
        expires_at=created_at + timedelta(hours=1),
        messages=[
            MessageSchema(role="user", content="Bonjour"),
            MessageSchema(role="assistant", content="Bonjour !"),
        ],
    )
    connection = FakeConnection(
        [
            FakeResult(scalar=memory.conversation_id),
            FakeResult(),
            FakeResult(),
        ]
    )
    persistence = PostgresGuestConversationPersistence(FakeEngine(connection))

    persistence.save(memory)

    assert len(connection.executions) == 3
    assert isinstance(connection.executions[1][1], list)
    assert len(connection.executions[1][1]) == 2
