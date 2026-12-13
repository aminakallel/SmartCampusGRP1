"""Opt-in integration test; runs only against the dedicated SA-18 test database."""

import os

import pytest
from sqlalchemy import create_engine, text

from scripts.seed_catalogue_demo import _isolated_database_url, seed_catalogue
from scripts.validate_initial_data import read_initial_data

TEST_DATABASE_ENV = "SA18_TEST_DATABASE_URL"


@pytest.mark.skipif(not os.environ.get(TEST_DATABASE_ENV), reason=f"set {TEST_DATABASE_ENV} for isolated PostgreSQL integration")
def test_catalogue_seed_persists_and_is_idempotent_in_isolated_postgres():
    database_url = _isolated_database_url(os.environ[TEST_DATABASE_ENV])
    fixture = read_initial_data()
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            current_db = connection.execute(text("SELECT current_database()")).scalar_one()
            assert current_db == "smartcampus_test"
            missing_tables = connection.execute(
                text(
                    """SELECT name FROM unnest(ARRAY[
                           'etablissements', 'formations_parcours', 'criteres_admission'
                       ]) AS tables(name)
                       WHERE to_regclass('public.' || name) IS NULL"""
                )
            ).scalars().all()
            assert missing_tables == [], "apply the reviewed SA-12 catalogue migration to this isolated DB first"

        with engine.begin() as connection:
            first = seed_catalogue(connection, fixture)
        with engine.begin() as connection:
            second = seed_catalogue(connection, fixture)

        assert second.establishments_reused == len(fixture.etablissements)
        assert second.programs_reused == len(fixture.formations_parcours)
        assert second.criteria_reused == len(fixture.criteres_admission)
        assert second.establishments_inserted == second.programs_inserted == second.criteria_inserted == 0
        assert first.establishments_inserted + first.establishments_reused == len(fixture.etablissements)
        assert first.programs_inserted + first.programs_reused == len(fixture.formations_parcours)
        assert first.criteria_inserted + first.criteria_reused == len(fixture.criteres_admission)

        with engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM public.etablissements WHERE code IN ('IIT', 'ISB')")).scalar_one() == 2
            assert connection.execute(text("SELECT count(*) FROM public.formations_parcours WHERE code_parcours IN ('DEMO-IIT-INFO-LIC', 'DEMO-ISB-GEST-LIC')")).scalar_one() == 2
    finally:
        engine.dispose()
