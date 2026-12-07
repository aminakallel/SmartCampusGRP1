"""FastAPI authentication and role-enforcement dependencies."""

from __future__ import annotations

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.schemas import UserPublic
from app.auth.security import decode_access_token
from app.auth.store import AuthStore, get_user_store
from app.core.config import Settings, get_settings

_bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    store: AuthStore = Depends(get_user_store),
    settings: Settings = Depends(get_settings),
) -> UserPublic:
    """Validate the Bearer JWT and return the active authenticated user."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(credentials.credentials, settings=settings)
    user = store.get_user_by_id(str(payload["sub"]))
    if user is None or not user.est_actif:
        raise HTTPException(
            status_code=401,
            detail="Invalid or inactive user session",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_admin(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
    """Restrict access to verified administrator accounts."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Administrator privileges required",
        )
    return current_user
