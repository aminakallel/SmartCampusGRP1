"""Reusable Argon2id password hashing and verification helpers."""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_PASSWORD_HASHER = PasswordHasher()
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_UTF8_BYTES = 1024


def validate_password(password: str) -> None:
    """Reject empty/weak bootstrap secrets and unreasonable input sizes.

    Whitespace is preserved as part of the password; only an all-whitespace
    value is rejected. No composition rules are imposed.
    """
    if not isinstance(password, str):
        raise ValueError("Password must be text")
    if len(password) < MIN_PASSWORD_LENGTH or not password.strip():
        raise ValueError("Password must be at least 12 characters and not all whitespace")
    if len(password.encode("utf-8")) > MAX_PASSWORD_UTF8_BYTES:
        raise ValueError("Password is too long")


def hash_password(password: str) -> str:
    """Return an encoded Argon2id hash using argon2-cffi's safe defaults."""
    validate_password(password)
    return _PASSWORD_HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a password without leaking malformed-hash or mismatch details."""
    if not isinstance(password_hash, str) or not isinstance(password, str):
        return False
    try:
        return bool(_PASSWORD_HASHER.verify(password_hash, password))
    except (VerifyMismatchError, VerificationError, InvalidHashError, TypeError):
        return False
