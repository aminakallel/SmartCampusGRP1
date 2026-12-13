"""Database-independent tests for the SA-18 demonstration admin seed."""

from copy import deepcopy
from uuid import uuid4

import pytest

from app.core.passwords import hash_password, verify_password
from scripts import seed_admin_demo as seed_module
from scripts.seed_admin_demo import (
    AdminIdentity,
    SeedConflict,
    seed_demo_admin,
)


TEST_ONLY_SECRET = "unit-test-only-admin-secret-2026"


class FakeResult:
    def __init__(self, scalar=None, rows=None):
        self.scalar = scalar
        self.rows = rows or []

    def scalar_one_or_none(self):
        return self.scalar

    def mappings(self):
        return self

    def all(self):
        return self.rows


class FakeUserConnection:
    def __init__(self):
        self.rows = []
        self.statements = []

    def execute(self, statement, params=None):
        sql = str(statement)
        params = params or {}
        self.statements.append(sql)
        if "pg_advisory_xact_lock" in sql:
            return FakeResult()
        if "FROM public.utilisateur" in sql:
            rows = [
                row for row in self.rows
                if row["id"] == params["id"]
                or row["email"].casefold() == params["email"].casefold()
            ]
            return FakeResult(rows=deepcopy(rows))
        if sql.startswith("INSERT INTO public.utilisateur"):
            row = dict(params)
            row["role"] = "admin"
            row["id"] = params["id"]
            self.rows.append(row)
            return FakeResult(row["id"])
        raise AssertionError(f"Unexpected SQL in fake user repository: {sql}")


def _identity():
    suffix = uuid4().hex
    return AdminIdentity(
        id=uuid4(),
        nom="Administrateur",
        prenom="Test",
        email=f"admin-{suffix}@example.invalid",
    )


def test_admin_seed_is_idempotent_and_never_replaces_existing_hash():
    connection = FakeUserConnection()
    identity = _identity()

    first = seed_demo_admin(connection, TEST_ONLY_SECRET, identity)
    original_hash = connection.rows[0]["mot_de_passe_hash"]
    second = seed_demo_admin(connection, TEST_ONLY_SECRET, identity)

    assert (first.inserted, first.reused) == (True, False)
    assert (second.inserted, second.reused) == (False, True)
    assert len(connection.rows) == 1
    assert connection.rows[0]["role"] == "admin"
    assert connection.rows[0]["mot_de_passe_hash"] == original_hash
    assert verify_password(original_hash, TEST_ONLY_SECRET)
    assert all("profil_candidat" not in sql for sql in connection.statements)


@pytest.mark.parametrize("conflict", ["candidate-role", "wrong-id", "wrong-email"])
def test_admin_seed_refuses_identity_or_role_conflicts_without_modification(conflict):
    connection = FakeUserConnection()
    identity = _identity()
    row = {
        "id": identity.id,
        "nom": identity.nom,
        "prenom": identity.prenom,
        "email": identity.email,
        "mot_de_passe_hash": hash_password(TEST_ONLY_SECRET),
        "role": "admin",
        "langue_preferee": identity.langue_preferee,
        "est_actif": identity.est_actif,
    }
    if conflict == "candidate-role":
        row["role"] = "candidat"
    elif conflict == "wrong-id":
        row["id"] = uuid4()
    else:
        row["email"] = f"other-{uuid4().hex}@example.invalid"
    connection.rows.append(row)
    before = deepcopy(connection.rows)

    with pytest.raises(SeedConflict):
        seed_demo_admin(connection, TEST_ONLY_SECRET, identity)

    assert connection.rows == before
    assert not any(sql.startswith("INSERT INTO public.utilisateur") for sql in connection.statements)


def test_admin_seed_refuses_password_mismatch_without_rehashing():
    connection = FakeUserConnection()
    identity = _identity()
    seed_demo_admin(connection, TEST_ONLY_SECRET, identity)
    before = deepcopy(connection.rows)

    with pytest.raises(SeedConflict, match="secret"):
        seed_demo_admin(connection, "different-unit-test-secret-2026", identity)

    assert connection.rows == before


def test_cli_refuses_missing_secret_before_creating_database_engine(monkeypatch, capsys):
    monkeypatch.delenv("SA18_ADMIN_PASSWORD", raising=False)
    monkeypatch.setattr(seed_module.sys, "argv", ["seed_admin_demo.py", "--allow-provisional-demo-data"])
    monkeypatch.setattr(
        seed_module,
        "create_engine",
        lambda *_args, **_kwargs: pytest.fail("database engine must not be created"),
    )

    assert seed_module.main() == 2
    assert "SA18_ADMIN_PASSWORD is required" in capsys.readouterr().err


def test_cli_refuses_invalid_secret_before_creating_database_engine(monkeypatch, capsys):
    monkeypatch.setenv("SA18_ADMIN_PASSWORD", "short")
    monkeypatch.setattr(seed_module.sys, "argv", ["seed_admin_demo.py", "--allow-provisional-demo-data"])
    monkeypatch.setattr(
        seed_module,
        "create_engine",
        lambda *_args, **_kwargs: pytest.fail("database engine must not be created"),
    )

    assert seed_module.main() == 2
    error = capsys.readouterr().err
    assert "SA18_ADMIN_PASSWORD is invalid" in error
    assert "short" not in error
