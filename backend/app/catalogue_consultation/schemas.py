<<<<<<< HEAD
﻿from datetime import date as Date
from decimal import Decimal
=======
"""Catalogue response and query types derived from the SA-21 candidate.

The public resource remains slug-addressed pending coordination with the SA-12
SERIAL identifier contract for the shared ``/api/v1/formations`` API.
"""

>>>>>>> origin/yasmin
from typing import Literal

from pydantic import BaseModel, Field

Etablissement = Literal["IIT", "ISB"]
Niveau = Literal["Licence", "Préparatoire", "Ingénierie", "Master", "Architecture"]
<<<<<<< HEAD
Statut = Literal["publiee", "brouillon"]
Devise = Literal["DT", "EUR"]


class ProgrammePublic(BaseModel):
    """Ce que l'API de consultation renvoie (sans le statut interne)."""
=======
Statut = Literal["BROUILLON", "PUBLIE", "ARCHIVE"]


class ProgrammePublic(BaseModel):
    """Public fields; internal lifecycle status is intentionally omitted."""
>>>>>>> origin/yasmin

    id: str
    slug: str
    nom: str
    etablissement: Etablissement
    niveau: Niveau
    duree: str
    description: str
    prerequis: list[str] = Field(default_factory=list)
    debouches: list[str] = Field(default_factory=list)
    motsCles: list[str] = Field(default_factory=list)
    lien: str | None = None


class Programme(ProgrammePublic):
<<<<<<< HEAD
    """Version complète avec le statut interne."""

    statut: Statut = "publiee"

CategorieTarif = Literal["national", "etranger"]
LangueTarif = Literal["FR", "ANG"]


class SourceTarif(BaseModel):
    """Document officiel à l'origine de la grille tarifaire."""

    document: str
    date: Date | None = None
    version: str | None = None


class PaiementMensuel(BaseModel):
    """Échéancier de paiement mensuel."""

    premiere_echeance: Decimal = Field(ge=0)
    echeances_suivantes: Decimal = Field(ge=0)
    nombre_echeances_suivantes: int = Field(ge=0)


class ModesPaiement(BaseModel):
    """Modes de paiement disponibles pour une année."""

    mensuel: PaiementMensuel | None = None
    trimestriel: list[Decimal] | None = None
    semestriel: list[Decimal] | None = None


class AnneeTarif(BaseModel):
    """Tarifs officiels d'une année d'études."""

    annee: int = Field(ge=1)
    droit_inscription: Decimal = Field(ge=0)
    scolarite: Decimal = Field(ge=0)
    total: Decimal = Field(ge=0)
    modes_paiement: ModesPaiement


class GrilleTarif(BaseModel):
    """Grille tarifaire applicable à une ou plusieurs formations."""

    id: str
    programmes: list[str]
    categorie: CategorieTarif
    langue: LangueTarif | None = None
    devise: Devise
    source: SourceTarif
    annees: list[AnneeTarif]


class TarifsData(BaseModel):
    """Fichier complet des grilles tarifaires d'un établissement."""

    etablissement: Etablissement
    devise_par_categorie: dict[CategorieTarif, Devise]
    grilles: list[GrilleTarif]


class EcheanceISB(BaseModel):
    """Une échéance du paiement en quatre versements."""

    pourcentage: Decimal = Field(ge=0, le=100)
    condition: str


class PaiementQuatreEcheancesISB(BaseModel):
    """Paiement réparti sur quatre échéances."""

    nombre_echeances: int = 4
    echeances: list[EcheanceISB]


class PaiementComptantISB(BaseModel):
    """Paiement intégral avec remise éventuelle."""

    remise_pourcentage: Decimal = Field(ge=0, le=100)
    date_limite: Date
    condition: str



class AnneeTarifISB(BaseModel):
    """Tarifs ISB publiés pour une année d'études."""

    annee: int = Field(ge=1)
    tarif_ttc: Decimal | None = Field(default=None, ge=0)
    mensualite: Decimal | None = Field(default=None, ge=0)


class ProgrammeTarifISB(BaseModel):
    """Tarifs disponibles pour une formation ISB."""

    programme_slug: str
    frais_inscription: Decimal | None = Field(default=None, ge=0)
    annees: list[AnneeTarifISB]


class TarifsDataISB(BaseModel):
    """Grille tarifaire officielle ISB."""

    etablissement: Literal["ISB"]
    annee_academique: str
    devise: Devise = "DT"
    source: SourceTarif
    nombre_mensualites: int = 10
    periode_mensualites: str
    paiement_quatre_echeances: PaiementQuatreEcheancesISB
    paiement_comptant: PaiementComptantISB
    programmes: list[ProgrammeTarifISB]

=======
    """Internal JSON-backed record, including the SA-12 publication status."""

    statut: Statut = "PUBLIE"
>>>>>>> origin/yasmin
