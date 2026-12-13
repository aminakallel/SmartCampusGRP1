"""Validate SA-18 pedagogical demo data without database access."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from scripts.validate_initial_data import read_initial_data

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "seed_data" / "initial_curriculum_data.json"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DemoMetadata(StrictModel):
    task: Literal["SA-18"]
    purpose: str = Field(min_length=1)
    status: Literal["demo_only_not_official"]
    notes: list[str] = Field(min_length=1)
    required_before_official_data: list[str] = Field(min_length=1)


class Specialty(StrictModel):
    seed_key: str = Field(min_length=1, max_length=100)
    formation_code_ref: str = Field(min_length=1, max_length=40)
    code: str = Field(min_length=1, max_length=40)
    libelle: str = Field(min_length=1, max_length=160)
    origine_donnee: Literal["OFFICIEL", "DEMO"]
    source_reference: str = Field(min_length=1, max_length=255)
    source_url: str | None = Field(default=None, max_length=255)


class Subject(StrictModel):
    seed_key: str = Field(min_length=1, max_length=100)
    code: str = Field(min_length=1, max_length=40)
    intitule: str = Field(min_length=1, max_length=180)
    description: str | None = None
    credits: Decimal | None = Field(
        default=None,
        ge=Decimal("0.00"),
        le=Decimal("999.99"),
        max_digits=5,
        decimal_places=2,
    )
    origine_donnee: Literal["OFFICIEL", "DEMO"]
    source_reference: str = Field(min_length=1, max_length=255)
    source_url: str | None = Field(default=None, max_length=255)


class Module(StrictModel):
    seed_key: str = Field(min_length=1, max_length=100)
    code: str = Field(min_length=1, max_length=40)
    intitule: str = Field(min_length=1, max_length=160)
    ordre: int = Field(ge=1, le=32767)
    origine_donnee: Literal["OFFICIEL", "DEMO"]
    source_reference: str = Field(min_length=1, max_length=255)
    source_url: str | None = Field(default=None, max_length=255)
    matieres: list[Subject] = Field(min_length=1)


class Semester(StrictModel):
    seed_key: str = Field(min_length=1, max_length=100)
    numero: int = Field(ge=1, le=20)
    intitule: str = Field(min_length=1, max_length=120)
    origine_donnee: Literal["OFFICIEL", "DEMO"]
    source_reference: str = Field(min_length=1, max_length=255)
    source_url: str | None = Field(default=None, max_length=255)
    modules: list[Module] = Field(min_length=1)


class PedagogicalProgram(StrictModel):
    seed_key: str = Field(min_length=1, max_length=100)
    formation_code_ref: str = Field(min_length=1, max_length=40)
    specialite_seed_key_ref: str | None = Field(default=None, max_length=100)
    code_programme: str = Field(min_length=1, max_length=40)
    intitule: str = Field(min_length=1, max_length=200)
    annee_academique: str | None = Field(default=None, max_length=20)
    origine_donnee: Literal["OFFICIEL", "DEMO"]
    source_reference: str = Field(min_length=1, max_length=255)
    source_url: str | None = Field(default=None, max_length=255)
    semestres: list[Semester] = Field(min_length=1)


class CurriculumDocument(StrictModel):
    metadata: DemoMetadata = Field(alias="_metadata")
    specialites: list[Specialty]
    programmes_pedagogiques: list[PedagogicalProgram] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_refs_and_keys(self) -> "CurriculumDocument":
        catalogue = read_initial_data()
        formation_codes = {record.data.code_parcours for record in catalogue.formations_parcours}
        specialty_keys = [item.seed_key for item in self.specialites]
        if len(specialty_keys) != len(set(specialty_keys)):
            raise ValueError("specialty seed keys must be unique")
        specialty_by_key = {item.seed_key: item for item in self.specialites}
        specialty_business_keys = [
            (item.formation_code_ref, item.code) for item in self.specialites
        ]
        if len(specialty_business_keys) != len(set(specialty_business_keys)):
            raise ValueError("specialty codes must be unique within a formation")
        for specialty in self.specialites:
            if specialty.formation_code_ref not in formation_codes:
                raise ValueError("specialty references an unknown SA-12 formation code")

        all_keys: list[str] = list(specialty_keys)
        programme_keys: set[str] = set()
        for programme in self.programmes_pedagogiques:
            if programme.formation_code_ref not in formation_codes:
                raise ValueError("pedagogical program references an unknown SA-12 formation code")
            if programme.specialite_seed_key_ref:
                specialty = specialty_by_key.get(programme.specialite_seed_key_ref)
                if specialty is None or specialty.formation_code_ref != programme.formation_code_ref:
                    raise ValueError("program specialty is missing or belongs to another formation")
            if programme.seed_key in programme_keys:
                raise ValueError("pedagogical program seed keys must be unique")
            programme_keys.add(programme.seed_key)
            all_keys.append(programme.seed_key)
            semester_numbers = [item.numero for item in programme.semestres]
            if len(semester_numbers) != len(set(semester_numbers)):
                raise ValueError("semester numbers must be unique within a pedagogical program")
            for semester in programme.semestres:
                all_keys.append(semester.seed_key)
                module_codes = [module.code for module in semester.modules]
                if len(module_codes) != len(set(module_codes)):
                    raise ValueError("module codes must be unique within a semester")
                for module in semester.modules:
                    all_keys.append(module.seed_key)
                    subject_codes = [subject.code for subject in module.matieres]
                    if len(subject_codes) != len(set(subject_codes)):
                        raise ValueError("subject codes must be unique within a module")
                    for subject in module.matieres:
                        all_keys.append(subject.seed_key)
        if len(all_keys) != len(set(all_keys)):
            raise ValueError("all curriculum seed keys must be unique")

        for item in [*self.specialites, *self.programmes_pedagogiques]:
            if item.origine_donnee == "OFFICIEL" and item.source_url is None:
                raise ValueError("official curriculum records require a source URL")
        for programme in self.programmes_pedagogiques:
            for semester in programme.semestres:
                if semester.origine_donnee == "OFFICIEL" and semester.source_url is None:
                    raise ValueError("official semesters require a source URL")
                for module in semester.modules:
                    if module.origine_donnee == "OFFICIEL" and module.source_url is None:
                        raise ValueError("official modules require a source URL")
                    for subject in module.matieres:
                        if subject.origine_donnee == "OFFICIEL" and subject.source_url is None:
                            raise ValueError("official subjects require a source URL")
        return self


class CurriculumDataError(ValueError):
    """Safe validation error for the SA-18 curriculum fixture."""


def validate_curriculum_data(payload: object) -> CurriculumDocument:
    try:
        return CurriculumDocument.model_validate(payload)
    except (ValidationError, ValueError) as exc:
        count = exc.error_count() if isinstance(exc, ValidationError) else 1
        raise CurriculumDataError(f"SA-18 curriculum fixture validation failed ({count} error(s)).") from None


def read_curriculum_data(path: Path = FIXTURE_PATH) -> CurriculumDocument:
    try:
        payload = json.loads(
            path.read_text(encoding="utf-8"),
            parse_float=Decimal,
        )
    except FileNotFoundError:
        raise CurriculumDataError("SA-18 curriculum fixture file is missing.") from None
    except (OSError, UnicodeError):
        raise CurriculumDataError("SA-18 curriculum fixture could not be read.") from None
    except json.JSONDecodeError:
        raise CurriculumDataError("SA-18 curriculum fixture is not valid JSON.") from None
    return validate_curriculum_data(payload)


if __name__ == "__main__":
    document = read_curriculum_data()
    programme_count = len(document.programmes_pedagogiques)
    semester_count = sum(len(item.semestres) for item in document.programmes_pedagogiques)
    module_count = sum(len(sem.modules) for item in document.programmes_pedagogiques for sem in item.semestres)
    subject_count = sum(len(mod.matieres) for item in document.programmes_pedagogiques for sem in item.semestres for mod in sem.modules)
    print(f"Validated provisional SA-18 curriculum fixture: {len(document.specialites)} specialties, {programme_count} plans, {semester_count} semesters, {module_count} modules, {subject_count} subjects.")
