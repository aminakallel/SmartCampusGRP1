"""Guest-session endpoints using UUID v4 session identifiers."""

from datetime import datetime, timedelta
from os import environ
from functools import lru_cache
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel

from app.conversation_memory.router import get_memory_service
from app.conversation_memory.service import TemporaryMemoryService
from app.services.guest_sessions import (
    InMemoryGuestSessionStore,
    GuestSession,
)
from app.services.postgres_guest_conversations import (
    PostgresGuestConversationPersistence,
    PostgresGuestSessionStore,
)
from app.db.database import engine


def _build_default_store() -> InMemoryGuestSessionStore:
    raw_ttl = environ.get("GUEST_SESSION_TTL_SECONDS")
    if raw_ttl is None:
        return InMemoryGuestSessionStore()
    try:
        ttl_seconds = int(raw_ttl)
    except ValueError as exc:
        raise RuntimeError("GUEST_SESSION_TTL_SECONDS must be an integer") from exc
    if ttl_seconds <= 0:
        raise RuntimeError("GUEST_SESSION_TTL_SECONDS must be positive")
    return InMemoryGuestSessionStore(ttl=timedelta(seconds=ttl_seconds))


router = APIRouter(prefix="/api/v1/sessions/visiteur", tags=["sessions visiteur"])


class GuestSessionResponse(BaseModel):
    session_id: UUID
    conversation_id: str
    created_at: datetime
    expires_at: datetime


@lru_cache
def get_guest_session_store():
    """Use PostgreSQL by default; keep process-local storage as an explicit mock mode."""
    if environ.get("SESSION_STORAGE_USE_IN_MEMORY", "").lower() == "true":
        return _build_default_store()
    return PostgresGuestSessionStore(
        PostgresGuestConversationPersistence(engine, ttl=_session_ttl())
    )


def _session_ttl() -> timedelta:
    raw_ttl = environ.get("GUEST_SESSION_TTL_SECONDS")
    if raw_ttl is None:
        return timedelta(hours=24)
    try:
        ttl_seconds = int(raw_ttl)
    except ValueError as exc:
        raise RuntimeError("GUEST_SESSION_TTL_SECONDS must be an integer") from exc
    if ttl_seconds <= 0:
        raise RuntimeError("GUEST_SESSION_TTL_SECONDS must be positive")
    return timedelta(seconds=ttl_seconds)


def _response(session: GuestSession) -> GuestSessionResponse:
    return GuestSessionResponse(
        session_id=session.session_id,
        conversation_id=session.conversation_id,
        created_at=session.created_at,
        expires_at=session.expires_at,
    )


def _require_v4(session_id: UUID) -> UUID:
    if session_id.version != 4:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="X-Session-ID must be a UUID v4",
        )
    return session_id


@router.post("", response_model=GuestSessionResponse, status_code=status.HTTP_201_CREATED)
def create_guest_session(
    store: InMemoryGuestSessionStore = Depends(get_guest_session_store),
    memory_service: TemporaryMemoryService = Depends(get_memory_service),
) -> GuestSessionResponse:
    session = store.create()
    try:
        memory_service.create_session(
            session_id=session.session_id,
            conversation_id=session.conversation_id,
            created_at=session.created_at,
            expires_at=session.expires_at,
        )
    except Exception:
        store.expire(session.session_id)
        raise
    return _response(session)


@router.get("", response_model=GuestSessionResponse)
def read_guest_session(
    x_session_id: UUID = Header(..., alias="X-Session-ID"),
    store: InMemoryGuestSessionStore = Depends(get_guest_session_store),
    memory_service: TemporaryMemoryService = Depends(get_memory_service),
) -> GuestSessionResponse:
    session_id = _require_v4(x_session_id)
    session = store.read(session_id)
    if session is None:
        memory_service.delete_session(session_id)
        raise HTTPException(status_code=404, detail="Guest session not found or expired")
    return _response(session)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def expire_guest_session(
    x_session_id: UUID = Header(..., alias="X-Session-ID"),
    store: InMemoryGuestSessionStore = Depends(get_guest_session_store),
    memory_service: TemporaryMemoryService = Depends(get_memory_service),
) -> Response:
    session_id = _require_v4(x_session_id)
    if not store.expire(session_id):
        memory_service.delete_session(session_id)
        raise HTTPException(status_code=404, detail="Guest session not found or expired")
    memory_service.delete_session(session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
