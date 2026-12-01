"""Rubix Data Sciences Business Check PDF parser."""
import re
from typing import Any, Dict

from backend.app.core.parsers import PdfDocument, format_inr, normalize_date
from backend.app.automations.credit_appraisal.parsers.shared import (
    build_appraisal_payload,
    generate_kyc_checklist,
    normalize_company_type,
)


def is_rubix(doc: PdfDocument) -> bool:
    """Returns True when the PDF head pages match Rubix Business Check markers."""
    head = "\n".join(doc.pages_text[:3])
    return "Business Check" in head


def parse_rubix_doc(doc: PdfDocument) -> Dict[str, Any]:
    """Parses a pre-loaded Rubix Data Sciences Business Check PdfDocument."""
    pages_text = doc.pages_text
    full_text = doc.full_text

    customer_name = ""
    for page in pages_text[:3]:
        m = re.search(
            r"Business Check\s*\|\s*([A-Z0-9\s,\.\(\)-]+?)\s+\d{2}-[A-Za-z]{3}-\d{4}",
            page,
        )
        if m:
            customer_name = m.group(1).strip()
            break

    if not customer_name and pages_text:
        p1_lines = [line.strip() for line in pages_text[0].split("\n") if line.strip()]
        if len(p1_lines) >= 2 and p1_lines[0].lower() == "business check":
            customer_name = p1_lines[1]

    if not customer_name:
        m = re.search(
            r"Company Name\s+([A-Z0-9\s,\.\(\)-]+?)(?:Company Address|\n)",
            full_text,
            re.IGNORECASE,
        )
        if m:
            customer_name = m.group(1).strip()

    customer_name = customer_name.upper()

    nature_of_business = ""
    for page in pages_text[1:5]:
        m = re.search(
            r"About\s+[^\n]+\n(.*?)(?:Above Average Counterparty Risk|Average Counterparty Risk|High Counterparty Risk|Low Counterparty Risk|Risk metrics|\Z)",
            page,
            re.DOTALL | re.IGNORECASE,
        )
        if m:
            nob = m.group(1).strip()
            nob = re.sub(
                r"\s*(?:Above Average|Average|High|Low|Very High)\s+Counterparty\s+Risk.*",
                "",
                nob,
                flags=re.DOTALL | re.IGNORECASE,
            ).strip()
            nob = re.sub(r"\s*Risk metrics.*", "", nob, flags=re.DOTALL | re.IGNORECASE).strip()
            nob = " ".join(nob.split())
            if len(nob) > 20:
                nature_of_business = nob
                break

    type_of_company = "Proprietorship"
    m_class = re.search(
        r"Class of Company\s+([A-Za-z\s]+?)(?:Company Activity|NIC Code|\n)",
        full_text,
        re.IGNORECASE,
    )
    if m_class:
        type_of_company = normalize_company_type(m_class.group(1))

    date_of_incorporation = ""
    m_date = re.search(
        r"Date of (?:Incorporation|Registration)\s+([0-9]{2}-[A-Za-z]{3}-[0-9]{4})",
        full_text,
        re.IGNORECASE,
    )
    if m_date:
        date_of_incorporation = normalize_date(m_date.group(1))

    registered_address = ""
    m_addr = re.search(
        r"Company Address\s+(.*?)(?:Company City|Company State|Company Pincode)",
        full_text,
        re.DOTALL | re.IGNORECASE,
    )
    if m_addr:
        registered_address = " ".join(m_addr.group(1).strip().split())
    else:
        m_gst_addr = re.search(
            r"GST.*?Address\s+(.*?)(?:Taxpayer Type|Status Active)",
            full_text,
            re.DOTALL | re.IGNORECASE,
        )
        if m_gst_addr:
            registered_address = " ".join(m_gst_addr.group(1).strip().split())

    rubix_credit_limit_lakhs = 0.0
    crif_credit_limit = "₹ 0.00"
    recommended_credit_days = 30

    m_limit = re.search(r"\(in lakhs\)\s*₹?\s*([\d\.]+)", full_text)
    if m_limit:
        try:
            rubix_credit_limit_lakhs = float(m_limit.group(1))
            val_rupees = int(round(rubix_credit_limit_lakhs * 100000))
            crif_credit_limit = format_inr(val_rupees)
        except (ValueError, TypeError):
            rubix_credit_limit_lakhs = 0.0

    m_days = re.search(r"Period \(in days\)\s*(\d+)", full_text)
    if m_days:
        try:
            recommended_credit_days = int(m_days.group(1))
        except (ValueError, TypeError):
            recommended_credit_days = 30

    risk_score = 0
    risk_grade = "Rx5"
    risk_description = "Above Average Counterparty Risk"

    m_score = re.search(r"Risk score\s+(\d+)", full_text, re.IGNORECASE)
    if m_score:
        risk_score = int(m_score.group(1))

    m_grade = re.search(r"Risk grade\s+(Rx\d)", full_text, re.IGNORECASE)
    if m_grade:
        risk_grade = m_grade.group(1)

    m_desc = re.search(
        r"Description\s+([A-Za-z\s]+?Counterparty Risk)",
        full_text,
        re.IGNORECASE,
    )
    if m_desc:
        risk_description = m_desc.group(1).strip()

    gst_delay_days = 0
    m_gst_d = re.search(
        r"GST.*?Current delay\s*(?:days|\(In Days\))\s*(\d+)",
        full_text,
        re.IGNORECASE | re.DOTALL,
    )
    if not m_gst_d:
        m_gst_d = re.search(
            r"GST Current Delay\s*\(In Days\)\s*(\d+)",
            full_text,
            re.IGNORECASE,
        )
    if m_gst_d:
        gst_delay_days = int(m_gst_d.group(1))

    pf_delay_days = 0
    m_pf_d = re.search(
        r"PF compliance.*?Current delay days\s*(\d+)",
        full_text,
        re.IGNORECASE | re.DOTALL,
    )
    if not m_pf_d:
        m_pf_d = re.search(
            r"PF Current Delay\s*\(In Days\)\s*(\d+)",
            full_text,
            re.IGNORECASE,
        )
    if m_pf_d:
        pf_delay_days = int(m_pf_d.group(1))

    court_cases_count = 0
    m_court = re.search(r"High Court\s+(\d+)", full_text)
    if m_court:
        court_cases_count = int(m_court.group(1))

    external_rating = "Not Found"
    m_ext = re.search(r"CRISIL\s+([A-Za-z0-9+-]+)", full_text)
    if m_ext and m_ext.group(1).lower() != "not":
        external_rating = f"CRISIL {m_ext.group(1)}"

    kyc_docs = generate_kyc_checklist(type_of_company, gst_delay_days, bureau="Rubix")

    return build_appraisal_payload(
        customer_name=customer_name,
        nature_of_business=nature_of_business,
        type_of_company=type_of_company,
        date_of_incorporation=date_of_incorporation,
        registered_address=registered_address,
        rubix_credit_limit_lakhs=rubix_credit_limit_lakhs,
        crif_credit_limit=crif_credit_limit,
        recommended_credit_days=recommended_credit_days,
        risk_score=risk_score,
        risk_grade=risk_grade,
        risk_description=risk_description,
        gst_delay_days=gst_delay_days,
        pf_delay_days=pf_delay_days,
        court_cases_count=court_cases_count,
        external_rating=external_rating,
        bureau_source="Rubix Data Sciences",
        kyc_documents=kyc_docs,
    )
