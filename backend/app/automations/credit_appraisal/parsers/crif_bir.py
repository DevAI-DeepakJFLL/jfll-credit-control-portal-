"""CRIF Solutions standard Business Information Report (BIR) parser."""
import re
from typing import Any, Dict

from backend.app.core.parsers import PdfDocument, normalize_date
from backend.app.automations.credit_appraisal.parsers.shared import (
    build_appraisal_payload,
    extract_legal_form,
    generate_kyc_checklist,
    normalize_company_type,
)


def is_crif_bir(doc: PdfDocument) -> bool:
    """Returns True when the PDF head pages match CRIF BIR markers."""
    head = "\n".join(doc.pages_text[:3])
    if "Business Information Report" in head and (
        "CRIF SOLUTIONS" in head or "CRIF Solutions" in head
    ):
        return True
    return "CRIF" in head.upper()


def parse_crif_bir_doc(doc: PdfDocument) -> Dict[str, Any]:
    """Parses a pre-loaded CRIF Business Information Report (BIR) PdfDocument."""
    pages_text = doc.pages_text
    full_text = doc.full_text

    customer_name = ""
    if pages_text:
        m_name = re.search(
            r"Business Information Report\s*\n\s*([A-Z0-9\s,\.\(\)&-]+?)\s*\n",
            pages_text[0],
        )
        if m_name:
            customer_name = m_name.group(1).strip()
    if not customer_name:
        m_name = re.search(
            r"Company\s*name\s+([A-Z0-9\s,\.\(\)&-]+?)(?:Address|GSTIN|\n)",
            full_text,
            re.IGNORECASE,
        )
        if m_name:
            customer_name = m_name.group(1).strip()
    customer_name = customer_name.upper()

    raw_form = extract_legal_form(
        pages_text,
        full_text,
        label_pattern=r"Legal Form",
        stop_pattern=r"GST Status|IEC Code|PAN\b|Year of Establishment",
    )
    type_of_company = normalize_company_type(raw_form) if raw_form else "Proprietorship"

    date_of_incorporation = ""
    m_year = re.search(r"Year of Establishment\s+(\d{4})", full_text, re.IGNORECASE)
    if m_year:
        date_of_incorporation = m_year.group(1).strip()
    else:
        m_date = re.search(
            r"Date of (?:Incorporation|Registration)\s+([0-9]{2}-[A-Za-z]{3}-[0-9]{4})",
            full_text,
            re.IGNORECASE,
        )
        if m_date:
            date_of_incorporation = normalize_date(m_date.group(1))

    search_addr_text = pages_text[1] if len(pages_text) > 1 else full_text
    registered_address = ""
    m_addr = re.search(
        r"Registered Address\s+(.*?)(?:Operating Address|\n\s*Operating|Website|\n\s*Website)",
        search_addr_text,
        re.DOTALL | re.IGNORECASE,
    )
    if m_addr:
        registered_address = " ".join(m_addr.group(1).split())
    elif len(pages_text) > 1:
        m_addr = re.search(
            r"Registered Address\s+(.*?)(?:Operating Address|Website|\n)",
            full_text,
            re.DOTALL | re.IGNORECASE,
        )
        if m_addr:
            registered_address = " ".join(m_addr.group(1).split())

    other_address = "N/A"
    m_op = re.search(
        r"Operating Address\s+(.*?)(?:Website|\n\s*Website|Email|\n\s*Email)",
        search_addr_text,
        re.DOTALL | re.IGNORECASE,
    )
    if not m_op and len(pages_text) > 1:
        m_op = re.search(
            r"Operating Address\s+(.*?)(?:Website|Email|\n\s*Website)",
            full_text,
            re.DOTALL | re.IGNORECASE,
        )
    if m_op:
        op_cleaned = " ".join(m_op.group(1).split())
        if op_cleaned and op_cleaned.upper() not in ("N/A", "-", "NA"):
            other_address = op_cleaned

    nature_of_business = ""
    if len(pages_text) > 1:
        m_nob = re.search(
            r"Fax\s+(?:N/A|[^\n]+)\s*\n\s*(.*?)\s*\n\s*(?:GOOGLE MAP|GLOBAL DUE DILIGENCE|\Z)",
            pages_text[1],
            re.DOTALL | re.IGNORECASE,
        )
        if m_nob:
            nature_of_business = " ".join(m_nob.group(1).split())
    if not nature_of_business:
        m_nob_gen = re.search(
            r"([A-Z][a-zA-Z0-9\s,\.\(\)&-]+?(?:is a partnership firm|is a private limited company|engaged as|operates as)[^\n]+)",
            full_text,
        )
        if m_nob_gen:
            nature_of_business = " ".join(m_nob_gen.group(1).split())

    risk_score = 0
    risk_grade = "Normal"
    m_score = re.search(r"Score\s+(\d+)\s*/\s*(\d+)", full_text)
    if m_score:
        risk_score = int(m_score.group(1))
    m_grade = re.search(r"Score index\s+([A-Za-z]+)", full_text, re.IGNORECASE)
    if m_grade:
        risk_grade = m_grade.group(1).strip()

    risk_description = f"Score: {risk_score}/99 ({risk_grade} Index)"

    kyc_docs = generate_kyc_checklist(type_of_company, 0, bureau="CRIF")

    return build_appraisal_payload(
        customer_name=customer_name,
        nature_of_business=nature_of_business,
        type_of_company=type_of_company,
        date_of_incorporation=date_of_incorporation,
        registered_address=registered_address,
        other_address=other_address,
        risk_score=risk_score,
        risk_grade=risk_grade,
        risk_description=risk_description,
        bureau_source="CRIF Solutions (BIR)",
        kyc_documents=kyc_docs,
    )
