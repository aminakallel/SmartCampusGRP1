"""Public entry point for extracting text from local PDF/DOCX files or bytes."""

from mimetypes import guess_type
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO

from app.documents.extraction.docx import extract_docx
from app.documents.extraction.models import EXTRACTION_SCHEMA_VERSION, ExtractionResult
from app.documents.extraction.pdf import extract_pdf

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_SUPPORTED_SUFFIXES = {".pdf": PDF_MIME, ".docx": DOCX_MIME}
_SUPPORTED_MIMES = {PDF_MIME, DOCX_MIME}


def _basename(value: str | Path | None) -> str:
    if value is None:
        return "document"
    posix_name = PurePosixPath(str(value)).name
    name = PureWindowsPath(posix_name).name
    return name or "document"


def _result(
    *,
    filename: str,
    title: str | None,
    mime_type: str,
    status: str,
    warnings: list[str],
    segments=None,
    document_id=None,
) -> ExtractionResult:
    return ExtractionResult(
        schema_version=EXTRACTION_SCHEMA_VERSION,
        document_id=str(document_id) if document_id is not None else None,
        filename=filename,
        title=title,
        mime_type=mime_type,
        status=status,
        warnings=list(dict.fromkeys(warnings)),
        segments=segments or [],
    )


def _invalid(filename: str, mime_type: str, message: str, *, title=None, document_id=None):
    return _result(
        filename=filename,
        title=title,
        mime_type=mime_type,
        status="invalid",
        warnings=[message],
        document_id=document_id,
    )


def _read_source(source: bytes | bytearray | memoryview | str | Path):
    if isinstance(source, (str, Path)):
        path = Path(source)
        return path.read_bytes(), path.name
    if isinstance(source, (bytes, bytearray, memoryview)):
        return bytes(source), None
    raise TypeError("unsupported source type")


def extract_document(
    source: bytes | bytearray | memoryview | str | Path,
    *,
    filename: str | None = None,
    mime_type: str | None = None,
    document_id: str | None = None,
    title: str | None = None,
) -> ExtractionResult:
    """Extract readable PDF/DOCX text without storing it or connecting to a DB.

    ``source`` may be a local filesystem path or file bytes. For bytes, provide a
    supported filename or MIME type so the parser can select the correct format.
    Parser exceptions are converted to generic warnings rather than exposing
    local paths or implementation details.
    """
    source_name = _basename(filename if filename is not None else source if isinstance(source, (str, Path)) else None)
    supplied_mime = (mime_type or "").split(";", 1)[0].strip().lower() or None
    try:
        data, path_name = _read_source(source)
    except (OSError, TypeError, ValueError):
        inferred = supplied_mime or guess_type(source_name)[0] or "application/octet-stream"
        return _invalid(
            source_name,
            inferred,
            "The source file could not be read.",
            title=title,
            document_id=document_id,
        )

    if filename is None and path_name:
        source_name = _basename(path_name)
    suffix = Path(source_name).suffix.lower()
    suffix_mime = _SUPPORTED_SUFFIXES.get(suffix)
    if not source_name or source_name == "document":
        if supplied_mime == PDF_MIME:
            source_name = "document.pdf"
            suffix_mime = PDF_MIME
        elif supplied_mime == DOCX_MIME:
            source_name = "document.docx"
            suffix_mime = DOCX_MIME

    effective_mime = supplied_mime or suffix_mime or guess_type(source_name)[0] or "application/octet-stream"
    if (
        effective_mime not in _SUPPORTED_MIMES
        or (suffix_mime is not None and suffix_mime != effective_mime)
        or (suffix and suffix_mime is None)
    ):
        return _invalid(
            source_name,
            effective_mime,
            "The file type is unsupported or conflicts with its filename.",
            title=title,
            document_id=document_id,
        )
    if not data:
        return _invalid(source_name, effective_mime, "The source file is empty.", title=title, document_id=document_id)

    if effective_mime == PDF_MIME:
        if not data.startswith(b"%PDF-"):
            return _invalid(source_name, effective_mime, "The file is not a valid PDF.", title=title, document_id=document_id)
        extractor = extract_pdf
    else:
        if not data.startswith(b"PK\x03\x04"):
            return _invalid(source_name, effective_mime, "The file is not a valid DOCX document.", title=title, document_id=document_id)
        extractor = extract_docx

    try:
        segments, warnings, extracted_title, partial = extractor(data)
    except Exception:
        return _invalid(
            source_name,
            effective_mime,
            "The document is malformed or could not be parsed.",
            title=title,
            document_id=document_id,
        )

    resolved_title = title.strip() if isinstance(title, str) and title.strip() else extracted_title
    if not resolved_title:
        resolved_title = next(
            (segment.text for segment in segments if segment.block_type == "heading"),
            Path(source_name).stem or None,
        )
    status = "partial" if partial or not segments else "complete"
    return _result(
        filename=source_name,
        title=resolved_title,
        mime_type=effective_mime,
        status=status,
        warnings=warnings,
        segments=segments,
        document_id=document_id,
    )