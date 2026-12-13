"""Create or safely reuse the isolated SA-18 demonstration admin account."""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from app.core.passwords import hash_password, validate_password, verify_password
from scripts.seed_catalogue_demo import _isolated_database_url

TEST_PASSWORD_ENV = "SA18_ADMIN_PASSWORD"
DATABASE_URL_ENV = "SA18_DATABASE_URL"
LOCK_NAMESPACE = 185205
LOCK_KEY = 1805


@dataclass(frozen=True)
class AdminIdentity:
    id: UUID
    nom: str
    prenom: str
    email: str
    langue_preferee: str = "fr"
    est_actif: bool = True


DEMO_ADMIN_IDENTITY = AdminIdentity(
    id=UUID("5b935c1c-8e7a-4fbd-a05d-18e18fa20001"),
    nom="Administrateur",
    prenom="Démo",
    email="admin.sa18@example.invalid",
)


class SeedConflict(RuntimeError):
    """The reserved demo admin identity conflicts with an existing account."""


@dataclass(frozen=True)
class SeedSummary:
    inserted: bool
    reused: bool


def _find_matching_account(connection: Connection, identity: AdminIdentity):
    return connection.execute(
        text(
            """SELECT id, nom, prenom, email, mot_de_passe_hash, role::text AS role,
                      langue_preferee::text AS langue_preferee, est_actif
                 FROM public.utilisateur
                WHERE id = :id OR lower(email) = lower(:email)
                FOR UPDATE"""
        ),
        {"id": identity.id, "email": identity.email},
    ).mappings().all()


def _reuse_existing_account(
    row: dict,
    identity: AdminIdentity,
    password: str,
) -> SeedSummary:
    if row["id"] != identity.id:
        raise SeedConflict("The reserved admin email belongs to a different account ID")
    if row["email"].casefold() != identity.email.casefold():
        raise SeedConflict("The reserved admin ID belongs to a different email")
    if row["role"] != "admin":
        raise SeedConflict("The reserved account does not have the admin role; promotion is refused")
    expected = {
        "nom": identity.nom,
        "prenom": identity.prenom,
        "langue_preferee": identity.langue_preferee,
        "est_actif": identity.est_actif,
    }
    mismatches = [column for column, value in expected.items() if row[column] != value]
    if mismatches:
        raise SeedConflict(f"Existing demo admin differs in: {', '.join(mismatches)}")
    if not verify_password(row["mot_de_passe_hash"], password):
        raise SeedConflict("The supplied admin secret does not match the existing account")
    return SeedSummary(inserted=False, reused=True)


def seed_demo_admin(
    connection: Connection,
    password: str,
    identity: AdminIdentity = DEMO_ADMIN_IDENTITY,
) -> SeedSummary:
    """Insert or reuse one admin in the caller's transaction, never promoting/updating.

    Password hashes are created only for a new row. Existing hashes are never
    replaced, and no candidate profile is created by this seed.
    """
    validate_password(password)
    connection.execute(
        text("SELECT pg_advisory_xact_lock(:namespace, :key)"),
        {"namespace": LOCK_NAMESPACE, "key": LOCK_KEY},
    )

    existing = _find_matching_account(connection, identity)
    if len(existing) > 1:
        raise SeedConflict("The reserved admin ID and email resolve to different accounts")
    if existing:
        return _reuse_existing_account(existing[0], identity, password)

    password_hash = hash_password(password)
    inserted_id = connection.execute(
        text(
            """INSERT INTO public.utilisateur (
                   id, nom, prenom, email, mot_de_passe_hash, role,
                   langue_preferee, est_actif
               ) VALUES (
                   :id, :nom, :prenom, :email, :mot_de_passe_hash, 'admin',
                   :langue_preferee, :est_actif
               )
               ON CONFLICT DO NOTHING
               RETURNING id"""
        ),
        {
            "id": identity.id,
            "nom": identity.nom,
            "prenom": identity.prenom,
            "email": identity.email,
            "mot_de_passe_hash": password_hash,
            "langue_preferee": identity.langue_preferee,
            "est_actif": identity.est_actif,
        },
    ).scalar_one_or_none()
    if inserted_id is not None:
        return SeedSummary(inserted=True, reused=False)

    # A concurrent non-seed writer may have claimed the ID or email. Re-read
    # and apply the same strict conflict rules; do not update that account.
    existing = _find_matching_account(connection, identity)
    if len(existing) != 1:
        raise SeedConflict("A concurrent account conflict could not be safely resolved")
    return _reuse_existing_account(existing[0], identity, password)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-provisional-demo-data",
        action="store_true",
        help="Explicitly allow creating the fictional admin in the isolated test DB.",
    )
    args = parser.parse_args()
    if not args.allow_provisional_demo_data:
        parser.error("demo admin creation requires --allow-provisional-demo-data")

    password = os.environ.get(TEST_PASSWORD_ENV)
    if password is None:
        print(f"{TEST_PASSWORD_ENV} is required; no database was contacted.", file=sys.stderr)
        return 2
    try:
        validate_password(password)
    except ValueError as exc:
        print(f"{TEST_PASSWORD_ENV} is invalid ({type(exc).__name__}); no database was contacted.", file=sys.stderr)
        return 2

    raw_url = os.environ.get(DATABASE_URL_ENV)
    if not raw_url:
        print(f"{DATABASE_URL_ENV} is required; no database was contacted.", file=sys.stderr)
        return 2
    try:
        database_url = _isolated_database_url(raw_url)
        engine = create_engine(database_url, pool_pre_ping=True)
        try:
            with engine.begin() as connection:
                result = seed_demo_admin(connection, password)
        finally:
            engine.dispose()
    except (SeedConflict, ValueError, SQLAlchemyError) as exc:
        print(f"SA-18 demo admin seed failed ({type(exc).__name__}); transaction rolled back.", file=sys.stderr)
        return 1

    state = "inserted" if result.inserted else "reused"
    print(f"SA-18 demo admin seed completed: account {state}; credentials were not logged.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
