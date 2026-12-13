"""Unit tests for the reusable Argon2id password component."""

import pytest

from app.core.passwords import hash_password, validate_password, verify_password


TEST_ONLY_SECRET = "unit-test-only-secret-2026"


def test_hash_password_uses_argon2id_and_verifies_only_matching_secret():
    encoded = hash_password(TEST_ONLY_SECRET)

    assert encoded.startswith("$argon2id$")
    assert len(encoded) < 255  # SA-17 mot_de_passe_hash column capacity
    assert verify_password(encoded, TEST_ONLY_SECRET) is True
    assert verify_password(encoded, "another-test-only-secret") is False


@pytest.mark.parametrize("invalid", ["", "            ", "short"])
def test_password_validation_rejects_missing_or_weak_secrets(invalid):
    with pytest.raises(ValueError):
        validate_password(invalid)


def test_password_validation_rejects_unreasonable_size():
    with pytest.raises(ValueError):
        validate_password("x" * 1025)


def test_password_verification_fails_closed_for_malformed_hash():
    assert verify_password("not-an-argon2-hash", TEST_ONLY_SECRET) is False
