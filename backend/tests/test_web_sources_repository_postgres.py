"""Opt-in transaction tests for web-source persistence on the isolated test DB."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import os
from threading import Event
from time import monotonic
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.documents.vector_repository import VECTOR_DIMENSION
from app.web_sources.extraction import ExtractedPage
from app.web_sources.lease import WebSourceIndexingLeaseManager
from app.web_sources.repository import (
    ConcurrentWebSourceUpdate,
    WebChunkWrite,
    WebSourceRepository,
    WebSourceRepositoryError,
)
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
def pg_factory():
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
            identity = connection.execute(
                text(
                    """
                    SELECT current_database() AS database_name,
                           current_user AS role_name,
                           inet_server_port() AS server_port
                    """
                )
            ).mappings().one()
            assert identity["database_name"] == "smartcampus_test"
            assert identity["role_name"] == "smartcampus_test"
            migrations = set(
                connection.execute(
                    text("SELECT version FROM public.schema_migrations")
                ).scalars()
            )
            if "0010_web_source_indexing.sql" not in migrations:
                pytest.skip("isolated test DB does not already have migration 0010")
            if "0011_web_source_indexing_lease.sql" not in migrations:
                pytest.skip("isolated test DB does not already have migration 0011")
            assert connection.execute(
                text(
                    "SELECT to_regclass('public.web_sources') IS NOT NULL "
                    "AND to_regclass('public.web_chunks') IS NOT NULL "
                    "AND to_regclass('public.web_source_indexing_lease') IS NOT NULL"
                )
            ).scalar_one()
            connection.rollback()
        yield sessionmaker(bind=engine, expire_on_commit=False)
    finally:
        engine.dispose()


@pytest.fixture
def indexing_lease(pg_factory):
    manager = WebSourceIndexingLeaseManager(pg_factory.kw["bind"])
    lease = manager._acquire(uuid4())
    assert lease is not None
    try:
        yield lease
    finally:
        manager._release(lease)


def _chunk(*, content, embedding_model="intfloat/multilingual-e5-base"):
    return WebChunkWrite(
        chunk_id=uuid4(),
        chunk_index=0,
        content=content,
        section_title="Programs",
        metadata={"canonical_url": "https://iit.tn/phase3-test"},
        embedding_model=embedding_model,
        provider_id="phase3-isolated-test",
        dimension=VECTOR_DIMENSION,
        embedding=[0.0] * VECTOR_DIMENSION,
    )


def test_failed_replacement_rolls_back_and_stale_concurrent_writer_cannot_overwrite(
    pg_factory,
    indexing_lease,
):
    source_id = uuid4()
    url = f"https://iit.tn/phase3-test/{uuid4().hex}"
    old_hash = "0" * 64
    winning_hash = "1" * 64
    stale_hash = "2" * 64
    vector = "[" + ",".join(["0.0"] * VECTOR_DIMENSION) + "]"

    try:
        with pg_factory.begin() as session:
            session.execute(
                text(
                    """
                    INSERT INTO public.web_sources
                        (id, canonical_url, domain, institution, title, content_type,
                         content_sha256, content_version, status, last_crawled_at,
                         last_indexed_at)
                    VALUES
                        (:id, :url, 'iit.tn', 'IIT', 'Previous title', 'html',
                         :hash, 1, 'indexed', now(), now())
                    """
                ),
                {"id": source_id, "url": url, "hash": old_hash},
            )
            session.execute(
                text(
                    """
                    INSERT INTO public.web_chunks
                        (chunk_id, source_id, source_version, chunk_index, content,
                         section_title, metadata, embedding_model, embedding)
                    VALUES
                        (:chunk_id, :source_id, 1, 0, 'previous chunk',
                         'Programs', CAST('{}' AS jsonb), 'test-old-model',
                         CAST(:embedding AS vector))
                    """
                ),
                {
                    "chunk_id": uuid4(),
                    "source_id": source_id,
                    "embedding": vector,
                },
            )

        repository = WebSourceRepository(pg_factory)
        snapshot = repository.get_snapshot(url)
        assert snapshot is not None
        page = ExtractedPage(
            canonical_url=url,
            title="New title",
            text="New page content",
            headings=("Programs",),
            internal_links=(),
            pdf_links=(),
        )

        with pytest.raises(WebSourceRepositoryError):
            repository.replace_indexed_source(
                lease=indexing_lease,
                page=page,
                domain="iit.tn",
                institution="IIT",
                content_sha256=winning_hash,
                chunks=[_chunk(content="new chunk", embedding_model="x" * 201)],
                expected_snapshot=snapshot,
                crawled_at=datetime.now(timezone.utc),
                indexed_at=datetime.now(timezone.utc),
            )

        with pg_factory() as session:
            preserved = session.execute(
                text(
                    """
                    SELECT content_sha256, content_version, title, status
                    FROM public.web_sources WHERE id = :id
                    """
                ),
                {"id": source_id},
            ).mappings().one()
            old_chunk = session.execute(
                text(
                    """
                    SELECT content FROM public.web_chunks
                    WHERE source_id = :id AND source_version = 1
                    """
                ),
                {"id": source_id},
            ).scalar_one()
        assert preserved["content_sha256"] == old_hash
        assert preserved["content_version"] == 1
        assert preserved["title"] == "Previous title"
        assert preserved["status"] == "indexed"
        assert old_chunk == "previous chunk"

        winning_result = repository.replace_indexed_source(
            lease=indexing_lease,
            page=page,
            domain="iit.tn",
            institution="IIT",
            content_sha256=winning_hash,
            chunks=[_chunk(content="winning chunk")],
            expected_snapshot=snapshot,
            crawled_at=datetime.now(timezone.utc),
            indexed_at=datetime.now(timezone.utc),
        )
        assert winning_result.content_version == 2

        with pytest.raises(ConcurrentWebSourceUpdate):
            repository.replace_indexed_source(
                lease=indexing_lease,
                page=page,
                domain="iit.tn",
                institution="IIT",
                content_sha256=stale_hash,
                chunks=[_chunk(content="stale chunk")],
                expected_snapshot=snapshot,
                crawled_at=datetime.now(timezone.utc),
                indexed_at=datetime.now(timezone.utc),
            )

        with pg_factory() as session:
            winner = session.execute(
                text(
                    """
                    SELECT content_sha256, content_version, title, status
                    FROM public.web_sources WHERE id = :id
                    """
                ),
                {"id": source_id},
            ).mappings().one()
            winning_chunk = session.execute(
                text(
                    """
                    SELECT content FROM public.web_chunks
                    WHERE source_id = :id AND source_version = 2
                    """
                ),
                {"id": source_id},
            ).scalar_one()
        assert winner["content_sha256"] == winning_hash
        assert winner["content_version"] == 2
        assert winner["title"] == "New title"
        assert winner["status"] == "indexed"
        assert winning_chunk == "winning chunk"
    finally:
        with pg_factory.begin() as session:
            session.execute(
                text("DELETE FROM public.web_sources WHERE id = :id"),
                {"id": source_id},
            )


def test_simultaneous_replacements_serialize_on_the_source_row_lock(
    pg_factory,
    indexing_lease,
):
    source_id = uuid4()
    url = f"https://iit.tn/phase3-concurrency/{uuid4().hex}"
    old_hash = "0" * 64
    winning_hash = "1" * 64
    stale_hash = "2" * 64
    vector = "[" + ",".join(["0.0"] * VECTOR_DIMENSION) + "]"
    lock_acquired = Event()
    release_lock = Event()
    second_select_started = Event()
    lock_hold_timeout = 12
    observer_timeout = 6
    future_timeout = 15
    test_id = uuid4().hex
    a_application_name = f"sa54-a-{test_id}"
    b_application_name = f"sa54-b-{test_id}"
    engine = pg_factory.kw["bind"]

    def page(title):
        return ExtractedPage(
            canonical_url=url,
            title=title,
            text=f"{title} page content",
            headings=("Programs",),
            internal_links=(),
            pdf_links=(),
        )

    def chunk(content):
        return WebChunkWrite(
            chunk_id=uuid4(),
            chunk_index=0,
            content=content,
            section_title="Programs",
            metadata={"canonical_url": url},
            embedding_model="intfloat/multilingual-e5-base",
            provider_id="phase3-isolated-test",
            dimension=VECTOR_DIMENSION,
            embedding=[0.0] * VECTOR_DIMENSION,
        )

    def worker_session_factory(application_name, worker_name):
        def create_session():
            session = pg_factory()

            def configure_transaction(_session, _transaction, connection):
                connection.info["sa54_worker"] = worker_name
                connection.execute(
                    text(
                        """
                        SELECT set_config('application_name', :application_name, true),
                               set_config('lock_timeout', '8000', true),
                               set_config('statement_timeout', '10000', true)
                        """
                    ),
                    {"application_name": application_name},
                ).one()

            event.listen(session, "after_begin", configure_transaction)
            return session

        return create_session

    try:
        with pg_factory.begin() as session:
            session.execute(
                text(
                    """
                    INSERT INTO public.web_sources
                        (id, canonical_url, domain, institution, title, content_type,
                         content_sha256, content_version, status, last_crawled_at,
                         last_indexed_at)
                    VALUES
                        (:id, :url, 'iit.tn', 'IIT', 'Previous title', 'html',
                         :hash, 1, 'indexed', now(), now())
                    """
                ),
                {"id": source_id, "url": url, "hash": old_hash},
            )
            session.execute(
                text(
                    """
                    INSERT INTO public.web_chunks
                        (chunk_id, source_id, source_version, chunk_index, content,
                         section_title, metadata, embedding_model, embedding)
                    VALUES
                        (:chunk_id, :source_id, 1, 0, 'previous chunk',
                         'Programs', CAST('{}' AS jsonb), 'test-old-model',
                         CAST(:embedding AS vector))
                    """
                ),
                {
                    "chunk_id": uuid4(),
                    "source_id": source_id,
                    "embedding": vector,
                },
            )

        repository = WebSourceRepository(pg_factory)
        snapshot = repository.get_snapshot(url)
        assert snapshot is not None

        def pause_first_writer_after_lock(
            connection,
            _cursor,
            statement,
            _parameters,
            _context,
            _executemany,
        ):
            if (
                connection.info.get("sa54_worker") == "A"
                and "FOR UPDATE" in statement.upper()
                and not lock_acquired.is_set()
            ):
                lock_acquired.set()
                if not release_lock.wait(lock_hold_timeout):
                    raise TimeoutError("timed out waiting to release transaction A")

        def note_second_writer_lock_attempt(
            connection,
            _cursor,
            statement,
            _parameters,
            _context,
            _executemany,
        ):
            if (
                connection.info.get("sa54_worker") == "B"
                and "FOR UPDATE" in statement.upper()
            ):
                second_select_started.set()

        event.listen(engine, "after_cursor_execute", pause_first_writer_after_lock)
        event.listen(engine, "before_cursor_execute", note_second_writer_lock_attempt)
        try:
            repository_a = WebSourceRepository(
                worker_session_factory(a_application_name, "A")
            )
            repository_b = WebSourceRepository(
                worker_session_factory(b_application_name, "B")
            )

            with ThreadPoolExecutor(max_workers=2) as executor:
                try:
                    first = executor.submit(
                        repository_a.replace_indexed_source,
                        lease=indexing_lease,
                        page=page("Winning title"),
                        domain="iit.tn",
                        institution="IIT",
                        content_sha256=winning_hash,
                        chunks=[chunk("winning chunk")],
                        expected_snapshot=snapshot,
                        crawled_at=datetime.now(timezone.utc),
                        indexed_at=datetime.now(timezone.utc),
                    )
                    assert lock_acquired.wait(future_timeout), (
                        "transaction A did not reach its locked source row"
                    )

                    second = executor.submit(
                        repository_b.replace_indexed_source,
                        lease=indexing_lease,
                        page=page("Stale title"),
                        domain="iit.tn",
                        institution="IIT",
                        content_sha256=stale_hash,
                        chunks=[chunk("stale chunk")],
                        expected_snapshot=snapshot,
                        crawled_at=datetime.now(timezone.utc),
                        indexed_at=datetime.now(timezone.utc),
                    )
                    assert second_select_started.wait(future_timeout), (
                        "transaction B did not attempt the source row lock"
                    )

                    deadline = monotonic() + observer_timeout
                    blocking_state = None
                    poll_interval = Event()
                    while monotonic() < deadline:
                        with engine.connect() as observer:
                            first_pid = observer.execute(
                                text(
                                    """
                                    SELECT pid
                                    FROM pg_stat_activity
                                    WHERE datname = current_database()
                                      AND application_name = :application_name
                                    """
                                ),
                                {"application_name": a_application_name},
                            ).scalar_one_or_none()
                            second_state = observer.execute(
                                text(
                                    """
                                    SELECT pid, wait_event_type,
                                           pg_blocking_pids(pid) AS blockers
                                    FROM pg_stat_activity
                                    WHERE datname = current_database()
                                      AND application_name = :application_name
                                    """
                                ),
                                {"application_name": b_application_name},
                            ).mappings().one_or_none()

                        if (
                            first_pid is not None
                            and second_state is not None
                            and second_state["wait_event_type"] == "Lock"
                            and first_pid in second_state["blockers"]
                        ):
                            blocking_state = (first_pid, second_state["pid"])
                            break
                        if second.done():
                            break
                        poll_interval.wait(0.025)

                    assert blocking_state is not None, (
                        "PostgreSQL did not report transaction B blocked by A"
                    )
                    assert blocking_state[0] != blocking_state[1]
                    assert not second.done(), (
                        "transaction B completed before transaction A released its lock"
                    )
                finally:
                    release_lock.set()

                winning_result = first.result(timeout=future_timeout)
                assert winning_result.status == "indexed"
                assert winning_result.content_version == 2
                with pytest.raises(ConcurrentWebSourceUpdate):
                    second.result(timeout=future_timeout)
        finally:
            release_lock.set()
            event.remove(engine, "after_cursor_execute", pause_first_writer_after_lock)
            event.remove(
                engine,
                "before_cursor_execute",
                note_second_writer_lock_attempt,
            )

        with pg_factory() as session:
            final_source = session.execute(
                text(
                    """
                    SELECT content_sha256, content_version, title, status
                    FROM public.web_sources
                    WHERE id = :id
                    """
                ),
                {"id": source_id},
            ).mappings().one()
            final_chunks = session.execute(
                text(
                    """
                    SELECT content, source_version
                    FROM public.web_chunks
                    WHERE source_id = :id
                    """
                ),
                {"id": source_id},
            ).mappings().all()
        assert final_source["content_sha256"] == winning_hash
        assert final_source["content_version"] == 2
        assert final_source["title"] == "Winning title"
        assert final_source["status"] == "indexed"
        assert [(row["content"], row["source_version"]) for row in final_chunks] == [
            ("winning chunk", 2)
        ]
    finally:
        release_lock.set()
        with pg_factory.begin() as session:
            session.execute(
                text("DELETE FROM public.web_sources WHERE id = :id"),
                {"id": source_id},
            )
