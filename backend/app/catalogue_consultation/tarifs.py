
from fastapi import HTTPException

from app.catalogue_consultation.repository import TarifRepository
from app.catalogue_consultation.schemas import (
    CategorieTarif,
    LangueTarif,
)
from app.catalogue_consultation.repository import TarifISBRepository


def obtenir_tarifs(
    programme_slug: str,
    annee: int,
    categorie: CategorieTarif,
    langue: LangueTarif | None,
    repository: TarifRepository,
) -> dict:
    """Retourne les tarifs officiels d'une formation."""

    grilles = repository.find_grilles(
        programme_slug=programme_slug,
        categorie=categorie,
    )

    if not grilles:
        raise HTTPException(
            status_code=404,
            detail="Les tarifs de cette formation ne sont pas disponibles.",
        )

    if langue is not None:
        grilles_exactes = [
            grille for grille in grilles
            if grille.langue == langue
        ]

        grilles_neutres = [
            grille for grille in grilles
            if grille.langue is None
        ]

        grilles = grilles_exactes or grilles_neutres

    if not grilles:
        raise HTTPException(
            status_code=404,
            detail="Aucune grille tarifaire disponible pour cette langue.",
        )

    if len(grilles) > 1:
        raise HTTPException(
            status_code=422,
            detail="Veuillez préciser la langue : FR ou ANG.",
        )

    grille = grilles[0]

    tarif_annee = next(
        (
            item for item in grille.annees
            if item.annee == annee
        ),
        None,
    )

    if tarif_annee is None:
        raise HTTPException(
            status_code=404,
            detail="Les tarifs de cette année ne sont pas disponibles.",
        )

    return {
        "programme_slug": programme_slug,
        "grille_id": grille.id,
        "annee": tarif_annee.annee,
        "categorie": grille.categorie,
        "langue": grille.langue,
        "devise": grille.devise,
        "droit_inscription": tarif_annee.droit_inscription,
        "scolarite": tarif_annee.scolarite,
        "total": tarif_annee.total,
        "modes_paiement": tarif_annee.modes_paiement,
        "source": grille.source,
    }

def obtenir_tarifs_isb(
    programme_slug: str,
    annee: int,
    repository: TarifISBRepository,
) -> dict:
    """Retourne les tarifs officiels ISB d'une formation."""

    programme = repository.find_by_programme(programme_slug)

    if programme is None:
        raise HTTPException(
            status_code=404,
            detail="Les tarifs de cette formation ne sont pas disponibles.",
        )

    tarif_annee = next(
        (item for item in programme.annees if item.annee == annee),
        None,
    )

    if tarif_annee is None:
        raise HTTPException(
            status_code=404,
            detail="Les tarifs de cette année ne sont pas disponibles.",
        )

    data = repository.get_data()

    return {
        "programme_slug": programme_slug,
        "etablissement": "ISB",
        "annee_academique": data.annee_academique,
        "annee": tarif_annee.annee,
        "devise": data.devise,
        "tarif_ttc": tarif_annee.tarif_ttc,
        "frais_inscription": programme.frais_inscription,
        "mensualite": tarif_annee.mensualite,
        "nombre_mensualites": data.nombre_mensualites,
        "periode_mensualites": data.periode_mensualites,
        "paiement_quatre_echeances": data.paiement_quatre_echeances,
        "paiement_comptant": data.paiement_comptant,
        "source": data.source,
    }
