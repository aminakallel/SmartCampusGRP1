from io import BytesIO

from docx import Document
import pytest

from app.documents.extraction import extract_document
from app.documents.extraction.service import DOCX_MIME, PDF_MIME


def _pdf_bytes(page_lines: list[list[str]], title: str = "") -> bytes:
    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    page_ids = [4 + 2 * index for index in range(len(page_lines))]
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects[2] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()

    def escape_pdf(value: str) -> str:
        return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    for index, lines in enumerate(page_lines):
        page_id = page_ids[index]
        content_id = page_id + 1
        commands = ["BT", "/F1 12 Tf", "72 740 Td"]
        for line_index, line in enumerate(lines):
            if line_index:
                commands.append("0 -18 Td")
            commands.append(f"({escape_pdf(line)}) Tj")
        commands.append("ET")
        stream = "\n".join(commands).encode("ascii")
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode()
        objects[content_id] = b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"

    info_id = 4 + 2 * len(page_lines)
    if title:
        objects[info_id] = f"<< /Title ({escape_pdf(title)}) >>".encode("ascii")
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for object_id in range(1, info_id + 1):
        offsets.append(len(output))
        output.extend(f"{object_id} 0 obj\n".encode())
        output.extend(objects.get(object_id, b"<< >>"))
        output.extend(b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {info_id + 1}\n".encode())
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(
        f"trailer\n<< /Size {info_id + 1} /Root 1 0 R /Info {info_id} 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n".encode()
    )
    return bytes(output)


def _docx_bytes() -> bytes:
    document = Document()
    document.core_properties.title = "DOCX demo title"
    document.add_heading("Admission", level=1)
    document.add_paragraph("First paragraph before the table.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Criterion"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Diploma"
    table.cell(1, 1).text = "Required"
    document.add_paragraph("Paragraph after the table.")
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def test_extracts_pdf_text_page_by_page_and_uses_pdf_title_metadata():
    result = extract_document(
        _pdf_bytes([["ADMISSION", "First page text."], ["Second page text."]], "Official PDF title"),
        filename="guide.pdf",
        document_id="doc-123",
    )

    assert result.status == "complete"
    assert result.filename == "guide.pdf"
    assert result.title == "Official PDF title"
    assert result.document_id == "doc-123"
    assert result.mime_type == PDF_MIME
    assert {segment.page_number for segment in result.segments} == {1, 2}
    assert any(segment.section == "ADMISSION" for segment in result.segments)
    assert "First page text." in "\n".join(segment.text for segment in result.segments)
    assert "Second page text." in "\n".join(segment.text for segment in result.segments)


def test_extracts_pdf_tabular_content_as_rows():
    result = extract_document(
        _pdf_bytes([["CODE          VALUE", "LIC-01        Computing"]]),
        filename="table.pdf",
    )

    tables = [segment for segment in result.segments if segment.block_type == "table"]
    assert result.status == "complete"
    assert tables
    assert tables[0].table_rows
    assert tables[0].table_rows[0] == ["CODE", "VALUE"]
    assert len(tables[0].table_rows) == 2
    assert all(len(row) == 2 for row in tables[0].table_rows)
    assert not any(
        segment.block_type == "heading" and segment.text == "CODE          VALUE"
        for segment in result.segments
    )
    assert any("LIC-01" in cell for row in tables[0].table_rows for cell in row)
    assert any("Computing" in cell for row in tables[0].table_rows for cell in row)


def test_pdf_section_heading_preceding_uppercase_table_header_keeps_both_roles():
    result = extract_document(
        _pdf_bytes(
            [["ADMISSION", "CODE          VALUE", "LIC-01        Computing"]]
        ),
        filename="section-table.pdf",
    )

    headings = [segment for segment in result.segments if segment.block_type == "heading"]
    tables = [segment for segment in result.segments if segment.block_type == "table"]

    assert len(headings) == 1
    assert headings[0].text == "ADMISSION"
    assert headings[0].section == "ADMISSION"
    assert len(tables) == 1
    assert tables[0].section == "ADMISSION"
    assert tables[0].table_rows == [["CODE", "VALUE"], ["LIC-01", "Computing"]]
    assert all(segment.text != "CODE          VALUE" for segment in headings)


def test_pdf_does_not_merge_distinct_tables_with_repeated_headers():
    result = extract_document(
        _pdf_bytes(
            [[
                "CODE          VALUE",
                "LIC-01        Computing",
                "CODE          VALUE",
                "LIC-02        Business",
            ]]
        ),
        filename="two-tables.pdf",
    )

    tables = [segment for segment in result.segments if segment.block_type == "table"]

    assert len(tables) == 2
    assert tables[0].table_rows == [["CODE", "VALUE"], ["LIC-01", "Computing"]]
    assert tables[1].table_rows == [["CODE", "VALUE"], ["LIC-02", "Business"]]


def test_extracts_docx_paragraphs_and_tables_in_body_order_without_page_numbers():
    result = extract_document(_docx_bytes(), filename="guide.docx", document_id="doc-456")

    assert result.status == "complete"
    assert result.title == "DOCX demo title"
    assert result.document_id == "doc-456"
    assert result.mime_type == DOCX_MIME
    assert all(segment.page_number is None for segment in result.segments)
    kinds = [segment.block_type for segment in result.segments]
    assert kinds == ["heading", "paragraph", "table", "paragraph"]
    texts = [segment.text for segment in result.segments]
    assert texts[1] == "First paragraph before the table."
    assert "Criterion | Value" in texts[2]
    assert texts[3] == "Paragraph after the table."
    assert [segment.block_index for segment in result.segments] == list(range(len(result.segments)))


def test_unreadable_local_path_keeps_only_the_basename(tmp_path):
    missing_path = tmp_path / "missing.pdf"

    result = extract_document(missing_path)

    assert result.status == "invalid"
    assert result.filename == "missing.pdf"
    assert str(tmp_path) not in result.model_dump_json()


def test_extracts_local_pdf_path_and_never_returns_the_directory(tmp_path):
    path = tmp_path / "local.pdf"
    path.write_bytes(_pdf_bytes([["Local file text."]]))

    result = extract_document(path)

    assert result.status == "complete"
    assert result.filename == "local.pdf"
    assert str(tmp_path) not in result.model_dump_json()


@pytest.mark.parametrize(
    ("content", "filename", "expected_status"),
    [
        (b"", "empty.pdf", "invalid"),
        (b"not a PDF", "invalid.pdf", "invalid"),
        (_pdf_bytes([["looks like a pdf"]]), "document.txt", "invalid"),
        (b"%PDF-1.4\ntruncated", "broken.pdf", "invalid"),
    ],
)
def test_handles_empty_invalid_malformed_and_unsupported_files(content, filename, expected_status):
    result = extract_document(content, filename=filename)

    assert result.status == expected_status
    assert result.segments == []
    assert result.warnings


def test_reports_valid_image_only_or_empty_text_pdf_as_partial_without_ocr():
    result = extract_document(_pdf_bytes([[]]), filename="scan.pdf")

    assert result.status == "partial"
    assert result.segments == []
    assert any("OCR" in warning for warning in result.warnings)


def test_reports_partial_when_only_some_pdf_pages_have_text():
    result = extract_document(_pdf_bytes([["Readable page."], []]), filename="mixed.pdf")

    assert result.status == "partial"
    assert any(segment.page_number == 1 for segment in result.segments)
    assert not any(segment.page_number == 2 for segment in result.segments)
    assert any("Page 2" in warning for warning in result.warnings)


def test_rejects_malformed_docx_without_exposing_parser_details():
    result = extract_document(b"PK\x03\x04broken", filename="broken.docx")

    assert result.status == "invalid"
    assert result.segments == []
    assert result.warnings == ["The document is malformed or could not be parsed."]
