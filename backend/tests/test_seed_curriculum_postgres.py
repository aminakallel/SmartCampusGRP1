"""Opt-in PostgreSQL tests; all writes are contained in rollback-only transactions."""

from decimal import Decimal
import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from scripts.seed_catalogue_demo import _isolated_database_url
from scripts.seed_curriculum_demo import SeedConflict, seed_curriculum
from scripts.validate_curriculum_data import read_curriculum_data

TEST_DATABASE_ENV = "SA18_TEST_DATABASE_URL"
TABLES = ("specialites", "programmes_pedagogiques", "semestres", "modules", "matieres")


def _fixture_with_credit(fixture, credit: Decimal):
    programs = list(fixture.programmes_pedagogiques)
    program = programs[0]
    semesters = list(program.semestres)
    semester = semesters[0]
    modules = list(semester.modules)
    module = modules[0]
    subjects = list(module.matieres)
    subjects[0] = subjects[0].model_copy(update={"credits": credit})
    modules[0] = module.model_copy(update={"matieres": subjects})
    semesters[0] = semester.model_copy(update={"modules": modules})
    programs[0] = program.model_copy(update={"semestres": semesters})
    return fixture.model_copy(update={"programmes_pedagogiques": programs})


def _fixture_with_unique_keys(fixture, namespace: str):
    specialty_keys = {
        item.seed_key: f"{namespace}-sp-{index}"
        for index, item in enumerate(fixture.specialites)
    }
    specialties = [
        item.model_copy(update={
            "seed_key": specialty_keys[item.seed_key],
            "code": f"{namespace}-spc-{index}",
        })
        for index, item in enumerate(fixture.specialites)
    ]
    programs = []
    for program_index, program in enumerate(fixture.programmes_pedagogiques):
        semesters = []
        for semester_index, semester in enumerate(program.semestres):
            modules = []
            for module_index, module in enumerate(semester.modules):
                subjects = [
                    subject.model_copy(update={
                        "seed_key": f"{namespace}-sub-{program_index}-{semester_index}-{module_index}-{subject_index}",
                        "code": f"{namespace}-sbc-{program_index}-{semester_index}-{module_index}-{subject_index}",
                    })
                    for subject_index, subject in enumerate(module.matieres)
                ]
                modules.append(module.model_copy(update={
                    "seed_key": f"{namespace}-mod-{program_index}-{semester_index}-{module_index}",
                    "code": f"{namespace}-mdc-{program_index}-{semester_index}-{module_index}",
                    "matieres": subjects,
                }))
            semesters.append(semester.model_copy(update={
                "seed_key": f"{namespace}-sem-{program_index}-{semester_index}",
                "modules": modules,
            }))
        programs.append(program.model_copy(update={
            "seed_key": f"{namespace}-prog-{program_index}",
            "code_programme": f"{namespace}-prc-{program_index}",
            "specialite_seed_key_ref": specialty_keys[program.specialite_seed_key_ref],
            "semestres": semesters,
        }))
    return fixture.model_copy(update={
        "specialites": specialties,
        "programmes_pedagogiques": programs,
    })


def _assert_schema_ready(connection):
    assert connection.execute(text("SELECT current_database()")).scalar_one() == "smartcampus_test"
    missing = connection.execute(
        text("""SELECT name FROM unnest(CAST(:names AS text[])) AS t(name)
                 WHERE to_regclass('public.' || name) IS NULL"""),
        {"names": ["formations_parcours", *TABLES]},
    ).scalars().all()
    assert missing == [], "apply SA-12 and the reviewed SA-18 migration to the isolated DB first"


def _assert_duplicate_rejected(connection, statement, params):
    with pytest.raises(IntegrityError):
        with connection.begin_nested():
            connection.execute(text(statement), params)


@pytest.mark.skipif(not os.environ.get(TEST_DATABASE_ENV), reason=f"set {TEST_DATABASE_ENV} for isolated PostgreSQL integration")
def test_curriculum_seed_is_idempotent_and_database_constraints_reject_duplicates():
    database_url = _isolated_database_url(os.environ[TEST_DATABASE_ENV])
    fixture = _fixture_with_unique_keys(
        _fixture_with_credit(read_curriculum_data(), Decimal("3.50")),
        f"qa-{uuid4().hex[:12]}",
    )
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            outer = connection.begin()
            try:
                _assert_schema_ready(connection)

                first = seed_curriculum(connection, fixture)
                second = seed_curriculum(connection, fixture)

                assert (first.specialties_inserted, first.programs_inserted,
                        first.semesters_inserted, first.modules_inserted,
                        first.subjects_inserted) == (2, 2, 4, 4, 6)
                assert (first.specialties_reused, first.programs_reused,
                        first.semesters_reused, first.modules_reused,
                        first.subjects_reused) == (0, 0, 0, 0, 0)
                assert (second.specialties_inserted, second.programs_inserted,
                        second.semesters_inserted, second.modules_inserted,
                        second.subjects_inserted) == (0, 0, 0, 0, 0)
                assert (second.specialties_reused, second.programs_reused,
                        second.semesters_reused, second.modules_reused,
                        second.subjects_reused) == (2, 2, 4, 4, 6)

                key_sets = {
                    "specialites": [item.seed_key for item in fixture.specialites],
                    "programmes_pedagogiques": [item.seed_key for item in fixture.programmes_pedagogiques],
                    "semestres": [semester.seed_key for item in fixture.programmes_pedagogiques for semester in item.semestres],
                    "modules": [module.seed_key for item in fixture.programmes_pedagogiques
                                for semester in item.semestres for module in semester.modules],
                    "matieres": [subject.seed_key for item in fixture.programmes_pedagogiques
                                 for semester in item.semestres for module in semester.modules
                                 for subject in module.matieres],
                }
                expected_counts = {
                    "specialites": 2,
                    "programmes_pedagogiques": 2,
                    "semestres": 4,
                    "modules": 4,
                    "matieres": 6,
                }
                for table, keys in key_sets.items():
                    assert connection.execute(
                        text(f"SELECT count(*) FROM public.{table} WHERE seed_key = ANY(:keys)"),
                        {"keys": keys},
                    ).scalar_one() == expected_counts[table]

                joined_count = connection.execute(
                    text("""SELECT count(*) FROM public.matieres m
                             JOIN public.modules mo ON mo.id = m.module_id
                             JOIN public.semestres s ON s.id = mo.semestre_id
                             JOIN public.programmes_pedagogiques pp ON pp.id = s.programme_pedagogique_id
                             JOIN public.formations_parcours f ON f.id = pp.formation_id
                             WHERE pp.seed_key = ANY(:keys)"""),
                    {"keys": key_sets["programmes_pedagogiques"]},
                ).scalar_one()
                assert joined_count == expected_counts["matieres"]

                specialty_link_mismatches = connection.execute(
                    text("""SELECT count(*) FROM public.programmes_pedagogiques pp
                             JOIN public.specialites sp ON sp.id = pp.specialite_id
                             WHERE pp.formation_id <> sp.formation_id
                               AND pp.seed_key = ANY(:keys)"""),
                    {"keys": key_sets["programmes_pedagogiques"]},
                ).scalar_one()
                assert specialty_link_mismatches == 0

                credit_value = connection.execute(
                    text("SELECT credits FROM public.matieres WHERE seed_key = :seed_key"),
                    {"seed_key": key_sets["matieres"][0]},
                ).scalar_one()
                assert credit_value == Decimal("3.50")

                duplicate_suffix = uuid4().hex
                duplicate_statements = [
                    (
                        """INSERT INTO public.specialites
                           (formation_id, code, libelle, origine_donnee, source_reference, source_url, seed_key)
                           SELECT formation_id, code, libelle, origine_donnee, source_reference, source_url, :new_key
                           FROM public.specialites WHERE seed_key = :source_key""",
                        {"new_key": f"qa-dup-specialty-{duplicate_suffix}", "source_key": key_sets["specialites"][0]},
                    ),
                    (
                        """INSERT INTO public.semestres
                           (programme_pedagogique_id, numero, intitule, origine_donnee, source_reference, source_url, seed_key)
                           SELECT programme_pedagogique_id, numero, intitule, origine_donnee, source_reference, source_url, :new_key
                           FROM public.semestres WHERE seed_key = :source_key""",
                        {"new_key": f"qa-dup-semester-{duplicate_suffix}", "source_key": key_sets["semestres"][0]},
                    ),
                    (
                        """INSERT INTO public.modules
                           (semestre_id, code, intitule, ordre, origine_donnee, source_reference, source_url, seed_key)
                           SELECT semestre_id, code, intitule, ordre, origine_donnee, source_reference, source_url, :new_key
                           FROM public.modules WHERE seed_key = :source_key""",
                        {"new_key": f"qa-dup-module-{duplicate_suffix}", "source_key": key_sets["modules"][0]},
                    ),
                    (
                        """INSERT INTO public.matieres
                           (module_id, code, intitule, description, credits, origine_donnee,
                            source_reference, source_url, seed_key)
                           SELECT module_id, code, intitule, description, credits, origine_donnee,
                                  source_reference, source_url, :new_key
                           FROM public.matieres WHERE seed_key = :source_key""",
                        {"new_key": f"qa-dup-subject-{duplicate_suffix}", "source_key": key_sets["matieres"][0]},
                    ),
                ]
                for statement, params in duplicate_statements:
                    _assert_duplicate_rejected(connection, statement, params)
            finally:
                if outer.is_active:
                    outer.rollback()
    finally:
        engine.dispose()


@pytest.mark.skipif(not os.environ.get(TEST_DATABASE_ENV), reason=f"set {TEST_DATABASE_ENV} for isolated PostgreSQL integration")
def test_divergent_preexisting_seed_key_is_preserved_after_seed_rollback():
    database_url = _isolated_database_url(os.environ[TEST_DATABASE_ENV])
    fixture = read_curriculum_data()
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            outer = connection.begin()
            try:
                _assert_schema_ready(connection)
                base = fixture.specialites[0]
                suffix = uuid4().hex
                seed_key = f"qa-conflict-{suffix}"
                code = f"QA-{suffix[:24]}"
                formation_id = connection.execute(
                    text("SELECT id FROM public.formations_parcours WHERE code_parcours = :code"),
                    {"code": base.formation_code_ref},
                ).scalar_one()
                original_row = {
                    "formation_id": formation_id,
                    "code": code,
                    "libelle": "Valeur préexistante du test",
                    "origine_donnee": "DEMO",
                    "source_reference": "Ligne isolée de test SA-18",
                    "source_url": None,
                    "seed_key": seed_key,
                }
                connection.execute(
                    text("""INSERT INTO public.specialites
                           (formation_id, code, libelle, origine_donnee, source_reference, source_url, seed_key)
                           VALUES (:formation_id, :code, :libelle, :origine_donnee,
                                   :source_reference, :source_url, :seed_key)"""),
                    original_row,
                )

                expected = base.model_copy(update={
                    "seed_key": seed_key,
                    "code": code,
                    "libelle": "Valeur différente proposée par le seed",
                    "source_reference": "Contenu divergent utilisé uniquement par le test",
                })
                conflicting_fixture = fixture.model_copy(update={"specialites": [expected]})
                with pytest.raises(SeedConflict, match="differs in"):
                    with connection.begin_nested():
                        seed_curriculum(connection, conflicting_fixture)

                after_failure = connection.execute(
                    text("""SELECT formation_id, code, libelle, origine_donnee,
                                    source_reference, source_url, seed_key
                             FROM public.specialites WHERE seed_key = :seed_key"""),
                    {"seed_key": seed_key},
                ).mappings().one()
                assert dict(after_failure) == original_row
            finally:
                if outer.is_active:
                    outer.rollback()
    finally:
        engine.dispose()
