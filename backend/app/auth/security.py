"""JWT token creation and verification helpers."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import HTTPException

from app.auth.schemas import UserPublic
from app.core.config import Settings, get_settings

_LOGGER = logging.getLogger(__name__)
_DEV_EPHEMERAL_SECRET: str | None = None


def _resolve_jwt_secret(settings: Settings) -> str:
    global _DEV_EPHEMERAL_SECRET
    if settings.jwt_secret_key:
        return settings.jwt_secret_key
    if settings.environment.lower() == "development":
        if _DEV_EPHEMERAL_SECRET is None:
            _DEV_EPHEMERAL_SECRET = secrets.token_urlsafe(48)
            _LOGGER.warning(
                "JWT_SECRET_KEY is unset; using an ephemeral development secret for this process."
            )
        return _DEV_EPHEMERAL_SECRET
    raise HTTPException(
        status_code=503,
        detail="Authentication service is not configured",
    )


def create_access_token(user: UserPublic, settings: Settings | None = None) -> str:
    """Create a signed JWT access token for an authenticated user."""
    cfg = settings or get_settings()
    secret = _resolve_jwt_secret(cfg)
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.id,
        "email": user.email,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=cfg.access_token_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=cfg.jwt_algorithm)


def decode_access_token(token: str, settings: Settings | None = None) -> dict:
    """Decode and validate a Bearer JWT access token."""
    cfg = settings or get_settings()
    secret = _resolve_jwt_secret(cfg)
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[cfg.jwt_algorithm],
            options={"require": ["sub", "exp", "role"]},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    return payload
