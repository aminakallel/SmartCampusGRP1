"""Deterministic token-aware chunking for extracted public web pages."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re
import unicodedata
from uuid import NAMESPACE_URL, UUID, uuid5

from app.web_sources.extraction import ExtractedPage, ExtractedSection

MAX_E5_TOKENS = 512
DEFAULT_WEB_CHUNKER_VERSION = "1"
TokenCounter = Callable[[str], int]


class WebChunkingError(ValueError):
    """A page cannot be represented as valid, bounded web chunks."""


@dataclass(frozen=True, slots=True)
class WebChunkingConfig:
    """Token budget and overlap for document inputs sent to E5."""

    max_tokens: int = MAX_E5_TOKENS
    overlap_tokens: int = 48
    chunker_version: str = DEFAULT_WEB_CHUNKER_VERSION

    def __post_init__(self) -> None:
        if (
            isinstance(self.max_tokens, bool)
            or not isinstance(self.max_tokens, int)
            or not 1 <= self.max_tokens <= MAX_E5_TOKENS
        ):
            raise ValueError("max_tokens must be between 1 and 512")
        if (
            isinstance(self.overlap_tokens, bool)
            or not isinstance(self.overlap_tokens, int)
            or not 0 <= self.overlap_tokens < self.max_tokens
        ):
            raise ValueError("overlap_tokens must be non-negative and smaller than max_tokens")
        if not isinstance(self.chunker_version, str) or not self.chunker_version.strip():
            raise ValueError("chunker_version must not be empty")


@dataclass(frozen=True, slots=True)
class WebChunkDraft:
    """Chunk text and provenance ready for embedding."""

    chunk_id: UUID
    chunk_index: int
    content: str
    section_title: str | None
    metadata: dict[str, str | None]


def _format_embedding_text(
    title: str | None,
    section_title: str | None,
    body: str,
) -> str:
    context: list[str] = []
    if title and (
        not section_title
        or title.strip().casefold() != section_title.strip().casefold()
    ):
        context.append(f"Title: {title}")
    if section_title:
        context.append(f"Section: {section_title}")
    if not context:
        return body
    context_text = "\n".join(context)
    return f"{context_text}\n\n{body}"


def _checked_token_count(token_counter: TokenCounter, text: str) -> int:
    count = token_counter(text)
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise WebChunkingError("token counter returned an invalid token count")
    return count


def _word_units(text: str) -> list[str]:
    return re.findall(r"\S+\s*", text, flags=re.UNICODE)


def _grapheme_units(text: str) -> list[str]:
    units: list[str] = []
    for character in text:
        if units and unicodedata.combining(character):
            units[-1] += character
        else:
            units.append(character)
    return units


def _split_oversized_unit(
    unit: str,
    *,
    title: str | None,
    section_title: str | None,
    token_counter: TokenCounter,
    max_tokens: int,
) -> list[str]:
    characters = _grapheme_units(unit)
    parts: list[str] = []
    start = 0
    while start < len(characters):
        low = 1
        high = len(characters) - start
        best_end = start
        while low <= high:
            width = (low + high) // 2
            candidate = "".join(characters[start : start + width])
            formatted = _format_embedding_text(title, section_title, candidate)
            if _checked_token_count(token_counter, formatted) <= max_tokens:
                best_end = start + width
                low = width + 1
            else:
                high = width - 1
        if best_end == start:
            raise WebChunkingError("page context leaves no room for content within the token budget")
        parts.append("".join(characters[start:best_end]))
        start = best_end
    return parts


def _page_sections(page: ExtractedPage) -> tuple[ExtractedSection, ...]:
    if page.sections and any(
        section.text.strip()
        or (section.heading and section.heading.strip())
        for section in page.sections
    ):
        return page.sections
    if page.text.strip():
        return (ExtractedSection(heading=None, text=page.text),)
    return ()


def _make_draft(
    *,
    page: ExtractedPage,
    section: ExtractedSection,
    body: str,
    chunk_index: int,
    content_sha256: str,
    token_counter: TokenCounter,
    config: WebChunkingConfig,
) -> WebChunkDraft:
    content = _format_embedding_text(page.title, section.heading, body)
    if _checked_token_count(token_counter, content) > config.max_tokens:
        raise WebChunkingError("chunk exceeded the configured token budget")
    seed = (
        f"{page.canonical_url}\0{content_sha256}\0"
        f"{config.chunker_version}\0{chunk_index}"
    )
    return WebChunkDraft(
        chunk_id=uuid5(NAMESPACE_URL, seed),
        chunk_index=chunk_index,
        content=content,
        section_title=section.heading,
        metadata={
            "canonical_url": page.canonical_url,
            "page_title": page.title,
            "section_title": section.heading,
            "chunker_version": config.chunker_version,
        },
    )


def chunk_page(
    page: ExtractedPage,
    *,
    content_sha256: str,
    token_counter: TokenCounter,
    config: WebChunkingConfig = WebChunkingConfig(),
) -> list[WebChunkDraft]:
    """Chunk a page without truncation, measuring the full raw E5 document text.

    The token counter receives unprefixed chunk text; the E5 provider adds the
    ``passage: `` prefix exactly once and counts special tokens itself. Overlap
    accounting includes the title/section context sent with each chunk.
    """
    if not isinstance(page, ExtractedPage):
        raise TypeError("page must be an ExtractedPage")
    if (
        not isinstance(content_sha256, str)
        or not re.fullmatch(r"[0-9a-f]{64}", content_sha256)
    ):
        raise ValueError("content_sha256 must be a lowercase SHA-256 digest")
    if not callable(token_counter):
        raise TypeError("token_counter must be callable")

    drafts: list[WebChunkDraft] = []
    for section in _page_sections(page):
        if not isinstance(section.heading, (str, type(None))) or not isinstance(section.text, str):
            raise WebChunkingError("page contains an invalid extracted section")
        units = _word_units(section.text.strip())
        if not units:
            if section.heading and section.heading.strip():
                drafts.append(
                    _make_draft(
                        page=page,
                        section=section,
                        body="",
                        chunk_index=len(drafts),
                        content_sha256=content_sha256,
                        token_counter=token_counter,
                        config=config,
                    )
                )
            continue
        start = 0

        while start < len(units):
            selected: list[str] = []
            index = start
            while index < len(units):
                candidate_body = "".join(selected + [units[index]]).strip()
                formatted = _format_embedding_text(page.title, section.heading, candidate_body)
                token_count = _checked_token_count(token_counter, formatted)
                if token_count <= config.max_tokens:
                    selected.append(units[index])
                    index += 1
                    continue
                if selected:
                    break

                split_units = _split_oversized_unit(
                    units[index],
                    title=page.title,
                    section_title=section.heading,
                    token_counter=token_counter,
                    max_tokens=config.max_tokens,
                )
                if len(split_units) < 2:
                    raise WebChunkingError("an oversized text unit could not be split safely")
                units[index : index + 1] = split_units

            body = "".join(selected).strip()
            if not body:
                raise WebChunkingError("chunking produced empty content")

            drafts.append(
                _make_draft(
                    page=page,
                    section=section,
                    body=body,
                    chunk_index=len(drafts),
                    content_sha256=content_sha256,
                    token_counter=token_counter,
                    config=config,
                )
            )

            if index >= len(units):
                break

            next_start = index
            if config.overlap_tokens:
                for candidate_start in range(index - 1, start, -1):
                    overlap_body = "".join(units[candidate_start:index]).strip()
                    overlap_text = _format_embedding_text(
                        page.title,
                        section.heading,
                        overlap_body,
                    )
                    if (
                        _checked_token_count(token_counter, overlap_text)
                        <= config.overlap_tokens
                    ):
                        next_start = candidate_start
                    else:
                        break
            start = next_start

    return drafts
