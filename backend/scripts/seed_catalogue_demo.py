"""Load only the provisional SA-18 catalogue fixtures into an isolated test DB.

This is separate from seed_demo.py, which continues to populate the staging
schema. The loader never updates an existing catalogue row: a conflicting
business code aborts the whole transaction. Criteria have no SA-12 UNIQUE key;
they are reused by exact value match under a transaction-scoped advisory lock.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, URL, make_url
from sqlalchemy.exc import SQLAlchemyError

from scripts.validate_initial_data import (
    AdmissionCriteriaData,
    InitialDataDocument,
    ProgramData,
    read_initial_data,
)

ISOLATED_DB_NAME = "smartcampus_test"
ISOLATED_DB_HOST = "127.0.0.1"
ISOLATED_DB_PORT = 55433
ADVISORY_LOCK_NAMESPACE = 185205
ADVISORY_LOCK_KEY = 18


class SeedConflict(RuntimeError):
    """Existing catalogue data conflicts with the provisional fixture."""


class SeedReferenceError(RuntimeError):
    """A business-code reference does not resolve to exactly one database row."""


@dataclass(frozen=True)
class SeedSummary:
    establishments_inserted: int = 0
    establishments_reused: int = 0
    programs_inserted: int = 0
    programs_reused: int = 0
    criteria_inserted: int = 0
    criteria_reused: int = 0


def _json_parameter(value: list[str]) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _require_same_values(
    table: str,
    business_key: str,
    actual: dict[str, Any],
    expected: dict[str, Any],
) -> None:
    mismatched = [column for column, value in expected.items() if actual[column] != value]
    if mismatched:
        # Do not include row contents; they may later contain institution data.
        raise SeedConflict(
            f"Existing {table} row for {business_key!r} differs in: {', '.join(mismatched)}"
        )


def _resolve_id(connection: Connection, table: str, column: str, value: str) -> int:
    # Table and column are internal constants, never fixture-controlled identifiers.
    row = connection.execute(
        text(f"SELECT id FROM public.{table} WHERE {column} = :value"),
        {"value": value},
    ).scalar_one_or_none()
    if row is None:
        raise SeedReferenceError(f"No row found in {table} for the configured business code")
    return int(row)


def _ensure_establishment(connection: Connection, data: dict[str, Any]) -> bool:
    inserted_id = connection.execute(
        text(
            """INSERT INTO public.etablissements (code, nom, ville, site_web, est_actif)
               VALUES (:code, :nom, :ville, :site_web, :est_actif)
               ON CONFLICT (code) DO NOTHING
               RETURNING id"""
        ),
        data,
    ).scalar_one_or_none()
    if inserted_id is not None:
        return True

    existing = connection.execute(
        text("SELECT code, nom, ville, site_web, est_actif FROM public.etablissements WHERE code = :code"),
        {"code": data["code"]},
    ).mappings().one_or_none()
    if existing is None:
        raise SeedReferenceError("Establishment insert conflicted but its code could not be resolved")
    _require_same_values("etablissements", str(data["code"]), dict(existing), data)
    return False


def _program_values(data: ProgramData, etablissement_id: int) -> dict[str, Any]:
    values = data.model_dump(mode="python")
    values["etablissement_id"] = etablissement_id
    values["tags_interets"] = _json_parameter(values["tags_interets"])
    return values


def _ensure_program(connection: Connection, data: dict[str, Any]) -> bool:
    inserted_id = connection.execute(
        text(
            """INSERT INTO public.formations_parcours (
                   etablissement_id, code_parcours, type_parcours, titre, duree_semestres,
                   resume, objectifs_pedagogiques, debouches, modalite, langue_enseignement,
                   tags_interets, statut, source_reference, source_url, derniere_synchro_at
               ) VALUES (
                   :etablissement_id, :code_parcours, :type_parcours, :titre, :duree_semestres,
                   :resume, :objectifs_pedagogiques, :debouches, :modalite, :langue_enseignement,
                   CAST(:tags_interets AS jsonb), :statut, :source_reference, :source_url,
                   :derniere_synchro_at
               )
               ON CONFLICT (code_parcours) DO NOTHING
               RETURNING id"""
        ),
        data,
    ).scalar_one_or_none()
    if inserted_id is not None:
        return True

    existing = connection.execute(
        text(
            """SELECT etablissement_id, code_parcours, type_parcours, titre, duree_semestres,
                      resume, objectifs_pedagogiques, debouches, modalite, langue_enseignement,
                      tags_interets, statut, source_reference, source_url, derniere_synchro_at
                 FROM public.formations_parcours WHERE code_parcours = :code_parcours"""
        ),
        {"code_parcours": data["code_parcours"]},
    ).mappings().one_or_none()
    if existing is None:
        raise SeedReferenceError("Program insert conflicted but its code could not be resolved")
    expected = dict(data)
    expected["tags_interets"] = json.loads(expected["tags_interets"])
    _require_same_values("formations_parcours", str(data["code_parcours"]), dict(existing), expected)
    return False


def _criteria_values(data: AdmissionCriteriaData, parcours_id: int) -> dict[str, Any]:
    values = data.model_dump(mode="python")
    values["parcours_id"] = parcours_id
    values["filieres_acceptees"] = _json_parameter(values["filieres_acceptees"])
    return values


def _ensure_criteria(connection: Connection, data: dict[str, Any]) -> bool:
    params = dict(data)
    params["filieres_acceptees_json"] = params.pop("filieres_acceptees")
    matches = connection.execute(
        text(
            """SELECT id FROM public.criteres_admission
                WHERE parcours_id = :parcours_id
                  AND niveau_requis = :niveau_requis
                  AND filieres_acceptees = CAST(:filieres_acceptees_json AS jsonb)
                  AND score_ou_moyenne_min IS NOT DISTINCT FROM
                      CAST(:score_ou_moyenne_min AS numeric(5,2))
                  AND prerequis_matieres IS NOT DISTINCT FROM :prerequis_matieres
                  AND modalites_admission IS NOT DISTINCT FROM :modalites_admission
                  AND priorite = :priorite"""
        ),
        params,
    ).mappings().all()
    if len(matches) > 1:
        raise SeedConflict(
            "Multiple identical admission criteria already exist; resolve the data before seeding"
        )
    if matches:
        return False

    connection.execute(
        text(
            """INSERT INTO public.criteres_admission (
                   parcours_id, niveau_requis, filieres_acceptees, score_ou_moyenne_min,
                   prerequis_matieres, modalites_admission, priorite
               ) VALUES (
                   :parcours_id, :niveau_requis, CAST(:filieres_acceptees_json AS jsonb),
                   CAST(:score_ou_moyenne_min AS numeric(5,2)), :prerequis_matieres,
                   :modalites_admission, :priorite
               )"""
        ),
        params,
    )
    return True


def seed_catalogue(connection: Connection, fixture: InitialDataDocument) -> SeedSummary:
    """Insert or reuse the catalogue section inside the caller's transaction.

    Criteria idempotency is value-based, not a fabricated business UNIQUE key.
    The advisory lock serializes concurrent executions of this loader only.
    """
    connection.execute(
        text("SELECT pg_advisory_xact_lock(:namespace, :key)"),
        {"namespace": ADVISORY_LOCK_NAMESPACE, "key": ADVISORY_LOCK_KEY},
    )

    counts = {
        "establishments_inserted": 0,
        "establishments_reused": 0,
        "programs_inserted": 0,
        "programs_reused": 0,
        "criteria_inserted": 0,
        "criteria_reused": 0,
    }
    for record in fixture.etablissements:
        inserted = _ensure_establishment(connection, record.data.model_dump(mode="python"))
        counts["establishments_inserted" if inserted else "establishments_reused"] += 1

    for record in fixture.formations_parcours:
        establishment_id = _resolve_id(
            connection, "etablissements", "code", record.etablissement_code_ref
        )
        values = _program_values(record.data, establishment_id)
        inserted = _ensure_program(connection, values)
        counts["programs_inserted" if inserted else "programs_reused"] += 1

    for record in fixture.criteres_admission:
        program_id = _resolve_id(
            connection, "formations_parcours", "code_parcours", record.parcours_code_ref
        )
        values = _criteria_values(record.data, program_id)
        inserted = _ensure_criteria(connection, values)
        counts["criteria_inserted" if inserted else "criteria_reused"] += 1

    return SeedSummary(**counts)


def _isolated_database_url(raw_url: str) -> URL:
    url = make_url(raw_url)
    if (
        url.drivername != "postgresql+psycopg"
        or url.host != ISOLATED_DB_HOST
        or url.port != ISOLATED_DB_PORT
        or url.database != ISOLATED_DB_NAME
    ):
        raise ValueError(
            "SA-18 loader requires the isolated PostgreSQL target "
            "127.0.0.1:55433/smartcampus_test"
        )
    return url


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-provisional-demo-data",
        action="store_true",
        help="Explicitly allow loading the clearly fictional SA-18 fixture into the isolated test DB.",
    )
    args = parser.parse_args()
    if not args.allow_provisional_demo_data:
        parser.error("fixture data is provisional; pass --allow-provisional-demo-data only for an isolated demo DB")

    raw_url = os.environ.get("SA18_DATABASE_URL")
    if not raw_url:
        print("SA18_DATABASE_URL is required; no database was contacted.", file=sys.stderr)
        return 2
    try:
        database_url = _isolated_database_url(raw_url)
        fixture = read_initial_data()
        engine = create_engine(database_url, pool_pre_ping=True)
        try:
            with engine.begin() as connection:
                summary = seed_catalogue(connection, fixture)
        finally:
            engine.dispose()
    except (SeedConflict, SeedReferenceError, ValueError, SQLAlchemyError) as exc:
        # Avoid printing URLs, credentials, fixture values, SQL parameters or server details.
        print(f"SA-18 catalogue seed failed ({type(exc).__name__}); transaction rolled back.", file=sys.stderr)
        return 1

    print(
        "SA-18 catalogue seed completed: "
        f"establishments inserted/reused={summary.establishments_inserted}/{summary.establishments_reused}, "
        f"programs={summary.programs_inserted}/{summary.programs_reused}, "
        f"criteria={summary.criteria_inserted}/{summary.criteria_reused}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
