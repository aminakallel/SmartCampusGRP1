"""DOCX extraction preserving paragraph/table order from the document body."""

from io import BytesIO

from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.documents.extraction.models import ExtractionSegment


def _looks_like_heading(text: str, style_name: str) -> bool:
    style = style_name.strip().lower()
    if style.startswith(("heading", "titre", "title")):
        return True
    words = text.split()
    return (
        bool(text)
        and len(text) <= 120
        and len(words) <= 8
        and not text.endswith((".", ";", "?", "!"))
        and (text.isupper() or text.istitle())
    )


def extract_docx(data: bytes):
    """Return (segments, warnings, metadata_title, partial)."""
    document = Document(BytesIO(data))
    segments: list[ExtractionSegment] = []
    warnings: list[str] = []
    metadata_title = document.core_properties.title.strip() or None
    current_section: str | None = None
    heuristic_used = False

    for child in document.element.body.iterchildren():
        if isinstance(child, CT_P):
            paragraph = Paragraph(child, document)
            text = paragraph.text.strip()
            if not text:
                continue
            style_name = paragraph.style.name if paragraph.style is not None else ""
            if _looks_like_heading(text, style_name):
                current_section = text
                heuristic_used = heuristic_used or not style_name.lower().startswith(
                    ("heading", "titre", "title")
                )
                kind = "heading"
            else:
                kind = "paragraph"
            segments.append(
                ExtractionSegment(
                    page_number=None,
                    section=current_section,
                    block_index=len(segments),
                    block_type=kind,
                    text=text,
                )
            )
        elif isinstance(child, CT_Tbl):
            table = Table(child, document)
            rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
            if not any(cell for row in rows for cell in row):
                continue
            table_text = "\n".join(" | ".join(row) for row in rows)
            segments.append(
                ExtractionSegment(
                    page_number=None,
                    section=current_section,
                    block_index=len(segments),
                    block_type="table",
                    text=table_text,
                    table_rows=rows,
                )
            )

    if heuristic_used:
        warnings.append("Some section labels were inferred heuristically and may be inaccurate.")
    warnings.append(
        "DOCX headers, footers, floating text boxes, images, and rendered page layout are not extracted."
    )
    partial = not segments
    if partial:
        warnings.append("No extractable body text or tables were found.")
    return segments, list(dict.fromkeys(warnings)), metadata_title, partial