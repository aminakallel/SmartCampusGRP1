from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import sqlite
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.web_sources.extraction import ExtractedPage
from app.web_sources.lease import WebSourceLease, WebSourceLeaseLost
from app.web_sources.repository import (
    ConcurrentWebSourceUpdate,
    WebChunkWrite,
    WebSourceDatabaseUnavailable,
    WebSourceRepository,
    WebSourceRepositoryError,
    WebSourceSnapshot,
)
from app.documents.vector_repository import VECTOR_DIMENSION


class _FakeSource:
    def __init__(
        self,
        *,
        source_id=None,
        canonical_url="https://iit.tn/programs",
        content_sha256="a" * 64,
        content_version=1,
        status="indexed",
        content_type="html",
    ):
        self.id = source_id or uuid4()
        self.canonical_url = canonical_url
        self.domain = "iit.tn"
        self.institution = "IIT"
        self.title = "Old title"
        self.content_type = content_type
        self.content_sha256 = content_sha256
        self.content_version = content_version
        self.status = status
        self.last_crawled_at = None
        self.last_indexed_at = None
        self.error_code = None


class _FakeDatabase:
    def __init__(self, source):
        self.source = source
        self.chunks = [{"content": "previous indexed chunk"}]
        self.fail_chunk_insert = False


class _FakeSession:
    def __init__(self, database, *, lease_valid=True):
        self.database = database
        self.lease_valid = lease_valid
        self.statements = []
        self._backup = None

    @contextmanager
    def begin(self):
        self._backup = deepcopy((self.database.source, self.database.chunks))
        try:
            yield
        except Exception:
            self.database.source, self.database.chunks = self._backup
            raise

    def scalar(self, _statement):
        return self.database.source

    def execute(self, statement, params=None):
        query = str(statement)
        self.statements.append((query, params))
        if "web_source_indexing_lease" in query:
            return SimpleNamespace(
                scalar_one_or_none=lambda: 1 if self.lease_valid else None
            )
        if query.startswith("DELETE FROM web_chunks"):
            self.database.chunks = []
        elif "INSERT INTO public.web_chunks" in query:
            if self.database.fail_chunk_insert:
                raise RuntimeError("simulated vector insert failure")
            self.database.chunks.extend(params)
        return type("Result", (), {"rowcount": 1})()

    def flush(self):
        return None

    def rollback(self):
        return None

    def close(self):
        return None


def _write(*, model="intfloat/multilingual-e5-base", dimension=VECTOR_DIMENSION, vector=None):
    return WebChunkWrite(
        chunk_id=uuid4(),
        chunk_index=0,
        content="Title: Programs\n\nNew chunk",
        section_title="Programs",
        metadata={"canonical_url": "https://iit.tn/programs"},
        embedding_model=model,
        provider_id="test-provider",
        dimension=dimension,
        embedding=vector or [0.25] * VECTOR_DIMENSION,
    )


def _lease():
    return WebSourceLease(owner_id=uuid4(), fencing_token=7)


def _page():
    return ExtractedPage(
        canonical_url="https://iit.tn/programs",
        title="New title",
        text="New page body",
        headings=("Programs",),
        internal_links=(),
        pdf_links=(),
    )


def _read_source(*, source_id=None, canonical_url="https://iit.tn/programs"):
    now = datetime.now(timezone.utc)
    return SimpleNamespace(
        id=source_id or uuid4(),
        canonical_url=canonical_url,
        domain="iit.tn",
        institution="IIT",
        title="Programs",
        content_type="html",
        content_version=1,
        status="indexed",
        last_crawled_at=now,
        last_indexed_at=now,
        error_code=None,
        created_at=now,
        updated_at=now,
    )


def test_list_sources_returns_empty_page_and_closes_session():
    session = Mock()
    session.scalar.return_value = 0
    session.execute.return_value.all.return_value = []
    repository = WebSourceRepository(lambda: session)

    sources, total = repository.list_sources(limit=10, offset=20)

    assert sources == []
    assert total == 0
    session.scalar.assert_called_once()
    session.execute.assert_called_once()
    session.close.assert_called_once()


def test_list_sources_maps_multiple_rows_and_applies_pagination():
    first_source = _read_source(canonical_url="https://iit.tn/first")
    second_source = _read_source(canonical_url="https://iit.tn/second")
    session = Mock()
    session.scalar.return_value = 5
    session.execute.return_value.all.return_value = [
        (first_source, 3),
        (second_source, 1),
    ]
    repository = WebSourceRepository(lambda: session)

    sources, total = repository.list_sources(limit=2, offset=1)

    assert total == 5
    assert [source.id for source in sources] == [
        first_source.id,
        second_source.id,
    ]
    assert [source.chunk_count for source in sources] == [3, 1]
    statement = session.execute.call_args.args[0]
    compiled = str(
        statement.compile(
            dialect=sqlite.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )
    assert "LIMIT 2 OFFSET 1" in compiled
    assert "web_sources.created_at DESC" in compiled
    session.close.assert_called_once()


def test_get_source_maps_existing_source_and_closes_session():
    source = _read_source()
    session = Mock()
    session.execute.return_value.one_or_none.return_value = (source, 4)
    repository = WebSourceRepository(lambda: session)

    result = repository.get_source(source.id)

    assert result is not None
    assert result.id == source.id
    assert result.canonical_url == source.canonical_url
    assert result.chunk_count == 4
    session.execute.assert_called_once()
    session.close.assert_called_once()


def test_get_source_returns_none_for_missing_source_and_closes_session():
    session = Mock()
    session.execute.return_value.one_or_none.return_value = None
    repository = WebSourceRepository(lambda: session)

    result = repository.get_source(uuid4())

    assert result is None
    session.execute.assert_called_once()
    session.close.assert_called_once()


@pytest.mark.parametrize("operation", ["list", "get"])
def test_source_reads_wrap_sqlalchemy_errors_and_close_session(operation):
    session = Mock()
    if operation == "list":
        session.scalar.side_effect = SQLAlchemyError("simulated SQL error")
    else:
        session.execute.side_effect = SQLAlchemyError("simulated SQL error")
    repository = WebSourceRepository(lambda: session)

    with pytest.raises(WebSourceRepositoryError) as error:
        if operation == "list":
            repository.list_sources()
        else:
            repository.get_source(uuid4())

    assert isinstance(error.value.__cause__, SQLAlchemyError)
    session.close.assert_called_once()


def test_source_read_classifies_postgres_connection_failure_as_unavailable():
    session = Mock()
    session.scalar.side_effect = OperationalError(
        "SELECT 1",
        {},
        OSError("simulated connection failure"),
    )
    repository = WebSourceRepository(lambda: session)

    with pytest.raises(WebSourceDatabaseUnavailable):
        repository.get_snapshot("https://iit.tn/programs")

    session.close.assert_called_once()


def test_chunk_preparation_validates_vector_and_serializes_json_metadata():
    prepared = WebSourceRepository._prepare_chunks([_write()])

    assert len(prepared) == 1
    assert prepared[0]["embedding"].startswith("[0.25,")
    assert json.loads(prepared[0]["metadata"]) == {
        "canonical_url": "https://iit.tn/programs"
    }


@pytest.mark.parametrize(
    "chunk",
    [
        _write(dimension=767, vector=[0.25] * 767),
        _write(vector=[float("nan")] + [0.25] * (VECTOR_DIMENSION - 1)),
        _write(model=""),
        _write(vector=["invalid"] * VECTOR_DIMENSION),
    ],
)
def test_invalid_embedding_data_is_rejected_before_persistence(chunk):
    with pytest.raises(WebSourceRepositoryError):
        WebSourceRepository._prepare_chunks([chunk])


def test_failed_chunk_insert_rolls_back_source_metadata_and_old_chunks():
    source = _FakeSource()
    database = _FakeDatabase(source)
    database.fail_chunk_insert = True
    session = _FakeSession(database)
    repository = WebSourceRepository(lambda: session)
    snapshot = WebSourceSnapshot(
        source_id=source.id,
        content_version=source.content_version,
        content_sha256=source.content_sha256,
        status=source.status,
    )

    with pytest.raises(Exception, match="atomic web source replacement failed"):
        repository.replace_indexed_source(
            lease=_lease(),
            page=_page(),
            domain="iit.tn",
            institution="IIT",
            content_sha256="b" * 64,
            chunks=[_write()],
            expected_snapshot=snapshot,
            crawled_at=datetime.now(timezone.utc),
            indexed_at=datetime.now(timezone.utc),
        )

    assert database.source.content_sha256 == "a" * 64
    assert database.source.content_version == 1
    assert database.source.title == "Old title"
    assert database.source.status == "indexed"
    assert database.chunks == [{"content": "previous indexed chunk"}]
    insert_sql, parameters = session.statements[-1]
    assert "CAST(:metadata AS jsonb)" in insert_sql
    assert "CAST(:embedding AS vector)" in insert_sql
    assert parameters[0]["chunk_id"]
    assert parameters[0]["metadata"] == (
        '{"canonical_url":"https://iit.tn/programs"}'
    )


def test_stale_snapshot_is_rejected_without_touching_existing_chunks():
    source = _FakeSource(content_sha256="b" * 64, content_version=2)
    database = _FakeDatabase(source)
    session = _FakeSession(database)
    repository = WebSourceRepository(lambda: session)
    stale_snapshot = WebSourceSnapshot(
        source_id=source.id,
        content_version=1,
        content_sha256="a" * 64,
        status="indexed",
    )

    with pytest.raises(ConcurrentWebSourceUpdate):
        repository.replace_indexed_source(
            lease=_lease(),
            page=_page(),
            domain="iit.tn",
            institution="IIT",
            content_sha256="c" * 64,
            chunks=[_write()],
            expected_snapshot=stale_snapshot,
            crawled_at=datetime.now(timezone.utc),
            indexed_at=datetime.now(timezone.utc),
        )

    assert database.source.content_sha256 == "b" * 64
    assert database.source.content_version == 2
    assert database.chunks == [{"content": "previous indexed chunk"}]


def test_conflicting_run_with_same_winning_content_is_a_no_op():
    source = _FakeSource(content_sha256="b" * 64, content_version=2)
    database = _FakeDatabase(source)
    session = _FakeSession(database)
    repository = WebSourceRepository(lambda: session)
    stale_snapshot = WebSourceSnapshot(
        source_id=source.id,
        content_version=1,
        content_sha256="a" * 64,
        status="indexed",
    )

    result = repository.replace_indexed_source(
        lease=_lease(),
        page=_page(),
        domain="iit.tn",
        institution="IIT",
        content_sha256="b" * 64,
        chunks=[_write()],
        expected_snapshot=stale_snapshot,
        crawled_at=datetime.now(timezone.utc),
        indexed_at=datetime.now(timezone.utc),
    )

    assert result.status == "unchanged"
    assert result.content_version == 2
    assert database.chunks == [{"content": "previous indexed chunk"}]


def test_recording_a_failure_does_not_mark_an_existing_indexed_source_failed():
    source = _FakeSource()
    database = _FakeDatabase(source)
    session = _FakeSession(database)
    repository = WebSourceRepository(lambda: session)
    snapshot = WebSourceSnapshot(
        source_id=source.id,
        content_version=source.content_version,
        content_sha256=source.content_sha256,
        status=source.status,
    )

    recorded = repository.record_failure(
        lease=_lease(),
        canonical_url=source.canonical_url,
        domain="iit.tn",
        institution="IIT",
        title="Newly crawled title",
        error_code="embedding_failed",
        expected_snapshot=snapshot,
        crawled_at=datetime.now(timezone.utc),
    )

    assert recorded is True
    assert source.status == "indexed"
    assert source.content_sha256 == "a" * 64
    assert source.content_version == 1
    assert source.error_code == "embedding_failed"
    assert database.chunks == [{"content": "previous indexed chunk"}]
    assert "FOR SHARE" in session.statements[0][0]


def test_mark_unchanged_checks_lease_inside_its_transaction():
    source = _FakeSource()
    session = _FakeSession(_FakeDatabase(source))
    repository = WebSourceRepository(lambda: session)
    snapshot = WebSourceSnapshot(
        source_id=source.id,
        content_version=source.content_version,
        content_sha256=source.content_sha256,
        status=source.status,
    )

    updated = repository.mark_unchanged(
        lease=_lease(),
        canonical_url=source.canonical_url,
        content_sha256=source.content_sha256,
        expected_snapshot=snapshot,
        crawled_at=datetime.now(timezone.utc),
    )

    assert updated is True
    assert "FOR SHARE" in session.statements[0][0]


def test_stale_lease_is_rejected_before_recording_failure():
    source = _FakeSource()
    database = _FakeDatabase(source)
    session = _FakeSession(database, lease_valid=False)
    repository = WebSourceRepository(lambda: session)
    snapshot = WebSourceSnapshot(
        source_id=source.id,
        content_version=source.content_version,
        content_sha256=source.content_sha256,
        status=source.status,
    )

    with pytest.raises(WebSourceLeaseLost):
        repository.record_failure(
            lease=_lease(),
            canonical_url=source.canonical_url,
            domain="iit.tn",
            institution="IIT",
            title="New title",
            error_code="crawl_failed",
            expected_snapshot=snapshot,
            crawled_at=datetime.now(timezone.utc),
        )

    assert source.error_code is None
    assert database.chunks == [{"content": "previous indexed chunk"}]
    assert "FOR SHARE" in session.statements[0][0]


def test_repository_rejects_urls_outside_the_declared_official_domain():
    repository = WebSourceRepository(lambda: pytest.fail("database must not be used"))
    page = ExtractedPage(
        canonical_url="https://outside.example/page",
        title="External",
        text="External content",
        headings=(),
        internal_links=(),
        pdf_links=(),
    )

    with pytest.raises(WebSourceRepositoryError, match="official domain"):
        repository.replace_indexed_source(
            lease=_lease(),
            page=page,
            domain="iit.tn",
            institution="IIT",
            content_sha256="b" * 64,
            chunks=[_write()],
            expected_snapshot=None,
            crawled_at=datetime.now(timezone.utc),
            indexed_at=datetime.now(timezone.utc),
        )


def test_stale_lease_is_rejected_before_replacing_indexed_content():
    source = _FakeSource()
    database = _FakeDatabase(source)
    session = _FakeSession(database, lease_valid=False)
    repository = WebSourceRepository(lambda: session)
    snapshot = WebSourceSnapshot(
        source_id=source.id,
        content_version=source.content_version,
        content_sha256=source.content_sha256,
        status=source.status,
    )

    with pytest.raises(WebSourceLeaseLost):
        repository.replace_indexed_source(
            lease=_lease(),
            page=_page(),
            domain="iit.tn",
            institution="IIT",
            content_sha256="b" * 64,
            chunks=[_write()],
            expected_snapshot=snapshot,
            crawled_at=datetime.now(timezone.utc),
            indexed_at=datetime.now(timezone.utc),
        )

    assert database.source.content_sha256 == "a" * 64
    assert database.chunks == [{"content": "previous indexed chunk"}]
    assert "FOR SHARE" in session.statements[0][0]
