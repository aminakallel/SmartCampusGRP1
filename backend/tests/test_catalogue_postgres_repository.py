"""Unit tests for PostgreSQL row-to-API projection (no database required)."""

from decimal import Decimal

import pytest

from app.catalogue_consultation.postgres_repository import PostgresCatalogueRepository


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self._rows


class FakeSession:
    def __init__(self, rows):
        self.rows = rows
        self.statement = None
        self.params = None

    def execute(self, statement, params):
        self.statement = statement
        self.params = params
        return FakeResult(self.rows)


def _row(**overrides):
    row = {
        "formation_id": 101,
        "slug": "persistent-public-slug",
        "titre": "Licence de test",
        "etablissement_code": "IIT",
        "type_parcours": "LICENCE",
        "duree_semestres": None,
        "resume": "Description depuis PostgreSQL",
        "debouches": None,
        "tags_interets": ["informatique"],
        "source_url": "https://example.invalid/programme",
        "critere_id": None,
        "niveau_requis": None,
        "filieres_acceptees": None,
        "score_ou_moyenne_min": None,
        "prerequis_matieres": None,
        "modalites_admission": None,
        "priorite": None,
    }
    row.update(overrides)
    return row


def test_projection_preserves_id_slug_and_maps_nullable_duration_and_text_arrays():
    session = FakeSession([_row(debouches="Développement logiciel")])
    item = PostgresCatalogueRepository(session).find_all(None, None, None)[0]

    assert item.id == item.slug == "persistent-public-slug"
    assert item.nom == "Licence de test"
    assert item.etablissement == "IIT"
    assert item.niveau == "Licence"
    assert item.duree == "À renseigner"
    assert item.description == "Description depuis PostgreSQL"
    assert item.debouches == ["Développement logiciel"]
    assert item.motsCles == ["informatique"]
    assert item.lien == "https://example.invalid/programme"
    assert item.prerequis == []


def test_numeric_duration_uses_explicit_semester_format_and_criteria_order():
    rows = [
        _row(
            critere_id=4,
            niveau_requis="BAC",
            filieres_acceptees=["Mathématiques"],
            score_ou_moyenne_min=Decimal("12.50"),
            prerequis_matieres="Mathématiques",
            modalites_admission=None,
            priorite=1,
            duree_semestres=6,
        ),
        _row(critere_id=None, duree_semestres=6),
    ]
    item = PostgresCatalogueRepository(FakeSession(rows)).find_by_slug("persistent-public-slug")

    assert item is not None
    assert item.duree == "6 semestres"
    assert item.prerequis == [
        "Niveau requis : BAC",
        "Filière acceptée : Mathématiques",
        "Score ou moyenne minimum : 12.50",
        "Matières prérequises : Mathématiques",
    ]


def test_repository_queries_only_public_active_rows_and_uses_database_filters():
    session = FakeSession([_row()])
    repository = PostgresCatalogueRepository(session)
    assert repository.find_all("IIT", "Licence", None)

    assert "f.statut = 'PUBLIE'" in str(session.statement)
    assert "e.est_actif IS TRUE" in str(session.statement)
    assert "JOIN public.criteres_admission" in str(session.statement)
    assert session.params["etablissement"] == "IIT"
    assert session.params["type_parcours"] == "LICENCE"


def test_optional_null_binds_have_explicit_schema_string_types():
    session = FakeSession([_row()])
    PostgresCatalogueRepository(session).find_all(None, None, None)

    bind_types = {
        name: bind.type.length
        for name, bind in session.statement._bindparams.items()
    }
    assert bind_types == {"slug": 255, "etablissement": 20, "type_parcours": 30}
    assert session.params == {
        "slug": None,
        "etablissement": None,
        "type_parcours": None,
    }


def test_optional_binds_preserve_populated_filters_and_nullable_slug():
    session = FakeSession([_row()])
    PostgresCatalogueRepository(session).find_all("IIT", "Licence", None)

    assert session.params == {
        "slug": None,
        "etablissement": "IIT",
        "type_parcours": "LICENCE",
    }
    assert session.statement._bindparams["slug"].type.length == 255
    assert session.statement._bindparams["etablissement"].type.length == 20
    assert session.statement._bindparams["type_parcours"].type.length == 30


def test_detail_query_types_slug_and_keeps_other_optional_filters_null():
    session = FakeSession([_row()])
    PostgresCatalogueRepository(session).find_by_slug("persistent-public-slug")

    assert session.params == {
        "slug": "persistent-public-slug",
        "etablissement": None,
        "type_parcours": None,
    }
    assert session.statement._bindparams["slug"].type.length == 255


def test_unknown_database_type_is_not_guessed():
    session = FakeSession([_row(type_parcours="INGENIEUR_SPECIAL" )])
    with pytest.raises(ValueError, match="Unmapped catalogue type"):
        PostgresCatalogueRepository(session).find_all(None, None, None)


def test_search_remains_case_and_accent_insensitive_after_database_fetch():
    session = FakeSession([_row(titre="Licence en Mécatronique")])
    results = PostgresCatalogueRepository(session).find_all(None, None, "mecatronique")
    assert [item.slug for item in results] == ["persistent-public-slug"]
