"""PostgreSQL concurrency coverage for SA-49 processing claims.

This opt-in test only accepts the isolated 127.0.0.1:55433/smartcampus_test
target. It never reads DATABASE_URL and does not apply migrations.
"""

from __future__ import annotations

import hashlib
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.documents.extraction.models import ExtractionResult, ExtractionSegment
from app.documents.models import DocumentProcessingState
from app.documents.processing_service import DocumentProcessingError, DocumentProcessingService
from app.documents.storage import LocalDocumentStorage
from app.documents.vector_repository import VECTOR_DIMENSION
from app.documents.vector_repository import VectorChunkRepository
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
    """Validate URL components before any connection and verify DB identity read-only."""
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
            migrations = set(connection.execute(text(
                "SELECT version FROM public.schema_migrations"
            )).scalars())
            assert "0008_sa46_vector_chunks.sql" in migrations
            assert "0009_sa49_document_processing.sql" in migrations
            assert connection.execute(text(
                "SELECT to_regclass('public.document_processing_states') IS NOT NULL"
            )).scalar_one()
            connection.rollback()
        yield engine
    finally:
        engine.dispose()


class _ConcurrentTestProvider:
    provider_id = "sa49-postgres-test"
    model_id = "sa49-concurrency-768"
    dimension = VECTOR_DIMENSION

    def embed_documents(self, texts):
        return [[1.0] + [0.0] * (VECTOR_DIMENSION - 1) for _ in texts]


def _unit_vector(axis: int) -> list[float]:
    vector = [0.0] * VECTOR_DIMENSION
    vector[axis] = 1.0
    return vector


def _seed_document(factory, *, document_id, creator_id, email, storage_key, data):
    with factory.begin() as session:
        collision = session.execute(text("""
            SELECT EXISTS (SELECT 1 FROM public.utilisateur
                           WHERE id = :creator_id OR email = :email)
                OR EXISTS (SELECT 1 FROM public.documents_officiels WHERE id = :document_id)
        """), {
            "creator_id": creator_id,
            "email": email,
            "document_id": document_id,
        }).scalar_one()
        assert collision is False
        session.execute(text("""
            INSERT INTO public.utilisateur
                (id, nom, prenom, email, mot_de_passe_hash, role)
            VALUES
                (:id, 'SA-50 test', 'Integration', :email,
                 'test-only-not-a-real-hash', 'candidat'::public.role_utilisateur)
        """), {"id": creator_id, "email": email})
        session.execute(text("""
            INSERT INTO public.documents_officiels
                (id, titre, categorie, nom_fichier, cle_stockage, type_mime,
                 taille_octets, empreinte_sha256, statut, cree_par)
            VALUES
                (:id, 'SA-50 integration fixture', 'integration-test', :filename,
                 :storage_key, 'application/pdf', :size, :digest, 'BROUILLON', :creator_id)
        """), {
            "id": document_id,
            "filename": f"sa50-{document_id.hex}.pdf",
            "storage_key": str(storage_key),
            "size": len(data),
            "digest": sha256(data).hexdigest(),
            "creator_id": creator_id,
        })


def _repository_chunk(*, chunk_id, content, vector, phase):
    return {
        "chunk_id": str(chunk_id),
        "chunk_index": 0,
        "content": content,
        "page_start": 1,
        "page_end": 1,
        "section": "SA-50 integration",
        "embedding_model": "sa50-test-768",
        "metadata": {"phase": phase},
        "embedding": vector,
    }


def test_concurrent_calls_claim_one_document_version_once(pg_engine, tmp_path):
    document_id = uuid4()
    creator_id = uuid4()
    run_id = uuid4()
    email = f"sa49-{run_id.hex}@example.test"
    pdf = b"%PDF-1.7\nSA-49 isolated concurrency fixture\n%%EOF"
    digest = hashlib.sha256(pdf).hexdigest()
    storage = LocalDocumentStorage(tmp_path / "documents")
    storage_key = uuid4()
    storage.save(storage_key, pdf)

    factory = sessionmaker(bind=pg_engine, expire_on_commit=False)
    entered_extractor = threading.Event()
    release_extractor = threading.Event()
    call_lock = threading.Lock()
    extractor_calls = 0

    def blocking_extractor(source, *, filename, mime_type, document_id, title):
        nonlocal extractor_calls
        with call_lock:
            extractor_calls += 1
        entered_extractor.set()
        if not release_extractor.wait(timeout=20):
            raise TimeoutError("test extractor release was not signalled")
        return ExtractionResult(
            document_id=document_id,
            filename=filename,
            title=title,
            mime_type=mime_type,
            status="complete",
            segments=[ExtractionSegment(
                page_number=1,
                section="Concurrency test",
                block_index=0,
                block_type="paragraph",
                text="Unique SA-49 PostgreSQL concurrency test content.",
            )],
        )

    def seed_fixtures():
        with factory.begin() as session:
            collision = session.execute(text("""
                SELECT EXISTS (SELECT 1 FROM public.utilisateur
                               WHERE id = :creator_id OR email = :email)
                    OR EXISTS (SELECT 1 FROM public.documents_officiels WHERE id = :document_id)
            """), {
                "creator_id": creator_id,
                "email": email,
                "document_id": document_id,
            }).scalar_one()
            assert collision is False
            session.execute(text("""
                INSERT INTO public.utilisateur
                    (id, nom, prenom, email, mot_de_passe_hash, role)
                VALUES
                    (:id, 'SA-49 test', 'Concurrency', :email,
                     'test-only-not-a-real-hash', 'candidat'::public.role_utilisateur)
            """), {"id": creator_id, "email": email})
            session.execute(text("""
                INSERT INTO public.documents_officiels
                    (id, titre, categorie, nom_fichier, cle_stockage, type_mime,
                     taille_octets, empreinte_sha256, statut, cree_par)
                VALUES
                    (:id, 'SA-49 concurrency fixture', 'integration-test', :filename,
                     :storage_key, 'application/pdf', :size, :digest, 'BROUILLON', :creator_id)
            """), {
                "id": document_id,
                "filename": f"sa49-{document_id.hex}.pdf",
                "storage_key": str(storage_key),
                "size": len(pdf),
                "digest": digest,
                "creator_id": creator_id,
            })

    seed_fixtures()
    processor = DocumentProcessingService(
        session_factory=factory,
        embedding_provider=_ConcurrentTestProvider(),
        storage=storage,
        extractor=blocking_extractor,
    )

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(processor.process_document, document_id, 1, digest)
            try:
                assert entered_extractor.wait(timeout=10), "first caller did not acquire the claim"
                second = executor.submit(processor.process_document, document_id, 1, digest)
                second_result = second.result(timeout=10)
            finally:
                release_extractor.set()
            first_result = first.result(timeout=30)

        assert first_result.status == "indexed"
        assert first_result.started is True
        assert second_result.status == "processing"
        assert second_result.started is False
        assert extractor_calls == 1

        with factory() as session:
            state = session.get(DocumentProcessingState, (document_id, 1))
            assert state is not None
            assert state.status == "indexed"
            assert state.attempt_count == 1
            chunk_count = session.execute(text("""
                SELECT count(*) FROM public.document_chunks WHERE document_id = :document_id
            """), {"document_id": document_id}).scalar_one()
            assert chunk_count == first_result.indexed_chunks == 1
    finally:
        release_extractor.set()
        with factory.begin() as session:
            session.execute(text(
                "DELETE FROM public.documents_officiels WHERE id = :document_id"
            ), {"document_id": document_id})
            session.execute(text(
                "DELETE FROM public.utilisateur WHERE id = :creator_id"
            ), {"creator_id": creator_id})
            leftovers = session.execute(text("""
                SELECT
                    (SELECT count(*) FROM public.document_processing_states
                     WHERE document_id = :document_id)
                  + (SELECT count(*) FROM public.document_chunks
                     WHERE document_id = :document_id)
                  + (SELECT count(*) FROM public.documents_officiels
                     WHERE id = :document_id)
                  + (SELECT count(*) FROM public.utilisateur WHERE id = :creator_id)
            """), {"document_id": document_id, "creator_id": creator_id}).scalar_one()
            assert leftovers == 0
        storage.delete(storage_key)


def test_stale_chunks_are_hidden_and_failed_replace_rolls_back(pg_engine):
    factory = sessionmaker(bind=pg_engine, expire_on_commit=False)
    document_id, creator_id, storage_key = uuid4(), uuid4(), uuid4()
    email = f"sa50-visible-{uuid4().hex}@example.test"
    original_data = b"%PDF-1.7\nversion one\n%%EOF"
    new_data = b"%PDF-1.7\nversion two\n%%EOF"
    _seed_document(
        factory,
        document_id=document_id,
        creator_id=creator_id,
        email=email,
        storage_key=storage_key,
        data=original_data,
    )

    repo = VectorChunkRepository
    try:
        with factory() as session:
            repository = repo(session)
            session.execute(text("""
                UPDATE public.documents_officiels
                SET statut = 'PUBLIE', publie_le = now()
                WHERE id = :document_id
            """), {"document_id": document_id})
            session.commit()
            repository.replace_document(document_id, 1, [
                _repository_chunk(
                    chunk_id=uuid4(), content="old version chunk", vector=_unit_vector(0), phase="v1"
                )
            ])

            session.execute(text("""
                UPDATE public.documents_officiels
                SET version = 2, empreinte_sha256 = :digest
                WHERE id = :document_id
            """), {"digest": sha256(new_data).hexdigest(), "document_id": document_id})
            session.execute(text("""
                INSERT INTO public.document_processing_states
                    (document_id, document_version, source_sha256, status)
                VALUES (:document_id, 2, :digest, 'failed')
            """), {
                "document_id": document_id,
                "digest": sha256(new_data).hexdigest(),
            })
            session.commit()

            # Old rows remain physically present until sync, but are not searchable.
            assert repository.search(_unit_vector(0), document_id=document_id) == []
            with pytest.raises(SQLAlchemyError):
                repository.replace_document(document_id, 2, [
                    _repository_chunk(
                        chunk_id=uuid4(), content="   ", vector=_unit_vector(1), phase="invalid"
                    )
                ])
            session.rollback()
            old_rows = session.execute(text("""
                SELECT count(*) FROM public.document_chunks
                WHERE document_id = :document_id AND document_version = 1
            """), {"document_id": document_id}).scalar_one()
            assert old_rows == 1
            assert repository.search(_unit_vector(0), document_id=document_id) == []

            repository.replace_document(document_id, 2, [
                _repository_chunk(
                    chunk_id=uuid4(), content="current version chunk", vector=_unit_vector(1), phase="v2"
                )
            ])
            # Chunks alone are not sufficient when a processing state exists:
            # a failed version remains hidden until its atomic indexed transition.
            assert repository.search(_unit_vector(1), document_id=document_id) == []
            session.execute(text("""
                UPDATE public.document_processing_states
                SET status = 'indexed'
                WHERE document_id = :document_id AND document_version = 2
            """), {"document_id": document_id})
            session.commit()
            visible = repository.search(_unit_vector(1), document_id=document_id)
            assert len(visible) == 1
            assert visible[0]["document_version"] == 2
            assert visible[0]["content"] == "current version chunk"
    finally:
        with factory.begin() as session:
            session.execute(text(
                "DELETE FROM public.documents_officiels WHERE id = :id"
            ), {"id": document_id})
            session.execute(text(
                "DELETE FROM public.utilisateur WHERE id = :id"
            ), {"id": creator_id})
            assert session.execute(text("""
                SELECT count(*) FROM public.document_chunks WHERE document_id = :id
            """), {"id": document_id}).scalar_one() == 0


def test_old_processing_cannot_overwrite_newer_version(pg_engine, tmp_path):
    factory = sessionmaker(bind=pg_engine, expire_on_commit=False)
    document_id, creator_id, storage_key = uuid4(), uuid4(), uuid4()
    email = f"sa50-race-{uuid4().hex}@example.test"
    old_data = b"%PDF-1.7\nold processing source\n%%EOF"
    new_data = b"%PDF-1.7\nnew processing source\n%%EOF"
    old_digest, new_digest = sha256(old_data).hexdigest(), sha256(new_data).hexdigest()
    _seed_document(
        factory,
        document_id=document_id,
        creator_id=creator_id,
        email=email,
        storage_key=storage_key,
        data=old_data,
    )
    with factory.begin() as session:
        session.execute(text("""
            UPDATE public.documents_officiels
            SET statut = 'PUBLIE', publie_le = now()
            WHERE id = :id
        """), {"id": document_id})
    storage = LocalDocumentStorage(tmp_path / "race-storage")
    storage.save(storage_key, old_data)
    old_started = threading.Event()
    release_old = threading.Event()

    def extractor(source, *, filename, mime_type, document_id, title):
        if source == old_data:
            old_started.set()
            if not release_old.wait(timeout=20):
                raise TimeoutError("old processing was not released")
            text_value = "old processing chunk"
        else:
            text_value = "new processing chunk"
        return ExtractionResult(
            document_id=document_id,
            filename=filename,
            title=title,
            mime_type=mime_type,
            status="complete",
            segments=[ExtractionSegment(
                page_number=1,
                section="race",
                block_index=0,
                block_type="paragraph",
                text=text_value,
            )],
        )

    processor = DocumentProcessingService(
        session_factory=factory,
        embedding_provider=_ConcurrentTestProvider(),
        storage=storage,
        extractor=extractor,
    )
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            old_future = executor.submit(processor.process_document, document_id, 1, old_digest)
            try:
                assert old_started.wait(timeout=10)
                with factory.begin() as session:
                    session.execute(text("""
                        UPDATE public.documents_officiels
                        SET version = 2, empreinte_sha256 = :digest
                        WHERE id = :id
                    """), {"digest": new_digest, "id": document_id})
                storage.save(storage_key, new_data)
                new_result = processor.process_document(document_id, 2, new_digest)
            finally:
                release_old.set()
            old_result = old_future.result(timeout=30)

        assert new_result.status == "indexed"
        assert old_result.status == "failed"
        assert old_result.error_code == "document_deleted_or_superseded"
        with factory() as session:
            visible = VectorChunkRepository(session).search(_unit_vector(0), document_id=document_id)
            assert [row["content"] for row in visible] == ["new processing chunk"]
            with pytest.raises(DocumentProcessingError):
                processor.process_document(document_id, 1, old_digest)
            assert [row["content"] for row in VectorChunkRepository(session).search(
                _unit_vector(0), document_id=document_id
            )] == ["new processing chunk"]
            assert session.execute(text("""
                SELECT status FROM public.document_processing_states
                WHERE document_id = :id AND document_version = 1
            """), {"id": document_id}).scalar_one() == "failed"
    finally:
        release_old.set()
        with factory.begin() as session:
            session.execute(text(
                "DELETE FROM public.documents_officiels WHERE id = :id"
            ), {"id": document_id})
            session.execute(text(
                "DELETE FROM public.utilisateur WHERE id = :id"
            ), {"id": creator_id})
        storage.delete(storage_key)


def test_delete_during_processing_cannot_recreate_chunks(pg_engine, tmp_path):
    factory = sessionmaker(bind=pg_engine, expire_on_commit=False)
    document_id, creator_id, storage_key = uuid4(), uuid4(), uuid4()
    email = f"sa50-delete-race-{uuid4().hex}@example.test"
    data = b"%PDF-1.7\ndelete during processing\n%%EOF"
    digest = sha256(data).hexdigest()
    _seed_document(
        factory,
        document_id=document_id,
        creator_id=creator_id,
        email=email,
        storage_key=storage_key,
        data=data,
    )
    storage = LocalDocumentStorage(tmp_path / "delete-storage")
    storage.save(storage_key, data)
    entered = threading.Event()
    release = threading.Event()

    def extractor(source, *, filename, mime_type, document_id, title):
        entered.set()
        if not release.wait(timeout=20):
            raise TimeoutError("delete race processing was not released")
        return ExtractionResult(
            document_id=document_id,
            filename=filename,
            title=title,
            mime_type=mime_type,
            status="complete",
            segments=[ExtractionSegment(
                page_number=1, section="delete", block_index=0,
                block_type="paragraph", text="must not be indexed",
            )],
        )

    processor = DocumentProcessingService(
        session_factory=factory,
        embedding_provider=_ConcurrentTestProvider(),
        storage=storage,
        extractor=extractor,
    )
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(processor.process_document, document_id, 1, digest)
            try:
                assert entered.wait(timeout=10)
                with factory.begin() as session:
                    session.execute(text(
                        "DELETE FROM public.documents_officiels WHERE id = :id"
                    ), {"id": document_id})
            finally:
                release.set()
            outcome = future.result(timeout=30)
        assert outcome.status == "failed"
        assert outcome.error_code == "document_deleted_or_superseded"
        with factory() as session:
            assert session.execute(text("""
                SELECT count(*) FROM public.document_chunks WHERE document_id = :id
            """), {"id": document_id}).scalar_one() == 0
            assert session.execute(text("""
                SELECT count(*) FROM public.document_processing_states WHERE document_id = :id
            """), {"id": document_id}).scalar_one() == 0
    finally:
        release.set()
        with factory.begin() as session:
            session.execute(text(
                "DELETE FROM public.documents_officiels WHERE id = :id"
            ), {"id": document_id})
            session.execute(text(
                "DELETE FROM public.utilisateur WHERE id = :id"
            ), {"id": creator_id})
        storage.delete(storage_key)
