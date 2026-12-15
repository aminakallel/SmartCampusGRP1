"""Orchestration for indexing public HTML pages into the web-source tables."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import hashlib
import json
import logging
import re
from typing import Literal, Protocol
from urllib.parse import urlsplit

from app.documents.embeddings import ChunkEmbedding, EmbeddingError
from app.documents.vector_repository import VECTOR_DIMENSION
from app.web_sources.chunking import (
    WebChunkDraft,
    WebChunkingConfig,
    WebChunkingError,
    chunk_page,
)
from app.web_sources.crawler import START_URLS, CrawlFailure, WebCrawler
from app.web_sources.extraction import (
    ALLOWED_HOSTS,
    ExtractedPage,
    canonical_page_url,
)
from app.web_sources.lease import WebSourceLease, WebSourceLeaseLost
from app.web_sources.repository import (
    ConcurrentWebSourceUpdate,
    ReplaceResult,
    WebChunkWrite,
    WebSourceDatabaseUnavailable,
    WebSourceRepository,
    WebSourceRepositoryError,
    WebSourceSnapshot,
)


_LOGGER = logging.getLogger(__name__)
_DOMAIN_INSTITUTION = {"iit.tn": "IIT", "isb.tn": "ISB"}
_SAFE_ERROR_CODE = re.compile(r"^[a-z0-9_]{1,100}$")


class WebEmbeddingProvider(Protocol):
    """The existing E5 provider plus its exact document-token counter."""

    provider_id: str
    model_id: str
    dimension: int
    max_tokens: int

    def count_document_tokens(self, text: str) -> int: ...

    def embed_documents(self, texts: Sequence[str]) -> Sequence[Sequence[float]]: ...


@dataclass(frozen=True, slots=True)
class WebIndexingConfig:
    """Per-service batch and chunking settings; no application settings are changed."""

    chunking: WebChunkingConfig = field(default_factory=WebChunkingConfig)
    embedding_batch_size: int = 16

    def __post_init__(self) -> None:
        if (
            isinstance(self.embedding_batch_size, bool)
            or not isinstance(self.embedding_batch_size, int)
            or self.embedding_batch_size < 1
        ):
            raise ValueError("embedding_batch_size must be a positive integer")


@dataclass(frozen=True, slots=True)
class PageIndexResult:
    """Outcome and safe error code for one crawled page."""

    canonical_url: str
    status: Literal["indexed", "skipped", "failed"]
    chunks_written: int = 0
    error_code: str | None = None
    failure_recorded: bool = False


@dataclass(frozen=True, slots=True)
class SiteIndexResult:
    """Per-site summary separating crawl failures from individual page results."""

    domain: str
    pages_discovered: int
    pdf_urls: tuple[str, ...]
    pages: tuple[PageIndexResult, ...]
    site_error_code: str | None = None

    @property
    def indexed_pages(self) -> int:
        return sum(page.status == "indexed" for page in self.pages)

    @property
    def skipped_pages(self) -> int:
        return sum(page.status == "skipped" for page in self.pages)

    @property
    def failed_pages(self) -> int:
        return sum(page.status == "failed" for page in self.pages)

    @property
    def chunks_written(self) -> int:
        return sum(page.chunks_written for page in self.pages)


@dataclass(frozen=True, slots=True)
class IndexingRunResult:
    """Aggregated statistics for one manual or future scheduled indexing run."""

    sites: tuple[SiteIndexResult, ...]

    @property
    def indexed_pages(self) -> int:
        return sum(site.indexed_pages for site in self.sites)

    @property
    def skipped_pages(self) -> int:
        return sum(site.skipped_pages for site in self.sites)

    @property
    def failed_pages(self) -> int:
        return sum(site.failed_pages for site in self.sites)

    @property
    def chunks_written(self) -> int:
        return sum(site.chunks_written for site in self.sites)

    @property
    def pdf_urls_discovered(self) -> int:
        return sum(len(site.pdf_urls) for site in self.sites)


class WebIndexingService:
    """Crawl and index each official site independently without touching PDF data."""

    def __init__(
        self,
        *,
        crawler: WebCrawler,
        embedding_provider: WebEmbeddingProvider,
        repository: WebSourceRepository,
        config: WebIndexingConfig = WebIndexingConfig(),
    ) -> None:
        if config.chunking.max_tokens > getattr(
            embedding_provider, "max_tokens", 512
        ):
            raise ValueError("chunk token budget exceeds the embedding provider limit")
        self._crawler = crawler
        self._embedding_provider = embedding_provider
        self._repository = repository
        self._config = config

    async def index_all(self, lease: WebSourceLease) -> IndexingRunResult:
        """Index IIT and ISB separately so a failure at one does not block the other."""
        sites: list[SiteIndexResult] = []
        for start_url in START_URLS:
            sites.append(await self.index_site(start_url, lease))
        return IndexingRunResult(sites=tuple(sites))

    async def index_site(
        self,
        start_url: str,
        lease: WebSourceLease,
    ) -> SiteIndexResult:
        identity = self._site_identity(start_url)
        if identity is None or start_url not in START_URLS:
            raise ValueError("start_url must be one of the official site roots")
        domain, _institution = identity

        try:
            crawl_result = await self._crawler.crawl((start_url,))
        except Exception:
            _LOGGER.exception("Website crawl failed for %s", domain)
            return SiteIndexResult(
                domain=domain,
                pages_discovered=0,
                pdf_urls=(),
                pages=(),
                site_error_code="website_crawl_failed",
            )

        pdf_urls = tuple(
            sorted(
                {
                    canonical_page_url(url) or url
                    for url in crawl_result.pdf_urls
                    if self._same_site(url, domain)
                }
            )
        )
        page_results: list[PageIndexResult] = []

        for failure in crawl_result.failures:
            if self._same_site(failure.url, domain):
                page_results.append(await self._record_crawl_failure(failure, lease))

        pages_discovered = 0
        seen_urls: set[str] = set()
        for original_page in crawl_result.pages:
            if not self._same_site(original_page.canonical_url, domain):
                continue
            pages_discovered += 1
            page = self._canonicalize_page(original_page)
            if page is None:
                page_results.append(
                    PageIndexResult(
                        canonical_url=original_page.canonical_url,
                        status="failed",
                        error_code="unsafe_source_url",
                    )
                )
                continue
            if page.canonical_url in seen_urls:
                page_results.append(
                    PageIndexResult(
                        canonical_url=page.canonical_url,
                        status="skipped",
                        error_code="duplicate_url",
                    )
                )
                continue
            seen_urls.add(page.canonical_url)
            try:
                page_results.append(
                    await asyncio.to_thread(self._index_page, page, lease)
                )
            except (WebSourceLeaseLost, WebSourceDatabaseUnavailable):
                raise
            except Exception:
                _LOGGER.exception(
                    "Unexpected page indexing failure for %s",
                    page.canonical_url,
                )
                page_results.append(
                    PageIndexResult(
                        canonical_url=page.canonical_url,
                        status="failed",
                        error_code="processing_failed",
                    )
                )

        return SiteIndexResult(
            domain=domain,
            pages_discovered=pages_discovered,
            pdf_urls=pdf_urls,
            pages=tuple(page_results),
        )

    def _index_page(
        self,
        page: ExtractedPage,
        lease: WebSourceLease,
    ) -> PageIndexResult:
        crawled_at = datetime.now(timezone.utc)
        identity = self._site_identity(page.canonical_url)
        if identity is None:
            return PageIndexResult(
                canonical_url=page.canonical_url,
                status="failed",
                error_code="unsafe_source_url",
            )
        domain, institution = identity

        if not page.text.strip() and not any(section.text.strip() for section in page.sections):
            return self._failure(
                page=page,
                lease=lease,
                domain=domain,
                institution=institution,
                error_code="empty_content",
                expected_snapshot=None,
                crawled_at=crawled_at,
            )

        content_sha256 = self._content_hash(page)
        try:
            snapshot = self._repository.get_snapshot(page.canonical_url)
        except WebSourceDatabaseUnavailable:
            raise
        except WebSourceRepositoryError:
            _LOGGER.exception("Could not read web source state for %s", page.canonical_url)
            return PageIndexResult(
                canonical_url=page.canonical_url,
                status="failed",
                error_code="persistence_failed",
            )

        if (
            snapshot is not None
            and snapshot.status == "indexed"
            and snapshot.content_sha256 == content_sha256
        ):
            try:
                marked = self._repository.mark_unchanged(
                    lease=lease,
                    canonical_url=page.canonical_url,
                    content_sha256=content_sha256,
                    expected_snapshot=snapshot,
                    crawled_at=crawled_at,
                )
            except (WebSourceLeaseLost, WebSourceDatabaseUnavailable):
                raise
            except WebSourceRepositoryError:
                _LOGGER.exception(
                    "Could not update crawl timestamp for %s",
                    page.canonical_url,
                )
                return PageIndexResult(
                    canonical_url=page.canonical_url,
                    status="failed",
                    error_code="persistence_failed",
                )
            if marked:
                return PageIndexResult(
                    canonical_url=page.canonical_url,
                    status="skipped",
                )
            return self._failure(
                page=page,
                lease=lease,
                domain=domain,
                institution=institution,
                error_code="concurrent_update",
                expected_snapshot=snapshot,
                crawled_at=crawled_at,
            )

        try:
            drafts = chunk_page(
                page,
                content_sha256=content_sha256,
                token_counter=self._embedding_provider.count_document_tokens,
                config=self._config.chunking,
            )
        except EmbeddingError:
            _LOGGER.exception("E5 token counting failed for %s", page.canonical_url)
            return self._failure(
                page=page,
                lease=lease,
                domain=domain,
                institution=institution,
                error_code="tokenization_failed",
                expected_snapshot=snapshot,
                crawled_at=crawled_at,
            )
        except WebChunkingError:
            _LOGGER.exception("Web page chunking failed for %s", page.canonical_url)
            return self._failure(
                page=page,
                lease=lease,
                domain=domain,
                institution=institution,
                error_code="chunking_failed",
                expected_snapshot=snapshot,
                crawled_at=crawled_at,
            )

        if not drafts:
            return self._failure(
                page=page,
                lease=lease,
                domain=domain,
                institution=institution,
                error_code="empty_content",
                expected_snapshot=snapshot,
                crawled_at=crawled_at,
            )

        try:
            chunks = self._embed_drafts(
                drafts,
                domain=domain,
                institution=institution,
                content_sha256=content_sha256,
            )
        except EmbeddingError:
            _LOGGER.exception("Web page embedding failed for %s", page.canonical_url)
            return self._failure(
                page=page,
                lease=lease,
                domain=domain,
                institution=institution,
                error_code="embedding_failed",
                expected_snapshot=snapshot,
                crawled_at=crawled_at,
            )

        indexed_at = datetime.now(timezone.utc)
        try:
            result = self._repository.replace_indexed_source(
                lease=lease,
                page=page,
                domain=domain,
                institution=institution,
                content_sha256=content_sha256,
                chunks=chunks,
                expected_snapshot=snapshot,
                crawled_at=crawled_at,
                indexed_at=indexed_at,
            )
        except (WebSourceLeaseLost, WebSourceDatabaseUnavailable):
            raise
        except ConcurrentWebSourceUpdate:
            return self._failure(
                page=page,
                lease=lease,
                domain=domain,
                institution=institution,
                error_code="concurrent_update",
                expected_snapshot=snapshot,
                crawled_at=crawled_at,
            )
        except WebSourceRepositoryError:
            _LOGGER.exception("Web page persistence failed for %s", page.canonical_url)
            return self._failure(
                page=page,
                lease=lease,
                domain=domain,
                institution=institution,
                error_code="persistence_failed",
                expected_snapshot=snapshot,
                crawled_at=crawled_at,
            )

        return PageIndexResult(
            canonical_url=page.canonical_url,
            status="indexed" if result.status == "indexed" else "skipped",
            chunks_written=result.chunks_written,
        )

    def _embed_drafts(
        self,
        drafts: Sequence[WebChunkDraft],
        *,
        domain: str,
        institution: str,
        content_sha256: str,
    ) -> list[WebChunkWrite]:
        provider_id = self._embedding_provider.provider_id
        model_id = self._embedding_provider.model_id
        dimension = self._embedding_provider.dimension
        if (
            not isinstance(provider_id, str)
            or not provider_id.strip()
            or not isinstance(model_id, str)
            or not model_id.strip()
            or isinstance(dimension, bool)
            or not isinstance(dimension, int)
            or dimension != VECTOR_DIMENSION
        ):
            raise EmbeddingError("embedding provider metadata is invalid")

        chunks: list[WebChunkWrite] = []
        for start in range(0, len(drafts), self._config.embedding_batch_size):
            batch = drafts[start : start + self._config.embedding_batch_size]
            try:
                vectors = self._embedding_provider.embed_documents(
                    [draft.content for draft in batch]
                )
            except Exception:
                raise EmbeddingError("embedding provider request failed") from None
            if (
                not isinstance(vectors, Sequence)
                or isinstance(vectors, (str, bytes))
                or len(vectors) != len(batch)
            ):
                raise EmbeddingError("embedding provider returned an invalid batch")

            for draft, vector in zip(batch, vectors):
                try:
                    embedding = ChunkEmbedding(
                        chunk_id=str(draft.chunk_id),
                        provider_id=provider_id,
                        model_id=model_id,
                        dimension=dimension,
                        vector=list(vector),
                    )
                except Exception:
                    raise EmbeddingError(
                        "embedding provider returned an invalid vector"
                    ) from None
                metadata = dict(draft.metadata)
                metadata.update(
                    {
                        "domain": domain,
                        "institution": institution,
                        "content_sha256": content_sha256,
                    }
                )
                chunks.append(
                    WebChunkWrite(
                        chunk_id=draft.chunk_id,
                        chunk_index=draft.chunk_index,
                        content=draft.content,
                        section_title=draft.section_title,
                        metadata=metadata,
                        embedding_model=model_id,
                        provider_id=provider_id,
                        dimension=dimension,
                        embedding=embedding.vector,
                    )
                )
        return chunks

    def _failure(
        self,
        *,
        page: ExtractedPage,
        lease: WebSourceLease,
        domain: str,
        institution: str,
        error_code: str,
        expected_snapshot: WebSourceSnapshot | None,
        crawled_at: datetime,
    ) -> PageIndexResult:
        safe_code = (
            error_code if _SAFE_ERROR_CODE.fullmatch(error_code) else "processing_failed"
        )
        try:
            recorded = self._repository.record_failure(
                lease=lease,
                canonical_url=page.canonical_url,
                domain=domain,
                institution=institution,
                title=page.title,
                error_code=safe_code,
                expected_snapshot=expected_snapshot,
                crawled_at=crawled_at,
            )
        except (WebSourceLeaseLost, WebSourceDatabaseUnavailable):
            raise
        except WebSourceRepositoryError:
            _LOGGER.exception(
                "Could not persist failure code for %s",
                page.canonical_url,
            )
            recorded = False
        return PageIndexResult(
            canonical_url=page.canonical_url,
            status="failed",
            error_code=safe_code,
            failure_recorded=recorded,
        )

    async def _record_crawl_failure(
        self,
        failure: CrawlFailure,
        lease: WebSourceLease,
    ) -> PageIndexResult:
        canonical_url = canonical_page_url(failure.url)
        identity = self._site_identity(failure.url)
        code = (
            failure.code
            if _SAFE_ERROR_CODE.fullmatch(failure.code)
            else "crawl_failed"
        )
        if canonical_url is None or identity is None:
            return PageIndexResult(
                canonical_url=failure.url,
                status="failed",
                error_code="crawl_failed",
            )
        domain, institution = identity
        try:
            snapshot = await asyncio.to_thread(
                self._repository.get_snapshot,
                canonical_url,
            )
            recorded = await asyncio.to_thread(
                self._repository.record_failure,
                lease=lease,
                canonical_url=canonical_url,
                domain=domain,
                institution=institution,
                title=None,
                error_code=code,
                expected_snapshot=snapshot,
                crawled_at=datetime.now(timezone.utc),
            )
        except (WebSourceLeaseLost, WebSourceDatabaseUnavailable):
            raise
        except WebSourceRepositoryError:
            _LOGGER.exception("Could not record crawl failure for %s", canonical_url)
            recorded = False
        return PageIndexResult(
            canonical_url=canonical_url,
            status="failed",
            error_code=code,
            failure_recorded=recorded,
        )

    @staticmethod
    def _content_hash(page: ExtractedPage) -> str:
        payload = {
            "title": page.title,
            "text": page.text,
            "sections": [
                {"heading": section.heading, "text": section.text}
                for section in page.sections
            ],
        }
        serialized = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(serialized).hexdigest()

    @classmethod
    def _canonicalize_page(cls, page: ExtractedPage) -> ExtractedPage | None:
        canonical_url = canonical_page_url(page.canonical_url)
        if canonical_url is None:
            return None
        return replace(page, canonical_url=canonical_url)

    @staticmethod
    def _site_identity(url: str) -> tuple[str, str] | None:
        try:
            parsed = urlsplit(url)
        except ValueError:
            return None
        host = (parsed.hostname or "").lower()
        try:
            port = parsed.port
        except ValueError:
            return None
        if (
            parsed.scheme != "https"
            or host not in ALLOWED_HOSTS
            or parsed.username is not None
            or parsed.password is not None
            or port not in (None, 443)
            or parsed.query
            or parsed.fragment
        ):
            return None
        domain = host[4:] if host.startswith("www.") else host
        institution = _DOMAIN_INSTITUTION.get(domain)
        if institution is None:
            return None
        return domain, institution

    @classmethod
    def _same_site(cls, url: str, domain: str) -> bool:
        identity = cls._site_identity(url)
        return identity is not None and identity[0] == domain
