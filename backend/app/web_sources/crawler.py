"""Bounded, allowlisted crawler for public IIT and ISB website pages."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
import ipaddress
import socket
from typing import Awaitable, Callable, Sequence
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpcore
import httpx

from app.web_sources.extraction import (
    ALLOWED_HOSTS,
    ExtractedPage,
    canonical_page_url,
    extract_html_page,
    normalize_url,
)

START_URLS = ("https://iit.tn/", "https://isb.tn/")
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_MAX_REDIRECTS = 5
_USER_AGENT = "SmartCampusPublicIndexer/1.0"
_CHUNK_SIZE = 16 * 1024

HostResolver = Callable[[str], Awaitable[Sequence[str]]]


@dataclass(frozen=True, slots=True)
class CrawlFailure:
    """A safe, non-sensitive failure code for one skipped URL."""

    url: str
    code: str


@dataclass(frozen=True, slots=True)
class CrawlResult:
    """HTML pages and discovered PDF URLs; no response is persisted or indexed."""

    pages: tuple[ExtractedPage, ...]
    pdf_urls: tuple[str, ...]
    failures: tuple[CrawlFailure, ...]


@dataclass(frozen=True, slots=True)
class _FetchResult:
    status_code: int
    headers: httpx.Headers
    body: bytes
    url: str


class _CrawlError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


async def _resolve_host(host: str) -> Sequence[str]:
    """Resolve a host asynchronously and return its IP addresses."""
    loop = asyncio.get_running_loop()
    results = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return tuple(dict.fromkeys(result[4][0] for result in results))


async def _resolve_public_addresses(
    host: str,
    resolver: HostResolver,
) -> tuple[str, ...]:
    try:
        addresses = tuple(await resolver(host))
    except (OSError, socket.gaierror):
        raise _CrawlError("dns_failure") from None
    if not addresses:
        raise _CrawlError("dns_failure")

    for address in addresses:
        try:
            parsed_address = ipaddress.ip_address(address)
        except ValueError:
            raise _CrawlError("dns_failure") from None
        if (
            isinstance(parsed_address, ipaddress.IPv6Address)
            and parsed_address.ipv4_mapped is not None
        ):
            parsed_address = parsed_address.ipv4_mapped
        is_site_local = (
            isinstance(parsed_address, ipaddress.IPv6Address)
            and parsed_address.is_site_local
        )
        if (
            not parsed_address.is_global
            or parsed_address.is_private
            or parsed_address.is_loopback
            or parsed_address.is_link_local
            or parsed_address.is_multicast
            or parsed_address.is_reserved
            or parsed_address.is_unspecified
            or is_site_local
        ):
            raise _CrawlError("non_public_address")
    return addresses


class _PublicNetworkBackend(httpcore.AsyncNetworkBackend):
    """Resolve and pin a public IP at the actual TCP connection boundary."""

    def __init__(self, resolver: HostResolver) -> None:
        self._resolver = resolver
        self._delegate = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Sequence[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        if host not in ALLOWED_HOSTS:
            raise _CrawlError("unsafe_host")
        addresses = await _resolve_public_addresses(host, self._resolver)
        return await self._delegate.connect_tcp(
            addresses[0],
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Sequence[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        return await self._delegate.connect_unix_socket(
            path,
            timeout=timeout,
            socket_options=socket_options,
        )

    async def sleep(self, seconds: float) -> None:
        await self._delegate.sleep(seconds)


class _PinnedAsyncHTTPTransport(httpx.AsyncHTTPTransport):
    def __init__(self, resolver: HostResolver) -> None:
        super().__init__(
            trust_env=False,
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=0),
        )
        # HTTPX does not expose a resolver hook; use its httpcore pool backend so
        # the IP checked here is the same address used for the TCP connection.
        self._pool._network_backend = _PublicNetworkBackend(resolver)


def _site_domain(host: str) -> str:
    return host[4:] if host.startswith("www.") else host


class WebCrawler:
    """Crawl only bounded, public HTML pages on the IIT and ISB domains."""

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: HostResolver | None = None,
        timeout_seconds: float = 10.0,
        max_response_bytes: int = 1_000_000,
        max_pages: int = 100,
        max_depth: int = 3,
        user_agent: str = _USER_AGENT,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_response_bytes <= 0 or max_pages <= 0 or max_depth < 0:
            raise ValueError("crawler limits must be positive")
        if not user_agent.strip():
            raise ValueError("user_agent must not be empty")
        self.transport = transport
        self.resolver = resolver or _resolve_host
        self.timeout_seconds = timeout_seconds
        self.max_response_bytes = max_response_bytes
        self.max_pages = max_pages
        self.max_depth = max_depth
        self.user_agent = user_agent

    async def crawl(self, start_urls: Sequence[str] = START_URLS) -> CrawlResult:
        """Crawl public HTML starting from the two official sites or safe seeds."""
        queue: deque[tuple[str, int]] = deque()
        seen: set[str] = set()
        for start_url in start_urls:
            normalized = normalize_url(start_url)
            if normalized is None:
                raise ValueError("start_urls must contain only allowlisted public URLs")
            queue.append((normalized, 0))

        pages: list[ExtractedPage] = []
        pdf_urls: set[str] = set()
        failures: list[CrawlFailure] = []
        robots_cache: dict[str, RobotFileParser | None] = {}
        attempted = 0

        transport = self.transport or _PinnedAsyncHTTPTransport(self.resolver)
        async with httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(self.timeout_seconds),
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": self.user_agent},
        ) as client:
            while queue and attempted < self.max_pages:
                request_url, depth = queue.popleft()
                request_key = canonical_page_url(request_url)
                if request_key is None or request_key in seen:
                    continue
                seen.add(request_key)
                attempted += 1

                try:
                    fetched = await self._fetch(
                        client,
                        request_url,
                        robots_cache=robots_cache,
                    )
                    media_type = (
                        fetched.headers.get("content-type", "")
                        .split(";", 1)[0]
                        .strip()
                        .lower()
                    )
                    if media_type not in {"text/html", "application/xhtml+xml"}:
                        raise _CrawlError("not_html")

                    page = extract_html_page(
                        fetched.body.decode("utf-8", errors="replace"),
                        fetched.url,
                    )
                    pages.append(page)
                    page_key = canonical_page_url(page.canonical_url)
                    if page_key:
                        seen.add(page_key)
                    pdf_urls.update(page.pdf_links)
                    if depth < self.max_depth:
                        for link in page.internal_links:
                            link_key = canonical_page_url(link)
                            if link_key and link_key not in seen:
                                queue.append((link, depth + 1))
                except httpx.TimeoutException:
                    failures.append(CrawlFailure(request_url, "timeout"))
                except httpx.HTTPError:
                    failures.append(CrawlFailure(request_url, "http_error"))
                except _CrawlError as error:
                    failures.append(CrawlFailure(request_url, error.code))
                except (UnicodeError, ValueError):
                    failures.append(CrawlFailure(request_url, "invalid_html"))

        return CrawlResult(
            pages=tuple(pages),
            pdf_urls=tuple(sorted(pdf_urls)),
            failures=tuple(failures),
        )

    async def _fetch(
        self,
        client: httpx.AsyncClient,
        url: str,
        *,
        robots_cache: dict[str, RobotFileParser | None],
        check_robots: bool = True,
        robots_host: str | None = None,
        return_http_errors: bool = False,
    ) -> _FetchResult:
        current_url = url
        visited_redirect_urls: set[str] = set()

        for redirect_count in range(_MAX_REDIRECTS + 1):
            current_url = await self._validate_public_url(current_url)
            host = urlsplit(current_url).hostname
            if host is None:
                raise _CrawlError("invalid_host")
            if robots_host is not None and host != robots_host:
                raise _CrawlError("unsafe_robots_redirect")
            if check_robots:
                parser = await self._robots_for(client, host, robots_cache)
                if not parser.can_fetch(self.user_agent, current_url):
                    raise _CrawlError("robots_disallowed")

            if current_url in visited_redirect_urls:
                raise _CrawlError("redirect_loop")
            visited_redirect_urls.add(current_url)

            client.cookies.clear()
            request = client.build_request(
                "GET",
                current_url,
                headers={"Accept": "text/html, application/xhtml+xml"},
            )
            response = await client.send(request, stream=True)
            try:
                if response.status_code in _REDIRECT_STATUSES:
                    if redirect_count >= _MAX_REDIRECTS:
                        raise _CrawlError("too_many_redirects")
                    location = response.headers.get("location")
                    if not location:
                        raise _CrawlError("invalid_redirect")
                    next_url = normalize_url(
                        location,
                        base_url=current_url,
                        allow_http_upgrade=False,
                        preserve_trailing_slash=True,
                    )
                    if next_url is None:
                        raise _CrawlError("unsafe_redirect")
                    current_url = next_url
                    continue

                if return_http_errors:
                    if response.status_code == 404:
                        return _FetchResult(
                            response.status_code,
                            response.headers,
                            b"",
                            current_url,
                        )
                    if not 200 <= response.status_code < 300:
                        return _FetchResult(
                            response.status_code,
                            response.headers,
                            b"",
                            current_url,
                        )
                elif not 200 <= response.status_code < 300:
                    raise _CrawlError("http_status")

                body = await self._read_limited(response)
                return _FetchResult(
                    response.status_code,
                    response.headers,
                    body,
                    current_url,
                )
            finally:
                client.cookies.clear()
                await response.aclose()

        raise _CrawlError("too_many_redirects")

    async def _validate_public_url(self, url: str) -> str:
        normalized = normalize_url(
            url,
            allow_http_upgrade=False,
            preserve_trailing_slash=True,
        )
        if normalized is None:
            raise _CrawlError("unsafe_url")
        host = urlsplit(normalized).hostname
        if host not in ALLOWED_HOSTS:
            raise _CrawlError("unsafe_host")
        await _resolve_public_addresses(host, self.resolver)
        return normalized

    async def _read_limited(self, response: httpx.Response) -> bytes:
        content_length = response.headers.get("content-length")
        if content_length is not None:
            try:
                declared_length = int(content_length)
            except ValueError:
                raise _CrawlError("invalid_content_length") from None
            if declared_length < 0:
                raise _CrawlError("invalid_content_length")
            if declared_length > self.max_response_bytes:
                raise _CrawlError("response_too_large")

        chunks: list[bytes] = []
        total_size = 0
        async for chunk in response.aiter_bytes(chunk_size=_CHUNK_SIZE):
            total_size += len(chunk)
            if total_size > self.max_response_bytes:
                raise _CrawlError("response_too_large")
            chunks.append(chunk)
        return b"".join(chunks)

    async def _robots_for(
        self,
        client: httpx.AsyncClient,
        host: str,
        cache: dict[str, RobotFileParser | None],
    ) -> RobotFileParser:
        if host in cache:
            parser = cache[host]
            if parser is None:
                raise _CrawlError("robots_unavailable")
            return parser

        robots_url = urlunsplit(("https", host, "/robots.txt", "", ""))
        try:
            response = await self._fetch(
                client,
                robots_url,
                robots_cache=cache,
                check_robots=False,
                robots_host=host,
                return_http_errors=True,
            )
        except (httpx.HTTPError, _CrawlError):
            cache[host] = None
            raise _CrawlError("robots_unavailable") from None

        parser = RobotFileParser(robots_url)
        if response.status_code == 404:
            parser.parse([])
        elif 200 <= response.status_code < 300:
            parser.parse(response.body.decode("utf-8", errors="replace").splitlines())
        else:
            cache[host] = None
            raise _CrawlError("robots_unavailable")
        cache[host] = parser
        return parser
