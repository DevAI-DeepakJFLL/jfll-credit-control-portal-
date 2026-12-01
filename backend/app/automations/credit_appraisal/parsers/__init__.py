"""Ordered credit bureau parser registry and single-pass dispatch helpers."""
from typing import Any, Callable, Dict, Tuple

from backend.app.core.parsers import PdfDocument, load_pdf_document
from backend.app.automations.credit_appraisal.parsers.crif_bir import (
    is_crif_bir,
    parse_crif_bir_doc,
)
from backend.app.automations.credit_appraisal.parsers.crif_birl import (
    calculate_epfo_delay,
    extract_birl_court_cases,
    is_crif_birl,
    parse_crif_birl_doc,
)
from backend.app.automations.credit_appraisal.parsers.crif_skyminder import (
    is_crif_skyminder,
    parse_crif_skyminder_doc,
)
from backend.app.automations.credit_appraisal.parsers.rubix import (
    is_rubix,
    parse_rubix_doc,
)
from backend.app.automations.credit_appraisal.parsers.shared import (
    build_appraisal_payload,
    generate_kyc_checklist,
    normalize_company_type,
)

BureauMatcher = Callable[[PdfDocument], bool]
BureauParser = Callable[[PdfDocument], Dict[str, Any]]

# Order matters: SkyMinder contains "CRIF" text, so it must precede generic CRIF_BIR fallback.
BUREAU_PARSERS: Tuple[Tuple[str, BureauMatcher, BureauParser], ...] = (
    ("RUBIX", is_rubix, parse_rubix_doc),
    ("CRIF_SKYMINDER", is_crif_skyminder, parse_crif_skyminder_doc),
    ("CRIF_BIRL", is_crif_birl, parse_crif_birl_doc),
    ("CRIF_BIR", is_crif_bir, parse_crif_bir_doc),
)


def match_bureau_parser(doc: PdfDocument) -> Tuple[str, BureauParser]:
    """Matches a PdfDocument against the ordered bureau parser registry."""
    for format_code, match_fn, parse_fn in BUREAU_PARSERS:
        if match_fn(doc):
            return format_code, parse_fn
    return "RUBIX", parse_rubix_doc


def detect_bureau_format(pdf_path: str) -> str:
    """Detects the bureau format code for a PDF file in a single read pass."""
    doc = load_pdf_document(pdf_path)
    format_code, _ = match_bureau_parser(doc)
    return format_code


def extract_bureau_pdf(pdf_path: str) -> Dict[str, Any]:
    """Loads the PDF once, detects its bureau format, and runs the matched parser."""
    doc = load_pdf_document(pdf_path)
    _, parse_fn = match_bureau_parser(doc)
    return parse_fn(doc)


__all__ = [
    "BUREAU_PARSERS",
    "build_appraisal_payload",
    "calculate_epfo_delay",
    "detect_bureau_format",
    "extract_birl_court_cases",
    "extract_bureau_pdf",
    "generate_kyc_checklist",
    "is_crif_bir",
    "is_crif_birl",
    "is_crif_skyminder",
    "is_rubix",
    "match_bureau_parser",
    "normalize_company_type",
    "parse_crif_bir_doc",
    "parse_crif_birl_doc",
    "parse_crif_skyminder_doc",
    "parse_rubix_doc",
]
