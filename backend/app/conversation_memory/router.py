from functools import lru_cache
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import UUID4

from app.conversation_memory.schemas import (
    MessageCreate,
    SessionMemorySchema,
    TemporaryInfoUpdate,
)
from app.auth.dependencies import get_optional_current_user
from app.auth.models import UserAccount, UserRole
from app.conversation_memory.service import (
    MemorySessionNotFound,
    TemporaryMemoryService,
)


@lru_cache
def get_memory_service() -> TemporaryMemoryService:
    """Provide shared PostgreSQL memory by default or the explicit in-memory mock."""
    from app.api.routes.guest_sessions import get_guest_session_store

    store = get_guest_session_store()
    repository = getattr(store, "memory_repository", None)
    return TemporaryMemoryService(repository=repository)


router = APIRouter(
    prefix="/memory/sessions",
    tags=["Temporary Memory"],
)


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Guest session not found or expired",
    )


def _authorize_memory(memory: SessionMemorySchema, user: UserAccount | None) -> None:
    if memory.account_id is None:
        return
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer authentication is required for an attached conversation",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.role != UserRole.ADMIN and user.id != memory.account_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")


@router.post("/{session_id}/messages", response_model=SessionMemorySchema)
def add_message(
    session_id: UUID4,
    message: MessageCreate,
    service: TemporaryMemoryService = Depends(get_memory_service),
    user: UserAccount | None = Depends(get_optional_current_user),
) -> SessionMemorySchema:
    try:
        memory = service.get_memory(UUID(str(session_id)))
        if memory is None:
            raise _not_found()
        _authorize_memory(memory, user)
        return service.add_message(
            session_id=UUID(str(session_id)),
            role=message.role,
            content=message.content,
            metadata=message.metadata,
        )
    except MemorySessionNotFound as exc:
        raise _not_found() from exc


@router.get("/{session_id}", response_model=SessionMemorySchema)
def get_session_memory(
    session_id: UUID4,
    service: TemporaryMemoryService = Depends(get_memory_service),
    user: UserAccount | None = Depends(get_optional_current_user),
) -> SessionMemorySchema:
    memory = service.get_memory(UUID(str(session_id)))
    if memory is None:
        raise _not_found()
    _authorize_memory(memory, user)
    return memory


@router.patch("/{session_id}/information", response_model=SessionMemorySchema)
def update_session_information(
    session_id: UUID4,
    data: TemporaryInfoUpdate,
    service: TemporaryMemoryService = Depends(get_memory_service),
    user: UserAccount | None = Depends(get_optional_current_user),
) -> SessionMemorySchema:
    try:
        memory = service.get_memory(UUID(str(session_id)))
        if memory is None:
            raise _not_found()
        _authorize_memory(memory, user)
        return service.update_temporary_info(
            session_id=UUID(str(session_id)),
            information=data.information,
        )
    except MemorySessionNotFound as exc:
        raise _not_found() from exc


@router.delete("/{session_id}")
def delete_session(
    session_id: UUID4,
    service: TemporaryMemoryService = Depends(get_memory_service),
    user: UserAccount | None = Depends(get_optional_current_user),
) -> dict[str, str]:
    memory = service.get_memory(UUID(str(session_id)))
    if memory is None:
        raise _not_found()
    _authorize_memory(memory, user)
    service.delete_session(UUID(str(session_id)))
    return {"message": "Session memory deleted successfully"}
