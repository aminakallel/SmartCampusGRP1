"""Opt-in PostgreSQL tests using only rollback-contained writes."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from scripts.seed_catalogue_demo import _isolated_database_url
from scripts.seed_tariffs_demo import SeedConflict, seed_tariffs
from scripts.validate_tariff_data import read_tariff_data

TEST_DATABASE_ENV = "SA18_TEST_DATABASE_URL"


def _fixture_with_unique_keys(fixture, namespace: str):
    records = [
        record.model_copy(update={"seed_key": f"{namespace}-{index}"})
        for index, record in enumerate(fixture.tarifs)
    ]
    return fixture.model_copy(update={"tarifs": records})


def _assert_schema_ready(connection):
    assert connection.execute(text("SELECT current_database()")).scalar_one() == "smartcampus_test"
    missing = connection.execute(
        text("""SELECT name FROM unnest(CAST(:names AS text[])) AS t(name)
                 WHERE to_regclass('public.' || name) IS NULL"""),
        {"names": ["formations_parcours", "tarifs_formation"]},
    ).scalars().all()
    assert missing == [], "apply SA-12 and SA-18 tariff migrations to isolated smartcampus_test first"


@pytest.mark.skipif(
    not os.environ.get(TEST_DATABASE_ENV),
    reason=f"set {TEST_DATABASE_ENV} for isolated PostgreSQL integration",
)
def test_tariff_seed_persists_relations_and_is_idempotent_then_rolls_back():
    database_url = _isolated_database_url(os.environ[TEST_DATABASE_ENV])
    fixture = _fixture_with_unique_keys(read_tariff_data(), f"qa-tariff-{uuid4().hex[:12]}")
    test_keys = [item.seed_key for item in fixture.tarifs]
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            outer = connection.begin()
            try:
                _assert_schema_ready(connection)
                first = seed_tariffs(connection, fixture)
                second = seed_tariffs(connection, fixture)
                assert (first.tariffs_inserted, first.tariffs_reused) == (4, 0)
                assert (second.tariffs_inserted, second.tariffs_reused) == (0, 4)

                rows = connection.execute(
                    text("""SELECT t.formation_id, f.code_parcours, t.type_frais,
                                  t.montant, t.devise, t.valide_du, t.valide_jusqu_au,
                                  t.origine_donnee, t.source_reference
                             FROM public.tarifs_formation t
                             JOIN public.formations_parcours f ON f.id = t.formation_id
                            WHERE t.seed_key = ANY(:keys)"""),
                    {"keys": [item.seed_key for item in fixture.tarifs]},
                ).mappings().all()
                assert len(rows) == 4
                assert {row["code_parcours"] for row in rows} == {
                    "DEMO-IIT-INFO-LIC", "DEMO-ISB-GEST-LIC"
                }
                assert all(row["devise"] == "TND" for row in rows)
                assert all(row["origine_donnee"] == "DEMO" for row in rows)
                assert all("fictif" in row["source_reference"].casefold() for row in rows)

                with pytest.raises(IntegrityError):
                    with connection.begin_nested():
                        connection.execute(
                            text("""INSERT INTO public.tarifs_formation
                                   (formation_id, type_frais, montant, devise, valide_du,
                                    valide_jusqu_au, origine_donnee, source_reference, seed_key)
                                   VALUES (:formation_id, 'SCOLARITE', 1.000, 'TND', DATE '2026-09-01',
                                           DATE '2027-08-31', 'DEMO', 'demo sans attribution suffisante', :key)"""),
                            {"formation_id": rows[0]["formation_id"], "key": f"{uuid4().hex}-bad-notice"},
                        )

                with pytest.raises(IntegrityError):
                    with connection.begin_nested():
                        connection.execute(
                            text("""INSERT INTO public.tarifs_formation
                                   (formation_id, type_frais, montant, devise, valide_du,
                                    valide_jusqu_au, origine_donnee, source_reference, seed_key)
                                   VALUES (-1, 'SCOLARITE', 1.000, 'TND', DATE '2026-09-01',
                                           DATE '2027-08-31', 'DEMO', 'fictif test non officiel', :key)"""),
                            {"key": f"{uuid4().hex}-bad-fk"},
                        )
            finally:
                if outer.is_active:
                    outer.rollback()
        with engine.connect() as verification:
            remaining = verification.execute(
                text("SELECT count(*) FROM public.tarifs_formation WHERE seed_key = ANY(:keys)"),
                {"keys": test_keys},
            ).scalar_one()
            assert remaining == 0, "rollback must remove all tariff rows created by this test"
    finally:
        engine.dispose()


@pytest.mark.skipif(
    not os.environ.get(TEST_DATABASE_ENV),
    reason=f"set {TEST_DATABASE_ENV} for isolated PostgreSQL integration",
)
def test_divergent_preexisting_tariff_is_preserved_and_test_rows_roll_back():
    database_url = _isolated_database_url(os.environ[TEST_DATABASE_ENV])
    fixture = read_tariff_data()
    engine = create_engine(database_url, pool_pre_ping=True)
    seed_key = f"qa-tariff-conflict-{uuid4().hex}"
    try:
        with engine.connect() as connection:
            outer = connection.begin()
            try:
                _assert_schema_ready(connection)
                base = fixture.tarifs[0]
                formation_id = connection.execute(
                    text("SELECT id FROM public.formations_parcours WHERE code_parcours = :code"),
                    {"code": base.formation_code_ref},
                ).scalar_one()
                original = {
                    "formation_id": formation_id,
                    "type_frais": base.data.type_frais,
                    "montant": base.data.montant,
                    "devise": base.data.devise,
                    "valide_du": base.data.valide_du,
                    "valide_jusqu_au": base.data.valide_jusqu_au,
                    "origine_donnee": "DEMO",
                    "source_reference": "Montant fictif de test préexistant, non officiel.",
                    "source_url": None,
                    "seed_key": seed_key,
                }
                with connection.begin_nested():
                    connection.execute(
                        text("""INSERT INTO public.tarifs_formation
                               (formation_id, type_frais, montant, devise, valide_du,
                                valide_jusqu_au, origine_donnee, source_reference, source_url, seed_key)
                               VALUES (:formation_id, :type_frais, :montant, :devise, :valide_du,
                                       :valide_jusqu_au, :origine_donnee, :source_reference,
                                       :source_url, :seed_key)"""),
                        original,
                    )

                conflict_data = base.model_copy(update={"seed_key": seed_key})
                conflict_data = conflict_data.model_copy(update={
                    "data": conflict_data.data.model_copy(update={"montant": conflict_data.data.montant + 1})
                })
                conflicting_fixture = fixture.model_copy(update={"tarifs": [conflict_data]})
                with pytest.raises(SeedConflict, match="montant"):
                    with connection.begin_nested():
                        seed_tariffs(connection, conflicting_fixture)

                after = connection.execute(
                    text("""SELECT formation_id, type_frais, montant, devise, valide_du,
                                  valide_jusqu_au, origine_donnee, source_reference, source_url, seed_key
                             FROM public.tarifs_formation WHERE seed_key = :seed_key"""),
                    {"seed_key": seed_key},
                ).mappings().one()
                assert dict(after) == original
            finally:
                if outer.is_active:
                    outer.rollback()
        with engine.connect() as verification:
            remaining = verification.execute(
                text("SELECT count(*) FROM public.tarifs_formation WHERE seed_key = :key"),
                {"key": seed_key},
            ).scalar_one()
            assert remaining == 0, "rollback must remove the temporary conflict row"
    finally:
        engine.dispose()
