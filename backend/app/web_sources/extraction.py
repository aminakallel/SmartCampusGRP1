"""HTML parsing and URL normalization for the official-site crawler."""

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import posixpath
import re
from typing import Literal
from urllib.parse import (
    parse_qsl,
    quote,
    unquote,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)

ALLOWED_HOSTS = frozenset(
    {"iit.tn", "www.iit.tn", "isb.tn", "www.isb.tn"}
)
_TRACKING_QUERY_PREFIXES = ("utm_",)
_TRACKING_QUERY_KEYS = {"fbclid", "gclid", "mc_cid", "mc_eid"}
_PRIVATE_PATH_SEGMENTS = {
    "account",
    "admin",
    "auth",
    "dashboard",
    "espace-prive",
    "espace-personnel",
    "login",
    "password",
    "portail",
    "portal",
    "private",
    "profile",
    "reset",
    "sign-in",
    "signin",
}
_NON_PAGE_SUFFIXES = {
    ".7z",
    ".avi",
    ".css",
    ".csv",
    ".doc",
    ".docx",
    ".gif",
    ".gz",
    ".ico",
    ".jpeg",
    ".jpg",
    ".js",
    ".json",
    ".mp3",
    ".mp4",
    ".png",
    ".ppt",
    ".pptx",
    ".rar",
    ".svg",
    ".webp",
    ".xls",
    ".xlsx",
    ".zip",
}
_SKIP_TAGS = {
    "aside",
    "button",
    "footer",
    "form",
    "iframe",
    "nav",
    "noscript",
    "script",
    "select",
    "style",
    "svg",
    "textarea",
}
_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
_BLOCK_TAGS = {
    "article",
    "blockquote",
    "br",
    "dd",
    "div",
    "dl",
    "dt",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "li",
    "main",
    "ol",
    "p",
    "section",
    "table",
    "td",
    "th",
    "tr",
    "ul",
}
_BOILERPLATE_MARKERS = {
    "breadcrumb",
    "cookie",
    "footer",
    "menu",
    "navigation",
    "sidebar",
    "social-share",
}
_TRACKING_RE = re.compile(r"[\w-]+", re.UNICODE)


@dataclass(frozen=True, slots=True)
class ExtractedSection:
    """A heading and the cleaned body text that follows it."""

    heading: str | None
    text: str


@dataclass(frozen=True, slots=True)
class ExtractedPage:
    """Public, normalized content extracted from one HTML response."""

    canonical_url: str
    title: str | None
    text: str
    headings: tuple[str, ...]
    internal_links: tuple[str, ...]
    pdf_links: tuple[str, ...]
    content_type: Literal["html"] = "html"
    sections: tuple[ExtractedSection, ...] = ()


def _site_domain(host: str) -> str:
    return host[4:] if host.startswith("www.") else host


def normalize_url(
    value: str,
    *,
    base_url: str | None = None,
    allow_http_upgrade: bool = True,
    preserve_trailing_slash: bool = False,
) -> str | None:
    """Normalize an allowed public URL; return None for unsafe or unsupported URLs.

    HTTP links on the four allowlisted hosts are upgraded to HTTPS. Non-tracking
    query parameters are rejected so crawler URLs cannot carry session or user data.
    """
    if not isinstance(value, str) or not value or len(value) > 8192:
        return None
    if any(ord(character) < 32 for character in value):
        return None

    try:
        resolved = urljoin(base_url, value) if base_url else value
        parsed = urlsplit(resolved)
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        return None

    if (
        parsed.username is not None
        or parsed.password is not None
        or host not in ALLOWED_HOSTS
    ):
        return None
    if parsed.scheme.lower() == "http":
        if not allow_http_upgrade or port not in (None, 80):
            return None
        scheme = "https"
    elif parsed.scheme.lower() == "https":
        if port not in (None, 443):
            return None
        scheme = "https"
    else:
        return None

    try:
        query_items = parse_qsl(
            parsed.query,
            keep_blank_values=True,
            max_num_fields=100,
        )
    except ValueError:
        return None
    safe_query_items = [
        (key, item)
        for key, item in query_items
        if not key.lower().startswith(_TRACKING_QUERY_PREFIXES)
        and key.lower() not in _TRACKING_QUERY_KEYS
    ]
    if safe_query_items:
        return None

    decoded_path = unquote(parsed.path or "/")
    if "\\" in decoded_path:
        return None
    had_trailing_slash = decoded_path.endswith("/")
    path = posixpath.normpath(decoded_path)
    if not path.startswith("/"):
        path = f"/{path}"
    if path != "/":
        path = path.rstrip("/")
        if preserve_trailing_slash and had_trailing_slash:
            path += "/"
    if any(
        segment.lower() in _PRIVATE_PATH_SEGMENTS
        for segment in path.split("/")
        if segment
    ):
        return None

    path = quote(path, safe="/:@!$&'()*+,;=-._~")
    return urlunsplit((scheme, host, path, urlencode(safe_query_items), ""))


def canonical_page_url(value: str, *, base_url: str | None = None) -> str | None:
    """Return a stable URL key with www aliases collapsed."""
    normalized = normalize_url(value, base_url=base_url)
    if normalized is None:
        return None
    parsed = urlsplit(normalized)
    return urlunsplit(
        (
            parsed.scheme,
            _site_domain(parsed.hostname or ""),
            parsed.path,
            parsed.query,
            "",
        )
    )


def _is_pdf_link(url: str, declared_type: str) -> bool:
    return (
        urlsplit(url).path.lower().endswith(".pdf")
        or declared_type.split(";", 1)[0].strip().lower() == "application/pdf"
    )


def _is_page_link(url: str) -> bool:
    suffix = posixpath.splitext(urlsplit(url).path.lower())[1]
    return suffix not in _NON_PAGE_SUFFIXES


class _PageParser(HTMLParser):
    def __init__(self, response_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.response_url = response_url
        self.title_parts: list[str] = []
        self.title_depth = 0
        self.head_depth = 0
        self.heading_tag: str | None = None
        self.heading_parts: list[str] = []
        self.headings: list[str] = []
        self.text_parts: list[str] = []
        self.section_text_parts: list[str] = []
        self.sections: list[ExtractedSection] = []
        self.current_section_heading: str | None = None
        self.internal_links: list[str] = []
        self.pdf_links: list[str] = []
        self.canonical_href: str | None = None
        self.skip_stack: list[str] = []

    def _record_link(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        href = attributes.get("href")
        if not href:
            return
        if tag == "link" and "canonical" in (attributes.get("rel") or "").lower().split():
            self.canonical_href = href
        if tag != "a":
            return

        normalized = normalize_url(href, base_url=self.response_url)
        if normalized is None:
            return
        if _is_pdf_link(normalized, attributes.get("type") or ""):
            self.pdf_links.append(canonical_page_url(normalized) or normalized)
        elif _is_page_link(normalized):
            self.internal_links.append(canonical_page_url(normalized) or normalized)

    def _is_boilerplate(self, tag: str, attrs: list[tuple[str, str | None]]) -> bool:
        if tag in _SKIP_TAGS:
            return True
        attributes = dict(attrs)
        if (attributes.get("role") or "").lower() == "navigation":
            return True
        for attribute in ("class", "id"):
            value = (attributes.get(attribute) or "").lower().replace("_", "-")
            markers = set(_TRACKING_RE.findall(value))
            if markers & _BOILERPLATE_MARKERS:
                return True
        return False

    def _append_newline(self) -> None:
        if self.text_parts and not self.text_parts[-1].endswith("\n"):
            self.text_parts.append("\n")
        if (
            not self.heading_tag
            and self.section_text_parts
            and not self.section_text_parts[-1].endswith("\n")
        ):
            self.section_text_parts.append("\n")

    def _flush_section(self) -> None:
        lines = [
            " ".join(line.split())
            for line in "".join(self.section_text_parts).splitlines()
        ]
        cleaned_lines: list[str] = []
        for line in lines:
            if line and (not cleaned_lines or cleaned_lines[-1] != line):
                cleaned_lines.append(line)
        section_text = "\n".join(cleaned_lines)
        if section_text or self.current_section_heading:
            self.sections.append(
                ExtractedSection(
                    heading=self.current_section_heading,
                    text=section_text,
                )
            )
        self.section_text_parts = []

    def _finish_heading(self) -> None:
        if self.heading_tag is None:
            return
        heading = " ".join("".join(self.heading_parts).split())
        if heading:
            self.headings.append(heading)
            self.current_section_heading = heading
        self.heading_tag = None
        self.heading_parts = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.skip_stack:
            if tag not in _VOID_TAGS:
                self.skip_stack.append(tag)
            return
        if self._is_boilerplate(tag, attrs):
            if tag not in _VOID_TAGS:
                self.skip_stack.append(tag)
            return

        self._record_link(tag, attrs)

        if self.title_depth and tag != "title":
            self.title_depth = 0
        if tag == "head":
            self.head_depth += 1
        elif tag == "body":
            self.head_depth = 0
        elif tag == "title":
            self.title_depth = 1

        if self.heading_tag and tag in _BLOCK_TAGS and tag != self.heading_tag:
            self._finish_heading()
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self._finish_heading()
            self._flush_section()
            self.heading_tag = tag
            self._append_newline()
        elif tag in _BLOCK_TAGS:
            self._append_newline()

    def handle_startendtag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if self.skip_stack:
            for index in range(len(self.skip_stack) - 1, -1, -1):
                if self.skip_stack[index] == tag:
                    del self.skip_stack[index:]
                    break
            return

        if tag == "title" and self.title_depth:
            self.title_depth -= 1
        elif tag == "head" and self.head_depth:
            self.head_depth -= 1

        if tag == self.heading_tag:
            self._finish_heading()
        if tag in _BLOCK_TAGS:
            self._append_newline()

    def handle_data(self, data: str) -> None:
        if self.skip_stack:
            return
        if self.title_depth:
            self.title_parts.append(data)
        if self.head_depth:
            return
        self.text_parts.append(data)
        if self.heading_tag:
            self.heading_parts.append(data)
        elif not self.title_depth:
            self.section_text_parts.append(data)


def extract_html_page(html_text: str, response_url: str) -> ExtractedPage:
    """Extract useful text, headings, and same-site HTML/PDF links from HTML."""
    if not isinstance(html_text, str):
        raise TypeError("html_text must be a string")
    normalized_response_url = normalize_url(response_url, allow_http_upgrade=False)
    if normalized_response_url is None:
        raise ValueError("response_url is outside the allowed HTTPS sites")

    # Recover malformed HTML containing a nested, unclosed title tag.
    html_text = re.sub(
        r"(?is)(<title\b[^>]*>.*?)<title\b[^>]*>",
        r"\1</title>",
        html_text,
        count=1,
    )

    parser = _PageParser(normalized_response_url)
    parser.feed(html_text)
    parser.close()
    parser._finish_heading()
    parser._flush_section()

    title = " ".join("".join(parser.title_parts).split()) or None
    if title is None and parser.headings:
        title = parser.headings[0]

    lines = [" ".join(line.split()) for line in "".join(parser.text_parts).splitlines()]
    cleaned_lines: list[str] = []
    for line in lines:
        if line and (not cleaned_lines or cleaned_lines[-1] != line):
            cleaned_lines.append(line)
    text = "\n".join(cleaned_lines)

    response_root = _site_domain(urlsplit(normalized_response_url).hostname or "")
    canonical_url = canonical_page_url(normalized_response_url) or normalized_response_url
    if parser.canonical_href:
        candidate = canonical_page_url(
            parser.canonical_href,
            base_url=normalized_response_url,
        )
        if candidate and _site_domain(urlsplit(candidate).hostname or "") == response_root:
            canonical_url = candidate

    return ExtractedPage(
        canonical_url=canonical_url,
        title=title,
        text=text,
        headings=tuple(dict.fromkeys(parser.headings)),
        internal_links=tuple(dict.fromkeys(parser.internal_links)),
        pdf_links=tuple(dict.fromkeys(parser.pdf_links)),
        sections=tuple(parser.sections),
    )
