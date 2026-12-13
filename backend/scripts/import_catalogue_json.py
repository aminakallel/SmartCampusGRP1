"""Persist the existing public catalogue JSON in the isolated SA-22 test database.

This is an explicit, idempotent import. It preserves public slugs and does not
reuse the two provisional SA-18 demo formation rows.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, URL, make_url
from sqlalchemy.exc import SQLAlchemyError

from app.catalogue_consultation.postgres_repository import NIVEAU_TO_TYPE_PARCOURS
from app.catalogue_consultation.repository import DATA_FILE

TEST_DATABASE_HOST = "127.0.0.1"
TEST_DATABASE_PORT = 55433
TEST_DATABASE_NAME = "smartcampus_test"
SOURCE_REFERENCE = (
    "app/catalogue_consultation/data/programmes.json; données candidates non vérifiées officiellement"
)
UNKNOWN_REQUIRED_VALUE = "Non renseignée"


class CatalogueImportError(ValueError):
    """A source record cannot be transferred without guessing or loss."""


@dataclass(frozen=True)
class ImportSummary:
    inserted: int
    reused: int


def _database_url(raw_url: str) -> URL:
    url = make_url(raw_url)
    if (
        url.drivername != "postgresql+psycopg"
        or url.host != TEST_DATABASE_HOST
        or url.port != TEST_DATABASE_PORT
        or url.database != TEST_DATABASE_NAME
    ):
        raise ValueError(
            "Catalogue JSON import is restricted to 127.0.0.1:55433/smartcampus_test"
        )
    return url


def _read_source(path: Path = DATA_FILE) -> list[dict[str, Any]]:
    try:
        items = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CatalogueImportError("Catalogue JSON cannot be read") from exc
    if not isinstance(items, list):
        raise CatalogueImportError("Catalogue JSON root must be a list")
    return items


def _duration(value: Any) -> int | None:
    if value == "À renseigner":
        return None
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 20:
        return value
    raise CatalogueImportError("Unsupported duration format; no value was guessed")


def _code_from_slug(slug: str) -> str:
    # This is a technical, non-official key; the API identity remains the stored slug.
    return "JSON-" + hashlib.sha256(slug.encode("utf-8")).hexdigest()[:32]


def map_source_record(record: dict[str, Any]) -> dict[str, Any]:
    """Map a JSON entry to SQL columns, rejecting unsupported/lossy values."""
    try:
        slug = record["slug"]
        if not isinstance(slug, str) or not slug or record["id"] != slug:
            raise CatalogueImportError("Catalogue id must equal its persistent slug")
        level = record["niveau"]
        type_parcours = NIVEAU_TO_TYPE_PARCOURS[level]
        institution = record["etablissement"]
        if institution not in {"IIT", "ISB"}:
            raise CatalogueImportError("Unknown institution code in catalogue JSON")
        prerequisites = record.get("prerequis", [])
        outcomes = record.get("debouches", [])
        if prerequisites:
            raise CatalogueImportError(
                "Non-empty prerequisite arrays require an approved criteria mapping"
            )
        if not isinstance(outcomes, list) or len(outcomes) > 1:
            raise CatalogueImportError(
                "Multiple outcomes cannot be stored losslessly in the SQL text field"
            )
        if outcomes and not isinstance(outcomes[0], str):
            raise CatalogueImportError("Outcome entries must be strings")
        keywords = record.get("motsCles", [])
        if not isinstance(keywords, list) or any(not isinstance(value, str) for value in keywords):
            raise CatalogueImportError("Keywords must be a list of strings")
        status = {"publiee": "PUBLIE", "brouillon": "BROUILLON", "archive": "ARCHIVE"}[
            record["statut"]
        ]
        debouches = outcomes[0] if outcomes else None
        return {
            "slug": slug,
            "code_parcours": _code_from_slug(slug),
            "type_parcours": type_parcours,
            "titre": record["nom"],
            "duree_semestres": _duration(record["duree"]),
            "resume": record["description"],
            "objectifs_pedagogiques": None,
            "debouches": debouches,
            "modalite": UNKNOWN_REQUIRED_VALUE,
            "langue_enseignement": UNKNOWN_REQUIRED_VALUE,
            "tags_interets": keywords,
            "statut": status,
            "source_reference": SOURCE_REFERENCE,
            "source_url": record.get("lien"),
            "derniere_synchro_at": None,
            "etablissement_code": institution,
        }
    except (KeyError, TypeError) as exc:
        raise CatalogueImportError("Catalogue record has missing or invalid fields") from exc


def _resolve_establishment_id(connection: Connection, code: str) -> int:
    row = connection.execute(
        text("SELECT id FROM public.etablissements WHERE code = :code AND est_actif IS TRUE"),
        {"code": code},
    ).scalar_one_or_none()
    if row is None:
        raise CatalogueImportError(
            "An active IIT/ISB establishment must exist before catalogue import"
        )
    return int(row)


def _ensure_program(connection: Connection, data: dict[str, Any]) -> bool:
    expected = {key: value for key, value in data.items() if key != "etablissement_code"}
    expected["etablissement_id"] = _resolve_establishment_id(
        connection, data["etablissement_code"]
    )
    expected["tags_interets_json"] = json.dumps(
        expected.pop("tags_interets"), ensure_ascii=False, separators=(",", ":")
    )
    inserted = connection.execute(
        text(
            """INSERT INTO public.formations_parcours (
                   slug, etablissement_id, code_parcours, type_parcours, titre,
                   duree_semestres, resume, objectifs_pedagogiques, debouches,
                   modalite, langue_enseignement, tags_interets, statut,
                   source_reference, source_url, derniere_synchro_at
               ) VALUES (
                   :slug, :etablissement_id, :code_parcours, :type_parcours, :titre,
                   :duree_semestres, :resume, :objectifs_pedagogiques, :debouches,
                   :modalite, :langue_enseignement, CAST(:tags_interets_json AS jsonb),
                   :statut, :source_reference, :source_url, :derniere_synchro_at
               ) ON CONFLICT DO NOTHING RETURNING id"""
        ),
        expected,
    ).scalar_one_or_none()
    if inserted is not None:
        return True

    existing = connection.execute(
        text(
            """SELECT etablissement_id, slug, code_parcours, type_parcours, titre,
                      duree_semestres, resume, objectifs_pedagogiques, debouches,
                      modalite, langue_enseignement, tags_interets, statut,
                      source_reference, source_url, derniere_synchro_at
                 FROM public.formations_parcours WHERE slug = :slug"""
        ),
        {"slug": data["slug"]},
    ).mappings().one_or_none()
    if existing is None:
        raise CatalogueImportError("A code or slug uniqueness conflict cannot be reconciled")
    expected_values = dict(expected)
    expected_values["tags_interets"] = json.loads(expected_values.pop("tags_interets_json"))
    mismatches = [key for key, value in expected_values.items() if existing[key] != value]
    if mismatches:
        raise CatalogueImportError(
            "Persisted catalogue row differs in: " + ", ".join(mismatches)
        )
    return False


def import_catalogue(connection: Connection, records: list[dict[str, Any]]) -> ImportSummary:
    # Validate and map the complete payload before the first SQL statement so a
    # duplicate or invalid later entry cannot leave partial work on a caller's
    # connection when the caller owns the transaction.
    mapped_records: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()
    seen_codes: set[str] = set()
    for raw_record in records:
        mapped = map_source_record(raw_record)
        slug = mapped["slug"]
        code = mapped["code_parcours"]
        if slug in seen_slugs:
            raise CatalogueImportError(f"Duplicate catalogue slug: {slug}")
        if code in seen_codes:
            raise CatalogueImportError(f"Duplicate technical catalogue code for slug: {slug}")
        seen_slugs.add(slug)
        seen_codes.add(code)
        mapped_records.append(mapped)

    connection.execute(text("SELECT pg_advisory_xact_lock(185205, 2205)"))
    inserted = reused = 0
    for mapped in mapped_records:
        if _ensure_program(connection, mapped):
            inserted += 1
        else:
            reused += 1
    return ImportSummary(inserted=inserted, reused=reused)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-isolated-test-import",
        action="store_true",
        help="Required acknowledgement for importing only into smartcampus_test on port 55433.",
    )
    args = parser.parse_args()
    if not args.allow_isolated_test_import:
        parser.error("explicit isolated-test acknowledgement is required")
    raw_url = os.environ.get("SA22_TEST_DATABASE_URL")
    if not raw_url:
        print("SA22_TEST_DATABASE_URL is required; no database was contacted.", file=sys.stderr)
        return 2
    try:
        url = _database_url(raw_url)
        records = _read_source()
        engine = create_engine(url, pool_pre_ping=True)
        try:
            with engine.begin() as connection:
                result = import_catalogue(connection, records)
        finally:
            engine.dispose()
    except (CatalogueImportError, ValueError, SQLAlchemyError) as exc:
        print(
            f"Catalogue JSON import failed ({type(exc).__name__}); transaction rolled back.",
            file=sys.stderr,
        )
        return 1
    print(f"Catalogue JSON import complete: inserted={result.inserted}, reused={result.reused}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
