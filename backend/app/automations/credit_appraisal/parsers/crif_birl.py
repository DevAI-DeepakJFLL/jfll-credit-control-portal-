"""CRIF Solutions Corporate Limited Business Information Report (BIRL) parser."""
import re
from datetime import date
from typing import Any, Dict

from backend.app.core.parsers import PdfDocument, format_inr, normalize_date
from backend.app.core.parsers.common import MONTHS_MAP as _MONTHS
from backend.app.automations.credit_appraisal.parsers.shared import (
    build_appraisal_payload,
    extract_legal_form,
    generate_kyc_checklist,
    normalize_company_type,
)

RE_EPFO = re.compile(r"\d{10,15}\s+(\d{1,2}-[A-Za-z]{3}-\d{2,4})\s+[\d\.]+\s+([A-Za-z]{3}-\d{2,4})")
RE_COURT_VS = re.compile(r"vs\s*\.\s*([A-Z0-9\s,\.\(\)&-]+?)\s+(?:Pending|Active)", re.IGNORECASE)
RE_COURT_PENDING = re.compile(r"\b(?:Pending|Active)\b", re.IGNORECASE)
RE_COURT_LEGAL_HISTORY = re.compile(r"LEGAL HISTORY\s*(.*?)(?:ANNEXURE|END OF REPORT|\Z)", re.DOTALL)


def calculate_epfo_delay(epfo_text: str) -> int:
    """Computes delay in days for the latest EPFO contribution (due 15th of next month)."""
    m = RE_EPFO.search(epfo_text)
    if not m:
        return 0
    credit_date_str = m.group(1)
    wage_month_str = m.group(2)
    w_parts = wage_month_str.split("-")
    if len(w_parts) != 2:
        return 0
    w_mon = w_parts[0].lower()
    w_year = int(w_parts[1])
    if w_year < 100:
        w_year += 2000
    month_num = int(_MONTHS.get(w_mon, "0"))
    if month_num == 0:
        return 0
    if month_num == 12:
        due_month = 1
        due_year = w_year + 1
    else:
        due_month = month_num + 1
        due_year = w_year
    due_date = date(due_year, due_month, 15)

    c_parts = credit_date_str.split("-")
    if len(c_parts) != 3:
        return 0
    c_day = int(c_parts[0])
    c_mon = int(_MONTHS.get(c_parts[1].lower(), "0"))
    c_year = int(c_parts[2])
    if c_year < 100:
        c_year += 2000
    if c_mon == 0:
        return 0
    credit_date = date(c_year, c_mon, c_day)
    return max(0, (credit_date - due_date).days)


def extract_birl_court_cases(text: str) -> int:
    """Extracts active or pending court cases from CRIF BIRL Legal History section."""
    m_lh = RE_COURT_LEGAL_HISTORY.search(text)
    if not m_lh:
        return 0
    lh_text = m_lh.group(1)
    if "no results found" in lh_text.lower() or "no match found" in lh_text.lower():
        return 0
    case_matches = RE_COURT_VS.findall(lh_text)
    if case_matches:
        unique_defendants = set(" ".join(m.split()) for m in case_matches)
        return len(unique_defendants)
    pending_matches = RE_COURT_PENDING.findall(lh_text)
    return len(pending_matches)


def is_crif_birl(doc: PdfDocument) -> bool:
    """Returns True when the PDF head pages match CRIF BIRL markers."""
    head = "\n".join(doc.pages_text[:3])
    return "ABOUT COMPANY" in head and any(
        key in head for key in ("BIR Report", "CS/BIL", "Unable\nTo\nRate", "Credit Limit (INR Cr)")
    )


def parse_crif_birl_doc(doc: PdfDocument) -> Dict[str, Any]:
    """Parses a pre-loaded CRIF BIRL PdfDocument."""
    pages_text = doc.pages_text
    full_text = doc.full_text

    customer_name = ""
    if pages_text:
        m_name = re.search(
            r"KEY OBSERVATIONS\s*\n\s*([A-Z0-9\s,\.\(\)&-]+?)\s*\n\s*Report Type",
            pages_text[0],
        )
        if m_name:
            customer_name = m_name.group(1).strip()
    if not customer_name:
        m_name = re.search(
            r"BIR Report\s*\n\s*([A-Z0-9\s,\.\(\)&-]+?)\s*\n\s*Requested on:",
            full_text,
        )
        if m_name:
            customer_name = m_name.group(1).strip()
    customer_name = customer_name.upper()

    raw_form = extract_legal_form(
        pages_text,
        full_text,
        label_pattern=r"Legal Form\(s\)",
        stop_pattern=r"Registration\(s\)|Registration\b|Company Status",
    )
    type_of_company = normalize_company_type(raw_form) if raw_form else "PRIVATE LIMITED"

    date_of_incorporation = ""
    m_date = re.search(r"Incorporation Date\s+([0-9]{2}-[A-Za-z]{3}-[0-9]{4})", full_text)
    if m_date:
        date_of_incorporation = normalize_date(m_date.group(1))

    search_p2 = pages_text[1] if len(pages_text) > 1 else full_text
    registered_address = ""
    m_addr = re.search(
        r"Registered Address\s+(.*?)(?:Operating Address|\n\s*Operating)",
        search_p2,
        re.DOTALL,
    )
    if not m_addr and len(pages_text) > 1:
        m_addr = re.search(
            r"Registered Address\s+(.*?)(?:Operating Address|\n\s*Operating)",
            full_text,
            re.DOTALL,
        )
    if m_addr:
        registered_address = " ".join(m_addr.group(1).split())

    other_address = "N/A"
    m_op = re.search(
        r"Operating Address\s+(.*?)(?:Telephone Number\(s\)|Email\(s\)|Website\(s\)|\n\s*Telephone)",
        search_p2,
        re.DOTALL,
    )
    if not m_op and len(pages_text) > 1:
        m_op = re.search(
            r"Operating Address\s+(.*?)(?:Telephone Number\(s\)|Email\(s\)|Website\(s\)|\n\s*Telephone)",
            full_text,
            re.DOTALL,
        )
    if m_op:
        op_cleaned = " ".join(m_op.group(1).split())
        if op_cleaned and op_cleaned.upper() not in ("N/A", "-", "NA"):
            other_address = op_cleaned

    nature_of_business = ""
    m_nob = re.search(
        r"INDUSTRY AND SEGMENT\(S\)\s*(.*?)\s*Registered Address",
        search_p2,
        re.DOTALL,
    )
    if not m_nob and len(pages_text) > 1:
        m_nob = re.search(
            r"INDUSTRY AND SEGMENT\(S\)\s*(.*?)\s*Registered Address",
            full_text,
            re.DOTALL,
        )
    if m_nob:
        nob = " ".join(m_nob.group(1).split())
        nob = re.sub(r"\binterna\s*onal\b", "international", nob)
        nob = re.sub(r"\blogis\s*cs\b", "logistics", nob)
        nature_of_business = nob

    risk_score = 80
    risk_grade = "Rating 4/5"
    m_rat = re.search(r"Rating\s*(\d+)\s*/\s*(\d+)", full_text)
    if m_rat:
        num = int(m_rat.group(1))
        den = int(m_rat.group(2))
        risk_score = int(round((num / den) * 100))
        risk_grade = f"Rating {num}/{den}"

    risk_index = "Low Risk"
    m_idx = re.search(r"Risk Index\s+([A-Za-z\s]+?)(?:Credit Limit|\n)", full_text)
    if m_idx:
        risk_index = m_idx.group(1).strip()

    trend_summary = "activity increase"
    m_trend = re.search(r"Business Trend\s+(.*?)(?:Please refer|\n\s*\*)", full_text, re.DOTALL)
    if m_trend:
        tr_text = m_trend.group(1).lower()
        if "increase in activities" in tr_text or "activity increase" in tr_text:
            trend_summary = "activity increase"
        elif "decrease in activities" in tr_text or "activity decrease" in tr_text:
            trend_summary = "activity decrease"
        elif "stable" in tr_text:
            trend_summary = "stable"

    risk_description = f"{risk_grade}, {risk_index} (Business trend: {trend_summary})"

    crif_credit_limit = "₹ 0.00"
    rubix_credit_limit_lakhs = 0.0
    m_lim = re.search(r"Credit Limit \(INR Cr\)\s*([\d\.]+)", full_text)
    if m_lim:
        try:
            cr_val = float(m_lim.group(1))
            val_rupees = int(round(cr_val * 10000000))
            crif_credit_limit = format_inr(val_rupees)
            rubix_credit_limit_lakhs = round(cr_val * 100, 2)
        except (ValueError, TypeError):
            pass

    court_cases_count = extract_birl_court_cases(full_text)

    pf_delay_days = 0
    epfo_idx = full_text.find("ANNEXURE - ESTABLISHMENTS REGISTERED UNDER EPFO")
    if epfo_idx != -1:
        epfo_section = full_text[epfo_idx : epfo_idx + 3000]
        pf_delay_days = calculate_epfo_delay(epfo_section)

    kyc_docs = generate_kyc_checklist(type_of_company, 0, bureau="CRIF")

    return build_appraisal_payload(
        customer_name=customer_name,
        nature_of_business=nature_of_business,
        type_of_company=type_of_company,
        date_of_incorporation=date_of_incorporation,
        registered_address=registered_address,
        other_address=other_address,
        rubix_credit_limit_lakhs=rubix_credit_limit_lakhs,
        crif_credit_limit=crif_credit_limit,
        risk_score=risk_score,
        risk_grade=risk_grade,
        risk_description=risk_description,
        pf_delay_days=pf_delay_days,
        court_cases_count=court_cases_count,
        bureau_source="CRIF Solutions (BIRL)",
        kyc_documents=kyc_docs,
    )
