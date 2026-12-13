"""Unit tests for the SQL-based SA-18 catalogue loader; no PostgreSQL required."""

import json
from copy import deepcopy

import pytest

from scripts.seed_catalogue_demo import (
    SeedConflict,
    SeedReferenceError,
    seed_catalogue,
)
from scripts.validate_initial_data import read_initial_data


class FakeResult:
    def __init__(self, scalar=None, rows=None):
        self._scalar = scalar
        self._rows = rows or []

    def scalar_one_or_none(self):
        return self._scalar

    def mappings(self):
        return self

    def all(self):
        return self._rows

    def one_or_none(self):
        assert len(self._rows) <= 1
        return self._rows[0] if self._rows else None


class FakeCatalogueConnection:
    """Implements just the SQL contract used by the loader."""

    def __init__(self):
        self.establishments = {}
        self.programs = {}
        self.criteria = []
        self.next_establishment_id = 1
        self.next_program_id = 1

    def execute(self, statement, params=None):
        sql = str(statement)
        params = params or {}
        if "pg_advisory_xact_lock" in sql:
            return FakeResult()

        if "INSERT INTO public.etablissements" in sql:
            code = params["code"]
            if code in self.establishments:
                return FakeResult()
            self.establishments[code] = {**params, "id": self.next_establishment_id}
            self.next_establishment_id += 1
            return FakeResult(self.establishments[code]["id"])
        if "SELECT code, nom, ville, site_web, est_actif" in sql:
            row = self.establishments.get(params["code"])
            return FakeResult(rows=[deepcopy(row)] if row else [])
        if "SELECT id FROM public.etablissements" in sql:
            row = self.establishments.get(params["value"])
            return FakeResult(row["id"] if row else None)

        if "INSERT INTO public.formations_parcours" in sql:
            code = params["code_parcours"]
            if code in self.programs:
                return FakeResult()
            row = dict(params)
            row["tags_interets"] = json.loads(row["tags_interets"])
            row["id"] = self.next_program_id
            self.programs[code] = row
            self.next_program_id += 1
            return FakeResult(row["id"])
        if "SELECT etablissement_id, code_parcours" in sql:
            row = self.programs.get(params["code_parcours"])
            return FakeResult(rows=[deepcopy(row)] if row else [])
        if "SELECT id FROM public.formations_parcours" in sql:
            row = self.programs.get(params["value"])
            return FakeResult(row["id"] if row else None)

        if "SELECT id FROM public.criteres_admission" in sql:
            expected = dict(params)
            expected["filieres_acceptees"] = json.loads(expected.pop("filieres_acceptees_json"))
            rows = [
                {"id": row["id"]}
                for row in self.criteria
                if all(row[key] == value for key, value in expected.items())
            ]
            return FakeResult(rows=rows)
        if "INSERT INTO public.criteres_admission" in sql:
            row = dict(params)
            row["filieres_acceptees"] = json.loads(row.pop("filieres_acceptees_json"))
            row["id"] = len(self.criteria) + 1
            self.criteria.append(row)
            return FakeResult(row["id"])

        raise AssertionError(f"Unexpected SQL in unit test: {sql}")


def test_catalogue_seed_is_idempotent_without_criteria_unique_constraint():
    connection = FakeCatalogueConnection()
    fixture = read_initial_data()

    first = seed_catalogue(connection, fixture)
    second = seed_catalogue(connection, fixture)

    assert (first.establishments_inserted, first.programs_inserted, first.criteria_inserted) == (2, 2, 2)
    assert (second.establishments_reused, second.programs_reused, second.criteria_reused) == (2, 2, 2)
    assert len(connection.establishments) == 2
    assert len(connection.programs) == 2
    assert len(connection.criteria) == 2
    assert all("id" not in item.data.model_dump() for item in fixture.etablissements)


def test_catalogue_seed_aborts_when_business_code_matches_different_data():
    connection = FakeCatalogueConnection()
    fixture = read_initial_data()
    seed_catalogue(connection, fixture)
    connection.establishments["IIT"]["nom"] = "Existing row maintained by the team"

    with pytest.raises(SeedConflict, match="differs in: nom"):
        seed_catalogue(connection, fixture)


def test_catalogue_seed_rejects_duplicate_identical_criteria_rows():
    connection = FakeCatalogueConnection()
    fixture = read_initial_data()
    seed_catalogue(connection, fixture)
    connection.criteria.append(deepcopy(connection.criteria[0]))

    with pytest.raises(SeedConflict, match="Multiple identical admission criteria"):
        seed_catalogue(connection, fixture)


def test_catalogue_seed_fails_if_a_business_code_reference_is_missing():
    connection = FakeCatalogueConnection()
    fixture = read_initial_data()
    modified_program = fixture.formations_parcours[0].model_copy(
        update={"etablissement_code_ref": "MISSING"}
    )
    fixture = fixture.model_copy(update={"formations_parcours": [modified_program]})

    with pytest.raises(SeedReferenceError, match="No row found"):
        seed_catalogue(connection, fixture)
