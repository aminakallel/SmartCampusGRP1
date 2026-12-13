"""Idempotently load provisional SA-18 pedagogical data in the isolated test DB."""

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
from scripts.validate_curriculum_data import CurriculumDocument, read_curriculum_data

LOCK_NAMESPACE = 185205
LOCK_KEY = 1803


class SeedConflict(RuntimeError):
    """A deterministic seed key already exists with different content."""


@dataclass(frozen=True)
class SeedSummary:
    specialties_inserted: int = 0
    specialties_reused: int = 0
    programs_inserted: int = 0
    programs_reused: int = 0
    semesters_inserted: int = 0
    semesters_reused: int = 0
    modules_inserted: int = 0
    modules_reused: int = 0
    subjects_inserted: int = 0
    subjects_reused: int = 0


def _ensure_row(connection: Connection, table: str, data: dict[str, Any]) -> bool:
    """Insert by seed_key or reuse only when every seeded value matches."""
    columns = tuple(data)
    names = ", ".join(columns)
    values = ", ".join(f":{column}" for column in columns)
    inserted = connection.execute(
        text(
            f"INSERT INTO public.{table} ({names}) VALUES ({values}) "
            "ON CONFLICT (seed_key) DO NOTHING RETURNING id"
        ),
        data,
    ).scalar_one_or_none()
    if inserted is not None:
        return True

    selected_columns = ", ".join(("id", *columns))
    existing = connection.execute(
        text(f"SELECT {selected_columns} FROM public.{table} WHERE seed_key = :seed_key"),
        {"seed_key": data["seed_key"]},
    ).mappings().one_or_none()
    if existing is None:
        raise SeedConflict(f"Seed key conflict could not be resolved in {table}")
    mismatches = [column for column in columns if existing[column] != data[column]]
    if mismatches:
        raise SeedConflict(f"Existing {table} seed key differs in: {', '.join(mismatches)}")
    return False


def _resolve_formation_id(connection: Connection, code: str) -> int:
    row = connection.execute(
        text("SELECT id FROM public.formations_parcours WHERE code_parcours = :code"),
        {"code": code},
    ).scalar_one_or_none()
    if row is None:
        raise SeedConflict("A curriculum formation reference does not resolve in SA-12")
    return int(row)


def _resolve_specialty_id(connection: Connection, seed_key: str | None) -> int | None:
    if seed_key is None:
        return None
    row = connection.execute(
        text("SELECT id FROM public.specialites WHERE seed_key = :seed_key"),
        {"seed_key": seed_key},
    ).scalar_one_or_none()
    if row is None:
        raise SeedConflict("A pedagogical program specialty reference does not resolve")
    return int(row)


def seed_curriculum(connection: Connection, fixture: CurriculumDocument) -> SeedSummary:
    """Insert/reuse curriculum rows in parent-before-child order in caller transaction."""
    connection.execute(
        text("SELECT pg_advisory_xact_lock(:namespace, :key)"),
        {"namespace": LOCK_NAMESPACE, "key": LOCK_KEY},
    )
    counts = {field: 0 for field in SeedSummary.__dataclass_fields__}
    for record in fixture.specialites:
        formation_id = _resolve_formation_id(connection, record.formation_code_ref)
        data = {
            "formation_id": formation_id,
            "code": record.code,
            "libelle": record.libelle,
            "origine_donnee": record.origine_donnee,
            "source_reference": record.source_reference,
            "source_url": record.source_url,
            "seed_key": record.seed_key,
        }
        inserted = _ensure_row(connection, "specialites", data)
        counts["specialties_inserted" if inserted else "specialties_reused"] += 1
        _resolve_specialty_id(connection, record.seed_key)

    for programme in fixture.programmes_pedagogiques:
        formation_id = _resolve_formation_id(connection, programme.formation_code_ref)
        specialite_id = _resolve_specialty_id(connection, programme.specialite_seed_key_ref)
        program_data = {
            "formation_id": formation_id,
            "specialite_id": specialite_id,
            "code_programme": programme.code_programme,
            "intitule": programme.intitule,
            "annee_academique": programme.annee_academique,
            "origine_donnee": programme.origine_donnee,
            "source_reference": programme.source_reference,
            "source_url": programme.source_url,
            "seed_key": programme.seed_key,
        }
        inserted = _ensure_row(connection, "programmes_pedagogiques", program_data)
        counts["programs_inserted" if inserted else "programs_reused"] += 1
        program_id = connection.execute(
            text("SELECT id FROM public.programmes_pedagogiques WHERE seed_key = :seed_key"),
            {"seed_key": programme.seed_key},
        ).scalar_one()

        for semester in programme.semestres:
            semester_data = {
                "programme_pedagogique_id": int(program_id),
                "numero": semester.numero,
                "intitule": semester.intitule,
                "origine_donnee": semester.origine_donnee,
                "source_reference": semester.source_reference,
                "source_url": semester.source_url,
                "seed_key": semester.seed_key,
            }
            inserted = _ensure_row(connection, "semestres", semester_data)
            counts["semesters_inserted" if inserted else "semesters_reused"] += 1
            semester_id = connection.execute(
                text("SELECT id FROM public.semestres WHERE seed_key = :seed_key"),
                {"seed_key": semester.seed_key},
            ).scalar_one()

            for module in semester.modules:
                module_data = {
                    "semestre_id": int(semester_id),
                    "code": module.code,
                    "intitule": module.intitule,
                    "ordre": module.ordre,
                    "origine_donnee": module.origine_donnee,
                    "source_reference": module.source_reference,
                    "source_url": module.source_url,
                    "seed_key": module.seed_key,
                }
                inserted = _ensure_row(connection, "modules", module_data)
                counts["modules_inserted" if inserted else "modules_reused"] += 1
                module_id = connection.execute(
                    text("SELECT id FROM public.modules WHERE seed_key = :seed_key"),
                    {"seed_key": module.seed_key},
                ).scalar_one()

                for subject in module.matieres:
                    subject_data = {
                        "module_id": int(module_id),
                        "code": subject.code,
                        "intitule": subject.intitule,
                        "description": subject.description,
                        "credits": subject.credits,
                        "origine_donnee": subject.origine_donnee,
                        "source_reference": subject.source_reference,
                        "source_url": subject.source_url,
                        "seed_key": subject.seed_key,
                    }
                    inserted = _ensure_row(connection, "matieres", subject_data)
                    counts["subjects_inserted" if inserted else "subjects_reused"] += 1
    return SeedSummary(**counts)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-provisional-demo-data", action="store_true")
    args = parser.parse_args()
    if not args.allow_provisional_demo_data:
        parser.error("fixture data is provisional; explicitly allow it for the isolated demo DB")
    raw_url = os.environ.get("SA18_DATABASE_URL")
    if not raw_url:
        print("SA18_DATABASE_URL is required; no database was contacted.", file=sys.stderr)
        return 2
    try:
        database_url = _isolated_database_url(raw_url)
        fixture = read_curriculum_data()
        engine = create_engine(database_url, pool_pre_ping=True)
        try:
            with engine.begin() as connection:
                summary = seed_curriculum(connection, fixture)
        finally:
            engine.dispose()
    except (SeedConflict, ValueError, SQLAlchemyError) as exc:
        print(f"SA-18 curriculum seed failed ({type(exc).__name__}); transaction rolled back.", file=sys.stderr)
        return 1
    print("SA-18 curriculum seed completed: " + ", ".join(f"{name}={getattr(summary, name)}" for name in SeedSummary.__dataclass_fields__) + ".")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
