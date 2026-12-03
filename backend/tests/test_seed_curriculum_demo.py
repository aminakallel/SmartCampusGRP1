"""Unit tests for curriculum fixture validation and idempotent seeding."""

from copy import deepcopy
from decimal import Decimal
import json
import re

import pytest

from scripts.seed_curriculum_demo import SeedConflict, seed_curriculum
from scripts.validate_curriculum_data import (
    FIXTURE_PATH,
    CurriculumDataError,
    read_curriculum_data,
    validate_curriculum_data,
)
from scripts.validate_initial_data import read_initial_data


class FakeResult:
    def __init__(self, scalar=None, rows=None):
        self.scalar = scalar
        self.rows = rows or []

    def scalar_one_or_none(self):
        return self.scalar

    def scalar_one(self):
        assert self.scalar is not None
        return self.scalar

    def mappings(self):
        return self

    def one_or_none(self):
        assert len(self.rows) <= 1
        return self.rows[0] if self.rows else None


class FakeCurriculumConnection:
    """Minimal in-memory repository for the SQL contract of the seed."""

    def __init__(self):
        self.rows = {
            "formations_parcours": {
                "DEMO-IIT-INFO-LIC": {"id": 11},
                "DEMO-ISB-GEST-LIC": {"id": 12},
            }
        }
        self.next_id = 100

    def execute(self, statement, params=None):
        sql = str(statement)
        params = params or {}
        if "pg_advisory_xact_lock" in sql:
            return FakeResult()
        if sql.startswith("SELECT id FROM public.formations_parcours"):
            row = self.rows["formations_parcours"].get(params["code"])
            return FakeResult(row["id"] if row else None)
        if sql.startswith("INSERT INTO public."):
            table = re.search(r"INSERT INTO public\.([a-z_]+)", sql).group(1)
            table_rows = self.rows.setdefault(table, {})
            seed_key = params["seed_key"]
            if seed_key in table_rows:
                return FakeResult()
            row = {**params, "id": self.next_id}
            self.next_id += 1
            table_rows[seed_key] = row
            return FakeResult(row["id"])
        select = re.search(r"FROM public\.([a-z_]+) WHERE seed_key", sql)
        if select:
            table = select.group(1)
            row = self.rows.get(table, {}).get(params["seed_key"])
            if row is None:
                return FakeResult()
            if sql.startswith("SELECT id FROM"):
                return FakeResult(row["id"])
            return FakeResult(rows=[deepcopy(row)])
        raise AssertionError(f"Unexpected SQL in fake repository: {sql}")


def _read_payload():
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"), parse_float=Decimal)


def _assert_invalid(payload):
    with pytest.raises(CurriculumDataError, match="validation failed"):
        validate_curriculum_data(payload)


def _fixture_with_credit(value: Decimal):
    fixture = read_curriculum_data()
    programs = list(fixture.programmes_pedagogiques)
    program = programs[0]
    semesters = list(program.semestres)
    semester = semesters[0]
    modules = list(semester.modules)
    module = modules[0]
    subjects = list(module.matieres)
    subjects[0] = subjects[0].model_copy(update={"credits": value})
    modules[0] = module.model_copy(update={"matieres": subjects})
    semesters[0] = semester.model_copy(update={"modules": modules})
    programs[0] = program.model_copy(update={"semestres": semesters})
    return fixture.model_copy(update={"programmes_pedagogiques": programs})


def test_curriculum_fixture_has_consistent_demo_records_for_both_institutions():
    fixture = read_curriculum_data()
    catalogue = {
        item.data.code_parcours: item.etablissement_code_ref
        for item in read_initial_data().formations_parcours
    }

    assert fixture.metadata.status == "demo_only_not_official"
    assert {catalogue[item.formation_code_ref] for item in fixture.specialites} == {"IIT", "ISB"}
    assert all(item.origine_donnee == "DEMO" for item in fixture.specialites)
    assert all(item.origine_donnee == "DEMO" for item in fixture.programmes_pedagogiques)
    assert all(subject.credits is None for program in fixture.programmes_pedagogiques
               for semester in program.semestres for module in semester.modules
               for subject in module.matieres)


def test_curriculum_seed_is_idempotent_and_resolves_parent_ids():
    connection = FakeCurriculumConnection()
    fixture = read_curriculum_data()
    first = seed_curriculum(connection, fixture)
    second = seed_curriculum(connection, fixture)

    assert (first.specialties_inserted, first.programs_inserted,
            first.semesters_inserted, first.modules_inserted,
            first.subjects_inserted) == (2, 2, 4, 4, 6)
    assert (second.specialties_reused, second.programs_reused,
            second.semesters_reused, second.modules_reused,
            second.subjects_reused) == (2, 2, 4, 4, 6)
    assert len(connection.rows["specialites"]) == 2
    assert len(connection.rows["programmes_pedagogiques"]) == 2
    assert len(connection.rows["semestres"]) == 4
    assert len(connection.rows["modules"]) == 4
    assert len(connection.rows["matieres"]) == 6


def test_curriculum_seed_rejects_existing_seed_key_with_different_content():
    connection = FakeCurriculumConnection()
    fixture = read_curriculum_data()
    seed_curriculum(connection, fixture)
    connection.rows["specialites"]["sa18-demo-iit-info-specialite"]["libelle"] = "edited"

    with pytest.raises(SeedConflict, match="differs in: libelle"):
        seed_curriculum(connection, fixture)


def test_curriculum_fixture_rejects_unknown_formation_reference():
    payload = _read_payload()
    payload["specialites"][0]["formation_code_ref"] = "UNKNOWN-CODE"
    _assert_invalid(payload)


def test_curriculum_fixture_rejects_specialty_from_another_formation():
    payload = _read_payload()
    payload["programmes_pedagogiques"][0]["specialite_seed_key_ref"] = "sa18-demo-isb-gestion-specialite"
    _assert_invalid(payload)


def test_curriculum_fixture_rejects_duplicate_specialty_business_code():
    payload = _read_payload()
    duplicate = deepcopy(payload["specialites"][0])
    duplicate["seed_key"] = "sa18-demo-iit-specialty-duplicate-code"
    payload["specialites"].append(duplicate)
    _assert_invalid(payload)


def test_curriculum_fixture_rejects_duplicate_semester_number():
    payload = _read_payload()
    duplicate = deepcopy(payload["programmes_pedagogiques"][0]["semestres"][0])
    duplicate["seed_key"] = "sa18-demo-iit-semester-duplicate-number"
    payload["programmes_pedagogiques"][0]["semestres"].append(duplicate)
    _assert_invalid(payload)


def test_curriculum_fixture_rejects_duplicate_module_code_in_semester():
    payload = _read_payload()
    modules = payload["programmes_pedagogiques"][0]["semestres"][0]["modules"]
    duplicate = deepcopy(modules[0])
    duplicate["seed_key"] = "sa18-demo-iit-module-duplicate-code"
    modules.append(duplicate)
    _assert_invalid(payload)


def test_curriculum_fixture_rejects_duplicate_subject_code_in_module():
    payload = _read_payload()
    subjects = payload["programmes_pedagogiques"][0]["semestres"][0]["modules"][0]["matieres"]
    duplicate = deepcopy(subjects[0])
    duplicate["seed_key"] = "sa18-demo-iit-subject-duplicate-code"
    subjects.append(duplicate)
    _assert_invalid(payload)


def test_decimal_credits_accept_two_places_and_are_reused_exactly():
    fixture = _fixture_with_credit(Decimal("3.50"))
    connection = FakeCurriculumConnection()

    first = seed_curriculum(connection, fixture)
    second = seed_curriculum(connection, fixture)

    subject_key = fixture.programmes_pedagogiques[0].semestres[0].modules[0].matieres[0].seed_key
    assert connection.rows["matieres"][subject_key]["credits"] == Decimal("3.50")
    assert first.subjects_inserted == 6
    assert second.subjects_reused == 6


@pytest.mark.parametrize("invalid_credit", [Decimal("3.501"), Decimal("1000.00")])
def test_curriculum_fixture_rejects_credits_outside_numeric_5_2(invalid_credit):
    payload = _read_payload()
    payload["programmes_pedagogiques"][0]["semestres"][0]["modules"][0]["matieres"][0]["credits"] = invalid_credit
    _assert_invalid(payload)
