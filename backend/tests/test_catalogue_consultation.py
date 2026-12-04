<<<<<<< HEAD
import json

from fastapi.testclient import TestClient

from app.catalogue_consultation.repository import MockCatalogueRepository, get_repository
from app.main import app
from datetime import date as Date
from decimal import Decimal

client = TestClient(app)
BASE = "/api/catalogue/programmes"
SLUG_MECATRONIQUE = "iit-licence-en-mecatronique-systemes-intelligents"


def test_liste_renvoie_des_formations_sans_statut():
    response = client.get(BASE)
    assert response.status_code == 200
    data = response.json()
    assert len(data) > 0
    assert "statut" not in data[0]


def test_filtre_par_etablissement():
    total = len(client.get(BASE).json())
    iit = client.get(BASE, params={"etablissement": "IIT"}).json()
    isb = client.get(BASE, params={"etablissement": "ISB"}).json()
    assert len(iit) > 0 and len(isb) > 0
    assert all(p["etablissement"] == "IIT" for p in iit)
    assert all(p["etablissement"] == "ISB" for p in isb)
    assert len(iit) + len(isb) == total


def test_filtre_par_niveau():
    data = client.get(BASE, params={"niveau": "Master"}).json()
    assert len(data) > 0
    assert all(p["niveau"] == "Master" for p in data)


def test_filtres_combines():
    data = client.get(BASE, params={"etablissement": "ISB", "niveau": "Master"}).json()
    assert len(data) > 0
    assert all(p["etablissement"] == "ISB" and p["niveau"] == "Master" for p in data)


def test_recherche_sans_accents_ni_majuscules():
    data = client.get(BASE, params={"q": "MECATRONIQUE"}).json()
    assert any("Mécatronique" in p["nom"] for p in data)


def test_recherche_sans_resultat_renvoie_liste_vide():
    response = client.get(BASE, params={"q": "zzzzzz"})
    assert response.status_code == 200
    assert response.json() == []


def test_recherche_trop_courte_est_refusee():
    assert client.get(BASE, params={"q": "a"}).status_code == 422


def test_filtre_invalide_est_refuse():
    assert client.get(BASE, params={"etablissement": "XYZ"}).status_code == 422


def test_detail_existant():
    slug = client.get(BASE).json()[0]["slug"]
    response = client.get(f"{BASE}/{slug}")
    assert response.status_code == 200
    assert response.json()["slug"] == slug


def test_detail_introuvable():
    response = client.get(f"{BASE}/formation-qui-n-existe-pas")
    assert response.status_code == 404
    assert response.json()["detail"] == "Formation introuvable."


def test_les_brouillons_sont_invisibles(tmp_path):
    draft = {
        "id": "x", "slug": "brouillon-test", "nom": "Brouillon", "etablissement": "IIT",
        "niveau": "Licence", "duree": "3 ans", "description": "Formation non publiée.",
        "statut": "brouillon",
    }
    file = tmp_path / "p.json"
    file.write_text(json.dumps([draft]), encoding="utf-8")
    app.dependency_overrides[get_repository] = lambda: MockCatalogueRepository(file)
    try:
        assert client.get(BASE).json() == []
        assert client.get(f"{BASE}/brouillon-test").status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_tarifs_officiels_premiere_annee_fr():
    response = client.get(
        f"{BASE}/{SLUG_MECATRONIQUE}/tarifs",
        params={
            "annee": 1,
            "categorie": "national",
            "langue": "FR",
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert data["grille_id"] == "licence_technologique_national_fr"
    assert data["categorie"] == "national"
    assert data["langue"] == "FR"
    assert data["devise"] == "DT"
    assert data["droit_inscription"] == 800
    assert data["scolarite"] == 5100
    assert data["total"] == 5900

    assert data["modes_paiement"]["mensuel"] == {
        "premiere_echeance": "460",
        "echeances_suivantes": "580",
        "nombre_echeances_suivantes": 8,
    }

    assert data["modes_paiement"]["trimestriel"] == [
        "1700", "1700", "1700"
    ]

    assert data["modes_paiement"]["semestriel"] == [
        "2550", "2550"
    ]

    assert data["source"]["document"] == "DC-RF-01"
    assert data["source"]["version"] == "04"


def test_tarifs_officiels_premiere_annee_ang():
    response = client.get(
        f"{BASE}/{SLUG_MECATRONIQUE}/tarifs",
        params={
            "annee": 1,
            "categorie": "national",
            "langue": "ANG",
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert data["langue"] == "ANG"
    assert data["devise"] == "DT"
    assert data["scolarite"] == 7100
    assert data["total"] == 7900


def test_langue_obligatoire_si_plusieurs_grilles():
    response = client.get(
        f"{BASE}/{SLUG_MECATRONIQUE}/tarifs",
        params={
            "annee": 1,
            "categorie": "national",
        },
    )

    assert response.status_code == 422
    assert "préciser la langue" in response.json()["detail"]


def test_tarifs_annee_invalide():
    response = client.get(
        f"{BASE}/{SLUG_MECATRONIQUE}/tarifs",
        params={
            "annee": 0,
            "categorie": "national",
            "langue": "FR",
        },
    )

    assert response.status_code == 422


def test_tarifs_annee_non_disponible():
    response = client.get(
        f"{BASE}/{SLUG_MECATRONIQUE}/tarifs",
        params={
            "annee": 4,
            "categorie": "national",
            "langue": "FR",
        },
    )

    assert response.status_code == 404


def test_tarifs_categorie_invalide():
    response = client.get(
        f"{BASE}/{SLUG_MECATRONIQUE}/tarifs",
        params={
            "annee": 1,
            "categorie": "international",
            "langue": "FR",
        },
    )

    assert response.status_code == 422


def test_tarifs_formation_sans_grille():
    response = client.get(
        f"{BASE}/iit-mastere-industries-4-0/tarifs",
        params={
            "annee": 1,
            "categorie": "national",
        },
    )

    assert response.status_code == 404


def test_tarifs_isb_premiere_annee():
    response = client.get(
        f"{BASE}/isb-licence-in-business-administration-eng/tarifs",
        params={"annee": 1},
    )

    assert response.status_code == 200
    data = response.json()

    assert data["etablissement"] == "ISB"
    assert data["annee_academique"] == "2026-2027"
    assert data["annee"] == 1
    assert data["devise"] == "DT"
    assert data["tarif_ttc"] == 10712
    assert data["frais_inscription"] == 800
    assert data["mensualite"] == 991
    assert data["nombre_mensualites"] == 10
    assert data["source"]["document"] == "DC-RF-01"


def test_tarifs_isb_master_annee_3_non_renseignee():
    response = client.get(
        f"{BASE}/isb-master-in-business-law-eng/tarifs",
        params={"annee": 3},
    )

    assert response.status_code == 200
    data = response.json()

    assert data["tarif_ttc"] is None
    assert data["mensualite"] is None


def test_tarifs_isb_programme_sans_tarif():
    response = client.get(
        f"{BASE}/isb-licence-nationale-en-droit-droit-prive/tarifs",
        params={"annee": 1},
    )

    assert response.status_code == 404

=======
"""SA-21 checks against the checked-in, provisional catalogue JSON dataset."""

import json

import pytest
from fastapi.testclient import TestClient

from app.catalogue_consultation.repository import MockCatalogueRepository, get_repository
from app.db.database import get_db
from app.main import app


BASE = "/api/v1/catalogue/programmes"


@pytest.fixture
def default_mock_client(monkeypatch):
    """Use the checked-in JSON repository and fail if a test reaches the DB dependency."""
    repository = MockCatalogueRepository()

    def forbid_database_access():
        pytest.fail("Mock catalogue tests must not request a PostgreSQL session")

    monkeypatch.setitem(app.dependency_overrides, get_repository, lambda: repository)
    monkeypatch.setitem(app.dependency_overrides, get_db, forbid_database_access)
    with TestClient(app) as client:
        yield client


def test_default_catalogue_dataset_is_loadable_and_contains_both_institutions():
    repository = MockCatalogueRepository()
    records = repository.find_all(None, None, None)

    assert records
    assert {record.etablissement for record in records} == {"IIT", "ISB"}
    assert all(record.statut == "PUBLIE" for record in records)


def test_default_catalogue_search_is_case_and_accent_insensitive(default_mock_client):
    response = default_mock_client.get(BASE, params={"q": "MECATRONIQUE"})

    assert response.status_code == 200
    assert any("Mécatronique" in item["nom"] for item in response.json())


def test_default_catalogue_public_detail_matches_list_record(default_mock_client):
    response = default_mock_client.get(BASE)
    assert response.status_code == 200
    record = response.json()[0]
    detail = default_mock_client.get(f"{BASE}/{record['slug']}")

    assert detail.status_code == 200
    assert detail.json() == record
    assert "statut" not in detail.json()


@pytest.mark.parametrize(
    ("filters", "expected_ids"),
    [
        ({"etablissement": "IIT"}, {"iit-licence", "iit-master"}),
        ({"niveau": "Licence"}, {"iit-licence", "isb-licence"}),
        ({"etablissement": "ISB", "niveau": "Master"}, {"isb-master"}),
    ],
    ids=["establishment", "level", "combined"],
)
def test_catalogue_filters_return_matching_records(
    tmp_path, monkeypatch, filters, expected_ids
):
    records = [
        {"id": "iit-licence", "slug": "iit-licence", "nom": "Licence IIT",
         "etablissement": "IIT", "niveau": "Licence", "duree": "3 ans",
         "description": "Exemple", "statut": "PUBLIE"},
        {"id": "iit-master", "slug": "iit-master", "nom": "Master IIT",
         "etablissement": "IIT", "niveau": "Master", "duree": "2 ans",
         "description": "Exemple", "statut": "PUBLIE"},
        {"id": "isb-licence", "slug": "isb-licence", "nom": "Licence ISB",
         "etablissement": "ISB", "niveau": "Licence", "duree": "3 ans",
         "description": "Exemple", "statut": "PUBLIE"},
        {"id": "isb-master", "slug": "isb-master", "nom": "Master ISB",
         "etablissement": "ISB", "niveau": "Master", "duree": "2 ans",
         "description": "Exemple", "statut": "PUBLIE"},
    ]
    data_file = tmp_path / "programmes.json"
    data_file.write_text(json.dumps(records), encoding="utf-8")
    repository = MockCatalogueRepository(data_file)
    monkeypatch.setitem(app.dependency_overrides, get_repository, lambda: repository)

    with TestClient(app) as client:
        response = client.get(BASE, params=filters)

    assert response.status_code == 200
    assert {item["id"] for item in response.json()} == expected_ids
>>>>>>> origin/yasmin
