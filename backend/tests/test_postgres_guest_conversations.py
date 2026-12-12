"""Optional SA-29 PostgreSQL integration test for an explicitly disposable DB."""

from __future__ import annotations

import os

import pytest

from tests.postgres_target import validate_test_database_url

_RAW_DATABASE_URL = os.getenv("TEST_SA29_DATABASE_URL", "").strip()
DATABASE_URL = (
    validate_test_database_url(_RAW_DATABASE_URL)
    if _RAW_DATABASE_URL
    else None
)
pytestmark = pytest.mark.skipif(
    DATABASE_URL is None,
    reason="Set TEST_SA29_DATABASE_URL to the isolated 127.0.0.1:55433/smartcampus_test database",
)

from uuid import UUID

from sqlalchemy import create_engine, text

from app.conversation_memory.service import TemporaryMemoryService
from app.services.conversation_attachment import (
    ConversationAttachmentService,
    GuestContextAlreadyClaimed,
    PostgresConversationAttachmentRepository,
)
from app.services.postgres_guest_conversations import (
    PostgresGuestConversationPersistence,
    PostgresGuestSessionStore,
)
from scripts.migrate import apply_migrations

def _create_user(engine, suffix: str) -> UUID:
    with engine.begin() as connection:
        return connection.execute(text("""
            INSERT INTO public.utilisateur
                (nom, prenom, email, mot_de_passe_hash, role, langue_preferee)
            VALUES ('Test', 'SA29', :email, 'test-only-not-a-real-hash', 'candidat', 'fr')
            RETURNING id
        """), {"email": f"sa29-{suffix}@example.test"}).scalar_one()


def test_postgres_sa29_survives_new_repository_and_prevents_takeover():
    """Persist a visitor flow, attach it, and verify from fresh adapters."""
    assert DATABASE_URL is not None
    apply_migrations(database_url=DATABASE_URL)
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    session_id = None
    user_ids: list[UUID] = []
    try:
        persistence = PostgresGuestConversationPersistence(engine)
        store = PostgresGuestSessionStore(persistence)
        memory = TemporaryMemoryService(repository=store.memory_repository)
        session = store.create()
        session_id = session.session_id
        memory.create_session(
            session_id=session.session_id,
            conversation_id=session.conversation_id,
            created_at=session.created_at,
            expires_at=session.expires_at,
        )
        memory.add_message(session_id, "user", "Je cherche une formation.")
        memory.add_message(session_id, "assistant", "Quel est votre niveau ?")

        owner_id = _create_user(engine, "owner")
        other_id = _create_user(engine, "other")
        user_ids.extend((owner_id, other_id))

        # A fresh persistence/repository pair proves that the history is durable,
        # not merely retained by the original Python service objects.
        restarted = PostgresGuestConversationPersistence(engine)
        before = restarted.get_memory(session_id)
        assert before is not None
        assert [message.content for message in before.messages] == [
            "Je cherche une formation.",
            "Quel est votre niveau ?",
        ]

        attachment = ConversationAttachmentService(
            PostgresConversationAttachmentRepository(restarted)
        )
        attached = attachment.attach(session_id, owner_id)
        assert attached.account_id == owner_id
        assert attached.conversation_id == session.conversation_id
        assert len(attached.messages) == 2

        persisted = PostgresGuestConversationPersistence(engine).get_memory(session_id)
        assert persisted is not None
        assert persisted.account_id == owner_id
        assert persisted.attached_at == attached.attached_at
        assert [message.content for message in persisted.messages] == [
            "Je cherche une formation.",
            "Quel est votre niveau ?",
        ]

        repeated = attachment.attach(session_id, owner_id)
        assert repeated.already_attached is True
        assert repeated.attached_at == attached.attached_at
        with pytest.raises(GuestContextAlreadyClaimed):
            attachment.attach(session_id, other_id)
    finally:
        with engine.begin() as connection:
            if session_id is not None:
                connection.execute(text(
                    "DELETE FROM public.session_visiteur WHERE session_id = :session_id"
                ), {"session_id": session_id})
            for user_id in user_ids:
                connection.execute(text(
                    "DELETE FROM public.utilisateur WHERE id = :user_id"
                ), {"user_id": user_id})
        engine.dispose()
