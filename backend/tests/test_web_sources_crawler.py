import asyncio
import gzip

import httpx
import pytest

from app.web_sources.crawler import (
    WebCrawler,
    _CrawlError,
    _PublicNetworkBackend,
)


async def _public_resolver(_host: str) -> tuple[str, ...]:
    return ("93.184.216.34",)


def test_network_backend_connects_to_the_validated_public_ip():
    connected_hosts: list[str] = []
    stream = object()

    class FakeBackend:
        async def connect_tcp(
            self,
            host,
            _port,
            *,
            timeout=None,
            local_address=None,
            socket_options=None,
        ):
            connected_hosts.append(host)
            return stream

    backend = _PublicNetworkBackend(_public_resolver)
    backend._delegate = FakeBackend()

    result = asyncio.run(backend.connect_tcp("iit.tn", 443))

    assert result is stream
    assert connected_hosts == ["93.184.216.34"]


def _response(request: httpx.Request, status: int, body: str = "", **headers) -> httpx.Response:
    return httpx.Response(
        status,
        headers=headers,
        content=body.encode("utf-8"),
        request=request,
    )


def _crawler(handler, **options) -> WebCrawler:
    return WebCrawler(
        transport=httpx.MockTransport(handler),
        resolver=options.pop("resolver", _public_resolver),
        **options,
    )


def test_crawls_html_links_but_does_not_fetch_pdf_or_external_urls():
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.host + request.url.path)
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        if request.url.path == "/":
            return _response(
                request,
                200,
                '<html><title>Home</title><a href="/next">Next</a>'
                '<a href="/docs/guide.pdf">PDF</a>'
                '<a href="https://outside.example/">External</a></html>',
                **{"content-type": "text/html"},
            )
        if request.url.path == "/next":
            return _response(
                request,
                200,
                "<html><title>Next</title><p>Public page</p></html>",
                **{"content-type": "text/html"},
            )
        return _response(request, 404)

    result = asyncio.run(
        _crawler(handler).crawl(["https://iit.tn/"])
    )

    assert [page.title for page in result.pages] == ["Home", "Next"]
    assert result.pdf_urls == ("https://iit.tn/docs/guide.pdf",)
    assert "iit.tn/docs/guide.pdf" not in requested
    assert not any("outside.example" in url for url in requested)
    assert result.failures == ()


def test_original_hostname_is_kept_in_the_http_host_header():
    host_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        host_headers.append(request.headers["host"])
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        return _response(
            request,
            200,
            "<html><title>Official site</title></html>",
            **{"content-type": "text/html"},
        )

    result = asyncio.run(
        _crawler(handler).crawl(["https://www.iit.tn/"])
    )

    assert len(result.pages) == 1
    assert host_headers == ["www.iit.tn", "www.iit.tn"]


def test_robots_txt_is_respected_before_fetching_linked_pages():
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        if request.url.path == "/robots.txt":
            return _response(
                request,
                200,
                "User-agent: *\nDisallow: /blocked\n",
                **{"content-type": "text/plain"},
            )
        return _response(
            request,
            200,
            '<html><title>Home</title><a href="/blocked">Private path</a></html>',
            **{"content-type": "text/html"},
        )

    result = asyncio.run(
        _crawler(handler).crawl(["https://iit.tn/"])
    )

    assert len(result.pages) == 1
    assert "/blocked" not in requested
    assert any(failure.code == "robots_disallowed" for failure in result.failures)


def test_robots_fetch_failure_fails_closed():
    requested_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return _response(request, 503)
        requested_pages.append(request.url.path)
        return _response(
            request,
            200,
            "<html><title>Should not crawl</title></html>",
            **{"content-type": "text/html"},
        )

    result = asyncio.run(
        _crawler(handler).crawl(["https://iit.tn/"])
    )

    assert result.pages == ()
    assert requested_pages == []
    assert any(failure.code == "robots_unavailable" for failure in result.failures)


def test_robots_timeout_fails_closed():
    requested_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            raise httpx.ReadTimeout("simulated robots timeout", request=request)
        requested_pages.append(request.url.path)
        return _response(
            request,
            200,
            "<html><title>Should not crawl</title></html>",
            **{"content-type": "text/html"},
        )

    result = asyncio.run(
        _crawler(handler).crawl(["https://iit.tn/"])
    )

    assert result.pages == ()
    assert requested_pages == []
    assert any(failure.code == "robots_unavailable" for failure in result.failures)


def test_redirect_to_external_host_is_rejected_without_following_it():
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        return _response(
            request,
            302,
            **{"location": "https://outside.example/"},
        )

    result = asyncio.run(
        _crawler(handler).crawl(["https://iit.tn/"])
    )

    assert result.pages == ()
    assert all("outside.example" not in url for url in requested)
    assert any(failure.code == "unsafe_redirect" for failure in result.failures)


@pytest.mark.parametrize(
    "location",
    [
        "https://localhost/",
        "https://127.0.0.1/",
        "https://[::1]/",
    ],
)
def test_redirect_to_loopback_is_rejected(location):
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        return _response(request, 302, **{"location": location})

    result = asyncio.run(
        _crawler(handler).crawl(["https://iit.tn/"])
    )

    assert len(requested) == 2
    assert any(failure.code == "unsafe_redirect" for failure in result.failures)


def test_redirect_loop_is_reported():
    requested_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        requested_pages.append(request.url.path)
        return _response(request, 302, **{"location": "/"})

    result = asyncio.run(
        _crawler(handler).crawl(["https://iit.tn/"])
    )

    assert requested_pages == ["/"]
    assert any(failure.code == "redirect_loop" for failure in result.failures)


def test_redirect_count_is_bounded():
    requested_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        requested_pages.append(request.url.path)
        step = int(request.url.path.rsplit("/", 1)[-1])
        return _response(
            request,
            302,
            **{"location": f"/step/{step + 1}"},
        )

    result = asyncio.run(
        _crawler(handler).crawl(["https://iit.tn/step/0"])
    )

    assert len(requested_pages) == 6
    assert any(failure.code == "too_many_redirects" for failure in result.failures)


def test_non_public_dns_address_is_rejected_before_any_http_request():
    requested: list[str] = []

    async def private_resolver(_host: str) -> tuple[str, ...]:
        return ("127.0.0.1",)

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return _response(request, 404)

    result = asyncio.run(
        _crawler(handler, resolver=private_resolver).crawl(["https://iit.tn/"])
    )

    assert requested == []
    assert result.pages == ()
    assert any(failure.code == "non_public_address" for failure in result.failures)


@pytest.mark.parametrize(
    "address",
    [
        "10.0.0.8",
        "127.0.0.1",
        "169.254.1.1",
        "224.0.0.1",
        "240.0.0.1",
        "0.0.0.0",
        "::1",
        "fc00::1",
        "fe80::1",
        "fec0::1",
        "ff02::1",
        "2001:db8::1",
        "::",
        "::ffff:10.0.0.8",
        "::ffff:224.0.0.1",
    ],
)
def test_non_public_address_categories_are_rejected(address):
    requested: list[str] = []

    async def resolver(_host: str) -> tuple[str, ...]:
        return (address,)

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return _response(request, 404)

    result = asyncio.run(
        _crawler(handler, resolver=resolver).crawl(["https://iit.tn/"])
    )

    assert requested == []
    assert any(failure.code == "non_public_address" for failure in result.failures)


def test_redirect_target_is_resolved_and_private_destinations_are_rejected():
    requested: list[str] = []

    async def resolver(host: str) -> tuple[str, ...]:
        if host == "isb.tn":
            return ("10.0.0.8",)
        return ("93.184.216.34",)

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        return _response(
            request,
            302,
            **{"location": "https://isb.tn/public"},
        )

    result = asyncio.run(
        _crawler(handler, resolver=resolver).crawl(["https://iit.tn/"])
    )

    assert not any("isb.tn" in url for url in requested)
    assert any(failure.code == "non_public_address" for failure in result.failures)


def test_connection_backend_rejects_dns_rebinding_before_connecting():
    resolutions = 0
    connected_hosts: list[str] = []

    async def changing_resolver(_host: str) -> tuple[str, ...]:
        nonlocal resolutions
        resolutions += 1
        if resolutions == 1:
            return ("93.184.216.34",)
        return ("10.0.0.8",)

    class FakeBackend:
        async def connect_tcp(self, host, _port, **_kwargs):
            connected_hosts.append(host)
            return object()

    crawler = _crawler(
        lambda request: _response(request, 404),
        resolver=changing_resolver,
    )
    backend = _PublicNetworkBackend(changing_resolver)
    backend._delegate = FakeBackend()

    async def check_rebinding():
        await crawler._validate_public_url("https://iit.tn/")
        with pytest.raises(_CrawlError, match="non_public_address"):
            await backend.connect_tcp("iit.tn", 443)

    asyncio.run(check_rebinding())

    assert resolutions == 2
    assert connected_hosts == []


def test_duplicate_links_are_crawled_only_once():
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        if request.url.path == "/":
            return _response(
                request,
                200,
                '<a href="/next?utm_source=home">A</a>'
                '<a href="https://www.iit.tn/next#section">B</a>',
                **{"content-type": "text/html"},
            )
        return _response(
            request,
            200,
            "<html><title>Next</title></html>",
            **{"content-type": "text/html"},
        )

    result = asyncio.run(
        _crawler(handler).crawl(["https://iit.tn/"])
    )

    assert len(result.pages) == 2
    assert requested.count("/next") == 1


def test_page_limit_bounds_the_number_of_requests():
    requested_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        requested_pages.append(request.url.path)
        if request.url.path == "/":
            return _response(
                request,
                200,
                '<a href="/next">Next</a>',
                **{"content-type": "text/html"},
            )
        return _response(
            request,
            200,
            "<html><title>Next</title></html>",
            **{"content-type": "text/html"},
        )

    result = asyncio.run(
        _crawler(handler, max_pages=1).crawl(["https://iit.tn/"])
    )

    assert len(result.pages) == 1
    assert requested_pages == ["/"]


def test_depth_limit_prevents_following_nested_links():
    requested_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        requested_pages.append(request.url.path)
        return _response(
            request,
            200,
            '<html><title>Page</title><a href="/nested">Nested</a></html>',
            **{"content-type": "text/html"},
        )

    result = asyncio.run(
        _crawler(handler, max_depth=0).crawl(["https://iit.tn/"])
    )

    assert len(result.pages) == 1
    assert requested_pages == ["/"]


def test_oversized_responses_are_rejected():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        return _response(
            request,
            200,
            "x" * 100,
            **{"content-type": "text/html", "content-length": "100"},
        )

    result = asyncio.run(
        _crawler(handler, max_response_bytes=50).crawl(["https://iit.tn/"])
    )

    assert result.pages == ()
    assert any(failure.code == "response_too_large" for failure in result.failures)


def test_decompressed_response_size_is_limited():
    compressed_body = gzip.compress(b"x" * 1000)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        return httpx.Response(
            200,
            headers={
                "content-type": "text/html",
                "content-encoding": "gzip",
                "content-length": str(len(compressed_body)),
            },
            content=compressed_body,
            request=request,
        )

    result = asyncio.run(
        _crawler(handler, max_response_bytes=100).crawl(["https://iit.tn/"])
    )

    assert result.pages == ()
    assert any(failure.code == "response_too_large" for failure in result.failures)


def test_chunked_response_size_is_limited_without_content_length():
    class OversizedStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"x" * 75
            yield b"y" * 75

        async def aclose(self):
            return None

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            stream=OversizedStream(),
            request=request,
        )

    result = asyncio.run(
        _crawler(handler, max_response_bytes=100).crawl(["https://iit.tn/"])
    )

    assert result.pages == ()
    assert any(failure.code == "response_too_large" for failure in result.failures)


def test_timeouts_are_reported_without_aborting_the_crawl():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return _response(request, 404)
        raise httpx.ReadTimeout("simulated timeout", request=request)

    result = asyncio.run(
        _crawler(handler).crawl(["https://iit.tn/"])
    )

    assert result.pages == ()
    assert any(failure.code == "timeout" for failure in result.failures)


def test_redirect_preserves_trailing_slash():
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)

        if request.url.path == "/robots.txt":
            return _response(request, 404)

        if request.url.path == "/a-propos":
            return _response(request, 301, **{"location": "/a-propos/"})

        if request.url.path == "/a-propos/":
            return _response(
                request,
                200,
                "<html><title>A propos</title></html>",
                **{"content-type": "text/html"},
            )

        return _response(request, 404)

    result = asyncio.run(
        _crawler(handler).crawl(["https://iit.tn/a-propos"])
    )

    assert len(result.pages) == 1
    assert result.pages[0].title == "A propos"
    assert "/a-propos/" in requested
    assert not any(
        failure.code == "redirect_loop" for failure in result.failures
    )
