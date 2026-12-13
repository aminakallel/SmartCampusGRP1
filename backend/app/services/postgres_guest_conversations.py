"""PostgreSQL persistence for visitor sessions, conversation memory and SA-29."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import Engine, text

from app.conversation_memory.schemas import MessageSchema, SessionMemorySchema
from app.services.guest_sessions import GuestSession, GuestSessionOwnershipConflict


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must be timezone-aware")
    return value.astimezone(timezone.utc)


class PostgresGuestConversationPersistence:
    """Shared transaction boundary for session, messages and account attachment."""

    def __init__(
        self,
        engine: Engine,
        ttl: timedelta = timedelta(hours=24),
        clock=None,
        max_messages: int = 20,
    ) -> None:
        if ttl.total_seconds() <= 0:
            raise ValueError("Session TTL must be positive")
        if max_messages <= 0:
            raise ValueError("max_messages must be positive")
        self.engine = engine
        self.ttl = ttl
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.max_messages = max_messages

    def create(self) -> GuestSession:
        now = _utc(self.clock())
        session_id = uuid4()
        conversation_id = f"conv_{uuid4()}"
        expires_at = now + self.ttl
        with self.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO public.session_visiteur(session_id, cree_le, expire_le)
                VALUES (:session_id, :created_at, :expires_at)
            """), {"session_id": session_id, "created_at": now, "expires_at": expires_at})
            connection.execute(text("""
                INSERT INTO public.conversations(
                    conversation_id, session_id, cree_le, expire_le
                ) VALUES (:conversation_id, :session_id, :created_at, :expires_at)
            """), {
                "conversation_id": conversation_id,
                "session_id": session_id,
                "created_at": now,
                "expires_at": expires_at,
            })
        return GuestSession(session_id, conversation_id, now, expires_at)

    def read_session(self, session_id: UUID) -> GuestSession | None:
        now = _utc(self.clock())
        with self.engine.begin() as connection:
            row = connection.execute(text("""
                SELECT s.session_id, c.conversation_id, s.cree_le, s.expire_le,
                       s.utilisateur_id, s.rattachee_le
                  FROM public.session_visiteur AS s
                  JOIN public.conversations AS c ON c.session_id = s.session_id
                 WHERE s.session_id = :session_id
            """), {"session_id": session_id}).mappings().one_or_none()
            if row is None:
                return None
            if row["utilisateur_id"] is None and row["expire_le"] <= now:
                connection.execute(text(
                    "DELETE FROM public.session_visiteur WHERE session_id = :session_id"
                ), {"session_id": session_id})
                return None
            return GuestSession(
                session_id=row["session_id"],
                conversation_id=row["conversation_id"],
                created_at=row["cree_le"],
                expires_at=row["expire_le"],
                account_id=row["utilisateur_id"],
                attached_at=row["rattachee_le"],
            )

    def expire(self, session_id: UUID) -> bool:
        now = _utc(self.clock())
        with self.engine.begin() as connection:
            result = connection.execute(text("""
                DELETE FROM public.session_visiteur
                 WHERE session_id = :session_id
                   AND utilisateur_id IS NULL
                   AND expire_le > :now
            """), {"session_id": session_id, "now": now})
        return result.rowcount == 1

    def attach_session(self, session_id: UUID, account_id: UUID) -> GuestSession:
        now = _utc(self.clock())
        with self.engine.begin() as connection:
            row = connection.execute(text("""
                SELECT s.session_id, c.conversation_id, s.cree_le, s.expire_le,
                       s.utilisateur_id, s.rattachee_le,
                       c.utilisateur_id AS conversation_user_id,
                       c.rattachee_le AS conversation_attached_at
                  FROM public.session_visiteur AS s
                  JOIN public.conversations AS c ON c.session_id = s.session_id
                 WHERE s.session_id = :session_id
                 FOR UPDATE OF s, c
            """), {"session_id": session_id}).mappings().one_or_none()
            if row is None or (
                row["utilisateur_id"] is None and row["expire_le"] <= now
            ):
                raise LookupError("Guest session not found or expired")
            current = row["utilisateur_id"]
            conversation_user = row["conversation_user_id"]
            if current is not None and current != account_id:
                raise GuestSessionOwnershipConflict("Guest session belongs to another account")
            if conversation_user is not None and conversation_user != account_id:
                raise GuestSessionOwnershipConflict("Conversation belongs to another account")
            attached_at = row["rattachee_le"] or row["conversation_attached_at"] or now
            if current is not None and conversation_user is not None:
                if row["rattachee_le"] != row["conversation_attached_at"]:
                    raise ValueError("Session and conversation attachment timestamps differ")
            connection.execute(text("""
                UPDATE public.session_visiteur
                   SET utilisateur_id = :account_id, rattachee_le = :attached_at
                 WHERE session_id = :session_id
            """), {"account_id": account_id, "attached_at": attached_at, "session_id": session_id})
            connection.execute(text("""
                UPDATE public.conversations
                   SET utilisateur_id = :account_id, rattachee_le = :attached_at,
                       modifie_le = :attached_at
                 WHERE session_id = :session_id
            """), {"account_id": account_id, "attached_at": attached_at, "session_id": session_id})
            return GuestSession(
                session_id=row["session_id"],
                conversation_id=row["conversation_id"],
                created_at=row["cree_le"],
                expires_at=row["expire_le"],
                account_id=account_id,
                attached_at=attached_at,
            )

    def rollback_attachment(self, session_id: UUID, account_id: UUID) -> bool:
        with self.engine.begin() as connection:
            connection.execute(text("""
                UPDATE public.session_visiteur
                   SET utilisateur_id = NULL, rattachee_le = NULL
                 WHERE session_id = :session_id AND utilisateur_id = :account_id
            """), {"session_id": session_id, "account_id": account_id})
            result = connection.execute(text("""
                UPDATE public.conversations
                   SET utilisateur_id = NULL, rattachee_le = NULL
                 WHERE session_id = :session_id AND utilisateur_id = :account_id
            """), {"session_id": session_id, "account_id": account_id})
        return result.rowcount == 1

    def save(self, memory: SessionMemorySchema) -> None:
        with self.engine.begin() as connection:
            row = connection.execute(text("""
                UPDATE public.conversations
                   SET informations_temporaires = CAST(:information AS jsonb),
                       modifie_le = now()
                 WHERE session_id = :session_id
                RETURNING conversation_id
            """), {
                "information": json.dumps(memory.temporary_info, ensure_ascii=False),
                "session_id": memory.session_id,
            }).scalar_one_or_none()
            if row is None:
                return
            message_rows = [
                {
                    "id": message.id,
                    "conversation_id": row,
                    "role": message.role,
                    "content": message.content,
                    "metadata": json.dumps(message.metadata, ensure_ascii=False),
                    "created_at": message.timestamp,
                }
                for message in memory.messages
            ]
            if message_rows:
                connection.execute(text("""
                    INSERT INTO public.messages_conversation
                        (id, conversation_id, role, contenu, metadata, cree_le)
                    VALUES (
                        :id, :conversation_id, :role, :content,
                        CAST(:metadata AS jsonb), :created_at
                    ) ON CONFLICT (id) DO NOTHING
                """), message_rows)
            connection.execute(text("""
                DELETE FROM public.messages_conversation
                 WHERE conversation_id = :conversation_id
                   AND id NOT IN (
                       SELECT id FROM public.messages_conversation
                        WHERE conversation_id = :conversation_id
                        ORDER BY ordre DESC LIMIT :max_messages
                   )
            """), {"conversation_id": row, "max_messages": self.max_messages})

    def get_memory(self, session_id: UUID | str) -> SessionMemorySchema | None:
        session_uuid = UUID(str(session_id))
        with self.engine.begin() as connection:
            rows = connection.execute(text("""
                SELECT s.session_id, c.conversation_id, s.cree_le, s.expire_le,
                       s.utilisateur_id, s.rattachee_le, c.informations_temporaires,
                       m.id AS message_id, m.role AS message_role,
                       m.contenu AS message_content, m.metadata AS message_metadata,
                       m.cree_le AS message_created_at
                  FROM public.session_visiteur AS s
                  JOIN public.conversations AS c ON c.session_id = s.session_id
                  LEFT JOIN public.messages_conversation AS m
                    ON m.conversation_id = c.conversation_id
                 WHERE s.session_id = :session_id
                 ORDER BY m.ordre
            """), {"session_id": session_uuid}).mappings().all()
            if not rows:
                return None
        row = rows[0]
        return SessionMemorySchema(
            session_id=row["session_id"],
            conversation_id=row["conversation_id"],
            messages=[MessageSchema(
                id=message["message_id"],
                role=message["message_role"],
                content=message["message_content"],
                metadata=message["message_metadata"],
                timestamp=message["message_created_at"],
            ) for message in rows if message["message_id"] is not None],
            temporary_info=row["informations_temporaires"],
            created_at=row["cree_le"],
            expires_at=row["expire_le"],
            account_id=row["utilisateur_id"],
            attached_at=row["rattachee_le"],
        )

    def delete_memory(self, session_id: UUID | str) -> bool:
        with self.engine.begin() as connection:
            connection.execute(text("""
                DELETE FROM public.messages_conversation
                 WHERE conversation_id = (
                     SELECT conversation_id FROM public.conversations
                      WHERE session_id = :session_id
                 )
            """), {"session_id": UUID(str(session_id))})
            result = connection.execute(text("""
                UPDATE public.conversations SET informations_temporaires = '{}'::jsonb
                 WHERE session_id = :session_id
            """), {"session_id": UUID(str(session_id))})
        return result.rowcount == 1

    def clear_memory(self) -> None:
        with self.engine.begin() as connection:
            connection.execute(text("DELETE FROM public.messages_conversation"))
            connection.execute(text(
                "UPDATE public.conversations SET informations_temporaires = '{}'::jsonb"
            ))


class PostgresGuestSessionStore:
    """The SA-25 store adapter sharing one DB with SA-26/SA-29 history."""

    def __init__(self, persistence: PostgresGuestConversationPersistence) -> None:
        self.persistence = persistence
        self.memory_repository = PostgresMemoryRepository(persistence)

    def create(self) -> GuestSession:
        return self.persistence.create()

    def read(self, session_id: UUID) -> GuestSession | None:
        return self.persistence.read_session(session_id)

    def expire(self, session_id: UUID) -> bool:
        return self.persistence.expire(session_id)

    def attach_account(self, session_id: UUID, account_id: UUID) -> GuestSession:
        return self.persistence.attach_session(session_id, account_id)

    def rollback_account_attachment(self, session_id: UUID, account_id: UUID) -> bool:
        return self.persistence.rollback_attachment(session_id, account_id)

    def purge_expired(self) -> int:
        now = _utc(self.persistence.clock())
        with self.persistence.engine.begin() as connection:
            result = connection.execute(text("""
                DELETE FROM public.session_visiteur
                 WHERE utilisateur_id IS NULL AND expire_le <= :now
            """), {"now": now})
        return result.rowcount


class PostgresMemoryRepository:
    """Repository adapter for the existing temporary-memory service contract."""

    def __init__(self, persistence: PostgresGuestConversationPersistence) -> None:
        self.persistence = persistence

    def save(self, memory: SessionMemorySchema) -> None:
        self.persistence.save(memory)

    def get(self, session_id: UUID | str) -> SessionMemorySchema | None:
        return self.persistence.get_memory(session_id)

    def delete(self, session_id: UUID | str) -> bool:
        return self.persistence.delete_memory(session_id)

    def clear(self) -> None:
        self.persistence.clear_memory()
