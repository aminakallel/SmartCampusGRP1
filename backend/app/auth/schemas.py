"""Pydantic schemas for SA-28 authentication and admin access endpoints."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.passwords import validate_password

RoleUtilisateur = Literal["candidat", "admin"]
LangueEchange = Literal["fr", "tunisien", "arabizi"]


def _normalize_email(value: str) -> str:
    cleaned = value.strip().lower()
    if "@" not in cleaned or cleaned.startswith("@") or cleaned.endswith("@"):
        raise ValueError("Adresse e-mail invalide")
    local, _, domain = cleaned.partition("@")
    if not local or "." not in domain or domain.startswith(".") or domain.endswith("."):
        raise ValueError("Adresse e-mail invalide")
    return cleaned


def _clean_name(value: str) -> str:
    cleaned = value.strip()
    if not 2 <= len(cleaned) <= 100:
        raise ValueError("Doit contenir entre 2 et 100 caractères")
    return cleaned


class UserPublic(BaseModel):
    """Public representation of an authenticated user (never includes password hash)."""

    id: str
    nom: str
    prenom: str
    email: str
    role: RoleUtilisateur
    langue_preferee: LangueEchange = "fr"
    est_actif: bool = True


class LoginRequest(BaseModel):
    """Email + password credentials for user or admin login."""

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _normalize_email(value)


class RegisterRequest(BaseModel):
    """Public candidate registration payload (role is always 'candidat')."""

    nom: str
    prenom: str
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=12, max_length=1024)
    langue_preferee: LangueEchange = "fr"
    session_id: UUID | None = None

    @field_validator("nom", "prenom")
    @classmethod
    def validate_names(cls, value: str) -> str:
        return _clean_name(value)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _normalize_email(value)


class ForgotPasswordRequest(BaseModel):
    """Request to initiate a password reset email."""

    email: str = Field(min_length=3, max_length=255)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _normalize_email(value)


class ForgotPasswordResponse(BaseModel):
    """Generic response that avoids disclosing whether an email exists in production."""

    message: str
    dev_reset_url: str | None = None


class ResetPasswordRequest(BaseModel):
    """Complete a password reset using the emailed token."""

    token: str = Field(min_length=16, max_length=512)
    new_password: str = Field(min_length=12, max_length=1024)


class ChangePasswordRequest(BaseModel):
    """Change the authenticated user's password."""

    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        validate_password(value)
        return value


class MessageResponse(BaseModel):
    """Simple confirmation message envelope."""

    message: str


class TokenResponse(BaseModel):
    """Bearer JWT response returned by login and register endpoints."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserPublic
    conversation_rattachee: bool = False


class AdminOverviewResponse(BaseModel):
    """Summary returned to verified administrators."""

    admin: UserPublic
    store: Literal["postgres", "memory"]
    total_users: int
    total_admins: int
    total_candidates: int
