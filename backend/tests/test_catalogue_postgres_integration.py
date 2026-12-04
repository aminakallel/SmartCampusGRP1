"""HTTP integration tests against an explicitly isolated PostgreSQL database.

Set SA22_TEST_DATABASE_URL to postgresql+psycopg://...@127.0.0.1:55433/smartcampus_test.
The required migrations must already be applied. No fallback to DATABASE_URL or .env exists.
Each test uses a transaction and rolls it back; sequences may advance as normal in PostgreSQL.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.catalogue_consultation.repository import DATA_FILE
from app.db.database import get_db
from app.main import app
from scripts.import_catalogue_json import CatalogueImportError, _database_url, import_catalogue


_RAW_URL = os.environ.get("SA22_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not _RAW_URL,
    reason="set SA22_TEST_DATABASE_URL to the isolated 127.0.0.1:55433/smartcampus_test database",
)

if _RAW_URL:
    # Reject an unsafe target at collection time; never fall back to DATABASE_URL.
    _SAFE_URL = _database_url(_RAW_URL)
    if make_url(_RAW_URL).password is None:
        # Passwordless local test roles are allowed; this branch intentionally prints no URL.
        pass


@pytest.fixture
def pg_http() -> Generator[tuple[TestClient, object], None, None]:
    assert _RAW_URL is not None
    engine = create_engine(_SAFE_URL, pool_pre_ping=True)
    connection = engine.connect()
    transaction = connection.begin()
    old_overrides = dict(app.dependency_overrides)
    try:
        required = (
            "etablissements",
            "formations_parcours",
            "criteres_admission",
        )
        missing = [
            name
            for name in required
            if connection.execute(
                text("SELECT to_regclass(:name)"), {"name": f"public.{name}"}
            ).scalar_one()
            is None
        ]
        if missing:
            pytest.fail(
                "Apply migrations 0002 and 0005 to the isolated test DB "
                f"to the isolated test DB first; missing tables: {', '.join(missing)}"
            )
        columns = {
            row["column_name"]
            for row in connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema='public' AND table_name='formations_parcours'"
                )
            ).mappings()
        }
        if not {"slug", "duree_semestres"}.issubset(columns):
            pytest.fail("Apply migration 0005_sa22_catalogue_api.sql to the isolated test DB")

        for code in ("IIT", "ISB"):
            connection.execute(
                text(
                    """INSERT INTO public.etablissements (code, nom, ville, est_actif)
                       VALUES (:code, :nom, 'QA fixture', TRUE)
                       ON CONFLICT (code) DO NOTHING"""
                ),
                {"code": code, "nom": f"{code} SA-22 isolated test fixture"},
            )
            connection.execute(
                text("UPDATE public.etablissements SET est_actif=TRUE WHERE code=:code"),
                {"code": code},
            )

        existing_public = connection.execute(
            text(
                """SELECT count(*) FROM public.formations_parcours f
                   JOIN public.etablissements e ON e.id=f.etablissement_id
                   WHERE f.statut='PUBLIE' AND e.est_actif IS TRUE"""
            )
        ).scalar_one()
        if existing_public:
            pytest.fail(
                "Use a fresh isolated catalogue test database with no pre-existing public rows; "
                "the test will not delete or overwrite them."
            )

        def override_get_db():
            # A fresh Session per request, joined to the fixture transaction by
            # a savepoint. Session rollback/close cannot end the outer test txn.
            # Requests in this suite are sequential; no concurrent use of this
            # connection is supported.
            session = Session(
                bind=connection,
                autoflush=False,
                autocommit=False,
                join_transaction_mode="create_savepoint",
            )
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        # Observe the ASGI error response as an HTTP client would. Starlette's
        # ServerErrorMiddleware re-raises handled server errors for the test
        # transport to optionally propagate; disabling that propagation lets
        # this suite assert the actual sanitized 500 response.
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, connection
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old_overrides)
        if transaction.is_active:
            transaction.rollback()
        connection.close()
        engine.dispose()


def _insert_program(connection, *, code: str, slug: str, etablissement: str = "IIT", status: str = "PUBLIE") -> int:
    return int(
        connection.execute(
            text(
                """INSERT INTO public.formations_parcours (
                       slug, etablissement_id, code_parcours, type_parcours, titre,
                       duree_semestres, resume, debouches, modalite, langue_enseignement,
                       tags_interets, statut, source_reference
                   ) SELECT :slug, e.id, :code, 'LICENCE', 'SA-22 DB fixture', 4,
                       'Unique PostgreSQL integration description', NULL,
                       'Non renseignée', 'Non renseignée', '[\"qa\"]'::jsonb,
                       :status, 'SA-22 isolated integration test'
                   FROM public.etablissements e WHERE e.code=:etablissement
                   RETURNING id"""
            ),
            {"slug": slug, "code": code, "status": status, "etablissement": etablissement},
        ).scalar_one()
    )


def test_pg_http_catalogue_empty_when_only_sa18_drafts_exist(pg_http) -> None:
    client, _connection = pg_http
    response = client.get("/api/v1/catalogue/programmes")
    assert response.status_code == 200
    assert response.json() == []


def test_pg_http_imports_and_lists_the_33_persisted_json_programmes(pg_http) -> None:
    client, connection = pg_http
    source = json.loads(DATA_FILE.read_text(encoding="utf-8-sig"))
    result = import_catalogue(connection, source)
    assert result.inserted == 33
    assert result.reused == 0

    response = client.get("/api/v1/catalogue/programmes")
    assert response.status_code == 200
    body = response.json()
    assert {row["slug"] for row in body} == {row["slug"] for row in source}
    assert all(row["id"] == row["slug"] for row in body)


def test_pg_http_import_is_idempotent_and_detail_preserves_public_fields(pg_http) -> None:
    client, connection = pg_http
    source = json.loads(DATA_FILE.read_text(encoding="utf-8-sig"))
    first = import_catalogue(connection, source)
    second = import_catalogue(connection, source)
    assert first.inserted == 33
    assert second.reused == 33

    expected = source[0]
    response = client.get(f"/api/v1/catalogue/programmes/{expected['slug']}")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == body["slug"] == expected["slug"]
    assert body["nom"] == expected["nom"]
    assert body["description"] == expected["description"]
    assert body["motsCles"] == expected["motsCles"]
    assert body["duree"] == "À renseigner"
    assert body["prerequis"] == []
    assert body["debouches"] == []


def test_pg_http_import_refuses_divergent_existing_slug_without_overwriting(pg_http) -> None:
    client, connection = pg_http
    source_record = json.loads(DATA_FILE.read_text(encoding="utf-8-sig"))[0]
    slug = source_record["slug"]
    suffix = uuid.uuid4().hex
    original = {
        "code": f"SA22-{suffix}",
        "titre": "Preexisting divergent test title",
        "source_reference": "preexisting isolated test row",
    }
    _insert_program(connection, code=original["code"], slug=slug)
    connection.execute(
        text(
            "UPDATE public.formations_parcours SET titre=:titre, source_reference=:source "
            "WHERE slug=:slug"
        ),
        {"titre": original["titre"], "source": original["source_reference"], "slug": slug},
    )

    with pytest.raises(CatalogueImportError, match="Persisted catalogue row differs"):
        import_catalogue(connection, [source_record])

    persisted = connection.execute(
        text(
            "SELECT titre, source_reference FROM public.formations_parcours WHERE slug=:slug"
        ),
        {"slug": slug},
    ).mappings().one()
    assert dict(persisted) == {
        "titre": original["titre"],
        "source_reference": original["source_reference"],
    }
    assert client.get(f"/api/v1/catalogue/programmes/{slug}").status_code == 200


def test_pg_http_filters_and_text_search(pg_http) -> None:
    client, connection = pg_http
    import_catalogue(connection, json.loads(DATA_FILE.read_text(encoding="utf-8-sig")))

    iit = client.get("/api/v1/catalogue/programmes", params={"etablissement": "IIT"})
    licence = client.get("/api/v1/catalogue/programmes", params={"niveau": "Licence"})
    search = client.get("/api/v1/catalogue/programmes", params={"q": "mecatronique"})
    empty = client.get("/api/v1/catalogue/programmes", params={"q": "aucun résultat xyz"})
    assert iit.status_code == licence.status_code == search.status_code == empty.status_code == 200
    assert all(row["etablissement"] == "IIT" for row in iit.json())
    assert all(row["niveau"] == "Licence" for row in licence.json())
    assert any("mécatronique" in row["nom"].casefold() for row in search.json())
    assert empty.json() == []


@pytest.mark.parametrize("status", ["BROUILLON", "ARCHIVE"])
def test_pg_http_hides_draft_and_archived_rows(pg_http, status: str) -> None:
    client, connection = pg_http
    suffix = uuid.uuid4().hex
    slug = f"sa22-{status.lower()}-{suffix}"
    _insert_program(connection, code=f"SA22-{suffix}", slug=slug, status=status)
    assert client.get(f"/api/v1/catalogue/programmes/{slug}").status_code == 404
    assert slug not in {row["slug"] for row in client.get("/api/v1/catalogue/programmes").json()}


def test_pg_http_hides_published_programme_at_inactive_establishment(pg_http) -> None:
    client, connection = pg_http
    suffix = uuid.uuid4().hex
    slug = f"sa22-inactive-{suffix}"
    _insert_program(connection, code=f"SA22-{suffix}", slug=slug, etablissement="ISB")
    connection.execute(text("UPDATE public.etablissements SET est_actif=FALSE WHERE code='ISB'"))
    assert client.get(f"/api/v1/catalogue/programmes/{slug}").status_code == 404


def test_pg_http_unknown_slug_returns_common_404(pg_http) -> None:
    client, _connection = pg_http
    response = client.get("/api/v1/catalogue/programmes/sa22-slug-not-present")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_pg_http_criteria_relation_is_returned_in_deterministic_order(pg_http) -> None:
    client, connection = pg_http
    suffix = uuid.uuid4().hex
    slug = f"sa22-criteria-{suffix}"
    formation_id = _insert_program(connection, code=f"SA22-{suffix}", slug=slug)
    connection.execute(
        text(
            """INSERT INTO public.criteres_admission
                   (parcours_id, niveau_requis, filieres_acceptees, priorite)
               VALUES (:id, 'BACCALAUREAT', '[\"SCIENCES\"]'::jsonb, 2),
                      (:id, 'CLASSE PREPARATOIRE', '[]'::jsonb, 1)"""
        ),
        {"id": formation_id},
    )
    prerequisites = client.get(f"/api/v1/catalogue/programmes/{slug}").json()["prerequis"]
    assert prerequisites == [
        "Niveau requis : CLASSE PREPARATOIRE",
        "Niveau requis : BACCALAUREAT",
        "Filière acceptée : SCIENCES",
    ]


def test_pg_http_new_database_row_is_visible_on_a_new_request_and_session(pg_http) -> None:
    client, connection = pg_http
    first = client.get("/api/v1/catalogue/programmes")
    assert first.status_code == 200
    suffix = uuid.uuid4().hex
    slug = f"sa22-live-{suffix}"
    _insert_program(connection, code=f"SA22-{suffix}", slug=slug)

    second = client.get(f"/api/v1/catalogue/programmes/{slug}")
    assert second.status_code == 200
    assert second.json()["id"] == second.json()["slug"] == slug
    assert second.json()["duree"] == "4 semestres"


def test_pg_http_sqlalchemy_failure_is_sanitized(pg_http, monkeypatch, caplog) -> None:
    from app.catalogue_consultation.postgres_repository import PostgresCatalogueRepository
    from sqlalchemy.exc import OperationalError

    secret = "private-sql-diagnostic"

    def fail(_self, **_kwargs):
        raise OperationalError("SELECT private", {}, RuntimeError(secret))

    monkeypatch.setattr(PostgresCatalogueRepository, "_find", fail)
    client, _connection = pg_http
    response = client.get("/api/v1/catalogue/programmes")

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "INTERNAL_SERVER_ERROR",
            "message": "Internal server error",
            "details": {},
        }
    }
    for private_detail in (secret, "SELECT private", "OperationalError", "RuntimeError"):
        assert private_detail not in response.text
    assert "Unhandled request error (OperationalError)" in caplog.text
    assert secret not in caplog.text
    assert "SELECT private" not in caplog.text
