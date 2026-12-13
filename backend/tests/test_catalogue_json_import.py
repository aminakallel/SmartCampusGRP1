"""Unit tests for the loss-aware transfer of the existing catalogue JSON."""

from __future__ import annotations

import json
import sys

import pytest

from app.catalogue_consultation.repository import DATA_FILE
import scripts.import_catalogue_json as importer
from scripts.import_catalogue_json import (
    CatalogueImportError,
    _code_from_slug,
    map_source_record,
)


def _source_records() -> list[dict]:
    return json.loads(DATA_FILE.read_text(encoding="utf-8-sig"))


def test_all_existing_records_keep_their_identity_and_public_information() -> None:
    records = _source_records()
    mapped = [map_source_record(record) for record in records]

    assert len(mapped) == 33
    assert len({item["slug"] for item in mapped}) == 33
    assert len({item["code_parcours"] for item in mapped}) == 33
    for source, target in zip(records, mapped, strict=True):
        assert target["slug"] == source["slug"] == source["id"]
        assert target["titre"] == source["nom"]
        assert target["resume"] == source["description"]
        assert target["tags_interets"] == source["motsCles"]
        assert target["source_url"] == source["lien"]
        assert target["duree_semestres"] is None
        assert target["statut"] == "PUBLIE"
        assert target["source_reference"].endswith("non vérifiées officiellement")


def test_internal_code_is_deterministic_and_not_the_public_slug() -> None:
    slug = "iit-programme-stable"
    assert _code_from_slug(slug) == _code_from_slug(slug)
    assert _code_from_slug(slug).startswith("JSON-")
    assert len(_code_from_slug(slug)) <= 40
    assert _code_from_slug(slug) != slug


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"id": "different-id"}, "id must equal"),
        ({"niveau": "Nouveau niveau"}, "missing or invalid"),
        ({"duree": "3 ans"}, "Unsupported duration"),
        ({"prerequis": ["BAC"]}, "approved criteria mapping"),
        ({"debouches": ["A", "B"]}, "stored losslessly"),
    ],
)
def test_transfer_refuses_ambiguous_or_lossy_source_values(changes, message) -> None:
    record = dict(_source_records()[0])
    record.update(changes)

    with pytest.raises(CatalogueImportError, match=message):
        map_source_record(record)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://demo@127.0.0.1:55432/smartcampus",
        "postgresql+psycopg://demo@127.0.0.1:55434/smartcampus_test",
        "postgresql+psycopg://demo@127.0.0.1:55433/other_database",
        "postgresql+psycopg://demo@localhost:55433/smartcampus_test",
        "postgresql://demo@127.0.0.1:55433/smartcampus_test",
    ],
    ids=["main-port-55432", "other-port", "other-database", "other-host", "wrong-driver"],
)
def test_database_url_rejects_every_non_test_target(url: str) -> None:
    with pytest.raises(ValueError, match="restricted to 127.0.0.1:55433/smartcampus_test"):
        importer._database_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://demo@127.0.0.1:55432/smartcampus",
        "postgresql+psycopg://demo@127.0.0.1:55434/smartcampus_test",
        "postgresql+psycopg://demo@127.0.0.1:55433/other_database",
        "postgresql+psycopg://demo@localhost:55433/smartcampus_test",
        "postgresql://demo@127.0.0.1:55433/smartcampus_test",
    ],
    ids=["main-port-55432", "other-port", "other-database", "other-host", "wrong-driver"],
)
def test_importer_refuses_unsafe_url_before_creating_engine(monkeypatch, capsys, url: str) -> None:
    monkeypatch.setenv("SA22_TEST_DATABASE_URL", url)
    monkeypatch.setattr(sys, "argv", ["import_catalogue_json", "--allow-isolated-test-import"])

    def forbidden_engine(*_args, **_kwargs):
        pytest.fail("create_engine must not be called for a rejected database target")

    monkeypatch.setattr(importer, "create_engine", forbidden_engine)
    assert importer.main() == 1
    output = capsys.readouterr()
    assert "Catalogue JSON import failed (ValueError)" in output.err
    assert "demo@" not in output.err
    assert "55432" not in output.err


def test_import_rejects_duplicate_json_slug_before_sql() -> None:
    records = _source_records()[:1]
    records.append(dict(records[0]))

    class NoSqlConnection:
        def execute(self, *_args, **_kwargs):
            pytest.fail("duplicate payload must be rejected before any SQL")

    with pytest.raises(CatalogueImportError, match="Duplicate catalogue slug"):
        importer.import_catalogue(NoSqlConnection(), records)


def test_import_rejects_duplicate_identity_with_mismatched_slug_before_sql() -> None:
    records = _source_records()[:1]
    duplicate = dict(records[0])
    duplicate["slug"] = f"{duplicate['slug']}-changed"
    duplicate["id"] = records[0]["id"]
    records.append(duplicate)

    class NoSqlConnection:
        def execute(self, *_args, **_kwargs):
            pytest.fail("invalid identity must be rejected before any SQL")

    with pytest.raises(CatalogueImportError, match="id must equal"):
        importer.import_catalogue(NoSqlConnection(), records)
