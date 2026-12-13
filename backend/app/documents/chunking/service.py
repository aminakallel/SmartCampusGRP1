"""Deterministic chunking for SA-44 extraction results."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from uuid import NAMESPACE_URL, uuid5

from app.documents.chunking.models import (
    ChunkingConfig,
    ChunkingResult,
    ChunkMetadata,
    DocumentChunk,
)
from app.documents.extraction.models import ExtractionResult, ExtractionSegment


_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?؟])\s+")


def _content_fingerprint(extraction: ExtractionResult) -> str:
    payload = extraction.model_dump(mode="json", exclude_none=False)
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _chunk_id(
    *,
    document_id: str | None,
    source_key: str | None,
    source_filename: str,
    fingerprint: str,
    config: ChunkingConfig,
    chunk_index: int,
) -> str:
    source_identity = source_key or document_id or f"anonymous:{source_filename}"
    identity = (
        f"smartcampus:sa45:{source_identity}:{fingerprint}:"
        f"{config.chunker_version}:{config.target_chars}:{config.overlap_chars}:{chunk_index}"
    )
    return str(uuid5(NAMESPACE_URL, identity))


def _split_text(text: str, config: ChunkingConfig) -> list[tuple[str, int, int, int]]:
    """Split text near sentences/words; return text, source offsets, overlap."""
    if not text:
        return []
    pieces: list[tuple[str, int, int, int]] = []
    start = 0
    previous_end = 0
    length = len(text)

    while start < length:
        hard_end = min(start + config.target_chars, length)
        end = hard_end
        if hard_end < length:
            minimum_boundary = start + max(1, config.target_chars // 2)
            sentence_ends = [
                start + match.start()
                for match in _SENTENCE_BOUNDARY.finditer(text[start:hard_end])
                if start + match.start() >= minimum_boundary
            ]
            if sentence_ends:
                end = sentence_ends[-1]
            else:
                whitespace = text.rfind(" ", minimum_boundary, hard_end)
                newline = text.rfind("\n", minimum_boundary, hard_end)
                boundary = max(whitespace, newline)
                if boundary > start:
                    end = boundary

        if end <= start:
            end = hard_end
        piece = text[start:end].strip()
        if piece:
            actual_overlap = max(0, previous_end - start)
            pieces.append((piece, start, end, actual_overlap))
        if end >= length:
            break

        next_start = max(start + 1, end - config.overlap_chars)
        # Start overlap at a word boundary where possible; this avoids splitting
        # Arabic/French words while keeping the next chunk attached to the prior.
        next_space = text.find(" ", next_start, end)
        next_newline = text.find("\n", next_start, end)
        candidates = [offset for offset in (next_space, next_newline) if offset >= 0]
        if candidates:
            next_start = min(candidates) + 1
        previous_end = end
        start = next_start

    return pieces


def _page_metadata(
    segments: Iterable[ExtractionSegment],
) -> tuple[list[int], int | None, int | None, int | None]:
    pages = list(
        dict.fromkeys(
            segment.page_number
            for segment in segments
            if segment.page_number is not None
        )
    )
    if not pages:
        return [], None, None, None
    page_start = min(pages)
    page_end = max(pages)
    page_number = page_start if page_start == page_end and len(pages) == 1 else None
    return pages, page_start, page_end, page_number


def chunk_extraction(
    extraction: ExtractionResult,
    config: ChunkingConfig | None = None,
    *,
    source_key: str | None = None,
) -> ChunkingResult:
    """Convert SA-44 output into deterministic, section-aware chunks.

    Invalid extractions produce an empty batch. Partial extractions retain their
    usable content and status/warnings. The function is pure: it performs no I/O.
    """
    settings = config or ChunkingConfig()
    if source_key is not None and not source_key.strip():
        raise ValueError("source_key must not be blank")
    normalized_source_key = source_key.strip() if source_key is not None else None
    fingerprint = _content_fingerprint(extraction)
    chunks: list[DocumentChunk] = []
    active_section: str | None = None
    paragraph_group: list[tuple[int, ExtractionSegment, str | None]] = []

    def append_chunk(
        *,
        text: str,
        source_indices: list[int],
        source_segments: list[ExtractionSegment],
        block_type: str,
        section: str | None,
        paragraph_group_char_start: int | None = None,
        paragraph_group_char_end: int | None = None,
        overlap_chars: int = 0,
        table_rows: list[list[str]] | None = None,
        table_row_start: int | None = None,
        table_row_end: int | None = None,
        oversized_table_row: bool = False,
    ) -> None:
        clean_text = text.strip()
        if not clean_text or not source_segments:
            return
        pages, page_start, page_end, page_number = _page_metadata(source_segments)
        index = len(chunks)
        metadata = ChunkMetadata(
            source_block_indices=source_indices,
            source_key=normalized_source_key,
            source_page_numbers=pages,
            source_page_start=page_start,
            source_page_end=page_end,
            paragraph_group_char_start=paragraph_group_char_start,
            paragraph_group_char_end=paragraph_group_char_end,
            overlap_chars=overlap_chars,
            table_rows=table_rows,
            table_row_start=table_row_start,
            table_row_end=table_row_end,
            oversized_table_row=oversized_table_row,
            extraction_schema_version=extraction.schema_version,
            extraction_status=extraction.status,
            extraction_warnings=list(extraction.warnings),
        )
        chunks.append(
            DocumentChunk(
                chunker_version=settings.chunker_version,
                chunk_id=_chunk_id(
                    document_id=extraction.document_id,
                    source_key=normalized_source_key,
                    source_filename=extraction.filename,
                    fingerprint=fingerprint,
                    config=settings,
                    chunk_index=index,
                ),
                document_id=extraction.document_id,
                source_filename=extraction.filename,
                title=extraction.title,
                page_number=page_number,
                section=section,
                block_type=block_type,  # type: ignore[arg-type]
                chunk_index=index,
                text=clean_text,
                metadata=metadata,
            )
        )

    def flush_paragraphs() -> None:
        nonlocal paragraph_group
        if not paragraph_group:
            return
        pieces: list[str] = []
        source_spans: list[tuple[int, int, int, ExtractionSegment]] = []
        cursor = 0
        for source_index, segment, _section in paragraph_group:
            value = segment.text.strip()
            if pieces:
                pieces.append("\n\n")
                cursor += 2
            start = cursor
            pieces.append(value)
            cursor += len(value)
            source_spans.append((start, cursor, source_index, segment))
        combined = "".join(pieces)
        section = paragraph_group[0][2]
        for piece, char_start, char_end, overlap in _split_text(combined, settings):
            contributing = [
                (source_index, segment)
                for span_start, span_end, source_index, segment in source_spans
                if span_start < char_end and span_end > char_start
            ]
            append_chunk(
                text=piece,
                source_indices=[index for index, _segment in contributing],
                source_segments=[segment for _index, segment in contributing],
                block_type="paragraph",
                section=section,
                paragraph_group_char_start=char_start,
                paragraph_group_char_end=char_end,
                overlap_chars=overlap,
            )
        paragraph_group = []

    if extraction.status != "invalid":
        for segment in extraction.segments:
            source_index = segment.block_index
            text = segment.text.strip()
            if segment.block_type == "heading":
                flush_paragraphs()
                if not text:
                    continue
                active_section = segment.section or text
                append_chunk(
                    text=text,
                    source_indices=[source_index],
                    source_segments=[segment],
                    block_type="heading",
                    section=segment.section or text,
                )
                continue
            if not text:
                continue

            section = segment.section if segment.section is not None else active_section
            active_section = section
            if paragraph_group and section != paragraph_group[0][2]:
                flush_paragraphs()

            if segment.block_type == "table":
                flush_paragraphs()
                rows = segment.table_rows
                if not rows:
                    # Without structured cells, preserve the whole table text
                    # intact rather than inventing row or column boundaries.
                    append_chunk(
                        text=text,
                        source_indices=[source_index],
                        source_segments=[segment],
                        block_type="table",
                        section=section,
                        oversized_table_row=len(text) > settings.target_chars,
                    )
                    continue

                row_groups: list[tuple[int, list[list[str]], str, bool]] = []
                current_rows: list[list[str]] = []
                current_texts: list[str] = []
                current_start = 0
                for row_index, row in enumerate(rows):
                    row_text = " | ".join(row)
                    candidate = "\n".join([*current_texts, row_text])
                    if current_rows and len(candidate) > settings.target_chars:
                        row_groups.append(
                            (current_start, current_rows, "\n".join(current_texts), False)
                        )
                        current_start = row_index
                        current_rows = []
                        current_texts = []
                        candidate = row_text
                    current_rows.append(row)
                    current_texts.append(row_text)
                    if len(row_text) > settings.target_chars and len(current_rows) == 1:
                        row_groups.append((current_start, current_rows, row_text, True))
                        current_start = row_index + 1
                        current_rows = []
                        current_texts = []
                if current_rows:
                    row_groups.append(
                        (current_start, current_rows, "\n".join(current_texts), False)
                    )
                for row_start, group_rows, table_text, oversized in row_groups:
                    append_chunk(
                        text=table_text,
                        source_indices=[source_index],
                        source_segments=[segment],
                        block_type="table",
                        section=section,
                        table_rows=group_rows,
                        table_row_start=row_start,
                        table_row_end=row_start + len(group_rows),
                        oversized_table_row=oversized,
                    )
                continue

            if segment.block_type == "paragraph":
                paragraph_group.append((source_index, segment, section))

    flush_paragraphs()
    return ChunkingResult(
        chunker_version=settings.chunker_version,
        document_id=extraction.document_id,
        source_key=normalized_source_key,
        source_filename=extraction.filename,
        source_title=extraction.title,
        source_status=extraction.status,
        source_warnings=list(extraction.warnings),
        chunks=chunks,
    )
