<<<<<<< HEAD
import json
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Protocol
from app.catalogue_consultation.schemas import (
    CategorieTarif,
    GrilleTarif,
    LangueTarif,
    Programme,
    ProgrammeTarifISB,
    TarifsData,
    TarifsDataISB,
)

=======
"""Read-only repository used until the SA-12 SQL migration/repository exists.

This JSON adapter is deliberately replaceable and has no database side effects.
"""

import json
import unicodedata
from pathlib import Path
from typing import Protocol

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.catalogue_consultation.schemas import Programme
from app.catalogue_consultation.postgres_repository import PostgresCatalogueRepository
>>>>>>> origin/yasmin

DATA_FILE = Path(__file__).resolve().parent / "data" / "programmes.json"


def _normalize(text: str) -> str:
<<<<<<< HEAD
    """Minuscules et sans accents : 'Mécatronique' devient 'mecatronique'."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn")


class CatalogueRepository(Protocol):
    def find_all(
        self, etablissement: str | None, niveau: str | None, q: str | None
    ) -> list[Programme]: ...

=======
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(char for char in decomposed if unicodedata.category(char) != "Mn")


class CatalogueRepository(Protocol):
    def find_all(self, etablissement: str | None, niveau: str | None, q: str | None) -> list[Programme]: ...
>>>>>>> origin/yasmin
    def find_by_slug(self, slug: str) -> Programme | None: ...


class MockCatalogueRepository:
<<<<<<< HEAD
    """Lit programmes.json (provisoire).

    À remplacer par un dépôt SQL (même deux méthodes) quand les tables du
    catalogue (SA-12) existeront : seul get_repository() changera.
    """

    def __init__(self, data_file: Path = DATA_FILE) -> None:
        raw = json.loads(data_file.read_text(encoding="utf-8"))
        self._items = [Programme.model_validate(item) for item in raw]

    def _published(self) -> list[Programme]:
        return [p for p in self._items if p.statut == "publiee"]

    def find_all(
        self, etablissement: str | None, niveau: str | None, q: str | None
    ) -> list[Programme]:
        result = self._published()
        if etablissement:
            result = [p for p in result if p.etablissement == etablissement]
        if niveau:
            result = [p for p in result if p.niveau == niveau]
        if q:
            needle = _normalize(q.strip())
            result = [
                p
                for p in result
                if needle in _normalize(" ".join([p.nom, p.description, *p.motsCles]))
=======
    """In-memory view of candidate catalogue JSON; no SQL or SERIAL IDs."""

    def __init__(
        self,
        data_file: Path = DATA_FILE,
        *,
        active_establishments: set[str] | None = None,
    ) -> None:
        raw = json.loads(data_file.read_text(encoding="utf-8-sig"))
        # The source candidate used lowercase French status labels. Convert only
        # those known labels to the canonical SA-12 enum names.
        for item in raw:
            item["statut"] = {
                "publiee": "PUBLIE",
                "brouillon": "BROUILLON",
                "archive": "ARCHIVE",
            }.get(item.get("statut"), item.get("statut", "PUBLIE"))
        self._items = [Programme.model_validate(item) for item in raw]
        # Candidate demo institutions are provisionally treated as active.
        # Production must obtain this set from ``etablissements.est_actif``.
        self._active_establishments = (
            {"IIT", "ISB"} if active_establishments is None else set(active_establishments)
        )

    def _public(self) -> list[Programme]:
        return [
            row for row in self._items
            if row.statut == "PUBLIE" and row.etablissement in self._active_establishments
        ]

    def find_all(self, etablissement: str | None, niveau: str | None, q: str | None) -> list[Programme]:
        result = self._public()
        if etablissement:
            result = [row for row in result if row.etablissement == etablissement]
        if niveau:
            result = [row for row in result if row.niveau == niveau]
        if q:
            needle = _normalize(q.strip())
            result = [
                row for row in result
                if needle in _normalize(" ".join([row.nom, row.description, *row.motsCles]))
>>>>>>> origin/yasmin
            ]
        return result

    def find_by_slug(self, slug: str) -> Programme | None:
<<<<<<< HEAD
        return next((p for p in self._published() if p.slug == slug), None)


@lru_cache
def get_repository() -> CatalogueRepository:
    return MockCatalogueRepository()


TARIFS_IIT_FILE = (
    Path(__file__).resolve().parent / "data" / "tarifs_iit.json"
)


class TarifRepository(Protocol):
    """Contrat d'accès aux grilles tarifaires."""

    def find_grilles(
        self,
        programme_slug: str,
        categorie: CategorieTarif,
        langue: LangueTarif | None = None,
    ) -> list[GrilleTarif]: ...


class MockTarifRepository:
    """Lit les grilles tarifaires depuis un fichier JSON."""

    def __init__(self, data_file: Path = TARIFS_IIT_FILE) -> None:
        raw = json.loads(data_file.read_text(encoding="utf-8"))
        self._data = TarifsData.model_validate(raw)

    def find_grilles(
        self,
        programme_slug: str,
        categorie: CategorieTarif,
        langue: LangueTarif | None = None,
    ) -> list[GrilleTarif]:
        return [
            grille
            for grille in self._data.grilles
            if programme_slug in grille.programmes
            and grille.categorie == categorie
            and (langue is None or grille.langue == langue)
        ]


@lru_cache
def get_tarif_repository() -> TarifRepository:
    return MockTarifRepository()


TARIFS_ISB_FILE = (
    Path(__file__).resolve().parent / "data" / "tarifs_isb.json"
)


class TarifISBRepository(Protocol):
    """Contrat d'accès aux tarifs ISB."""

    def get_data(self) -> TarifsDataISB: ...

    def find_by_programme(
        self,
        programme_slug: str,
    ) -> ProgrammeTarifISB | None: ...


class MockTarifISBRepository:
    """Lit les tarifs ISB depuis un fichier JSON."""

    def __init__(self, data_file: Path = TARIFS_ISB_FILE) -> None:
        raw = json.loads(data_file.read_text(encoding="utf-8"))
        self._data = TarifsDataISB.model_validate(raw)

    def get_data(self) -> TarifsDataISB:
        return self._data

    def find_by_programme(
        self,
        programme_slug: str,
    ) -> ProgrammeTarifISB | None:
        return next(
            (
                programme
                for programme in self._data.programmes
                if programme.programme_slug == programme_slug
            ),
            None,
        )


@lru_cache
def get_tarif_isb_repository() -> TarifISBRepository:
    return MockTarifISBRepository()
=======
        return next((row for row in self._public() if row.slug == slug), None)


def get_repository(db: Session = Depends(get_db)) -> CatalogueRepository:
    """Use PostgreSQL in the application; tests may override this dependency with the mock."""
    return PostgresCatalogueRepository(db)
>>>>>>> origin/yasmin
