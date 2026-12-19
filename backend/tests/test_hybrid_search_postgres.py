"""Opt-in FTS integration checks against the isolated PostgreSQL test DB."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.documents.vector_repository import VectorChunkRepository
from app.web_sources.repository import WebSourceRepository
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


@pytest.fixture(scope="module")
def pg_engine():
    assert TEST_DATABASE_URL is not None
    target = make_url(TEST_DATABASE_URL)
    assert (target.host, target.port, target.database, target.username) == (
        "127.0.0.1",
        55433,
        "smartcampus_test",
        "smartcampus_test",
    )
    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            identity = connection.execute(text(
                "SELECT current_database(), current_user"
            )).one()
            assert identity == ("smartcampus_test", "smartcampus_test")
            migrations = set(connection.execute(text(
                "SELECT version FROM public.schema_migrations"
            )).scalars())
            if "0012_hybrid_search.sql" not in migrations:
                pytest.skip("migration 0012 is not applied to the isolated test DB")
            connection.rollback()
        yield engine
    finally:
        engine.dispose()


def _vector_literal() -> str:
    return "[1," + ",".join("0" for _ in range(767)) + "]"


def test_postgres_fts_matches_french_english_arabizi_and_web_institutions(pg_engine):
    creator_id, document_id = uuid4(), uuid4()
    iit_source_id, isb_source_id = uuid4(), uuid4()
    document_chunk_id, weak_document_chunk_id = uuid4(), uuid4()
    iit_chunk_id, weak_iit_chunk_id, isb_chunk_id = uuid4(), uuid4(), uuid4()
    suffix = uuid4().hex
    engine_connection = pg_engine.connect()
    transaction = engine_connection.begin()
    try:
        engine_connection.execute(text("""
            INSERT INTO public.utilisateur
                (id, nom, prenom, email, mot_de_passe_hash, role)
            VALUES (:id, 'FTS test', 'Integration', :email,
                    'test-only-not-a-real-hash', 'candidat'::public.role_utilisateur)
        """), {"id": creator_id, "email": f"fts-{suffix}@example.test"})
        engine_connection.execute(text("""
            INSERT INTO public.documents_officiels
                (id, titre, categorie, nom_fichier, cle_stockage, type_mime,
                 taille_octets, empreinte_sha256, statut, cree_par, publie_le)
            VALUES (:id, 'FTS integration', 'test', :filename, :storage,
                    'application/pdf', 100, :digest, 'PUBLIE', :creator, now())
        """), {
            "id": document_id,
            "filename": f"fts-{suffix}.pdf",
            "storage": suffix,
            "digest": "a" * 64,
            "creator": creator_id,
        })
        engine_connection.execute(text("""
            INSERT INTO public.document_chunks
                (chunk_id, document_id, document_version, chunk_index, content,
                 section, embedding_model, metadata, embedding)
            VALUES
                (:chunk, :document, 1, 0, :content, 'Admission', 'test',
                 '{}'::jsonb, CAST(:embedding AS vector)),
                (:weak_chunk, :document, 1, 1, 'common', 'Admission', 'test',
                 '{}'::jsonb, CAST(:embedding AS vector))
        """), {
            "chunk": document_chunk_id,
            "weak_chunk": weak_document_chunk_id,
            "document": document_id,
            "content": "common rare conditions d'inscription and computer science. Chnowa chourout tasjil.",
            "embedding": _vector_literal(),
        })
        for source_id, chunk_id, institution, domain, content in (
            (iit_source_id, iit_chunk_id, "IIT", "iit.tn",
             "common rare admission requirements computer science IIT Chnowa chourout tasjil."),
            (isb_source_id, isb_chunk_id, "ISB", "isb.tn",
             "Admission requirements computer science ISB Chnowa chourout tasjil."),
        ):
            engine_connection.execute(text("""
                INSERT INTO public.web_sources
                    (id, canonical_url, domain, institution, title, content_type,
                     content_sha256, content_version, status)
                VALUES (:id, :url, :domain, :institution, :title, 'html',
                        :digest, 1, 'indexed')
            """), {
                "id": source_id,
                "url": f"https://{domain}/fts-{suffix}",
                "domain": domain,
                "institution": institution,
                "title": f"Admissions {institution}",
                "digest": ("b" if institution == "IIT" else "c") * 64,
            })
            engine_connection.execute(text("""
                INSERT INTO public.web_chunks
                    (chunk_id, source_id, source_version, chunk_index, content,
                     section_title, metadata, embedding_model, embedding)
                VALUES (:chunk, :source, 1, 0, :content, 'Admission',
                        '{}'::jsonb, 'test', CAST(:embedding AS vector))
            """), {
                "chunk": chunk_id,
                "source": source_id,
                "content": content,
                "embedding": _vector_literal(),
            })
            if institution == "IIT":
                engine_connection.execute(text("""
                    INSERT INTO public.web_chunks
                        (chunk_id, source_id, source_version, chunk_index, content,
                         section_title, metadata, embedding_model, embedding)
                    VALUES (:chunk, :source, 1, 1, 'common', 'Admission',
                            '{}'::jsonb, 'test', CAST(:embedding AS vector))
                """), {
                    "chunk": weak_iit_chunk_id,
                    "source": source_id,
                    "embedding": _vector_literal(),
                })

        with Session(
            bind=engine_connection,
            join_transaction_mode="create_savepoint",
        ) as session:
            vector_repository = VectorChunkRepository(session)
            document_hits = vector_repository.search_fts(
                "common rare",
                document_id=document_id,
            )
            language_hits = vector_repository.search_fts(
                "inscriptions computer science Chnowa chourout tasjil",
                document_id=document_id,
            )
        assert [row["chunk_id"] for row in document_hits] == [document_chunk_id]
        assert [row["chunk_id"] for row in language_hits] == [document_chunk_id]

        web_repository = WebSourceRepository(
            session_factory=lambda: Session(
                bind=engine_connection,
                join_transaction_mode="create_savepoint",
            )
        )
        iit_hits = web_repository.search_fts("common rare", institution="IIT")
        english_hits = web_repository.search_fts(
            "admission requirements", institution="IIT"
        )
        isb_hits = web_repository.search_fts("Chnowa chourout tasjil", institution="ISB")
        assert [row["chunk_id"] for row in iit_hits] == [str(iit_chunk_id)]
        assert str(weak_iit_chunk_id) not in [row["chunk_id"] for row in iit_hits]
        assert [row["chunk_id"] for row in english_hits] == [str(iit_chunk_id)]
        assert [row["chunk_id"] for row in isb_hits] == [str(isb_chunk_id)]
        assert iit_hits[0]["source"]["institution"] == "IIT"
        assert isb_hits[0]["source"]["institution"] == "ISB"
        assert iit_hits[0]["source"]["canonical_url"].endswith(f"fts-{suffix}")
    finally:
        transaction.rollback()
        engine_connection.close()


def test_document_fts_simple_any_fallback_returns_single_term_and_keeps_filters(
    pg_engine,
):
    creator_id = uuid4()
    fallback_document_id, other_document_id = uuid4(), uuid4()
    draft_document_id, stale_document_id = uuid4(), uuid4()
    fallback_chunk_id = uuid4()
    suffix = uuid4().hex
    engine_connection = pg_engine.connect()
    transaction = engine_connection.begin()
    try:
        engine_connection.execute(text("""
            INSERT INTO public.utilisateur
                (id, nom, prenom, email, mot_de_passe_hash, role)
            VALUES (:id, 'FTS fallback', 'Integration', :email,
                    'test-only-not-a-real-hash', 'candidat'::public.role_utilisateur)
        """), {"id": creator_id, "email": f"fts-fallback-{suffix}@example.test"})

        documents = [
            (fallback_document_id, "PUBLIE", 1),
            (other_document_id, "PUBLIE", 1),
            (draft_document_id, "BROUILLON", 1),
            (stale_document_id, "PUBLIE", 2),
        ]
        engine_connection.execute(text("""
            INSERT INTO public.documents_officiels
                (id, titre, categorie, nom_fichier, cle_stockage, type_mime,
                 taille_octets, empreinte_sha256, statut, cree_par, publie_le,
                 version)
            VALUES (:id, :title, 'test', :filename, :storage,
                    'application/pdf', 100, :digest, :status, :creator,
                    :published_at, :version)
        """), [
            {
                "id": document_id,
                "title": f"FTS fallback {index}",
                "filename": f"fts-fallback-{suffix}-{index}.pdf",
                "storage": f"{suffix}-{index}",
                "digest": f"{index:064x}",
                "status": status,
                "creator": creator_id,
                "version": version,
                "published_at": (
                    datetime.now(timezone.utc) if status == "PUBLIE" else None
                ),
            }
            for index, (document_id, status, version) in enumerate(documents)
        ])

        chunk_rows = [
            (fallback_chunk_id, fallback_document_id, 1, "common"),
            (uuid4(), other_document_id, 1, "common"),
            (uuid4(), draft_document_id, 1, "common"),
            (uuid4(), stale_document_id, 1, "common"),
        ]
        engine_connection.execute(text("""
            INSERT INTO public.document_chunks
                (chunk_id, document_id, document_version, chunk_index, content,
                 section, embedding_model, metadata, embedding)
            VALUES (:chunk_id, :document_id, :document_version, 0, :content,
                    'Fallback test', 'test', '{}'::jsonb,
                    CAST(:embedding AS vector))
        """), [
            {
                "chunk_id": chunk_id,
                "document_id": document_id,
                "document_version": chunk_version,
                "content": content,
                "embedding": _vector_literal(),
            }
            for chunk_id, document_id, chunk_version, content in chunk_rows
        ])

        with Session(
            bind=engine_connection,
            join_transaction_mode="create_savepoint",
        ) as session:
            repository = VectorChunkRepository(session)
            fallback_hits = repository.search_fts(
                "common rare",
                document_id=fallback_document_id,
            )
            draft_hits = repository.search_fts(
                "common rare",
                document_id=draft_document_id,
            )
            stale_hits = repository.search_fts(
                "common rare",
                document_id=stale_document_id,
            )

        assert [row["chunk_id"] for row in fallback_hits] == [fallback_chunk_id]
        assert fallback_hits[0]["content"] == "common"
        assert draft_hits == []
        assert stale_hits == []
    finally:
        transaction.rollback()
        engine_connection.close()


def test_web_fts_simple_any_fallback_keeps_status_version_and_institution_filters(
    pg_engine,
):
    suffix = uuid4().hex
    source_specs = [
        ("IIT", "indexed", 1, 1, "valid"),
        ("IIT", "failed", 1, 1, "failed"),
        ("IIT", "indexed", 2, 1, "stale"),
        ("ISB", "indexed", 1, 1, "isb"),
    ]
    source_ids = {label: uuid4() for *_, label in source_specs}
    chunk_ids = {label: uuid4() for *_, label in source_specs}
    engine_connection = pg_engine.connect()
    transaction = engine_connection.begin()
    try:
        engine_connection.execute(text("""
            INSERT INTO public.web_sources
                (id, canonical_url, domain, institution, title, content_type,
                 content_sha256, content_version, status)
            VALUES (:id, :url, :domain, :institution, :title, 'html',
                    :digest, :version, :status)
        """), [
            {
                "id": source_ids[label],
                "url": f"https://{institution.lower()}.tn/fts-fallback-{suffix}-{label}",
                "domain": f"{institution.lower()}.tn",
                "institution": institution,
                "title": f"Fallback {institution} {label}",
                "digest": f"{index + 1:064x}",
                "version": source_version,
                "status": status,
            }
            for index, (institution, status, source_version, _chunk_version, label)
            in enumerate(source_specs)
        ])
        engine_connection.execute(text("""
            INSERT INTO public.web_chunks
                (chunk_id, source_id, source_version, chunk_index, content,
                 section_title, metadata, embedding_model, embedding)
            VALUES (:chunk_id, :source_id, :source_version, 0, 'common',
                    'Fallback test', '{}'::jsonb, 'test',
                    CAST(:embedding AS vector))
        """), [
            {
                "chunk_id": chunk_ids[label],
                "source_id": source_ids[label],
                "source_version": chunk_version,
                "embedding": _vector_literal(),
            }
            for _institution, _status, _source_version, chunk_version, label
            in source_specs
        ])

        repository = WebSourceRepository(
            session_factory=lambda: Session(
                bind=engine_connection,
                join_transaction_mode="create_savepoint",
            )
        )
        iit_hits = repository.search_fts("common rare", institution="IIT")
        isb_hits = repository.search_fts("common rare", institution="ISB")
        all_hits = repository.search_fts("common rare")

        assert [row["chunk_id"] for row in iit_hits] == [str(chunk_ids["valid"])]
        assert [row["chunk_id"] for row in isb_hits] == [str(chunk_ids["isb"])]
        assert {row["chunk_id"] for row in all_hits} == {
            str(chunk_ids["valid"]),
            str(chunk_ids["isb"]),
        }
        assert all(row["text"] == "common" for row in all_hits)
    finally:
        transaction.rollback()
        engine_connection.close()
