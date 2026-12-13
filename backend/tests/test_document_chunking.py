from io import BytesIO

from docx import Document

from app.documents.chunking import ChunkingConfig, chunk_extraction
from app.documents.extraction import extract_document
from app.documents.extraction.models import ExtractionResult, ExtractionSegment


def _extraction(segments, *, status="complete", warnings=None, document_id="doc-1", filename="demo.pdf"):
    return ExtractionResult(
        schema_version="1.0",
        document_id=document_id,
        filename=filename,
        title="Guide fictif",
        mime_type="application/pdf" if filename.endswith(".pdf") else "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        status=status,
        warnings=warnings or [],
        segments=segments,
    )


def _segment(index, text, *, kind="paragraph", page=1, section="Admission", rows=None):
    return ExtractionSegment(
        page_number=page,
        section=section,
        block_index=index,
        block_type=kind,
        text=text,
        table_rows=rows,
    )


def test_actual_sa44_docx_result_can_be_chunked_without_contract_changes():
    document = Document()
    document.add_heading("Admission", level=1)
    document.add_paragraph("Texte fictif transmis depuis l'extracteur SA-44.")
    stream = BytesIO()
    document.save(stream)

    extraction = extract_document(
        stream.getvalue(),
        filename="guide-fictif.docx",
        document_id="sa44-doc-1",
    )
    result = chunk_extraction(extraction)

    assert result.source_status == "complete"
    assert result.document_id == "sa44-doc-1"
    assert [chunk.block_type for chunk in result.chunks] == ["heading", "paragraph"]
    assert result.chunks[1].section == "Admission"
    assert result.chunks[1].page_number is None
    assert result.chunks[1].metadata.source_block_indices == [1]


def test_short_paragraphs_are_kept_and_adjacent_same_section_text_is_grouped():
    result = chunk_extraction(
        _extraction(
            [
                _segment(0, "Le dossier est requis."),
                _segment(1, "الترشح مفتوح للطلبة."),
            ]
        )
    )

    assert len(result.chunks) == 1
    chunk = result.chunks[0]
    assert "Le dossier est requis." in chunk.text
    assert "الترشح مفتوح للطلبة." in chunk.text
    assert chunk.metadata.source_block_indices == [0, 1]
    assert chunk.section == "Admission"


def test_long_paragraph_splits_near_boundaries_with_configured_overlap():
    long_text = ("Phrase française complète. كلمة عربية واضحة. " * 70).strip()
    result = chunk_extraction(
        _extraction([_segment(0, long_text)]),
        ChunkingConfig(target_chars=240, overlap_chars=30),
    )

    assert len(result.chunks) > 2
    assert all(len(chunk.text) <= 240 for chunk in result.chunks)
    assert all(chunk.text and chunk.metadata.source_block_indices == [0] for chunk in result.chunks)
    assert any(chunk.metadata.overlap_chars > 0 for chunk in result.chunks[1:])
    for previous, current in zip(result.chunks, result.chunks[1:]):
        assert current.metadata.paragraph_group_char_start < previous.metadata.paragraph_group_char_end


def test_sections_and_heading_boundaries_are_preserved():
    result = chunk_extraction(
        _extraction(
            [
                _segment(0, "Admission", kind="heading", section="Admission"),
                _segment(1, "Conditions du premier passage."),
                _segment(2, "Frais", kind="heading", section="Frais"),
                _segment(3, "Montant de démonstration." , section="Frais"),
            ]
        )
    )

    assert [chunk.block_type for chunk in result.chunks] == ["heading", "paragraph", "heading", "paragraph"]
    assert [chunk.section for chunk in result.chunks] == ["Admission", "Admission", "Frais", "Frais"]
    assert result.chunks[0].metadata.source_block_indices == [0]
    assert result.chunks[1].metadata.source_block_indices == [1]


def test_page_metadata_tracks_pdf_spans_and_docx_unknown_pages():
    pdf = chunk_extraction(
        _extraction(
            [
                _segment(0, "Page une." , page=1),
                _segment(1, "Page deux." , page=2),
            ]
        )
    )
    docx = chunk_extraction(
        _extraction(
            [_segment(0, "Paragraphe Word.", page=None)],
            filename="demo.docx",
        )
    )

    assert len(pdf.chunks) == 1
    assert pdf.chunks[0].page_number is None
    assert pdf.chunks[0].metadata.source_page_numbers == [1, 2]
    assert pdf.chunks[0].metadata.source_page_start == 1
    assert pdf.chunks[0].metadata.source_page_end == 2
    assert docx.chunks[0].page_number is None
    assert docx.chunks[0].metadata.source_page_numbers == []


def test_table_rows_cells_and_row_boundaries_are_preserved():
    rows = [["CODE", "VALEUR"], ["IIT-01", "Informatique"], ["ISB-01", "Gestion"]]
    result = chunk_extraction(
        _extraction([_segment(0, "CODE | VALEUR\nIIT-01 | Informatique\nISB-01 | Gestion", kind="table", rows=rows)])
    )

    assert len(result.chunks) == 1
    assert result.chunks[0].block_type == "table"
    assert result.chunks[0].metadata.table_rows == rows
    assert "IIT-01 | Informatique" in result.chunks[0].text
    assert result.chunks[0].metadata.table_row_start == 0
    assert result.chunks[0].metadata.table_row_end == 3


def test_oversized_table_row_remains_intact_and_is_marked():
    row = ["LONG", "x" * 50]
    result = chunk_extraction(
        _extraction([_segment(0, "LONG | " + "x" * 50, kind="table", rows=[row])]),
        ChunkingConfig(target_chars=20, overlap_chars=2),
    )

    assert len(result.chunks) == 1
    assert result.chunks[0].metadata.table_rows == [row]
    assert result.chunks[0].metadata.oversized_table_row is True
    assert len(result.chunks[0].text) > 20


def test_empty_segments_are_ignored_without_losing_nonempty_text():
    result = chunk_extraction(
        _extraction([_segment(0, "  \n "), _segment(9, "À conserver.")])
    )

    assert len(result.chunks) == 1
    assert result.chunks[0].text == "À conserver."
    assert result.chunks[0].metadata.source_block_indices == [9]


def test_partial_documents_keep_status_warnings_and_available_chunks():
    result = chunk_extraction(
        _extraction(
            [_segment(0, "Texte lisible." )],
            status="partial",
            warnings=["Une page est illisible."],
        )
    )

    assert result.source_status == "partial"
    assert result.source_warnings == ["Une page est illisible."]
    assert result.chunks[0].metadata.extraction_status == "partial"
    assert result.chunks[0].metadata.extraction_warnings == result.source_warnings


def test_invalid_documents_produce_no_chunks_and_preserve_reason():
    result = chunk_extraction(
        _extraction([], status="invalid", warnings=["Fichier invalide."])
    )

    assert result.source_status == "invalid"
    assert result.chunks == []
    assert result.source_warnings == ["Fichier invalide."]


def test_french_arabic_and_mixed_content_is_preserved():
    source = "Admission en Tunisie — القبول في تونس — critères et الوثائق"
    result = chunk_extraction(_extraction([_segment(0, source)]))

    assert result.chunks[0].text == source


def test_chunk_ids_are_deterministic_and_change_with_content_or_chunker_version():
    source = _extraction([_segment(0, "Identifiant stable.")])
    first = chunk_extraction(source)
    repeated = chunk_extraction(source.model_copy(deep=True))
    changed_content = chunk_extraction(_extraction([_segment(0, "Contenu modifié.")]))
    changed_version = chunk_extraction(
        source,
        ChunkingConfig(chunker_version="2"),
    )

    assert first.chunks[0].chunk_id == repeated.chunks[0].chunk_id
    assert first.chunks[0].chunk_id != changed_content.chunks[0].chunk_id
    assert first.chunks[0].chunk_id != changed_version.chunks[0].chunk_id


def test_chunk_ids_do_not_collide_between_document_ids():
    first = chunk_extraction(_extraction([_segment(0, "Même contenu.")], document_id="doc-A"))
    second = chunk_extraction(_extraction([_segment(0, "Même contenu.")], document_id="doc-B"))

    assert first.chunks[0].chunk_id != second.chunks[0].chunk_id


def test_chunk_ids_can_disambiguate_documents_without_sa44_document_id():
    extraction = _extraction(
        [_segment(0, "Même contenu.")],
        document_id=None,
        filename="same-name.pdf",
    )
    first = chunk_extraction(extraction, source_key="stored-object-A")
    second = chunk_extraction(extraction, source_key="stored-object-B")

    assert first.chunks[0].chunk_id != second.chunks[0].chunk_id
    assert first.source_key == "stored-object-A"
    assert first.chunks[0].metadata.source_key == "stored-object-A"


def test_chunking_configuration_rejects_overlap_equal_to_or_larger_than_target():
    import pytest

    with pytest.raises(ValueError, match="smaller"):
        ChunkingConfig(target_chars=10, overlap_chars=10)
