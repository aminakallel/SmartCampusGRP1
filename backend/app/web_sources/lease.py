"""Shared fenced lease for manual and scheduled web-source indexing.

The database expiry makes abandoned leases recoverable. Persistence transactions
hold a shared lock on the lease row, so a new fencing token cannot be issued until
an already-authorized write finishes.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import lru_cache
import logging
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.database import engine as database_engine
from app.core.config import get_settings


_LOGGER = logging.getLogger(__name__)
_LEASE_NAME = "official-web-source-indexing"
_DEFAULT_LEASE_TTL_SECONDS = 60
_DEFAULT_HEARTBEAT_INTERVAL_SECONDS = 15


class WebSourceLeaseBusy(RuntimeError):
    """Another manual or scheduled indexing operation owns the lease."""


class WebSourceLeaseUnavailable(RuntimeError):
    """The lease cannot be safely acquired or maintained."""


class WebSourceLeaseLost(RuntimeError):
    """This indexing operation no longer owns the distributed lease."""


@dataclass(frozen=True, slots=True)
class WebSourceLease:
    """Unique owner and monotonically increasing fencing value for one run."""

    owner_id: UUID
    fencing_token: int


@dataclass(slots=True)
class WebSourceLeaseHandle:
    """Lease token and heartbeat state exposed to an indexing operation."""

    token: WebSourceLease
    lost: asyncio.Event

    def ensure_active(self) -> None:
        if self.lost.is_set():
            raise WebSourceLeaseLost("web-source indexing lease was lost")


class WebSourceIndexingLeaseManager:
    """Acquires, renews, and conditionally releases the shared PostgreSQL lease."""

    def __init__(
        self,
        engine: Engine,
        *,
        lease_ttl_seconds: int = _DEFAULT_LEASE_TTL_SECONDS,
        heartbeat_interval_seconds: int = _DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    ) -> None:
        if (
            lease_ttl_seconds < 2
            or heartbeat_interval_seconds < 1
            or heartbeat_interval_seconds >= lease_ttl_seconds
        ):
            raise ValueError("lease heartbeat must be shorter than its positive TTL")
        self._engine = engine
        self._lease_ttl_seconds = lease_ttl_seconds
        self._heartbeat_interval_seconds = heartbeat_interval_seconds

    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[WebSourceLeaseHandle]:
        owner_id = uuid4()
        token = await asyncio.to_thread(self._acquire, owner_id)
        if token is None:
            raise WebSourceLeaseBusy("another web-source indexing operation is active")

        handle = WebSourceLeaseHandle(token=token, lost=asyncio.Event())
        heartbeat = asyncio.create_task(self._heartbeat(handle))
        try:
            yield handle
        finally:
            heartbeat.cancel()
            try:
                await heartbeat
            except asyncio.CancelledError:
                pass
            try:
                await asyncio.to_thread(self._release, token)
            except WebSourceLeaseUnavailable:
                _LOGGER.error(
                    "Could not release web-source indexing lease; it will expire."
                )

    def _acquire(self, owner_id: UUID) -> WebSourceLease | None:
        try:
            with self._engine.begin() as connection:
                fencing_token = connection.execute(
                    text(
                        """
                        UPDATE public.web_source_indexing_lease
                        SET owner_id = :owner_id,
                            fencing_token = fencing_token + 1,
                            lease_expires_at = clock_timestamp()
                                + make_interval(
                                    secs => CAST(:lease_seconds AS double precision)
                                )
                        WHERE lease_name = :lease_name
                          AND (
                              owner_id IS NULL
                              OR lease_expires_at <= clock_timestamp()
                          )
                        RETURNING fencing_token
                        """
                    ),
                    {
                        "owner_id": owner_id,
                        "lease_name": _LEASE_NAME,
                        "lease_seconds": self._lease_ttl_seconds,
                    },
                ).scalar_one_or_none()
                if fencing_token is None:
                    lease_exists = connection.execute(
                        text(
                            """
                            SELECT 1
                            FROM public.web_source_indexing_lease
                            WHERE lease_name = :lease_name
                            """
                        ),
                        {"lease_name": _LEASE_NAME},
                    ).scalar_one_or_none()
                    if lease_exists is None:
                        raise WebSourceLeaseUnavailable(
                            "web-source indexing lease row is not initialized"
                        )
                    return None
                return WebSourceLease(
                    owner_id=owner_id,
                    fencing_token=int(fencing_token),
                )
        except WebSourceLeaseUnavailable:
            raise
        except SQLAlchemyError as error:
            raise WebSourceLeaseUnavailable(
                "could not acquire web-source indexing lease"
            ) from error

    def _renew(self, token: WebSourceLease) -> bool:
        try:
            with self._engine.begin() as connection:
                renewed = connection.execute(
                    text(
                        """
                        UPDATE public.web_source_indexing_lease
                        SET lease_expires_at = clock_timestamp()
                            + make_interval(
                                secs => CAST(:lease_seconds AS double precision)
                            )
                        WHERE lease_name = :lease_name
                          AND owner_id = :owner_id
                          AND fencing_token = :fencing_token
                          AND lease_expires_at > clock_timestamp()
                        RETURNING fencing_token
                        """
                    ),
                    {
                        "lease_name": _LEASE_NAME,
                        "owner_id": token.owner_id,
                        "fencing_token": token.fencing_token,
                        "lease_seconds": self._lease_ttl_seconds,
                    },
                ).scalar_one_or_none()
                return renewed is not None
        except SQLAlchemyError as error:
            raise WebSourceLeaseUnavailable(
                "could not renew web-source indexing lease"
            ) from error

    def _release(self, token: WebSourceLease) -> bool:
        try:
            with self._engine.begin() as connection:
                released = connection.execute(
                    text(
                        """
                        UPDATE public.web_source_indexing_lease
                        SET owner_id = NULL, lease_expires_at = NULL
                        WHERE lease_name = :lease_name
                          AND owner_id = :owner_id
                          AND fencing_token = :fencing_token
                        RETURNING fencing_token
                        """
                    ),
                    {
                        "lease_name": _LEASE_NAME,
                        "owner_id": token.owner_id,
                        "fencing_token": token.fencing_token,
                    },
                ).scalar_one_or_none()
                return released is not None
        except SQLAlchemyError as error:
            raise WebSourceLeaseUnavailable(
                "could not release web-source indexing lease"
            ) from error

    async def _heartbeat(self, handle: WebSourceLeaseHandle) -> None:
        while True:
            await asyncio.sleep(self._heartbeat_interval_seconds)
            try:
                renewed = await asyncio.to_thread(self._renew, handle.token)
            except WebSourceLeaseUnavailable:
                _LOGGER.exception("Web-source indexing lease heartbeat failed.")
                handle.lost.set()
                return
            if not renewed:
                _LOGGER.error("Web-source indexing lease ownership was lost.")
                handle.lost.set()
                return


def require_lease_ownership(session: Session, token: WebSourceLease) -> None:
    """Lock and validate the lease row inside the caller's persistence transaction."""
    if not isinstance(token, WebSourceLease):
        raise WebSourceLeaseLost("a valid web-source indexing lease is required")

    owned = session.execute(
        text(
            """
            SELECT fencing_token
            FROM public.web_source_indexing_lease
            WHERE lease_name = :lease_name
              AND owner_id = :owner_id
              AND fencing_token = :fencing_token
              AND lease_expires_at > clock_timestamp()
            FOR SHARE
            """
        ),
        {
            "lease_name": _LEASE_NAME,
            "owner_id": token.owner_id,
            "fencing_token": token.fencing_token,
        },
    ).scalar_one_or_none()
    if owned is None:
        raise WebSourceLeaseLost("web-source indexing lease ownership was lost")


@lru_cache(maxsize=1)
def get_web_source_indexing_lease_manager() -> WebSourceIndexingLeaseManager:
    settings = get_settings()
    return WebSourceIndexingLeaseManager(
        database_engine,
        lease_ttl_seconds=settings.web_index_lease_ttl_seconds,
        heartbeat_interval_seconds=settings.web_index_lease_heartbeat_seconds,
    )
