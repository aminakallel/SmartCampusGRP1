import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
import logging
from zoneinfo import ZoneInfo
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.core.config import Settings
from app.web_sources.crawler import START_URLS
from app.web_sources.indexing_service import PageIndexResult, SiteIndexResult
from app.web_sources.lease import (
    WebSourceLease,
    WebSourceLeaseBusy,
    WebSourceLeaseHandle,
    WebSourceLeaseUnavailable,
)
from app.web_sources.repository import WebSourceDatabaseUnavailable
from app.web_sources.scheduler import (
    WeeklyWebSourceScheduler,
)


def _settings(**overrides):
    values = {
        "_env_file": None,
        "environment": "development",
        "web_index_scheduler_enabled": True,
    }
    values.update(overrides)
    return Settings(**values)


def _site_result(start_url):
    domain = start_url.removeprefix("https://").strip("/")
    return SiteIndexResult(
        domain=domain,
        pages_discovered=1,
        pdf_urls=(),
        pages=(PageIndexResult(start_url, "indexed", chunks_written=2),),
    )


class _FakeIndexingService:
    def __init__(self, *, failure_url=None):
        self.failure_url = failure_url
        self.calls = []
        self.tokens = []

    async def index_site(self, start_url, lease):
        self.calls.append(start_url)
        self.tokens.append(lease)
        if start_url == self.failure_url:
            raise RuntimeError("sensitive test detail")
        return _site_result(start_url)


class _LeaseState:
    def __init__(self):
        self.held = False
        self.error = None
        self.acquire_count = 0
        self.release_count = 0


class _FakeLeaseManager:
    def __init__(self, lock_state):
        self.lock_state = lock_state
        self.token = WebSourceLease(owner_id=uuid4(), fencing_token=1)

    @asynccontextmanager
    async def acquire(self):
        self.lock_state.acquire_count += 1
        if self.lock_state.error:
            raise self.lock_state.error
        if self.lock_state.held:
            raise WebSourceLeaseBusy("busy")
        self.lock_state.held = True
        handle = WebSourceLeaseHandle(
            token=self.token,
            lost=asyncio.Event(),
        )
        try:
            yield handle
        finally:
            self.lock_state.held = False
            self.lock_state.release_count += 1


def _scheduler(service, lock_state=None, settings=None):
    state = lock_state or _LeaseState()
    scheduler = WeeklyWebSourceScheduler(
        settings or _settings(),
        service_factory=lambda: service,
        lease_manager=_FakeLeaseManager(state),
    )
    return scheduler, state


def test_scheduler_is_disabled_by_default_and_in_test_environments(monkeypatch):
    for variable in (
        "WEB_SOURCES_SCHEDULER_ENABLED",
        "WEB_SOURCES_SCHEDULER_DAY",
        "WEB_SOURCES_SCHEDULER_TIME",
        "WEB_SOURCES_SCHEDULER_TIMEZONE",
        "WEB_INDEX_SCHEDULER_ENABLED",
        "WEB_INDEX_SCHEDULER_DAY",
        "WEB_INDEX_SCHEDULER_TIME",
        "WEB_INDEX_SCHEDULER_TIMEZONE",
    ):
        monkeypatch.delenv(variable, raising=False)
    defaults = Settings(_env_file=None)
    explicitly_enabled_in_test = Settings(
        _env_file=None,
        environment="test",
        web_index_scheduler_enabled=True,
    )

    assert defaults.web_index_scheduler_enabled is False
    assert defaults.web_index_scheduler_active is False
    assert explicitly_enabled_in_test.web_index_scheduler_active is False


def test_scheduler_settings_are_read_from_environment(monkeypatch):
    monkeypatch.setenv("WEB_SOURCES_SCHEDULER_ENABLED", "true")
    monkeypatch.setenv("WEB_SOURCES_SCHEDULER_DAY", "THU")
    monkeypatch.setenv("WEB_SOURCES_SCHEDULER_TIME", "04:25")
    monkeypatch.setenv("WEB_SOURCES_SCHEDULER_TIMEZONE", "Africa/Tunis")

    settings = Settings(_env_file=None, environment="production")

    assert settings.web_index_scheduler_active is True
    assert settings.web_index_scheduler_day == "thu"
    assert settings.web_index_scheduler_time == "04:25"
    assert settings.web_index_scheduler_timezone == "Africa/Tunis"


def test_lease_ttl_and_heartbeat_settings_are_read_and_validated(monkeypatch):
    monkeypatch.setenv("WEB_INDEX_LEASE_TTL_SECONDS", "120")
    monkeypatch.setenv("WEB_INDEX_LEASE_HEARTBEAT_SECONDS", "30")

    settings = Settings(_env_file=None, environment="production")

    assert settings.web_index_lease_ttl_seconds == 120
    assert settings.web_index_lease_heartbeat_seconds == 30

    monkeypatch.delenv("WEB_INDEX_LEASE_TTL_SECONDS")
    monkeypatch.delenv("WEB_INDEX_LEASE_HEARTBEAT_SECONDS")
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,
            environment="production",
            web_index_lease_ttl_seconds=10,
            web_index_lease_heartbeat_seconds=10,
        )


def test_legacy_scheduler_environment_names_remain_supported(monkeypatch):
    for variable in (
        "WEB_SOURCES_SCHEDULER_ENABLED",
        "WEB_SOURCES_SCHEDULER_DAY",
        "WEB_SOURCES_SCHEDULER_TIME",
        "WEB_SOURCES_SCHEDULER_TIMEZONE",
    ):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("WEB_INDEX_SCHEDULER_ENABLED", "true")
    monkeypatch.setenv("WEB_INDEX_SCHEDULER_DAY", "wed")

    settings = Settings(_env_file=None, environment="production")

    assert settings.web_index_scheduler_active is True
    assert settings.web_index_scheduler_day == "wed"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("web_index_scheduler_day", "funday"),
        ("web_index_scheduler_time", "25:61"),
        ("web_index_scheduler_timezone", "Not/A_Timezone"),
    ],
)
def test_scheduler_rejects_invalid_schedule_configuration(field, value):
    with pytest.raises(ValueError):
        Settings(_env_file=None, **{field: value})


def test_scheduler_uses_configured_weekday_time_and_timezone():
    settings = _settings(
        web_index_scheduler_day="thu",
        web_index_scheduler_time="01:45",
        web_index_scheduler_timezone="Africa/Tunis",
    )
    scheduler, _ = _scheduler(_FakeIndexingService(), settings=settings)
    timezone = ZoneInfo("Africa/Tunis")
    now = datetime(2026, 1, 7, 0, 0, tzinfo=timezone)

    next_run = scheduler.trigger.get_next_fire_time(None, now)

    assert next_run is not None
    assert next_run.weekday() == 3
    assert (next_run.hour, next_run.minute) == (1, 45)
    assert next_run.tzinfo == timezone
    job = scheduler._scheduler.get_jobs()[0]
    assert job.max_instances == 1
    assert job.coalesce is True
    assert job.misfire_grace_time == 24 * 60 * 60


def test_scheduled_run_invokes_existing_indexer_for_both_sites_and_logs_summary(
    caplog,
):
    caplog.set_level(logging.INFO, logger="app.web_sources.scheduler")
    service = _FakeIndexingService()
    scheduler, lock_state = _scheduler(service)

    asyncio.run(scheduler.run_once())

    assert service.calls == list(START_URLS)
    assert len(service.tokens) == len(START_URLS)
    assert all(token.fencing_token == 1 for token in service.tokens)
    assert lock_state.held is False
    assert lock_state.acquire_count == 1
    assert lock_state.release_count == 1
    assert "Weekly official web-source indexing started" in caplog.text
    assert "institution=iit.tn" in caplog.text
    assert "institution=isb.tn" in caplog.text
    assert "duration_seconds=" in caplog.text


@pytest.mark.parametrize("failure_url", [START_URLS[0], START_URLS[1]])
def test_site_failure_does_not_prevent_other_and_is_logged(
    failure_url,
    caplog,
):
    service = _FakeIndexingService(failure_url=failure_url)
    scheduler, lock_state = _scheduler(service)

    asyncio.run(scheduler.run_once())

    assert service.calls == list(START_URLS)
    assert "Scheduled indexing failed for institution=" in caplog.text
    assert "RuntimeError" in caplog.text
    assert "sensitive test detail" not in caplog.text
    assert "status=partial_failure" in caplog.text
    assert lock_state.held is False


def test_run_is_marked_failed_when_both_institutions_fail(caplog):
    class FailingService:
        def __init__(self):
            self.calls = []

        async def index_site(self, start_url, _lease):
            self.calls.append(start_url)
            raise RuntimeError("site failure")

    service = FailingService()
    scheduler, _ = _scheduler(service)

    asyncio.run(scheduler.run_once())

    assert service.calls == list(START_URLS)
    assert "status=failed" in caplog.text


def test_overlapping_local_runs_are_skipped():
    async def run_test():
        started = asyncio.Event()
        release = asyncio.Event()

        class BlockingService(_FakeIndexingService):
            async def index_site(self, start_url, _lease):
                self.calls.append(start_url)
                if len(self.calls) == 1:
                    started.set()
                    await release.wait()
                return _site_result(start_url)

        service = BlockingService()
        scheduler, lock_state = _scheduler(service)
        first_run = asyncio.create_task(scheduler.run_once())
        await asyncio.wait_for(started.wait(), timeout=1)

        await scheduler.run_once()
        assert service.calls == [START_URLS[0]]

        release.set()
        await asyncio.wait_for(first_run, timeout=1)
        assert service.calls == list(START_URLS)
        assert lock_state.held is False

    asyncio.run(run_test())


def test_distributed_lock_skips_the_second_scheduler_instance():
    async def run_test():
        started = asyncio.Event()
        release = asyncio.Event()

        class BlockingService(_FakeIndexingService):
            async def index_site(self, start_url, _lease):
                self.calls.append(start_url)
                if len(self.calls) == 1:
                    started.set()
                    await release.wait()
                return _site_result(start_url)

        lock_state = _LeaseState()
        service_a = BlockingService()
        service_b = _FakeIndexingService()
        scheduler_a, _ = _scheduler(service_a, lock_state)
        scheduler_b, _ = _scheduler(service_b, lock_state)
        first_run = asyncio.create_task(scheduler_a.run_once())
        await asyncio.wait_for(started.wait(), timeout=1)

        await scheduler_b.run_once()
        assert service_b.calls == []
        assert lock_state.held is True

        release.set()
        await asyncio.wait_for(first_run, timeout=1)
        assert service_a.calls == list(START_URLS)
        assert lock_state.held is False
        assert lock_state.acquire_count == 2
        assert lock_state.release_count == 1

    asyncio.run(run_test())


def test_service_factory_failure_is_logged_and_releases_lock(caplog):
    def fail_service_factory():
        raise RuntimeError("sensitive service-factory detail")

    lock_state = _LeaseState()
    scheduler = WeeklyWebSourceScheduler(
        _settings(),
        service_factory=fail_service_factory,
        lease_manager=_FakeLeaseManager(lock_state),
    )

    asyncio.run(scheduler.run_once())

    assert "Weekly web-source indexing failed (RuntimeError)" in caplog.text
    assert "sensitive service-factory detail" not in caplog.text
    assert lock_state.held is False
    assert lock_state.release_count == 1


def test_database_unavailability_skips_indexing_and_fails_closed(caplog):
    state = _LeaseState()
    state.error = WebSourceLeaseUnavailable("database unavailable")
    service = _FakeIndexingService()
    scheduler, _ = _scheduler(service, state)

    asyncio.run(scheduler.run_once())

    assert service.calls == []
    assert state.held is False
    assert "could not safely continue (WebSourceLeaseUnavailable)" in caplog.text
    assert "database unavailable" not in caplog.text


def test_postgres_failure_during_a_site_stops_the_scheduled_run(caplog):
    class DatabaseFailingService:
        def __init__(self):
            self.calls = []

        async def index_site(self, start_url, _lease):
            self.calls.append(start_url)
            raise WebSourceDatabaseUnavailable("private database detail")

    service = DatabaseFailingService()
    scheduler, lock_state = _scheduler(service)

    asyncio.run(scheduler.run_once())

    assert service.calls == [START_URLS[0]]
    assert lock_state.held is False
    assert "private database detail" not in caplog.text


def test_fastapi_starts_scheduler_only_in_lifespan_and_shuts_it_down(monkeypatch):
    instances = []

    class FakeScheduler:
        def __init__(self, _settings, *, service_factory):
            self.service_factory = service_factory
            self.started = False
            self.stopped = False
            instances.append(self)

        def start(self):
            self.started = True

        async def shutdown(self):
            self.stopped = True

    monkeypatch.setattr(
        main_module,
        "WeeklyWebSourceScheduler",
        FakeScheduler,
    )
    application = main_module.create_app(_settings())

    assert instances == []
    with TestClient(application):
        assert len(instances) == 1
        assert instances[0].started is True
        assert instances[0].stopped is False
    assert instances[0].stopped is True


def test_fastapi_does_not_construct_scheduler_when_disabled(monkeypatch):
    def unexpected_scheduler(*_args, **_kwargs):
        pytest.fail("disabled scheduler must not be constructed")

    monkeypatch.setattr(
        main_module,
        "WeeklyWebSourceScheduler",
        unexpected_scheduler,
    )
    application = main_module.create_app(
        Settings(_env_file=None, environment="test")
    )

    with TestClient(application):
        assert application.state.web_source_scheduler is None


def test_apscheduler_starts_and_stops_cleanly_without_running_a_job():
    async def run_test():
        scheduler, _ = _scheduler(_FakeIndexingService())

        scheduler.start()
        assert scheduler._scheduler.running is True

        await asyncio.wait_for(scheduler.shutdown(), timeout=2)

        assert scheduler._scheduler.running is False

    asyncio.run(run_test())


def test_shutdown_waits_for_an_active_run_before_returning():
    async def run_test():
        started = asyncio.Event()
        release = asyncio.Event()

        class BlockingService(_FakeIndexingService):
            async def index_site(self, start_url, _lease):
                self.calls.append(start_url)
                if len(self.calls) == 1:
                    started.set()
                    await release.wait()
                return _site_result(start_url)

        service = BlockingService()
        scheduler, lock_state = _scheduler(service)
        scheduler.start()
        active_run = asyncio.create_task(scheduler.run_once())
        await asyncio.wait_for(started.wait(), timeout=1)

        stopping = asyncio.create_task(scheduler.shutdown())
        await asyncio.sleep(0)
        assert stopping.done() is False

        release.set()
        await asyncio.wait_for(stopping, timeout=2)
        await asyncio.wait_for(active_run, timeout=2)

        assert service.calls == list(START_URLS)
        assert lock_state.held is False


def test_shutdown_cancels_a_run_that_exceeds_the_wait_limit(monkeypatch):
    async def run_test():
        started = asyncio.Event()

        class BlockingService(_FakeIndexingService):
            async def index_site(self, start_url, _lease):
                self.calls.append(start_url)
                started.set()
                await asyncio.Event().wait()

        scheduler, lock_state = _scheduler(BlockingService())
        active_run = asyncio.create_task(scheduler.run_once())
        await asyncio.wait_for(started.wait(), timeout=1)

        monkeypatch.setattr(asyncio, "wait_for", asyncio.wait_for)
        await asyncio.wait_for(scheduler.shutdown(), timeout=13)
        await asyncio.sleep(0)

        assert active_run.cancelled() or active_run.done()
        assert lock_state.held is False

    asyncio.run(run_test())

    asyncio.run(run_test())
