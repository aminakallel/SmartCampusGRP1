
"""Real PostgreSQL integration coverage for the SA-46 vector repository.

The test is opt-in through TEST_DATABASE_URL and refuses every target other
than the isolated 127.0.0.1:55433/smartcampus_test database. It never reads
DATABASE_URL and never applies migrations.
"""

from __future__ import annotations

import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.documents.vector_repository import VECTOR_DIMENSION, VectorChunkRepository
from tests.postgres_target import validate_test_database_url


_RAW_TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_DATABASE_URL = (
    validate_test_database_url(_RAW_TEST_DATABASE_URL)
    if _RAW_TEST_DATABASE_URL
    else None
)
pytestmark = pytest.mark.skipif(
    TEST_DATABASE_URL is None,
    reason="Set TEST_DATABASE_URL to the isolated 127.0.0.1:55433/smartcampus_test target",
)

_REQUIRED_MIGRATIONS = {
    "0001_users_profiles.sql",
    "0002_sa12_catalogue.sql",
    "0003_guest_conversations.sql",
    "0003_sa18_pedagogical_catalogue.sql",
    "0004_sa18_tarifs.sql",
    "0005_sa22_catalogue_api.sql",
    "0006_documents_officiels.sql",
    "0006_sa14_gestion.sql",
    "0006_sa28_utilisateur.sql",
    "0007_password_reset_tokens.sql",
    "0007_sa42_documents_versions.sql",
    "0008_sa46_vector_chunks.sql",
}


@pytest.fixture(scope="module")
def pg_engine():
    """Validate the URL before connecting, then verify identity read-only."""
    assert TEST_DATABASE_URL is not None
    target = make_url(TEST_DATABASE_URL)
    assert target.host == "127.0.0.1"
    assert target.port == 55433
    assert target.database == "smartcampus_test"
    assert target.username == "smartcampus_test"

    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            identity = connection.execute(text("""
                SELECT current_database() AS database_name,
                       current_user AS role_name,
                       inet_server_port() AS server_port
            """)).mappings().one()

            assert identity["database_name"] == "smartcampus_test"
            assert identity["role_name"] == "smartcampus_test"

            # Port 55433 is the validated host-side endpoint; PostgreSQL inside
            # the container normally reports its internal listener (5432).

            migrations = set(connection.execute(text(
                "SELECT version FROM public.schema_migrations"
            )).scalars())
            assert _REQUIRED_MIGRATIONS <= migrations

            vector_version = connection.execute(text("""
                SELECT extversion FROM pg_extension WHERE extname = 'vector'
            """)).scalar_one()
            assert vector_version == "1.0.0"

            embedding_type = connection.execute(text("""
                SELECT format_type(a.atttypid, a.atttypmod)
                FROM pg_attribute AS a
                JOIN pg_class AS c ON c.oid = a.attrelid
                JOIN pg_namespace AS n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relname = 'document_chunks'
                  AND a.attname = 'embedding' AND a.attnum > 0
                  AND NOT a.attisdropped
            """)).scalar_one()
            assert embedding_type == "vector(768)"

            foreign_keys = connection.execute(text("""
                SELECT pg_get_constraintdef(oid)
                FROM pg_constraint
                WHERE conrelid = 'public.document_chunks'::regclass
                  AND contype = 'f'
                  AND confrelid = 'public.documents_officiels'::regclass
            """)).scalars().all()

            assert any(
                "FOREIGN KEY (document_id)" in definition
                and "ON DELETE CASCADE" in definition
                for definition in foreign_keys
            )

            connection.rollback()

        yield engine
    finally:
        engine.dispose()


def _unit_vector(axis: int, sign: float = 1.0) -> list[float]:
    values = [0.0] * VECTOR_DIMENSION
    values[axis] = sign
    return values


def _chunk(
    *,
    chunk_index: int,
    content: str,
    vector: list[float],
    run_id: UUID,
    phase: str,
) -> dict:
    return {
        "chunk_id": str(uuid4()),
        "chunk_index": chunk_index,
        "content": content,
        "page_start": chunk_index + 1,
        "page_end": chunk_index + 1,
        "section": "SA-46 integration",
        "embedding_model": "intfloat/multilingual-e5-base",
        "metadata": {
            "test_run_id": str(run_id),
            "phase": phase,
        },
        "embedding": vector,
    }


def _seed_document(
    session: Session,
    *,
    document_id: UUID,
    creator_id: UUID,
    run_id: UUID,
) -> None:
    session.execute(text("""
        INSERT INTO public.documents_officiels
            (id, titre, categorie, nom_fichier, cle_stockage, type_mime,
             taille_octets, empreinte_sha256, statut, cree_par)
        VALUES
            (:id, :title, 'integration-test', :filename, :storage_key,
             'application/pdf', 100, :digest, 'BROUILLON', :creator_id)
    """), {
        "id": document_id,
        "title": f"SA-46 integration {run_id.hex}",
        "filename": f"sa46-{document_id.hex}.pdf",
        "storage_key": str(uuid4()),
        "digest": "a" * 64,
        "creator_id": creator_id,
    })


def test_vector_repository_against_isolated_postgres(pg_engine):
    """Exercise writes, cosine ordering, filters, replacement and cascade."""
    run_id = uuid4()
    creator_id = uuid4()

    document_a, document_b, document_c = uuid4(), uuid4(), uuid4()
    test_email = f"sa46-{run_id.hex}@example.test"

    documents = (document_a, document_b, document_c)
    parameters = {
        f"doc_{index}": value
        for index, value in enumerate(documents)
    }
    placeholders = ", ".join(
        f":doc_{index}" for index in range(len(documents))
    )

    fixtures_committed = False

    with Session(pg_engine) as session:
        # Refuse UUID/email collisions before creating any fixtures.
        collision = session.execute(text("""
            SELECT EXISTS (
                SELECT 1 FROM public.utilisateur
                WHERE id = :creator_id OR email = :email
            )
            OR EXISTS (
                SELECT 1 FROM public.documents_officiels
                WHERE id IN (:doc_0, :doc_1, :doc_2)
            )
        """), {
            "creator_id": creator_id,
            "email": test_email,
            **parameters,
        }).scalar_one()

        assert collision is False

        try:
            session.execute(text("""
                INSERT INTO public.utilisateur
                    (id, nom, prenom, email, mot_de_passe_hash, role)
                VALUES
                    (:id, 'SA-46 test', 'Integration', :email,
                     'test-only-not-a-real-hash',
                     'candidat'::public.role_utilisateur)
            """), {
                "id": creator_id,
                "email": test_email,
            })

            for document_id in documents:
                _seed_document(
                    session,
                    document_id=document_id,
                    creator_id=creator_id,
                    run_id=run_id,
                )

            session.commit()
            fixtures_committed = True

            repository = VectorChunkRepository(session)

            initial_a = [
                _chunk(
                    chunk_index=0,
                    content="A nearest",
                    vector=_unit_vector(0),
                    run_id=run_id,
                    phase="v1",
                ),
                _chunk(
                    chunk_index=1,
                    content="A orthogonal",
                    vector=_unit_vector(1),
                    run_id=run_id,
                    phase="v1",
                ),
                _chunk(
                    chunk_index=2,
                    content="A opposite",
                    vector=_unit_vector(0, -1),
                    run_id=run_id,
                    phase="v1",
                ),
            ]

            assert repository.replace_document(
                document_a, 1, initial_a
            ) == 3

            assert repository.replace_document(
                document_b,
                1,
                [
                    _chunk(
                        chunk_index=0,
                        content="B control",
                        vector=_unit_vector(2),
                        run_id=run_id,
                        phase="control",
                    )
                ],
            ) == 1

            assert repository.replace_document(
                document_c,
                1,
                [
                    _chunk(
                        chunk_index=0,
                        content="C cascade",
                        vector=_unit_vector(3),
                        run_id=run_id,
                        phase="cascade",
                    )
                ],
            ) == 1

            # Public search must not expose draft documents.
            assert repository.search(
                _unit_vector(0),
                limit=10,
                document_id=document_a,
                metadata_filter={
                    "test_run_id": str(run_id),
                    "phase": "v1",
                },
            ) == []

            # Admin search can retrieve unpublished documents.
            ranked = repository.search(
                _unit_vector(0),
                limit=10,
                document_id=document_a,
                metadata_filter={
                    "test_run_id": str(run_id),
                    "phase": "v1",
                },
                include_unpublished=True,
            )

            assert [row["content"] for row in ranked] == [
                "A nearest",
                "A orthogonal",
                "A opposite",
            ]

            assert [row["cosine_distance"] for row in ranked] == pytest.approx(
                [0.0, 1.0, 2.0],
                abs=1e-6,
            )

            assert all(
                row["document_id"] == document_a
                for row in ranked
            )

            # Keep the SA-42 document row and repository version in agreement.
            session.execute(text("""
                UPDATE public.documents_officiels
                SET version = 2
                WHERE id = :id
            """), {"id": document_a})

            session.commit()

            assert repository.replace_document(
                document_a,
                2,
                [
                    _chunk(
                        chunk_index=0,
                        content="A replacement v2",
                        vector=_unit_vector(0),
                        run_id=run_id,
                        phase="v2",
                    )
                ],
            ) == 1

            after_replace = repository.search(
                _unit_vector(0),
                document_id=document_a,
                include_unpublished=True,
            )

            assert len(after_replace) == 1
            assert after_replace[0]["document_version"] == 2
            assert after_replace[0]["content"] == "A replacement v2"

            assert [
                row["content"]
                for row in repository.search(
                    _unit_vector(2),
                    document_id=document_b,
                    include_unpublished=True,
                )
            ] == ["B control"]

            # Delete A's chunks and verify B remains searchable.
            assert repository.delete_document(document_a) == 1

            assert repository.search(
                _unit_vector(0),
                document_id=document_a,
            ) == []

            assert [
                row["content"]
                for row in repository.search(
                    _unit_vector(2),
                    document_id=document_b,
                    include_unpublished=True,
                )
            ] == ["B control"]

            # Delete only the test document; verify the database FK
            # removes C's chunk.
            session.execute(text("""
                DELETE FROM public.documents_officiels
                WHERE id = :id
            """), {"id": document_c})

            session.commit()

            assert repository.search(
                _unit_vector(3),
                document_id=document_c,
            ) == []

            remaining_c = session.execute(text("""
                SELECT count(*)
                FROM public.document_chunks
                WHERE document_id = :id
            """), {"id": document_c}).scalar_one()

            assert remaining_c == 0

        finally:
            if fixtures_committed:
                session.rollback()

                session.execute(text(
                    f"""
                    DELETE FROM public.document_chunks
                    WHERE document_id IN ({placeholders})
                    """
                ), parameters)

                session.execute(text(
                    f"""
                    DELETE FROM public.documents_officiels
                    WHERE id IN ({placeholders})
                    """
                ), parameters)

                session.execute(text("""
                    DELETE FROM public.utilisateur
                    WHERE id = :creator_id
                """), {
                    "creator_id": creator_id,
                })

                session.commit()

                leftovers = session.execute(text("""
                    SELECT
                        (SELECT count(*) FROM public.document_chunks
                         WHERE document_id IN (:doc_0, :doc_1, :doc_2))
                      + (SELECT count(*) FROM public.documents_officiels
                         WHERE id IN (:doc_0, :doc_1, :doc_2))
                      + (SELECT count(*) FROM public.utilisateur
                         WHERE id = :creator_id)
                """), {
                    **parameters,
                    "creator_id": creator_id,
                }).scalar_one()

                assert leftovers == 0
