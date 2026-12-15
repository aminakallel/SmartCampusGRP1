from datetime import datetime, timezone
import asyncio
import math
from uuid import uuid4

import pytest

from app.documents.embeddings import EmbeddingError
from app.web_sources.crawler import CrawlFailure, CrawlResult, START_URLS
from app.web_sources.extraction import ExtractedPage
from app.web_sources.lease import WebSourceLease
from app.web_sources.indexing_service import (
    WebIndexingConfig,
    WebIndexingService,
)
from app.web_sources.chunking import WebChunkingConfig
from app.web_sources.repository import (
    ConcurrentWebSourceUpdate,
    ReplaceResult,
    WebSourceDatabaseUnavailable,
    WebSourceSnapshot,
)
from app.documents.vector_repository import VECTOR_DIMENSION


_TEST_LEASE = WebSourceLease(owner_id=uuid4(), fencing_token=1)


class _FakeCrawler:
    def __init__(self, results):
        self.results = results
        self.calls = []

    async def crawl(self, start_urls):
        self.calls.append(tuple(start_urls))
        value = self.results[start_urls[0]]
        if isinstance(value, Exception):
            raise value
        return value


class _FakeProvider:
    provider_id = "test-provider"
    model_id = "intfloat/multilingual-e5-base"
    dimension = VECTOR_DIMENSION
    max_tokens = 512

    def __init__(self):
        self.counted_inputs = []
        self.embedding_batches = []
        self.failure = None
        self.invalid_output = None
        self.fail_on_batch = None

    def count_document_tokens(self, text):
        self.counted_inputs.append(text)
        return len(("passage: " + text).split()) + 2

    def embed_documents(self, texts):
        self.embedding_batches.append(list(texts))
        if self.failure:
            raise RuntimeError("simulated model failure")
        if self.fail_on_batch == len(self.embedding_batches):
            raise RuntimeError("simulated later-batch model failure")
        if self.invalid_output == "cardinality":
            return []
        if self.invalid_output == "dimension":
            return [[0.1] * (VECTOR_DIMENSION - 1) for _ in texts]
        if self.invalid_output == "non_finite":
            return [[math.nan] + [0.1] * (VECTOR_DIMENSION - 1) for _ in texts]
        return [[0.1] * VECTOR_DIMENSION for _ in texts]


class _FakeRepository:
    def __init__(self):
        self.sources = {}
        self.chunks = {}
        self.failures = {}
        self.replace_calls = []

    def get_snapshot(self, canonical_url):
        record = self.sources.get(canonical_url)
        return record["snapshot"] if record else None

    def mark_unchanged(
        self,
        *,
        lease,
        canonical_url,
        content_sha256,
        expected_snapshot,
        crawled_at,
    ):
        record = self.sources.get(canonical_url)
        if (
            record is None
            or record["snapshot"] != expected_snapshot
            or record["snapshot"].status != "indexed"
            or record["snapshot"].content_sha256 != content_sha256
        ):
            return False
        record["last_crawled_at"] = crawled_at
        record["error_code"] = None
        return True

    def replace_indexed_source(
        self,
        *,
        lease,
        page,
        domain,
        institution,
        content_sha256,
        chunks,
        expected_snapshot,
        crawled_at,
        indexed_at,
    ):
        self.replace_calls.append((page.canonical_url, list(chunks)))
        record = self.sources.get(page.canonical_url)
        current = record["snapshot"] if record else None
        if current != expected_snapshot:
            if (
                current is not None
                and current.status == "indexed"
                and current.content_sha256 == content_sha256
            ):
                return ReplaceResult(
                    status="unchanged",
                    source_id=current.source_id,
                    content_version=current.content_version,
                    chunks_written=0,
                )
            raise ConcurrentWebSourceUpdate("simulated stale snapshot")

        version = 1
        source_id = uuid4()
        if current is not None:
            source_id = current.source_id
            version = current.content_version
            if (
                current.content_sha256 is not None
                and current.content_sha256 != content_sha256
            ):
                version += 1
        snapshot = WebSourceSnapshot(
            source_id=source_id,
            content_version=version,
            content_sha256=content_sha256,
            status="indexed",
        )
        self.sources[page.canonical_url] = {
            "snapshot": snapshot,
            "title": page.title,
            "domain": domain,
            "institution": institution,
            "last_crawled_at": crawled_at,
            "last_indexed_at": indexed_at,
            "error_code": None,
        }
        self.chunks[page.canonical_url] = list(chunks)
        return ReplaceResult(
            status="indexed",
            source_id=source_id,
            content_version=version,
            chunks_written=len(chunks),
        )

    def record_failure(
        self,
        *,
        lease,
        canonical_url,
        domain,
        institution,
        title,
        error_code,
        expected_snapshot,
        crawled_at,
    ):
        record = self.sources.get(canonical_url)
        current = record["snapshot"] if record else None
        if expected_snapshot is None:
            if record is not None:
                return False
            snapshot = WebSourceSnapshot(
                source_id=uuid4(),
                content_version=1,
                content_sha256=None,
                status="failed",
            )
            self.sources[canonical_url] = {
                "snapshot": snapshot,
                "title": title,
                "domain": domain,
                "institution": institution,
                "error_code": error_code,
            }
            self.failures[canonical_url] = error_code
            return True
        if current != expected_snapshot:
            return False
        if record is None:
            return False
        status = "indexed" if current.status == "indexed" else "failed"
        record["snapshot"] = WebSourceSnapshot(
            source_id=current.source_id,
            content_version=current.content_version,
            content_sha256=current.content_sha256,
            status=status,
        )
        record["error_code"] = error_code
        record["last_crawled_at"] = crawled_at
        self.failures[canonical_url] = error_code
        return True


def _page(url="https://iit.tn/programs", text="one two three four five six"):
    return ExtractedPage(
        canonical_url=url,
        title=None,
        text=text,
        headings=(),
        internal_links=(),
        pdf_links=(),
    )


def _service(*, page_results, config=None):
    crawler = _FakeCrawler(page_results)
    provider = _FakeProvider()
    repository = _FakeRepository()
    service = WebIndexingService(
        crawler=crawler,
        embedding_provider=provider,
        repository=repository,
        config=config or WebIndexingConfig(
            chunking=WebChunkingConfig(max_tokens=8, overlap_tokens=2),
            embedding_batch_size=1,
        ),
    )
    return service, crawler, provider, repository


def test_indexing_batches_chunks_and_never_sends_over_budget_text():
    page = _page()
    service, _crawler, provider, repository = _service(
        page_results={
            START_URLS[0]: CrawlResult((page,), (), ()),
        }
    )

    result = asyncio.run(service.index_site(START_URLS[0], _TEST_LEASE))

    assert result.indexed_pages == 1
    assert result.chunks_written > 1
    assert len(provider.embedding_batches) == result.chunks_written
    embedded_texts = [
        text for batch in provider.embedding_batches for text in batch
    ]
    assert all(not text.startswith("passage: ") for text in embedded_texts)
    assert all(
        provider.count_document_tokens(text) <= 8 for text in embedded_texts
    )
    assert len(repository.chunks[page.canonical_url]) == result.chunks_written
    assert all(
        chunk.metadata["content_sha256"]
        for chunk in repository.chunks[page.canonical_url]
    )


def test_unchanged_content_is_skipped_without_an_embedding_call():
    page = _page(text="same content")
    service, _crawler, provider, repository = _service(
        page_results={START_URLS[0]: CrawlResult((page,), (), ())}
    )

    first = asyncio.run(service.index_site(START_URLS[0], _TEST_LEASE))
    first_batch_count = len(provider.embedding_batches)
    second = asyncio.run(service.index_site(START_URLS[0], _TEST_LEASE))

    assert first.indexed_pages == 1
    assert second.skipped_pages == 1
    assert len(provider.embedding_batches) == first_batch_count
    assert repository.sources[page.canonical_url]["snapshot"].status == "indexed"


def test_changed_content_replaces_chunks_and_increments_the_source_version():
    page = _page(text="updated public content")
    service, _crawler, _provider, repository = _service(
        page_results={START_URLS[0]: CrawlResult((page,), (), ())}
    )
    old_snapshot = WebSourceSnapshot(
        source_id=uuid4(),
        content_version=3,
        content_sha256="b" * 64,
        status="indexed",
    )
    repository.sources[page.canonical_url] = {"snapshot": old_snapshot}
    repository.chunks[page.canonical_url] = ["previous version"]

    result = asyncio.run(service.index_site(START_URLS[0], _TEST_LEASE))

    assert result.indexed_pages == 1
    assert repository.sources[page.canonical_url]["snapshot"].content_version == 4
    assert repository.sources[page.canonical_url]["snapshot"].content_sha256 != "b" * 64
    assert repository.chunks[page.canonical_url] != ["previous version"]


def test_later_embedding_batch_failure_preserves_previous_indexed_data():
    page = _page(text="one two three four five six")
    service, _crawler, provider, repository = _service(
        page_results={START_URLS[0]: CrawlResult((page,), (), ())}
    )
    old_snapshot = WebSourceSnapshot(
        source_id=uuid4(),
        content_version=2,
        content_sha256="b" * 64,
        status="indexed",
    )
    repository.sources[page.canonical_url] = {"snapshot": old_snapshot}
    repository.chunks[page.canonical_url] = ["old complete chunk set"]
    provider.fail_on_batch = 2

    result = asyncio.run(service.index_site(START_URLS[0], _TEST_LEASE))

    assert result.failed_pages == 1
    assert result.pages[0].error_code == "embedding_failed"
    assert len(provider.embedding_batches) == 2
    assert repository.replace_calls == []
    assert repository.sources[page.canonical_url]["snapshot"] == old_snapshot
    assert repository.chunks[page.canonical_url] == ["old complete chunk set"]


def test_embedding_failure_preserves_the_previous_indexed_version_and_chunks():
    page = _page(text="updated content")
    service, _crawler, provider, repository = _service(
        page_results={START_URLS[0]: CrawlResult((page,), (), ())}
    )
    old_snapshot = WebSourceSnapshot(
        source_id=uuid4(),
        content_version=4,
        content_sha256="b" * 64,
        status="indexed",
    )
    repository.sources[page.canonical_url] = {
        "snapshot": old_snapshot,
        "title": "previous title",
        "error_code": None,
    }
    old_chunks = ["previous indexed chunk"]
    repository.chunks[page.canonical_url] = old_chunks
    provider.failure = True

    result = asyncio.run(service.index_site(START_URLS[0], _TEST_LEASE))

    assert result.failed_pages == 1
    assert result.pages[0].error_code == "embedding_failed"
    assert repository.sources[page.canonical_url]["snapshot"] == old_snapshot
    assert repository.sources[page.canonical_url]["snapshot"].status == "indexed"
    assert repository.chunks[page.canonical_url] == old_chunks
    assert repository.failures[page.canonical_url] == "embedding_failed"
    assert repository.replace_calls == []


@pytest.mark.parametrize("invalid_output", ["cardinality", "dimension", "non_finite"])
def test_invalid_embedding_responses_fail_without_replacing_existing_content(invalid_output):
    page = _page(text="new content")
    service, _crawler, provider, repository = _service(
        page_results={START_URLS[0]: CrawlResult((page,), (), ())}
    )
    old_snapshot = WebSourceSnapshot(
        source_id=uuid4(),
        content_version=1,
        content_sha256="c" * 64,
        status="indexed",
    )
    repository.sources[page.canonical_url] = {"snapshot": old_snapshot}
    repository.chunks[page.canonical_url] = ["old"]
    provider.invalid_output = invalid_output

    result = asyncio.run(service.index_site(START_URLS[0], _TEST_LEASE))

    assert result.failed_pages == 1
    assert result.pages[0].error_code == "embedding_failed"
    assert repository.sources[page.canonical_url]["snapshot"] == old_snapshot
    assert repository.chunks[page.canonical_url] == ["old"]


def test_iit_and_isb_failures_are_independent_and_pdf_links_are_not_indexed():
    isb_page = _page(
        url="https://isb.tn/programs",
        text="ISB public programme",
    )
    service, crawler, _provider, repository = _service(
        page_results={
            START_URLS[0]: RuntimeError("simulated IIT crawler failure"),
            START_URLS[1]: CrawlResult(
                (isb_page,),
                ("https://isb.tn/files/guide.pdf",),
                (),
            ),
        }
    )

    result = asyncio.run(service.index_all(_TEST_LEASE))

    assert len(crawler.calls) == 2
    assert result.sites[0].site_error_code == "website_crawl_failed"
    assert result.sites[1].indexed_pages == 1
    assert result.pdf_urls_discovered == 1
    assert "https://isb.tn/files/guide.pdf" not in repository.sources
    assert "https://isb.tn/programs" in repository.sources


def test_page_level_crawl_failures_are_reported_separately_from_site_failures():
    service, _crawler, _provider, repository = _service(
        page_results={
            START_URLS[0]: CrawlResult(
                (),
                (),
                (CrawlFailure("https://iit.tn/programs", "robots_disallowed"),),
            )
        }
    )

    result = asyncio.run(service.index_site(START_URLS[0], _TEST_LEASE))

    assert result.site_error_code is None
    assert result.failed_pages == 1
    assert result.pages[0].error_code == "robots_disallowed"
    assert result.pages[0].failure_recorded
    assert repository.sources["https://iit.tn/programs"]["snapshot"].status == "failed"


def test_crawl_failure_keeps_an_existing_indexed_page_available():
    url = "https://iit.tn/programs"
    service, _crawler, _provider, repository = _service(
        page_results={
            START_URLS[0]: CrawlResult(
                (),
                (),
                (CrawlFailure(url, "timeout"),),
            )
        }
    )
    snapshot = WebSourceSnapshot(
        source_id=uuid4(),
        content_version=2,
        content_sha256="d" * 64,
        status="indexed",
    )
    repository.sources[url] = {"snapshot": snapshot, "error_code": None}
    repository.chunks[url] = ["last successful content"]

    result = asyncio.run(service.index_site(START_URLS[0], _TEST_LEASE))

    assert result.failed_pages == 1
    assert result.pages[0].failure_recorded
    assert repository.sources[url]["snapshot"].status == "indexed"
    assert repository.sources[url]["snapshot"].content_sha256 == "d" * 64
    assert repository.chunks[url] == ["last successful content"]


def test_duplicate_canonical_pages_are_indexed_only_once():
    page = _page(text="duplicate page body")
    service, _crawler, provider, repository = _service(
        page_results={START_URLS[0]: CrawlResult((page, page), (), ())}
    )

    result = asyncio.run(service.index_site(START_URLS[0], _TEST_LEASE))

    assert result.pages_discovered == 2
    assert result.indexed_pages == 1
    assert result.skipped_pages == 1
    assert result.pages[1].error_code == "duplicate_url"
    assert len(provider.embedding_batches) == 1
    assert len(repository.chunks[page.canonical_url]) > 0


def test_postgres_unavailability_is_not_downgraded_to_a_page_failure():
    page = _page()
    service, _crawler, _provider, repository = _service(
        page_results={START_URLS[0]: CrawlResult((page,), (), ())}
    )

    def unavailable(_canonical_url):
        raise WebSourceDatabaseUnavailable("PostgreSQL unavailable")

    repository.get_snapshot = unavailable

    with pytest.raises(WebSourceDatabaseUnavailable):
        asyncio.run(service.index_site(START_URLS[0], _TEST_LEASE))
