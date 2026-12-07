"""PostgreSQL-backed implementation of the public catalogue repository."""

from __future__ import annotations

import unicodedata

from sqlalchemy import String, bindparam, text
from sqlalchemy.orm import Session

from app.catalogue_consultation.schemas import Niveau, Programme

# Explicit mapping for the levels present in the checked-in catalogue JSON.
# Unknown database types are rejected rather than guessed.
TYPE_PARCOURS_TO_NIVEAU: dict[str, Niveau] = {
    "PREPARATOIRE": "Préparatoire",
    "LICENCE": "Licence",
    "INGÉNIERIE": "Ingénierie",
    "MASTER": "Master",
    "ARCHITECTURE": "Architecture",
}
NIVEAU_TO_TYPE_PARCOURS = {value: key for key, value in TYPE_PARCOURS_TO_NIVEAU.items()}

_PUBLIC_ROWS = text(
    """
    SELECT
        f.id AS formation_id,
        f.slug,
        f.titre,
        e.code AS etablissement_code,
        f.type_parcours,
        f.duree_semestres,
        f.resume,
        f.debouches,
        f.tags_interets,
        f.source_url,
        c.id AS critere_id,
        c.niveau_requis,
        c.filieres_acceptees,
        c.score_ou_moyenne_min,
        c.prerequis_matieres,
        c.modalites_admission,
        c.priorite
    FROM public.formations_parcours AS f
    JOIN public.etablissements AS e ON e.id = f.etablissement_id
    LEFT JOIN public.criteres_admission AS c ON c.parcours_id = f.id
    WHERE f.statut = 'PUBLIE'
      AND e.est_actif IS TRUE
      AND f.slug IS NOT NULL
      AND (:slug IS NULL OR f.slug = :slug)
      AND (:etablissement IS NULL OR e.code = :etablissement)
      AND (:type_parcours IS NULL OR f.type_parcours = :type_parcours)
    ORDER BY f.id, c.priorite NULLS LAST, c.id NULLS LAST
    """
).bindparams(
    # PostgreSQL cannot infer the type of a NULL bind used in `:value IS NULL`.
    # Match each bind to the corresponding schema column explicitly.
    bindparam("slug", type_=String(255)),
    bindparam("etablissement", type_=String(20)),
    bindparam("type_parcours", type_=String(30)),
)


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.casefold())
    return "".join(char for char in decomposed if unicodedata.category(char) != "Mn")


def _criterion_values(row: dict) -> list[str]:
    """Render every non-null admission field as a deterministic public item."""
    values: list[str] = []
    if row["niveau_requis"]:
        values.append(f"Niveau requis : {row['niveau_requis']}")
    for stream in row["filieres_acceptees"] or []:
        values.append(f"Filière acceptée : {stream}")
    score = row["score_ou_moyenne_min"]
    if score is not None:
        values.append(f"Score ou moyenne minimum : {format(score, 'f')}")
    if row["prerequis_matieres"]:
        values.append(f"Matières prérequises : {row['prerequis_matieres']}")
    if row["modalites_admission"]:
        values.append(f"Modalités d’admission : {row['modalites_admission']}")
    return values


class PostgresCatalogueRepository:
    """Read only published, active catalogue records from the supplied session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def _find(
        self,
        *,
        slug: str | None = None,
        etablissement: str | None = None,
        niveau: Niveau | None = None,
    ) -> list[Programme]:
        type_parcours = NIVEAU_TO_TYPE_PARCOURS[niveau] if niveau is not None else None
        rows = self._session.execute(
            _PUBLIC_ROWS,
            {
                "slug": slug,
                "etablissement": etablissement,
                "type_parcours": type_parcours,
            },
        ).mappings()

        grouped: dict[int, dict] = {}
        for result in rows:
            row = dict(result)
            item = grouped.get(row["formation_id"])
            if item is None:
                level = TYPE_PARCOURS_TO_NIVEAU.get(row["type_parcours"])
                if level is None:
                    raise ValueError("Unmapped catalogue type encountered")
                duration = row["duree_semestres"]
                item = {
                    "id": row["slug"],
                    "slug": row["slug"],
                    "nom": row["titre"],
                    "etablissement": row["etablissement_code"],
                    "niveau": level,
                    "duree": "À renseigner" if duration is None else f"{duration} semestres",
                    "description": row["resume"],
                    "prerequis": [],
                    "debouches": (
                        [row["debouches"]]
                        if row["debouches"] is not None and row["debouches"].strip()
                        else []
                    ),
                    "motsCles": row["tags_interets"] or [],
                    "lien": row["source_url"],
                    "statut": "PUBLIE",
                }
                grouped[row["formation_id"]] = item
            if row["critere_id"] is not None:
                item["prerequis"].extend(_criterion_values(row))

        return [Programme.model_validate(item) for item in grouped.values()]

    def find_all(
        self, etablissement: str | None, niveau: Niveau | None, q: str | None
    ) -> list[Programme]:
        items = self._find(etablissement=etablissement, niveau=niveau)
        if q:
            needle = _normalize(q.strip())
            items = [
                item
                for item in items
                if needle
                in _normalize(" ".join([item.nom, item.description, *item.motsCles]))
            ]
        return items

    def find_by_slug(self, slug: str) -> Programme | None:
        return next(iter(self._find(slug=slug)), None)
