"""Unit tests for fictional SA-18 tariff validation and seeding."""

from copy import deepcopy
from decimal import Decimal
import json
import re

import pytest

from scripts.seed_tariffs_demo import SeedConflict, SeedReferenceError, seed_tariffs
from scripts.validate_tariff_data import (
    FIXTURE_PATH,
    TariffDataError,
    read_tariff_data,
    validate_tariff_data,
)


class FakeResult:
    def __init__(self, scalar=None, rows=None):
        self.scalar = scalar
        self.rows = rows or []

    def scalar_one_or_none(self):
        return self.scalar

    def mappings(self):
        return self

    def one_or_none(self):
        assert len(self.rows) <= 1
        return self.rows[0] if self.rows else None


class FakeTariffConnection:
    """In-memory implementation of the SQL statements used by the tariff seed."""

    def __init__(self):
        self.formations = {
            "DEMO-IIT-INFO-LIC": 11,
            "DEMO-ISB-GEST-LIC": 12,
        }
        self.rows = {}
        self.next_id = 100

    def execute(self, statement, params=None):
        sql = str(statement)
        params = params or {}
        if "pg_advisory_xact_lock" in sql:
            return FakeResult()
        if sql.startswith("SELECT id FROM public.formations_parcours"):
            return FakeResult(self.formations.get(params["code"]))
        if sql.startswith("INSERT INTO public.tarifs_formation"):
            key = params["seed_key"]
            if key in self.rows:
                return FakeResult()
            self.rows[key] = {**params, "id": self.next_id}
            self.next_id += 1
            return FakeResult(self.rows[key]["id"])
        if sql.startswith("SELECT ") and "FROM public.tarifs_formation WHERE seed_key" in sql:
            row = self.rows.get(params["seed_key"])
            return FakeResult(rows=[deepcopy(row)] if row else [])
        raise AssertionError(f"Unexpected SQL in fake tariff repository: {sql}")


def _payload():
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"), parse_float=Decimal)


def _assert_invalid(payload):
    with pytest.raises(TariffDataError, match="validation failed"):
        validate_tariff_data(payload)


def test_fixture_uses_decimal_and_covers_both_demo_formations():
    fixture = read_tariff_data()
    assert fixture.metadata.status == "demo_only_not_official"
    assert len(fixture.tarifs) == 4
    assert all(isinstance(item.data.montant, Decimal) for item in fixture.tarifs)
    assert {item.formation_code_ref for item in fixture.tarifs} == {
        "DEMO-IIT-INFO-LIC", "DEMO-ISB-GEST-LIC"
    }
    assert all(item.provisional is True for item in fixture.tarifs)
    assert all(item.data.origine_donnee == "DEMO" for item in fixture.tarifs)


@pytest.mark.parametrize("amount", [-1, Decimal("1.1234"), Decimal("1000000000.000")])
def test_fixture_rejects_negative_or_invalid_precision_amount(amount):
    payload = _payload()
    payload["tarifs"][0]["data"]["montant"] = amount
    _assert_invalid(payload)


def test_fixture_rejects_float_amount_input():
    payload = _payload()
    payload["tarifs"][0]["data"]["montant"] = 1.25
    _assert_invalid(payload)


@pytest.mark.parametrize("currency", ["tnd", "EURO", "TN", "T1D"])
def test_fixture_rejects_invalid_currency(currency):
    payload = _payload()
    payload["tarifs"][0]["data"]["devise"] = currency
    _assert_invalid(payload)


def test_fixture_rejects_inverted_validity_dates():
    payload = _payload()
    payload["tarifs"][0]["data"]["valide_du"] = "2027-09-01"
    payload["tarifs"][0]["data"]["valide_jusqu_au"] = "2027-08-31"
    _assert_invalid(payload)


def test_fixture_rejects_non_demo_origin():
    payload = _payload()
    payload["tarifs"][0]["data"]["origine_donnee"] = "OFFICIEL"
    _assert_invalid(payload)


def test_fixture_rejects_unknown_formation_code():
    payload = _payload()
    payload["tarifs"][0]["formation_code_ref"] = "UNKNOWN-FORMATION"
    _assert_invalid(payload)


def test_fixture_rejects_duplicate_seed_keys():
    payload = _payload()
    payload["tarifs"][1]["seed_key"] = payload["tarifs"][0]["seed_key"]
    _assert_invalid(payload)


def test_seed_inserts_and_reuses_all_tariffs_exactly():
    connection = FakeTariffConnection()
    fixture = read_tariff_data()
    first = seed_tariffs(connection, fixture)
    second = seed_tariffs(connection, fixture)
    assert (first.tariffs_inserted, first.tariffs_reused) == (4, 0)
    assert (second.tariffs_inserted, second.tariffs_reused) == (0, 4)
    assert len(connection.rows) == 4
    assert all(isinstance(row["montant"], Decimal) for row in connection.rows.values())


def test_seed_rejects_unknown_formation_at_repository_boundary():
    connection = FakeTariffConnection()
    del connection.formations["DEMO-IIT-INFO-LIC"]
    with pytest.raises(SeedReferenceError):
        seed_tariffs(connection, read_tariff_data())
    assert connection.rows == {}


def test_seed_conflict_does_not_overwrite_existing_row():
    connection = FakeTariffConnection()
    fixture = read_tariff_data()
    seed_tariffs(connection, fixture)
    key = fixture.tarifs[0].seed_key
    original = deepcopy(connection.rows[key])
    connection.rows[key]["montant"] = Decimal("999.999")

    with pytest.raises(SeedConflict, match="montant"):
        seed_tariffs(connection, fixture)
    assert connection.rows[key]["montant"] == Decimal("999.999")
    assert connection.rows[key]["id"] == original["id"]
