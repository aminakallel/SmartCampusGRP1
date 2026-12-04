"""Validate fictional SA-18 tariff fixtures without database access."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from scripts.validate_initial_data import read_initial_data

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "seed_data" / "initial_tariffs.json"
EXPECTED_FORMATION_CODES = {"DEMO-IIT-INFO-LIC", "DEMO-ISB-GEST-LIC"}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TariffMetadata(StrictModel):
    task: Literal["SA-18"]
    status: Literal["demo_only_not_official"]
    notice: str = Field(min_length=1)


class TariffData(StrictModel):
    type_frais: Literal["SCOLARITE", "INSCRIPTION"]
    montant: Decimal = Field(ge=Decimal("0"), max_digits=12, decimal_places=3)
    devise: str = Field(pattern=r"^[A-Z]{3}$", min_length=3, max_length=3)
    valide_du: date
    valide_jusqu_au: date | None = None
    origine_donnee: Literal["DEMO"]
    source_reference: str = Field(min_length=1, max_length=255)
    source_url: str | None = Field(default=None, max_length=255)

    @field_validator("montant", mode="before")
    @classmethod
    def require_decimal_input(cls, value: object) -> Decimal:
        if isinstance(value, float):
            raise ValueError("montant must not be represented as float")
        if isinstance(value, Decimal):
            return value
        if isinstance(value, int):
            return Decimal(value)
        if isinstance(value, str):
            try:
                return Decimal(value)
            except InvalidOperation:
                raise ValueError("montant must be a decimal number") from None
        raise ValueError("montant must be a decimal number")

    @model_validator(mode="after")
    def validate_demo_provenance(self) -> "TariffData":
        if self.valide_jusqu_au is not None and self.valide_jusqu_au < self.valide_du:
            raise ValueError("valide_jusqu_au must not precede valide_du")
        reference = self.source_reference.casefold()
        if "fictif" not in reference or "test" not in reference or "non officiel" not in reference:
            raise ValueError("demo tariff source_reference must identify fictitious test data as non-official")
        return self


class TariffRecord(StrictModel):
    seed_key: str = Field(min_length=1, max_length=100)
    formation_code_ref: str = Field(min_length=1, max_length=40)
    provisional: Literal[True]
    data: TariffData


class TariffDocument(StrictModel):
    metadata: TariffMetadata = Field(alias="_metadata")
    tarifs: list[TariffRecord] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_references_and_identities(self) -> "TariffDocument":
        keys = [item.seed_key for item in self.tarifs]
        if len(keys) != len(set(keys)):
            raise ValueError("tariff seed keys must be unique")

        catalogue = read_initial_data()
        known_codes = {record.data.code_parcours for record in catalogue.formations_parcours}
        unknown = {item.formation_code_ref for item in self.tarifs} - known_codes
        if unknown:
            raise ValueError("tariff references an unknown SA-12 formation code")
        if {item.formation_code_ref for item in self.tarifs} != EXPECTED_FORMATION_CODES:
            raise ValueError("demo tariffs must cover the configured IIT and ISB demo formations")

        pairs = [(item.formation_code_ref, item.data.type_frais) for item in self.tarifs]
        if len(pairs) != len(set(pairs)):
            raise ValueError("duplicate demo tariff type for a formation")
        if set(pairs) != {
            (code, kind)
            for code in EXPECTED_FORMATION_CODES
            for kind in ("SCOLARITE", "INSCRIPTION")
        }:
            raise ValueError("demo tariffs must include tuition and registration for IIT and ISB")
        return self


class TariffDataError(ValueError):
    """Safe validation error for the SA-18 tariff fixture."""


def validate_tariff_data(payload: object) -> TariffDocument:
    try:
        return TariffDocument.model_validate(payload)
    except (ValidationError, ValueError) as exc:
        count = exc.error_count() if isinstance(exc, ValidationError) else 1
        raise TariffDataError(f"SA-18 tariff fixture validation failed ({count} error(s)).") from None


def read_tariff_data(path: Path = FIXTURE_PATH) -> TariffDocument:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    except FileNotFoundError:
        raise TariffDataError("SA-18 tariff fixture file is missing.") from None
    except (OSError, UnicodeError):
        raise TariffDataError("SA-18 tariff fixture could not be read.") from None
    except json.JSONDecodeError:
        raise TariffDataError("SA-18 tariff fixture is not valid JSON.") from None
    return validate_tariff_data(payload)


if __name__ == "__main__":
    fixture = read_tariff_data()
    print(f"Validated provisional SA-18 tariff fixture: {len(fixture.tarifs)} fictitious tariff rows.")
