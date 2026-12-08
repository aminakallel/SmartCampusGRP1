"""Opt-in admin seed integration tests, contained in rollback-only transactions."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text

from app.core.passwords import hash_password, verify_password
from scripts.seed_admin_demo import AdminIdentity, SeedConflict, seed_demo_admin
from scripts.seed_catalogue_demo import _isolated_database_url

TEST_DATABASE_ENV = "SA18_TEST_DATABASE_URL"
TEST_ONLY_SECRET = "postgres-integration-test-only-secret-2026"


def _assert_schema_ready(connection):
    assert connection.execute(text("SELECT current_database()")).scalar_one() == "smartcampus_test"
    assert connection.execute(text("SELECT to_regclass('public.utilisateur')")).scalar_one() is not None


@pytest.mark.skipif(
    not os.environ.get(TEST_DATABASE_ENV),
    reason=f"set {TEST_DATABASE_ENV} for isolated PostgreSQL integration",
)
def test_admin_seed_creates_and_reuses_admin_without_candidate_profile_then_rolls_back():
    database_url = _isolated_database_url(os.environ[TEST_DATABASE_ENV])
    identity = AdminIdentity(
        id=uuid4(),
        nom="Administrateur",
        prenom="Test",
        email=f"sa18-admin-{uuid4().hex}@example.invalid",
    )
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            outer = connection.begin()
            try:
                _assert_schema_ready(connection)
                first = seed_demo_admin(connection, TEST_ONLY_SECRET, identity)
                second = seed_demo_admin(connection, TEST_ONLY_SECRET, identity)
                assert (first.inserted, first.reused) == (True, False)
                assert (second.inserted, second.reused) == (False, True)

                row = connection.execute(
                    text("""SELECT id, email, role::text AS role, mot_de_passe_hash
                             FROM public.utilisateur WHERE id = :id"""),
                    {"id": identity.id},
                ).mappings().one()
                assert row["email"] == identity.email
                assert row["role"] == "admin"
                assert verify_password(row["mot_de_passe_hash"], TEST_ONLY_SECRET)
                profile_count = connection.execute(
                    text("SELECT count(*) FROM public.profil_candidat WHERE utilisateur_id = :id"),
                    {"id": identity.id},
                ).scalar_one()
                assert profile_count == 0
            finally:
                if outer.is_active:
                    outer.rollback()

        with engine.connect() as verification:
            remaining = verification.execute(
                text("SELECT count(*) FROM public.utilisateur WHERE id = :id OR lower(email) = lower(:email)"),
                {"id": identity.id, "email": identity.email},
            ).scalar_one()
            assert remaining == 0, "outer rollback must remove the temporary admin"
    finally:
        engine.dispose()


@pytest.mark.skipif(
    not os.environ.get(TEST_DATABASE_ENV),
    reason=f"set {TEST_DATABASE_ENV} for isolated PostgreSQL integration",
)
def test_admin_seed_refuses_candidate_role_and_preserves_row_in_rollback_transaction():
    database_url = _isolated_database_url(os.environ[TEST_DATABASE_ENV])
    identity = AdminIdentity(
        id=uuid4(),
        nom="Candidat",
        prenom="Test",
        email=f"sa18-candidate-{uuid4().hex}@example.invalid",
    )
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            outer = connection.begin()
            try:
                _assert_schema_ready(connection)
                original_hash = hash_password(TEST_ONLY_SECRET)
                connection.execute(
                    text("""INSERT INTO public.utilisateur
                           (id, nom, prenom, email, mot_de_passe_hash, role)
                           VALUES (:id, :nom, :prenom, :email, :hash, 'candidat')"""),
                    {"id": identity.id, "nom": identity.nom, "prenom": identity.prenom,
                     "email": identity.email, "hash": original_hash},
                )
                with pytest.raises(SeedConflict, match="promotion"):
                    seed_demo_admin(connection, TEST_ONLY_SECRET, identity)

                preserved = connection.execute(
                    text("SELECT role::text AS role, mot_de_passe_hash FROM public.utilisateur WHERE id = :id"),
                    {"id": identity.id},
                ).mappings().one()
                assert preserved["role"] == "candidat"
                assert preserved["mot_de_passe_hash"] == original_hash
                assert connection.execute(
                    text("SELECT count(*) FROM public.profil_candidat WHERE utilisateur_id = :id"),
                    {"id": identity.id},
                ).scalar_one() == 0
            finally:
                if outer.is_active:
                    outer.rollback()
        with engine.connect() as verification:
            remaining = verification.execute(
                text("SELECT count(*) FROM public.utilisateur WHERE id = :id OR lower(email) = lower(:email)"),
                {"id": identity.id, "email": identity.email},
            ).scalar_one()
            assert remaining == 0, "outer rollback must remove the temporary candidate"
    finally:
        engine.dispose()
