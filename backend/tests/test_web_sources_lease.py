import asyncio
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.web_sources.lease import (
    WebSourceIndexingLeaseManager,
    WebSourceLeaseBusy,
    WebSourceLeaseLost,
    WebSourceLeaseUnavailable,
)


class _LeaseDatabase:
    def __init__(self):
        self.owner_id = None
        self.fencing_token = 0
        self.active = False
        self.fail_connection = False
        self.replace_owner_on_renew = False
        self.connections = []

    @contextmanager
    def begin(self):
        if self.fail_connection:
            raise SQLAlchemyError("simulated connection failure")
        connection = _LeaseConnection(self)
        self.connections.append(connection)
        yield connection


class _LeaseConnection:
    def __init__(self, database):
        self.database = database

    def execute(self, statement, parameters):
        query = str(statement)
        db = self.database
        if "fencing_token = fencing_token + 1" in query:
            if db.active:
                token = None
            else:
                db.owner_id = parameters["owner_id"]
                db.fencing_token += 1
                db.active = True
                token = db.fencing_token
            return SimpleNamespace(scalar_one_or_none=lambda: token)
        if query.lstrip().startswith("SELECT 1"):
            return SimpleNamespace(scalar_one_or_none=lambda: 1)
        if "SET lease_expires_at" in query:
            if db.replace_owner_on_renew:
                db.owner_id = uuid4()
                db.fencing_token += 1
                db.replace_owner_on_renew = False
                return SimpleNamespace(scalar_one_or_none=lambda: None)
            valid = (
                db.active
                and db.owner_id == parameters["owner_id"]
                and db.fencing_token == parameters["fencing_token"]
            )
            return SimpleNamespace(
                scalar_one_or_none=lambda: db.fencing_token if valid else None
            )
        if "SET owner_id = NULL" in query:
            valid = (
                db.owner_id == parameters["owner_id"]
                and db.fencing_token == parameters["fencing_token"]
            )
            if valid:
                db.owner_id = None
                db.active = False
            return SimpleNamespace(
                scalar_one_or_none=lambda: db.fencing_token if valid else None
            )
        raise AssertionError(f"Unexpected lease statement: {query}")


def test_shared_lease_serializes_owners_and_advances_fencing_token():
    async def run_test():
        database = _LeaseDatabase()
        manager_a = WebSourceIndexingLeaseManager(database)
        manager_b = WebSourceIndexingLeaseManager(database)

        async with manager_a.acquire() as first:
            assert first.token.fencing_token == 1
            with pytest.raises(WebSourceLeaseBusy):
                async with manager_b.acquire():
                    pytest.fail("contending owner must not enter")
            assert database.owner_id == first.token.owner_id

        assert database.active is False
        async with manager_b.acquire() as second:
            assert second.token.fencing_token == 2

    asyncio.run(run_test())


def test_lease_is_released_after_indexing_exception():
    async def run_test():
        database = _LeaseDatabase()
        manager = WebSourceIndexingLeaseManager(database)

        with pytest.raises(RuntimeError, match="simulated indexing failure"):
            async with manager.acquire():
                raise RuntimeError("simulated indexing failure")

        assert database.active is False

    asyncio.run(run_test())


def test_database_failure_during_acquisition_fails_closed():
    async def run_test():
        database = _LeaseDatabase()
        database.fail_connection = True
        manager = WebSourceIndexingLeaseManager(database)

        with pytest.raises(WebSourceLeaseUnavailable):
            async with manager.acquire():
                pytest.fail("indexing must not run without an acquired lease")

    asyncio.run(run_test())


def test_lost_lease_marks_handle_inactive_and_does_not_release_successor():
    async def run_test():
        database = _LeaseDatabase()
        database.replace_owner_on_renew = True
        manager = WebSourceIndexingLeaseManager(
            database,
            lease_ttl_seconds=3,
            heartbeat_interval_seconds=1,
        )

        async with manager.acquire() as handle:
            await asyncio.wait_for(handle.lost.wait(), timeout=2)
            with pytest.raises(WebSourceLeaseLost):
                handle.ensure_active()
            successor = database.owner_id
            assert successor != handle.token.owner_id

        assert database.owner_id == successor
        assert database.active is True

    asyncio.run(run_test())


def test_heartbeat_connection_failure_marks_lease_lost():
    async def run_test():
        database = _LeaseDatabase()
        manager = WebSourceIndexingLeaseManager(
            database,
            lease_ttl_seconds=3,
            heartbeat_interval_seconds=1,
        )

        async with manager.acquire() as handle:
            database.fail_connection = True
            await asyncio.wait_for(handle.lost.wait(), timeout=2)
            with pytest.raises(WebSourceLeaseLost):
                handle.ensure_active()
            database.fail_connection = False

        assert database.active is False

    asyncio.run(run_test())
