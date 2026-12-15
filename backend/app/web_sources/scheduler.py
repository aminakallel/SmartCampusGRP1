"""Weekly, distributed-lock-protected web-source indexing."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
import time
from zoneinfo import ZoneInfo

from apscheduler.events import EVENT_SCHEDULER_SHUTDOWN
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import Settings
from app.web_sources.crawler import START_URLS
from app.web_sources.indexing_service import SiteIndexResult, WebIndexingService
from app.web_sources.lease import (
    WebSourceIndexingLeaseManager,
    WebSourceLeaseBusy,
    WebSourceLeaseHandle,
    WebSourceLeaseLost,
    WebSourceLeaseUnavailable,
    get_web_source_indexing_lease_manager,
)
from app.web_sources.repository import WebSourceDatabaseUnavailable


_LOGGER = logging.getLogger(__name__)
_JOB_ID = "weekly-official-web-source-reindex"

IndexingServiceFactory = Callable[[], WebIndexingService]


class WeeklyWebSourceScheduler:
    """Schedule indexing with the same fenced lease used by manual indexing."""

    def __init__(
        self,
        settings: Settings,
        *,
        service_factory: IndexingServiceFactory,
        lease_manager: WebSourceIndexingLeaseManager | None = None,
    ) -> None:
        self._settings = settings
        self._service_factory = service_factory
        self._lease_manager = (
            lease_manager or get_web_source_indexing_lease_manager()
        )
        timezone = ZoneInfo(settings.web_index_scheduler_timezone)
        hour, minute = (
            int(part) for part in settings.web_index_scheduler_time.split(":")
        )
        self.trigger = CronTrigger(
            day_of_week=settings.web_index_scheduler_day,
            hour=hour,
            minute=minute,
            timezone=timezone,
        )
        self._scheduler = AsyncIOScheduler(timezone=timezone)
        self._scheduler.add_job(
            self.run_once,
            self.trigger,
            id=_JOB_ID,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=24 * 60 * 60,
        )
        self._scheduler_stopped = asyncio.Event()
        self._scheduler.add_listener(
            self._on_scheduler_shutdown,
            EVENT_SCHEDULER_SHUTDOWN,
        )
        self._run_lock = asyncio.Lock()
        self._run_finished = asyncio.Event()
        self._run_finished.set()
        self._active_run_task: asyncio.Task[None] | None = None
        self._closing = False

    def start(self) -> None:
        if not self._settings.web_index_scheduler_active:
            _LOGGER.info("Weekly web-source scheduler is disabled.")
            return
        self._scheduler.start()
        _LOGGER.info(
            "Weekly web-source scheduler started (day=%s, time=%s, timezone=%s).",
            self._settings.web_index_scheduler_day,
            self._settings.web_index_scheduler_time,
            self._settings.web_index_scheduler_timezone,
        )

    async def shutdown(self) -> None:
        self._closing = True
        try:
            if self._scheduler.running:
                self._scheduler.pause()
                self._scheduler.shutdown(wait=False)
                await asyncio.wait_for(self._scheduler_stopped.wait(), timeout=10)
        except asyncio.TimeoutError:
            _LOGGER.error("Timed out waiting for weekly scheduler shutdown.")
        except Exception as error:
            _LOGGER.error(
                "Could not stop weekly web-source scheduler cleanly (%s).",
                type(error).__name__,
            )
        active_run = self._active_run_task
        if active_run is not None and not active_run.done():
            try:
                await asyncio.wait_for(asyncio.shield(active_run), timeout=10)
            except asyncio.TimeoutError:
                _LOGGER.warning(
                    "Timed out waiting for active weekly indexing; cancelling it."
                )
                active_run.cancel()
                try:
                    await asyncio.wait_for(active_run, timeout=2)
                except (asyncio.TimeoutError, asyncio.CancelledError):
                    _LOGGER.error(
                        "Could not stop active weekly indexing cleanly."
                    )
        if self._run_finished.is_set() is False:
            await asyncio.wait_for(self._run_finished.wait(), timeout=2)

    def _on_scheduler_shutdown(self, _event) -> None:
        self._scheduler_stopped.set()

    async def run_once(self) -> None:
        if not self._settings.web_index_scheduler_active or self._closing:
            return
        if self._run_lock.locked():
            _LOGGER.warning("Overlapping local weekly web-index run was skipped.")
            return

        self._active_run_task = asyncio.current_task()
        async with self._run_lock:
            if self._closing:
                return
            self._run_finished.clear()
            started_at = time.monotonic()
            run_status = "completed"
            _LOGGER.info("Weekly official web-source indexing started.")
            try:
                async with self._lease_manager.acquire() as lease:
                    has_site_success, has_site_failures = await self._index_sites(
                        lease
                    )
                    if has_site_failures:
                        run_status = (
                            "partial_failure" if has_site_success else "failed"
                        )
            except WebSourceLeaseBusy:
                run_status = "skipped_distributed_lock"
                _LOGGER.info(
                    "Weekly web-source indexing skipped; another instance "
                    "owns the indexing lease."
                )
            except (
                WebSourceDatabaseUnavailable,
                WebSourceLeaseLost,
                WebSourceLeaseUnavailable,
            ) as error:
                run_status = "failed"
                _LOGGER.error(
                    "Weekly web-source indexing could not safely continue (%s).",
                    type(error).__name__,
                )
            except Exception as error:
                run_status = "failed"
                _LOGGER.error(
                    "Weekly web-source indexing failed (%s).",
                    type(error).__name__,
                )
            finally:
                duration = time.monotonic() - started_at
                _LOGGER.info(
                    "Weekly official web-source indexing finished "
                    "(status=%s, duration_seconds=%.2f).",
                    run_status,
                    duration,
                )
                self._run_finished.set()
                if self._active_run_task is asyncio.current_task():
                    self._active_run_task = None

    async def _index_sites(
        self,
        lease: WebSourceLeaseHandle,
    ) -> tuple[bool, bool]:
        service = self._service_factory()
        has_site_success = False
        has_failures = False
        for start_url in START_URLS:
            domain = start_url.removeprefix("https://").strip("/")
            try:
                lease.ensure_active()
                result = await service.index_site(start_url, lease.token)
                lease.ensure_active()
            except (WebSourceDatabaseUnavailable, WebSourceLeaseLost):
                has_failures = True
                _LOGGER.error(
                    "Scheduled indexing stopped after losing the lease "
                    "(institution=%s).",
                    domain,
                )
                break
            except Exception as error:
                has_failures = True
                _LOGGER.error(
                    "Scheduled indexing failed for institution=%s (%s).",
                    domain,
                    type(error).__name__,
                )
                continue
            site_failed = self._log_site_result(domain, result)
            has_site_success = has_site_success or bool(
                result.indexed_pages or result.skipped_pages
            )
            has_failures = has_failures or site_failed
        return has_site_success, has_failures

    @staticmethod
    def _log_site_result(domain: str, result: SiteIndexResult) -> bool:
        failed = bool(
            result.site_error_code
            or result.failed_pages
            or result.pages_discovered == 0
        )
        if failed and (result.indexed_pages or result.skipped_pages):
            site_status = "partial_failure"
        elif failed:
            site_status = "failed"
        else:
            site_status = "completed"
        level = logging.WARNING if failed else logging.INFO
        _LOGGER.log(
            level,
            "Scheduled indexing result for institution=%s "
            "(status=%s, indexed=%d, skipped=%d, failed=%d, chunks=%d, pdfs=%d).",
            domain,
            site_status,
            result.indexed_pages,
            result.skipped_pages,
            result.failed_pages,
            result.chunks_written,
            len(result.pdf_urls),
        )
        return failed
