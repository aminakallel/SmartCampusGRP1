<<<<<<< HEAD
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.catalogue_consultation.repository import (
    CatalogueRepository,
    TarifISBRepository,
    TarifRepository,
    get_repository,
    get_tarif_isb_repository,
    get_tarif_repository,
)

from app.catalogue_consultation.schemas import (
    CategorieTarif,
    Etablissement,
    LangueTarif,
    Niveau,
    ProgrammePublic,
)
from app.catalogue_consultation.tarifs import (
    obtenir_tarifs,
    obtenir_tarifs_isb,
)

# Lecture seule (SA-21). La gestion (création, modification, suppression) est SA-20.
router = APIRouter(prefix="/api/catalogue", tags=["Catalogue (consultation)"])
Repo = Annotated[CatalogueRepository, Depends(get_repository)]
TarifRepo = Annotated[
    TarifRepository,
    Depends(get_tarif_repository),
]
TarifISBRepo = Annotated[
    TarifISBRepository,
    Depends(get_tarif_isb_repository),
=======
"""SA-21 public, read-only catalogue endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BeforeValidator, StringConstraints

from app.catalogue_consultation.repository import CatalogueRepository, get_repository
from app.catalogue_consultation.schemas import Etablissement, Niveau, ProgrammePublic

router = APIRouter(prefix="/api/v1/catalogue", tags=["Catalogue (consultation)"])
RepositoryDependency = Annotated[CatalogueRepository, Depends(get_repository)]


def _strip_search_query(value: str | None) -> str | None:
    """Trim optional search input before enforcing its normalized length."""
    return value.strip() if value is not None else None


SearchTerm = Annotated[
    str,
    BeforeValidator(_strip_search_query),
    StringConstraints(
        min_length=2,
        max_length=100,
    ),
>>>>>>> origin/yasmin
]


@router.get(
    "/programmes",
    response_model=list[ProgrammePublic],
    summary="Lister les formations publiées",
)
def list_programmes(
<<<<<<< HEAD
    repo: Repo,
    etablissement: Etablissement | None = None,
    niveau: Niveau | None = None,
    q: Annotated[
        str | None,
        Query(min_length=2, max_length=100, description="Recherche texte, sans accents ni majuscules"),
    ] = None,
):
=======
    repo: RepositoryDependency,
    etablissement: Etablissement | None = None,
    niveau: Niveau | None = None,
    q: Annotated[SearchTerm | None, Query(
        description="Recherche dans le catalogue (2 à 100 caractères après trim)."
    )] = None,
) -> list[ProgrammePublic]:
>>>>>>> origin/yasmin
    return repo.find_all(etablissement, niveau, q)


@router.get(
<<<<<<< HEAD
    "/programmes/{slug}/tarifs",
    summary="Consulter les tarifs officiels d'une formation",
)
def get_tarifs(
    slug: str,
    annee: Annotated[int, Query(ge=1)],
    repo: Repo,
    tarif_repo: TarifRepo,
    tarif_isb_repo: TarifISBRepo,
    categorie: CategorieTarif | None = None,
    langue: LangueTarif | None = None,
):
    programme = repo.find_by_slug(slug)

    if programme is None:
        raise HTTPException(
            status_code=404,
            detail="Formation introuvable.",
        )

    if programme.etablissement == "IIT":
        if categorie is None:
            raise HTTPException(
                status_code=422,
                detail="Le paramètre 'categorie' est obligatoire pour les tarifs IIT.",
            )

        return obtenir_tarifs(
            programme_slug=slug,
            annee=annee,
            categorie=categorie,
            langue=langue,
            repository=tarif_repo,
        )

    if programme.etablissement == "ISB":
        return obtenir_tarifs_isb(
            programme_slug=slug,
            annee=annee,
            repository=tarif_isb_repo,
        )

    raise HTTPException(
        status_code=404,
        detail="Les tarifs de cet établissement ne sont pas disponibles.",
    )
@router.get(
=======
>>>>>>> origin/yasmin
    "/programmes/{slug}",
    response_model=ProgrammePublic,
    summary="Détail d'une formation publiée",
    responses={404: {"description": "Formation introuvable"}},
)
<<<<<<< HEAD
def get_programme(slug: str, repo: Repo):
    programme = repo.find_by_slug(slug)

    if programme is None:
        raise HTTPException(
            status_code=404,
            detail="Formation introuvable.",
        )

=======
def get_programme(slug: str, repo: RepositoryDependency) -> ProgrammePublic:
    programme = repo.find_by_slug(slug)
    if programme is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Formation introuvable.")
>>>>>>> origin/yasmin
    return programme
