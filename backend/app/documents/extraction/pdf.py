"""PDF text extraction with page-level provenance and conservative heuristics."""

from io import BytesIO
import re

import pdfplumber

from app.documents.extraction.models import ExtractionSegment


def _looks_like_heading(line: str) -> bool:
    value = line.strip()
    words = value.split()
    letters = [character for character in value if character.isalpha()]
    if not value or len(value) > 120 or not letters or len(words) > 12:
        return False
    if value.endswith((".", ";", "?", "!")):
        return False
    return value.isupper() or (value.istitle() and len(words) <= 8)


def _table_cells(line: str) -> list[str] | None:
    value = line.strip()
    if "|" in value:
        cells = [cell.strip() for cell in value.strip("|").split("|")]
    else:
        cells = [cell.strip() for cell in re.split(r"\s{2,}", value)]
    return cells if len(cells) > 1 and all(cells) else None


def _page_segments(text: str, page_number: int, first_index: int, current_section: str | None):
    segments: list[ExtractionSegment] = []
    warnings: list[str] = []
    buffered: list[str] = []
    buffered_type: str | None = None
    buffered_rows: list[list[str]] = []
    pending_table_blank_lines = 0
    section = current_section
    heuristic_used = False

    def flush() -> None:
        nonlocal buffered, buffered_type, buffered_rows, pending_table_blank_lines
        if not buffered or buffered_type is None:
            buffered = []
            buffered_rows = []
            buffered_type = None
            pending_table_blank_lines = 0
            return
        segment_text = "\n".join(buffered)
        segments.append(
            ExtractionSegment(
                page_number=page_number,
                section=section,
                block_index=first_index + len(segments),
                block_type=buffered_type,  # type: ignore[arg-type]
                text=segment_text,
                table_rows=buffered_rows or None,
            )
        )
        buffered = []
        buffered_rows = []
        buffered_type = None
        pending_table_blank_lines = 0

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            if buffered_type == "table":
                pending_table_blank_lines += 1
                # pdfplumber's layout output commonly inserts one empty line
                # between visual table rows. Longer gaps are treated as a
                # boundary so nearby, separate tables are not joined blindly.
                if pending_table_blank_lines > 1:
                    flush()
            else:
                flush()
            continue
        # Check for tabular structure first: uppercase column labels such as
        # "CODE          VALUE" also satisfy the heading heuristic.
        cells = _table_cells(raw_line)
        if cells:
            if buffered_type == "table" and buffered_rows:
                same_shape = len(cells) == len(buffered_rows[-1])
                repeated_header = cells == buffered_rows[0]
                if not same_shape or repeated_header:
                    flush()
            elif buffered_type is not None and buffered_type != "table":
                flush()
            kind = "table"
        elif _looks_like_heading(line):
            flush()
            section = line
            heuristic_used = True
            segments.append(
                ExtractionSegment(
                    page_number=page_number,
                    section=section,
                    block_index=first_index + len(segments),
                    block_type="heading",
                    text=line,
                )
            )
            continue
        else:
            if buffered_type == "table":
                flush()
            kind = "paragraph"
        if buffered_type != kind:
            flush()
            buffered_type = kind
        pending_table_blank_lines = 0
        if cells:
            buffered_rows.append(cells)
            buffered.append(" | ".join(cells))
        else:
            buffered.append(line)

    flush()
    if heuristic_used:
        warnings.append("Section labels were inferred heuristically and may be inaccurate.")
    if any(segment.block_type == "table" for segment in segments):
        warnings.append("PDF table cells were inferred from text spacing and may be incomplete.")
    return segments, warnings, section


def extract_pdf(data: bytes):
    """Return (segments, warnings, metadata_title, partial)."""
    segments: list[ExtractionSegment] = []
    warnings: list[str] = []
    partial = False
    metadata_title: str | None = None
    current_section: str | None = None

    with pdfplumber.open(BytesIO(data)) as pdf:
        raw_title = (pdf.metadata or {}).get("Title")
        if isinstance(raw_title, str) and raw_title.strip():
            metadata_title = raw_title.strip()
        if not pdf.pages:
            return [], ["The PDF contains no pages."], metadata_title, True

        for page_number, page in enumerate(pdf.pages, start=1):
            try:
                page_text = page.extract_text(layout=True) or ""
            except Exception:
                warnings.append(f"Page {page_number} could not be fully extracted.")
                partial = True
                continue
            if not page_text.strip():
                warnings.append(
                    f"Page {page_number} has no extractable text; OCR is not performed."
                )
                partial = True
                continue
            page_blocks, page_warnings, current_section = _page_segments(
                page_text, page_number, len(segments), current_section
            )
            segments.extend(page_blocks)
            warnings.extend(page_warnings)
            if not page_blocks:
                warnings.append(f"Page {page_number} produced no text segments.")
                partial = True

    if not segments:
        partial = True
        if not warnings:
            warnings.append("No extractable text was found; image-only pages require OCR.")
    return segments, list(dict.fromkeys(warnings)), metadata_title, partial
