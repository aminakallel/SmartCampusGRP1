"""Load provisional SA-18 demo tariffs into the isolated PostgreSQL test DB."""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from scripts.seed_catalogue_demo import _isolated_database_url
from scripts.validate_tariff_data import TariffDocument, read_tariff_data

LOCK_NAMESPACE = 185205
LOCK_KEY = 1804


class SeedConflict(RuntimeError):
    """A deterministic tariff seed key exists with different values."""


class SeedReferenceError(RuntimeError):
    """A tariff formation business code cannot be resolved."""


@dataclass(frozen=True)
class SeedSummary:
    tariffs_inserted: int = 0
    tariffs_reused: int = 0


def _resolve_formation_id(connection: Connection, code: str) -> int:
    row = connection.execute(
        text("SELECT id FROM public.formations_parcours WHERE code_parcours = :code"),
        {"code": code},
    ).scalar_one_or_none()
    if row is None:
        raise SeedReferenceError("A tariff formation reference does not resolve in SA-12")
    return int(row)


def _ensure_tariff(connection: Connection, data: dict[str, Any]) -> bool:
    inserted_id = connection.execute(
        text(
            """INSERT INTO public.tarifs_formation (
                   formation_id, type_frais, montant, devise, valide_du,
                   valide_jusqu_au, origine_donnee, source_reference, source_url, seed_key
               ) VALUES (
                   :formation_id, :type_frais, :montant, :devise, :valide_du,
                   :valide_jusqu_au, :origine_donnee, :source_reference, :source_url, :seed_key
               )
               ON CONFLICT (seed_key) DO NOTHING
               RETURNING id"""
        ),
        data,
    ).scalar_one_or_none()
    if inserted_id is not None:
        return True

    columns = (
        "formation_id", "type_frais", "montant", "devise", "valide_du",
        "valide_jusqu_au", "origine_donnee", "source_reference", "source_url", "seed_key",
    )
    selected = ", ".join(columns)
    existing = connection.execute(
        text(f"SELECT {selected} FROM public.tarifs_formation WHERE seed_key = :seed_key"),
        {"seed_key": data["seed_key"]},
    ).mappings().one_or_none()
    if existing is None:
        raise SeedConflict("Tariff seed key conflict could not be resolved")
    mismatched = [column for column in columns if existing[column] != data[column]]
    if mismatched:
        raise SeedConflict(f"Existing tariff seed key differs in: {', '.join(mismatched)}")
    return False


def seed_tariffs(connection: Connection, fixture: TariffDocument) -> SeedSummary:
    """Insert or exactly reuse tariff rows within the caller's transaction."""
    connection.execute(
        text("SELECT pg_advisory_xact_lock(:namespace, :key)"),
        {"namespace": LOCK_NAMESPACE, "key": LOCK_KEY},
    )
    inserted = 0
    reused = 0
    for record in fixture.tarifs:
        values = record.data.model_dump(mode="python")
        values["formation_id"] = _resolve_formation_id(connection, record.formation_code_ref)
        values["seed_key"] = record.seed_key
        if _ensure_tariff(connection, values):
            inserted += 1
        else:
            reused += 1
    return SeedSummary(tariffs_inserted=inserted, tariffs_reused=reused)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-provisional-demo-data",
        action="store_true",
        help="Explicitly allow fictitious tariff fixtures in the isolated test database.",
    )
    args = parser.parse_args()
    if not args.allow_provisional_demo_data:
        parser.error("tariff data is provisional; pass --allow-provisional-demo-data only for isolated tests")

    raw_url = os.environ.get("SA18_DATABASE_URL")
    if not raw_url:
        print("SA18_DATABASE_URL is required; no database was contacted.", file=sys.stderr)
        return 2
    try:
        database_url = _isolated_database_url(raw_url)
        fixture = read_tariff_data()
        engine = create_engine(database_url, pool_pre_ping=True)
        try:
            with engine.begin() as connection:
                summary = seed_tariffs(connection, fixture)
        finally:
            engine.dispose()
    except (SeedConflict, SeedReferenceError, ValueError, SQLAlchemyError) as exc:
        print(f"SA-18 tariff seed failed ({type(exc).__name__}); transaction rolled back.", file=sys.stderr)
        return 1

    print(
        "SA-18 tariff seed completed: "
        f"inserted={summary.tariffs_inserted}, reused={summary.tariffs_reused}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
