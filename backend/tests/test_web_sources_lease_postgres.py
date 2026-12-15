"""Opt-in real PostgreSQL coverage for the SA-54 distributed lease.

This suite never applies migrations and only accepts the isolated test target.
It skips while migration 0011 is absent. It is not a crawl or production test.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from threading import Barrier, Event
from time import monotonic
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.web_sources.lease import (
    WebSourceIndexingLeaseManager,
    WebSourceLease,
    WebSourceLeaseLost,
    WebSourceLeaseUnavailable,
    require_lease_ownership,
)
from tests.postgres_target import validate_test_database_url


RAW_TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_DATABASE_URL = (
    validate_test_database_url(RAW_TEST_DATABASE_URL)
    if RAW_TEST_DATABASE_URL
    else None
)
pytestmark = pytest.mark.skipif(
    TEST_DATABASE_URL is None,
    reason="Set TEST_DATABASE_URL to the isolated 127.0.0.1:55433/smartcampus_test target",
)

LEASE_NAME = "official-web-source-indexing"


@pytest.fixture(scope="module")
def pg_engine():
    assert TEST_DATABASE_URL is not None
    target = make_url(TEST_DATABASE_URL)
    assert target.host == "127.0.0.1"
    assert target.port == 55433
    assert target.database == "smartcampus_test"
    assert target.username == "smartcampus_test"

    engine = create_engine(
        TEST_DATABASE_URL,
        pool_pre_ping=True,
        pool_size=4,
        max_overflow=4,
    )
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
            if "0011_web_source_indexing_lease.sql" not in migrations:
                pytest.skip("migration 0011 is not applied in the isolated test DB")
            assert connection.execute(
                text(
                    "SELECT to_regclass('public.web_source_indexing_lease') IS NOT NULL"
                )
            ).scalar_one()
            connection.rollback()

        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    UPDATE public.web_source_indexing_lease
                    SET owner_id = NULL, lease_expires_at = NULL
                    WHERE lease_name = :lease_name
                    """
                ),
                {"lease_name": LEASE_NAME},
            )
        yield engine
    finally:
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    UPDATE public.web_source_indexing_lease
                    SET owner_id = NULL, lease_expires_at = NULL
                    WHERE lease_name = :lease_name
                    """
                ),
                {"lease_name": LEASE_NAME},
            )
        engine.dispose()


def _reset_leases(engine):
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                UPDATE public.web_source_indexing_lease
                SET owner_id = NULL, lease_expires_at = NULL
                WHERE lease_name = :lease_name
                """
            ),
            {"lease_name": LEASE_NAME},
        )


def test_concurrent_acquisition_has_one_owner_and_monotone_fencing(pg_engine):
    _reset_leases(pg_engine)
    manager_a = WebSourceIndexingLeaseManager(
        pg_engine,
        lease_ttl_seconds=30,
        heartbeat_interval_seconds=5,
    )
    manager_b = WebSourceIndexingLeaseManager(
        pg_engine,
        lease_ttl_seconds=30,
        heartbeat_interval_seconds=5,
    )
    barrier = Barrier(3)

    def acquire(manager):
        barrier.wait(timeout=5)
        return manager._acquire(uuid4())

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(acquire, manager_a)
        second = executor.submit(acquire, manager_b)
        barrier.wait(timeout=5)
        winners = [future.result(timeout=10) for future in (first, second)]

    acquired = [winner for winner in winners if winner is not None]
    assert len(acquired) == 1
    assert acquired[0].fencing_token >= 1

    assert manager_a._release(acquired[0]) or manager_b._release(acquired[0])
    next_owner = manager_b._acquire(uuid4())
    assert next_owner is not None
    assert next_owner.fencing_token > acquired[0].fencing_token
    manager_b._release(next_owner)


def test_expiration_allows_successor_with_higher_fencing_token(pg_engine):
    _reset_leases(pg_engine)
    manager = WebSourceIndexingLeaseManager(
        pg_engine,
        lease_ttl_seconds=2,
        heartbeat_interval_seconds=1,
    )
    first = manager._acquire(uuid4())
    assert first is not None
    assert manager._renew(first)

    with pg_engine.begin() as connection:
        connection.execute(
            text(
                """
                UPDATE public.web_source_indexing_lease
                SET lease_expires_at = clock_timestamp() - interval '1 second'
                WHERE lease_name = :lease_name
                """
            ),
            {"lease_name": LEASE_NAME},
        )

    successor = manager._acquire(uuid4())
    assert successor is not None
    assert successor.fencing_token > first.fencing_token
    assert manager._renew(first) is False
    assert manager._release(first) is False
    assert manager._renew(successor)
    manager._release(successor)


def test_for_share_blocks_lease_replacement_until_transaction_finishes(pg_engine):
    _reset_leases(pg_engine)
    manager = WebSourceIndexingLeaseManager(
        pg_engine,
        lease_ttl_seconds=30,
        heartbeat_interval_seconds=5,
    )
    owner = manager._acquire(uuid4())
    assert owner is not None
    protected = Event()
    attempted = Event()
    replacement_owner = uuid4()

    def protect_transaction():
        with Session(pg_engine) as session:
            with session.begin():
                require_lease_ownership(session, owner)
                protected.set()
                if not release_holder.wait(timeout=10):
                    raise TimeoutError("transaction A was not released")

    def attempt_replacement():
        attempted.set()
        with pg_engine.begin() as connection:
            connection.execute(
                text(
                    """
                    UPDATE public.web_source_indexing_lease
                    SET owner_id = :owner_id,
                        fencing_token = fencing_token + 1,
                        lease_expires_at = clock_timestamp() + interval '30 seconds'
                    WHERE lease_name = :lease_name
                    """
                ),
                {"lease_name": LEASE_NAME, "owner_id": replacement_owner},
            )

    release_holder = Event()
    with ThreadPoolExecutor(max_workers=2) as executor:
        holder = executor.submit(protect_transaction)
        assert protected.wait(timeout=5)
        contender = executor.submit(attempt_replacement)
        assert attempted.wait(timeout=5)

        deadline = monotonic() + 5
        while monotonic() < deadline:
            with pg_engine.connect() as observer:
                blocked = observer.execute(
                    text(
                        """
                        SELECT EXISTS (
                            SELECT 1
                            FROM pg_stat_activity
                            WHERE datname = current_database()
                              AND wait_event_type = 'Lock'
                              AND cardinality(pg_blocking_pids(pid)) > 0
                        )
                        """
                    )
                ).scalar_one()
            if blocked:
                break
        assert blocked
        assert not contender.done()

        release_holder.set()
        holder.result(timeout=10)
        contender.result(timeout=10)

    with pg_engine.connect() as connection:
        replacement_token = connection.execute(
            text(
                """
                SELECT fencing_token
                FROM public.web_source_indexing_lease
                WHERE lease_name = :lease_name
                """
            ),
            {"lease_name": LEASE_NAME},
        ).scalar_one()
    replacement = WebSourceLease(
        owner_id=replacement_owner,
        fencing_token=int(replacement_token),
    )
    assert manager._renew(replacement)
    manager._release(replacement)


def test_expired_lease_validation_rejects_repository_transaction(pg_engine):
    _reset_leases(pg_engine)
    manager = WebSourceIndexingLeaseManager(
        pg_engine,
        lease_ttl_seconds=2,
        heartbeat_interval_seconds=1,
    )
    owner = manager._acquire(uuid4())
    assert owner is not None

    with pg_engine.begin() as connection:
        connection.execute(
            text(
                """
                UPDATE public.web_source_indexing_lease
                SET lease_expires_at = clock_timestamp() - interval '1 second'
                WHERE lease_name = :lease_name
                """
            ),
            {"lease_name": LEASE_NAME},
        )

    with Session(pg_engine) as session:
        with session.begin():
            with pytest.raises(WebSourceLeaseLost):
                require_lease_ownership(session, owner)


def test_acquisition_fails_closed_when_postgres_is_unavailable():
    unavailable_engine = create_engine(
        "postgresql+psycopg://invalid:invalid@127.0.0.1:55434/smartcampus_test",
        connect_args={"connect_timeout": 1},
    )
    manager = WebSourceIndexingLeaseManager(
        unavailable_engine,
        lease_ttl_seconds=30,
        heartbeat_interval_seconds=5,
    )
    try:
        with pytest.raises(WebSourceLeaseUnavailable):
            manager._acquire(uuid4())
    finally:
        unavailable_engine.dispose()
