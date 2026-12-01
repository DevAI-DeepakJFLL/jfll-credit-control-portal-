"""
Centralized PDF Parsing Library.
Shared across all Credit Control CRM automations for fast, reliable document extraction.
"""
import io
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Union
import pypdf
from backend.app.core.parsers.common import clean_text


class PdfExtractionError(ValueError):
    """Raised when a PDF is corrupted, encrypted, or has no extractable text."""


@dataclass
class PdfDocument:
    """Single-pass extracted PDF document with lazy per-page layout fallback."""

    pages_text: List[str]
    full_text: str
    metadata: Dict[str, str]
    _reader: Optional[pypdf.PdfReader] = field(default=None, repr=False, compare=False)
    _layout_cache: Dict[int, str] = field(default_factory=dict, repr=False, compare=False)

    def page_layout_text(self, page_index: int) -> str:
        """Lazily extracts layout-mode text for a single page; returns '' if out of bounds."""
        if self._reader is None or page_index < 0 or page_index >= len(self._reader.pages):
            return ""
        if page_index not in self._layout_cache:
            try:
                raw = self._reader.pages[page_index].extract_text(extraction_mode="layout") or ""
            except pypdf.errors.PdfReadError as exc:
                raise PdfExtractionError(f"Failed to read PDF layout on page {page_index}: {exc}") from exc
            self._layout_cache[page_index] = raw
        return self._layout_cache[page_index]


def load_pdf_document(source: Union[str, bytes, io.BytesIO]) -> PdfDocument:
    """
    Opens and extracts a PDF once using plain extraction mode, validating boundary conditions
    (corrupt streams, password encryption, and scanned/empty documents).
    """
    stream: Union[str, io.BytesIO] = io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else source
    try:
        reader = pypdf.PdfReader(stream)
        if reader.is_encrypted:
            try:
                decrypt_status = reader.decrypt("")
            except Exception as exc:
                raise PdfExtractionError("PDF is password-protected or encrypted.") from exc
            if not decrypt_status:
                raise PdfExtractionError("PDF is password-protected or encrypted.")

        metadata = {str(k): str(v) for k, v in (reader.metadata or {}).items() if v is not None}
        pages_text = [clean_text(page.extract_text() or "") for page in reader.pages]
    except PdfExtractionError:
        raise
    except pypdf.errors.PdfReadError as exc:
        raise PdfExtractionError(f"Invalid or corrupted PDF: {exc}") from exc

    non_whitespace_len = sum(len("".join(page.split())) for page in pages_text)
    if non_whitespace_len < 20:
        raise PdfExtractionError("PDF contains no extractable text (scanned or empty document).")

    return PdfDocument(
        pages_text=pages_text,
        full_text="\n".join(pages_text),
        metadata=metadata,
        _reader=reader,
    )


def extract_pdf_pages_text(source: Union[str, bytes, io.BytesIO]) -> List[str]:
    """
    Extracts text page-by-page from a PDF file path or byte stream.
    Returns a list of cleaned strings, one per page.
    """
    return load_pdf_document(source).pages_text


def extract_full_pdf_text(source: Union[str, bytes, io.BytesIO]) -> str:
    """
    Extracts and concatenates all text across all pages of a PDF document.
    """
    return "\n\n".join(load_pdf_document(source).pages_text)
