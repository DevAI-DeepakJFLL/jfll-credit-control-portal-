"""
Credit Appraisal Bureau Parser Facade.
Delegates to modular bureau parsers via an ordered single-pass registry.
"""
from typing import Any, Dict

from backend.app.core.parsers import (
    format_inr as _format_inr,
    load_pdf_document,
    normalize_date as _normalize_date,
)
from backend.app.automations.credit_appraisal.parsers import (
    BUREAU_PARSERS,
    calculate_epfo_delay as _calculate_epfo_delay,
    detect_bureau_format,
    extract_birl_court_cases as _extract_birl_court_cases,
    extract_bureau_pdf,
    generate_kyc_checklist as _generate_kyc_checklist,
    parse_crif_bir_doc,
    parse_crif_birl_doc,
    parse_crif_skyminder_doc,
    parse_rubix_doc,
)


def parse_rubix_pdf(pdf_path: str) -> Dict[str, Any]:
    """Parses a Rubix Business Check PDF in a single read pass."""
    return parse_rubix_doc(load_pdf_document(pdf_path))


def parse_crif_bir_pdf(pdf_path: str) -> Dict[str, Any]:
    """Parses a CRIF Business Information Report (BIR) PDF in a single read pass."""
    return parse_crif_bir_doc(load_pdf_document(pdf_path))


def parse_crif_birl_pdf(pdf_path: str) -> Dict[str, Any]:
    """Parses a CRIF Business Information Report Limited (BIRL) PDF in a single read pass."""
    return parse_crif_birl_doc(load_pdf_document(pdf_path))


def parse_crif_skyminder_pdf(pdf_path: str) -> Dict[str, Any]:
    """Parses a CRIF Global SkyMinder PDF in a single read pass."""
    return parse_crif_skyminder_doc(load_pdf_document(pdf_path))


__all__ = [
    "BUREAU_PARSERS",
    "detect_bureau_format",
    "extract_bureau_pdf",
    "parse_rubix_pdf",
    "parse_crif_bir_pdf",
    "parse_crif_birl_pdf",
    "parse_crif_skyminder_pdf",
    "_normalize_date",
    "_format_inr",
    "_generate_kyc_checklist",
    "_calculate_epfo_delay",
    "_extract_birl_court_cases",
]
