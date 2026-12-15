from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.auth.dependencies import get_user_repository
from app.auth.models import UserAccount, UserRole
from app.auth.security import create_access_token
from app.core.config import Settings
from app.main import create_app
from app.web_sources import router as router_module
from app.web_sources.indexing_service import PageIndexResult, SiteIndexResult
from app.web_sources.lease import (
    WebSourceLease,
    WebSourceLeaseBusy,
    WebSourceLeaseHandle,
    WebSourceLeaseUnavailable,
)
from app.web_sources.repository import (
    WebSourceDatabaseUnavailable,
    WebSourceRecord,
    WebSourceRepositoryError,
)
from app.web_sources.router import (
    get_web_indexing_service,
    get_web_source_repository,
)


_JWT_SECRET = "smartcampus-sa54-admin-api-tests-secret"
_SITE_ROOTS = {
    "IIT": "https://iit.tn/",
    "ISB": "https://isb.tn/",
}


def _user(role: UserRole) -> UserAccount:
    now = datetime.now(timezone.utc)
    return UserAccount(
        id=uuid4(),
        nom="Test",
        prenom="Admin",
        email=f"{role.value}-{uuid4().hex}@example.test",
        mot_de_passe_hash="unused",
        role=role,
        langue_preferee="fr",
        est_actif=True,
        derniere_connexion=None,
        cree_le=now,
        modifie_le=now,
    )


class _UserRepository:
    def __init__(self, users):
        self.users = {user.id: user for user in users}

    def get_by_id(self, user_id):
        return self.users.get(user_id)


class _IndexingService:
    def __init__(self):
        self.calls = []
        self.leases = []
        self.results = {}
        self.error = None

    async def index_site(self, start_url, lease):
        self.calls.append(start_url)
        self.leases.append(lease)
        if self.error:
            raise self.error
        if start_url in self.results:
            return self.results[start_url]
        domain = "iit.tn" if start_url == _SITE_ROOTS["IIT"] else "isb.tn"
        return SiteIndexResult(
            domain=domain,
            pages_discovered=1,
            pdf_urls=(),
            pages=(
                PageIndexResult(
                    canonical_url=start_url,
                    status="indexed",
                    chunks_written=2,
                ),
            ),
        )


class _WebSourceRepository:
    def __init__(self, records=()):
        self.records = list(records)
        self.list_call = None
        self.source = None
        self.error = None

    def list_sources(self, *, limit, offset):
        self.list_call = (limit, offset)
        if self.error:
            raise self.error
        return self.records[offset : offset + limit], len(self.records)

    def get_source(self, source_id):
        if self.error:
            raise self.error
        if self.source is not None and self.source.id == source_id:
            return self.source
        return None


class _LeaseManager:
    def __init__(self):
        self.error = None

    @asynccontextmanager
    async def acquire(self):
        if self.error:
            raise self.error
        yield WebSourceLeaseHandle(
            token=WebSourceLease(owner_id=uuid4(), fencing_token=1),
            lost=asyncio.Event(),
        )


@pytest.fixture
def api_client(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", _JWT_SECRET)
    monkeypatch.setenv("JWT_ISSUER", "sa54-admin-api-tests")
    monkeypatch.setenv("JWT_ACCESS_TOKEN_TTL_SECONDS", "900")
    admin = _user(UserRole.ADMIN)
    candidate = _user(UserRole.CANDIDAT)
    users = _UserRepository([admin, candidate])
    indexing_service = _IndexingService()
    web_repository = _WebSourceRepository()
    lease_manager = _LeaseManager()

    application = create_app(Settings(_env_file=None, environment="test"))
    application.dependency_overrides[get_user_repository] = lambda: users
    application.dependency_overrides[get_web_indexing_service] = (
        lambda: indexing_service
    )
    application.dependency_overrides[get_web_source_repository] = (
        lambda: web_repository
    )
    application.dependency_overrides[
        router_module.get_web_source_indexing_lease_manager
    ] = lambda: lease_manager
    with TestClient(application) as client:
        yield {
            "client": client,
            "admin_headers": {
                "Authorization": f"Bearer {create_access_token(admin)}"
            },
            "candidate_headers": {
                "Authorization": f"Bearer {create_access_token(candidate)}"
            },
            "indexing_service": indexing_service,
            "web_repository": web_repository,
            "lease_manager": lease_manager,
        }


def _index_url(institution: str) -> str:
    return _SITE_ROOTS[institution].rstrip("/") + "/admissions"


def _record(source_id=None):
    now = datetime.now(timezone.utc)
    return WebSourceRecord(
        id=source_id or uuid4(),
        canonical_url="https://iit.tn/admissions",
        domain="iit.tn",
        institution="IIT",
        title="Admissions",
        content_type="html",
        content_version=2,
        status="indexed",
        last_crawled_at=now,
        last_indexed_at=now,
        error_code=None,
        created_at=now,
        updated_at=now,
        chunk_count=3,
    )


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        (
            "post",
            "/api/v1/admin/web-sources/index",
            {"json": {"institutions": ["IIT"]}},
        ),
        ("get", "/api/v1/admin/web-sources", {}),
        ("get", f"/api/v1/admin/web-sources/{uuid4()}", {}),
    ],
)
def test_admin_web_routes_reject_missing_bearer_token(
    api_client,
    method,
    path,
    kwargs,
):
    response = getattr(api_client["client"], method)(
        path,
        **kwargs,
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("post", "/api/v1/admin/web-sources/index", {"json": {"institutions": ["IIT"]}}),
        ("get", "/api/v1/admin/web-sources", {}),
        ("get", f"/api/v1/admin/web-sources/{uuid4()}", {}),
    ],
)
def test_web_source_admin_routes_reject_non_admin_users(
    api_client,
    method,
    path,
    kwargs,
):
    response = getattr(api_client["client"], method)(
        path,
        headers=api_client["candidate_headers"],
        **kwargs,
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.parametrize(
    ("institutions", "expected_roots"),
    [
        (["IIT"], [_SITE_ROOTS["IIT"]]),
        (["ISB"], [_SITE_ROOTS["ISB"]]),
        (["IIT", "ISB"], [_SITE_ROOTS["IIT"], _SITE_ROOTS["ISB"]]),
    ],
)
def test_admin_can_index_only_selected_official_institutions(
    api_client,
    institutions,
    expected_roots,
):
    response = api_client["client"].post(
        "/api/v1/admin/web-sources/index",
        headers=api_client["admin_headers"],
        json={"institutions": institutions},
    )

    assert response.status_code == 200
    assert response.json()["pages_indexed"] == len(institutions)
    assert api_client["indexing_service"].calls == expected_roots
    assert len(api_client["indexing_service"].leases) == len(expected_roots)
    assert all(
        lease.fencing_token == 1
        for lease in api_client["indexing_service"].leases
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"institutions": []},
        {"institutions": ["OTHER"]},
        {"institutions": ["IIT", "IIT"]},
        {"institutions": ["IIT"], "url": "https://outside.example/"},
    ],
)
def test_index_request_rejects_unknown_duplicate_or_arbitrary_input(
    api_client,
    payload,
):
    response = api_client["client"].post(
        "/api/v1/admin/web-sources/index",
        headers=api_client["admin_headers"],
        json=payload,
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert api_client["indexing_service"].calls == []


@pytest.mark.parametrize(
    ("lease_error", "expected_status", "expected_code"),
    [
        (WebSourceLeaseBusy("busy"), 409, "CONFLICT"),
        (WebSourceLeaseUnavailable("unavailable"), 503, "SERVICE_UNAVAILABLE"),
    ],
)
def test_index_requires_the_shared_lease_and_never_bypasses_it(
    api_client,
    lease_error,
    expected_status,
    expected_code,
):
    api_client["lease_manager"].error = lease_error

    response = api_client["client"].post(
        "/api/v1/admin/web-sources/index",
        headers=api_client["admin_headers"],
        json={"institutions": ["IIT"]},
    )

    assert response.status_code == expected_status
    assert response.json()["error"]["code"] == expected_code
    assert api_client["indexing_service"].calls == []


def test_postgres_unavailability_during_indexing_returns_503(api_client):
    api_client["indexing_service"].error = WebSourceDatabaseUnavailable(
        "private database details"
    )

    response = api_client["client"].post(
        "/api/v1/admin/web-sources/index",
        headers=api_client["admin_headers"],
        json={"institutions": ["IIT"]},
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert "private database details" not in response.text


def test_index_response_reports_unchanged_duplicate_and_partial_failure_counts(
    api_client,
):
    service = api_client["indexing_service"]
    service.results[_SITE_ROOTS["IIT"]] = SiteIndexResult(
        domain="iit.tn",
        pages_discovered=4,
        pdf_urls=("https://iit.tn/docs/guide.pdf",),
        pages=(
            PageIndexResult(_index_url("IIT"), "indexed", chunks_written=2),
            PageIndexResult("https://iit.tn/about", "skipped"),
            PageIndexResult("https://iit.tn/about/", "skipped", error_code="duplicate_url"),
            PageIndexResult(
                "https://iit.tn/admissions",
                "failed",
                error_code="embedding_failed",
            ),
        ),
    )
    service.results[_SITE_ROOTS["ISB"]] = SiteIndexResult(
        domain="isb.tn",
        pages_discovered=0,
        pdf_urls=(),
        pages=(),
        site_error_code="website_crawl_failed",
    )

    response = api_client["client"].post(
        "/api/v1/admin/web-sources/index",
        headers=api_client["admin_headers"],
        json={"institutions": ["IIT", "ISB"]},
    )

    assert response.status_code == 207
    body = response.json()
    assert body["status"] == "partial_failure"
    assert body["pages_discovered"] == 4
    assert body["pages_indexed"] == 1
    assert body["pages_unchanged"] == 1
    assert body["pages_duplicated"] == 1
    assert body["pages_failed"] == 1
    assert body["pdf_urls_discovered"] == 1
    assert body["institutions"][0]["error_codes"] == [
        {"code": "duplicate_url", "count": 1},
        {"code": "embedding_failed", "count": 1},
    ]
    assert body["institutions"][1]["site_error_code"] == "website_crawl_failed"


@pytest.mark.parametrize(
    ("site_result", "expected_code"),
    [
        (
            SiteIndexResult(
                domain="iit.tn",
                pages_discovered=0,
                pdf_urls=(),
                pages=(),
                site_error_code="website_crawl_failed",
            ),
            "website_crawl_failed",
        ),
        (
            SiteIndexResult(
                domain="iit.tn",
                pages_discovered=1,
                pdf_urls=(),
                pages=(
                    PageIndexResult(
                        "https://iit.tn/failure",
                        "failed",
                        error_code="embedding_failed",
                    ),
                ),
            ),
            "embedding_failed",
        ),
        (
            SiteIndexResult(
                domain="iit.tn",
                pages_discovered=1,
                pdf_urls=(),
                pages=(
                    PageIndexResult(
                        "https://iit.tn/failure",
                        "failed",
                        error_code="persistence_failed",
                    ),
                ),
            ),
            "persistence_failed",
        ),
        (
            SiteIndexResult(
                domain="iit.tn",
                pages_discovered=0,
                pdf_urls=(),
                pages=(),
            ),
            "no_pages_discovered",
        ),
    ],
)
def test_completely_failed_indexing_returns_503_with_safe_error_codes(
    api_client,
    site_result,
    expected_code,
):
    api_client["indexing_service"].results[_SITE_ROOTS["IIT"]] = site_result

    response = api_client["client"].post(
        "/api/v1/admin/web-sources/index",
        headers=api_client["admin_headers"],
        json={"institutions": ["IIT"]},
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    details = response.json()["error"]["details"]
    assert details["status"] == "failed"
    assert details["institutions"][0]["error_codes"] == [
        {"code": expected_code, "count": 1}
    ]


def test_list_web_sources_returns_pagination_and_safe_source_metadata(api_client):
    repository = api_client["web_repository"]
    repository.records = [_record(), _record()]

    response = api_client["client"].get(
        "/api/v1/admin/web-sources?limit=1&offset=1",
        headers=api_client["admin_headers"],
    )

    assert response.status_code == 200
    assert repository.list_call == (1, 1)
    assert response.json()["total"] == 2
    assert response.json()["items"][0]["chunk_count"] == 3
    assert response.json()["items"][0]["institution"] == "IIT"
    assert "embedding" not in response.json()["items"][0]


def test_source_detail_returns_404_for_missing_source(api_client):
    response = api_client["client"].get(
        f"/api/v1/admin/web-sources/{uuid4()}",
        headers=api_client["admin_headers"],
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_source_detail_returns_metadata_for_existing_source(api_client):
    source_id = uuid4()
    api_client["web_repository"].source = _record(source_id)

    response = api_client["client"].get(
        f"/api/v1/admin/web-sources/{source_id}",
        headers=api_client["admin_headers"],
    )

    assert response.status_code == 200
    assert response.json()["id"] == str(source_id)
    assert response.json()["content_version"] == 2
    assert response.json()["chunk_count"] == 3


def test_source_read_persistence_error_uses_service_unavailable_envelope(api_client):
    api_client["web_repository"].error = WebSourceRepositoryError("private details")

    response = api_client["client"].get(
        "/api/v1/admin/web-sources",
        headers=api_client["admin_headers"],
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert "private details" not in response.text


def test_indexing_service_composition_reuses_session_factory_and_cached_provider(
    monkeypatch,
):
    instances = {}

    class FakeProvider:
        model_id = "test-e5"
        provider_id = "test"
        dimension = 768
        max_tokens = 512

    class FakeRepository:
        def __init__(self, *, session_factory):
            instances["session_factory"] = session_factory

    class FakeCrawler:
        pass

    monkeypatch.setattr(router_module, "E5EmbeddingProvider", FakeProvider)
    monkeypatch.setattr(router_module, "WebSourceRepository", FakeRepository)
    monkeypatch.setattr(router_module, "WebCrawler", FakeCrawler)
    marker = object()
    monkeypatch.setattr(router_module, "SessionLocal", marker)
    get_web_indexing_service.cache_clear()
    try:
        first = get_web_indexing_service()
        second = get_web_indexing_service()

        assert first is second
        assert isinstance(first._embedding_provider, FakeProvider)
        assert isinstance(first._crawler, FakeCrawler)
        assert instances["session_factory"] is marker
    finally:
        get_web_indexing_service.cache_clear()
