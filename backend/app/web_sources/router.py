"""Administrator endpoints for manually indexing and inspecting web sources."""

from __future__ import annotations

from collections import Counter
from functools import lru_cache
import logging
import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse

from app.auth.dependencies import require_admin
from app.auth.models import UserAccount
from app.db.database import SessionLocal
from app.documents.e5_provider import E5EmbeddingProvider
from app.web_sources.crawler import WebCrawler
from app.web_sources.indexing_service import (
    SiteIndexResult,
    WebIndexingService,
)
from app.web_sources.lease import (
    WebSourceIndexingLeaseManager,
    WebSourceLeaseBusy,
    WebSourceLeaseLost,
    WebSourceLeaseUnavailable,
    get_web_source_indexing_lease_manager,
)
from app.web_sources.repository import (
    WebSourceDatabaseUnavailable,
    WebSourceRepository,
    WebSourceRepositoryError,
)
from app.web_sources.schemas import (
    ErrorCodeCount,
    Institution,
    InstitutionIndexSummary,
    WebIndexRequest,
    WebIndexResponse,
    WebSourceListResponse,
    WebSourceOut,
)


_LOGGER = logging.getLogger(__name__)
_SAFE_ERROR_CODE = re.compile(r"^[a-z0-9_]{1,100}$")
_SITE_ROOTS = {
    Institution.IIT: ("https://iit.tn/", "iit.tn"),
    Institution.ISB: ("https://isb.tn/", "isb.tn"),
}

router = APIRouter(prefix="/admin/web-sources", tags=["administration web"])


def get_web_source_repository() -> WebSourceRepository:
    return WebSourceRepository(session_factory=SessionLocal)


@lru_cache(maxsize=1)
def get_web_indexing_service() -> WebIndexingService:
    """Reuse the lazy E5 provider and the application's existing session factory."""
    return WebIndexingService(
        crawler=WebCrawler(),
        embedding_provider=E5EmbeddingProvider(),
        repository=WebSourceRepository(session_factory=SessionLocal),
    )


RepositoryDependency = Annotated[
    WebSourceRepository,
    Depends(get_web_source_repository),
]
IndexingLeaseManagerDependency = Annotated[
    WebSourceIndexingLeaseManager,
    Depends(get_web_source_indexing_lease_manager),
]
IndexingServiceDependency = Annotated[
    WebIndexingService,
    Depends(get_web_indexing_service),
]
AdminDependency = Annotated[UserAccount, Depends(require_admin)]


@router.post(
    "/index",
    response_model=WebIndexResponse,
    status_code=status.HTTP_200_OK,
    responses={
        207: {"model": WebIndexResponse, "description": "Indexation partielle"},
        409: {"description": "Une autre indexation est en cours"},
        503: {"description": "Échec complet de l'indexation"},
    },
    summary="Lancer l'indexation des sites institutionnels autorisés",
)
async def index_web_sources(
    request: WebIndexRequest,
    service: IndexingServiceDependency,
    lease_manager: IndexingLeaseManagerDependency,
    _admin: AdminDependency,
) -> WebIndexResponse | JSONResponse:
    site_results: list[SiteIndexResult] = []
    try:
        async with lease_manager.acquire() as lease:
            for institution in request.institutions:
                lease.ensure_active()
                start_url, _domain = _SITE_ROOTS[institution]
                site_results.append(await service.index_site(start_url, lease.token))
                lease.ensure_active()
    except WebSourceLeaseBusy as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Une indexation des sites institutionnels est déjà en cours.",
        ) from error
    except (
        WebSourceDatabaseUnavailable,
        WebSourceLeaseLost,
        WebSourceLeaseUnavailable,
    ) as error:
        _LOGGER.error(
            "Could not safely complete web-source indexing (%s).",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="L'indexation des sites institutionnels est temporairement indisponible.",
        ) from error

    response = _build_index_response(site_results)
    completed_pages = (
        response.pages_indexed
        + response.pages_unchanged
        + response.pages_duplicated
    )
    has_failures = any(
        site.status != "completed" for site in response.institutions
    )

    if completed_pages == 0 and has_failures:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "error": {
                    "code": "SERVICE_UNAVAILABLE",
                    "message": "L'indexation des sites institutionnels a échoué.",
                    "details": response.model_dump(mode="json"),
                }
            },
        )
    if has_failures:
        return JSONResponse(
            status_code=status.HTTP_207_MULTI_STATUS,
            content=response.model_dump(mode="json"),
        )
    return response


@router.get(
    "",
    response_model=WebSourceListResponse,
    summary="Lister les sources web indexées",
)
def list_web_sources(
    repository: RepositoryDependency,
    _admin: AdminDependency,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> WebSourceListResponse:
    try:
        sources, total = repository.list_sources(limit=limit, offset=offset)
    except WebSourceRepositoryError as error:
        _LOGGER.error("Could not list indexed web sources (%s)", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Les sources web sont temporairement indisponibles.",
        ) from error

    return WebSourceListResponse(
        items=[WebSourceOut.model_validate(source) for source in sources],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{source_id}",
    response_model=WebSourceOut,
    summary="Consulter le détail d'une source web",
)
def get_web_source(
    source_id: UUID,
    repository: RepositoryDependency,
    _admin: AdminDependency,
) -> WebSourceOut:
    try:
        source = repository.get_source(source_id)
    except WebSourceRepositoryError as error:
        _LOGGER.error("Could not read indexed web source (%s)", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="La source web est temporairement indisponible.",
        ) from error
    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source web introuvable.",
        )
    return WebSourceOut.model_validate(source)


def _build_index_response(sites: list[SiteIndexResult]) -> WebIndexResponse:
    institution_summaries: list[InstitutionIndexSummary] = []
    total_indexed = total_unchanged = total_duplicated = total_failed = 0
    total_discovered = total_chunks = total_pdfs = 0

    for site in sites:
        institution, domain = _institution_for_domain(site.domain)
        unchanged = sum(
            page.status == "skipped" and page.error_code is None
            for page in site.pages
        )
        duplicated = sum(
            page.status == "skipped" and page.error_code == "duplicate_url"
            for page in site.pages
        )
        failed = sum(page.status == "failed" for page in site.pages)
        error_counts: Counter[str] = Counter()
        for page in site.pages:
            if page.error_code:
                code = (
                    page.error_code
                    if _SAFE_ERROR_CODE.fullmatch(page.error_code)
                    else "processing_failed"
                )
                error_counts[code] += 1

        site_error_code = site.site_error_code
        if site_error_code:
            site_error_code = (
                site_error_code
                if _SAFE_ERROR_CODE.fullmatch(site_error_code)
                else "website_crawl_failed"
            )
            error_counts[site_error_code] += 1
        elif site.pages_discovered == 0:
            site_error_code = "no_pages_discovered"
            error_counts[site_error_code] += 1

        has_site_failures = bool(site_error_code or failed)
        has_site_success = bool(site.indexed_pages or unchanged or duplicated)
        if has_site_failures and has_site_success:
            site_status = "partial_failure"
        elif has_site_failures:
            site_status = "failed"
        else:
            site_status = "completed"

        institution_summaries.append(
            InstitutionIndexSummary(
                institution=institution,
                domain=domain,
                status=site_status,
                pages_discovered=site.pages_discovered,
                pages_indexed=site.indexed_pages,
                pages_unchanged=unchanged,
                pages_duplicated=duplicated,
                pages_failed=failed,
                chunks_written=site.chunks_written,
                pdf_urls_discovered=len(site.pdf_urls),
                site_error_code=site_error_code,
                error_codes=[
                    ErrorCodeCount(code=code, count=count)
                    for code, count in sorted(error_counts.items())
                ],
            )
        )
        total_discovered += site.pages_discovered
        total_indexed += site.indexed_pages
        total_unchanged += unchanged
        total_duplicated += duplicated
        total_failed += failed
        total_chunks += site.chunks_written
        total_pdfs += len(site.pdf_urls)

    any_failures = any(site.status != "completed" for site in institution_summaries)
    any_success = total_indexed + total_unchanged + total_duplicated > 0
    response_status = (
        "partial_failure"
        if any_failures and any_success
        else "failed"
        if any_failures
        else "completed"
    )
    return WebIndexResponse(
        status=response_status,
        pages_discovered=total_discovered,
        pages_indexed=total_indexed,
        pages_unchanged=total_unchanged,
        pages_duplicated=total_duplicated,
        pages_failed=total_failed,
        chunks_written=total_chunks,
        pdf_urls_discovered=total_pdfs,
        institutions=institution_summaries,
    )


def _institution_for_domain(domain: str) -> tuple[Institution, str]:
    for institution, (_start_url, expected_domain) in _SITE_ROOTS.items():
        if domain == expected_domain:
            return institution, expected_domain
    _LOGGER.error("Indexing service returned an unknown official domain.")
    raise ValueError("indexing service returned an unsupported domain")
