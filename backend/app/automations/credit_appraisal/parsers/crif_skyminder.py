"""CRIF Global SkyMinder international credit report PDF parser."""
import re
from typing import Any, Dict, Tuple

from backend.app.core.parsers import PdfDocument, format_currency, normalize_date
from backend.app.automations.credit_appraisal.parsers.shared import (
    build_appraisal_payload,
    extract_legal_form,
    generate_kyc_checklist,
    normalize_company_type,
)

_RISK_INDICATOR_SCORES = {1: 90, 2: 75, 3: 55, 4: 35, 5: 15}
_PLACEHOLDER_VALUES = {"-", "--", "n/a", "na", "none"}
_LEGAL_UNTRACED_PHRASES = (
    "could not be traced",
    "no negative information",
    "did not find",
    "no legal actions",
    "no match",
    "not available",
)
_SANCTIONS_CLEAR_PHRASES = (
    "did not find",
    "not found",
    "no negative information",
    "no match",
)
_SANCTIONS_UNTRACED_PHRASES = (
    "could not be traced",
    "not available",
    "no information",
)


def is_crif_skyminder(doc: PdfDocument) -> bool:
    """Returns True when PDF metadata or head pages match CRIF SkyMinder markers."""
    author = (doc.metadata.get("/Author") or "").lower()
    if "skyminder" in author:
        return True
    head = "\n".join(doc.pages_text[:3])
    head_low = head.lower()
    if "skyminder" in head_low:
        return True
    return "quick report" in head_low and bool(
        re.search(r"Order Number:\s*SKY", head, re.IGNORECASE)
    )


def _first_match(pattern: str, text: str, flags: int = re.IGNORECASE) -> str:
    m = re.search(pattern, text, flags)
    return " ".join(m.group(1).split()) if m else ""


def _clean_field(value: str) -> str:
    cleaned = " ".join((value or "").split())
    return "" if cleaned.lower() in _PLACEHOLDER_VALUES else cleaned


def _extract_nature_of_business(full_text: str) -> str:
    primary_industry = _first_match(r"Primary Industry\s*\n\s*([^\n]+)", full_text)
    if not primary_industry:
        primary_industry = _first_match(r"Primary Business Activity\s*\n\s*([^\n]+)", full_text)

    activities = ""
    m_act = re.search(
        r"\bActivities\s*\n\s*(.*?)(?:Branch:|Additional contacts:|\n\s*(?:Subject Company Employees|Import / Export))",
        full_text,
        re.DOTALL | re.IGNORECASE,
    )
    if m_act:
        activities = " ".join(m_act.group(1).split())

    if primary_industry and activities:
        return f"{primary_industry} | {activities}"
    return activities or primary_industry


def _extract_credit_limit(full_text: str) -> str:
    m_lim = re.search(r"Credit limit\s*\n\s*([A-Z]{3})\s*([\d,\.]+)", full_text, re.IGNORECASE)
    if m_lim:
        return format_currency(m_lim.group(2), m_lim.group(1))

    m_max = re.search(r"Maximum Credit\s+([\d,\.]+)\s+([A-Z]{3})", full_text, re.IGNORECASE)
    if m_max:
        return format_currency(m_max.group(1), m_max.group(2))

    return "₹ 0.00"


def _extract_risk_metrics(full_text: str) -> Tuple[int, str, str]:
    m_ind = re.search(
        r"CRIF Global SkyMinder Risk Indicator\s+(\d+|X)\s*\n\s*([^\n]+)",
        full_text,
        re.IGNORECASE,
    )
    ind = m_ind.group(1).strip() if m_ind else ""
    ind_label = m_ind.group(2).strip() if m_ind else ""

    m_rat = re.search(
        r"Rating\s*\n\s*(\d+|X)\s*/\s*(\d+)\s*\n\s*([^\n]+)",
        full_text,
        re.IGNORECASE,
    )
    if not m_rat:
        m_rat = re.search(
            r"Risk Indicator\s+(\d+)\s*/\s*(\d+)\s+([A-Za-z ]+)",
            full_text,
            re.IGNORECASE,
        )

    rat_num = m_rat.group(1).strip() if m_rat else ""
    rat_den = m_rat.group(2).strip() if m_rat else ""
    rat_label = m_rat.group(3).strip() if m_rat else ""

    if rat_num.isdigit() and rat_den.isdigit() and int(rat_den) > 0:
        risk_score = int(round((int(rat_num) / int(rat_den)) * 100))
    elif ind.isdigit():
        risk_score = _RISK_INDICATOR_SCORES.get(int(ind), 0)
    else:
        risk_score = 0

    if ind and rat_num and rat_den:
        risk_grade = f"Risk {ind} ({rat_num}/{rat_den})"
    elif ind:
        risk_grade = f"Risk {ind}"
    elif rat_num and rat_den:
        risk_grade = f"Rating {rat_num}/{rat_den}"
    else:
        risk_grade = "Unrated (X)"

    details = []
    adverse = _first_match(r"Presence of Adverse Data\s*\n?\s*([^\n]+)", full_text)
    if adverse:
        if "no negative information" in adverse.lower():
            details.append("No negative information")
        else:
            details.append(adverse.rstrip("."))

    fin_rating = _first_match(r"Financials Rating\s+([^\n]+)", full_text)
    if fin_rating:
        if "in order" in fin_rating.lower():
            details.append("Financials in order")
        else:
            details.append(fin_rating.rstrip("."))

    base_label = ind_label or rat_label or "Risk Evaluation"
    risk_description = f"{base_label} — {'; '.join(details)}" if details else base_label
    return risk_score, risk_grade, risk_description


def _extract_events_and_sanctions(text: str) -> Tuple[int, str]:
    # Strip trailing Legend section so explanatory legend prose never clears real hits
    events_text = re.split(r"(?im)^\s*Legend\b", text, maxsplit=1)[0]

    court_cases_count = 0
    m_legal = re.search(
        r"Legal Actions\s*\n\s*Start Date[^\n]*\n([\s\S]*?)(?:Historical And Legal Events|Legal Status and Historical Events|FINANCIAL INFORMATION|\bLegend\b|\Z)",
        events_text,
        re.IGNORECASE,
    )
    if m_legal:
        legal_body = m_legal.group(1)
        legal_low = " ".join(legal_body.lower().split())
        if not any(phrase in legal_low for phrase in _LEGAL_UNTRACED_PHRASES):
            rows = [
                line.strip()
                for line in legal_body.splitlines()
                if line.strip()
                and not line.strip().lower().startswith("start date")
                and not re.match(r"^\d+/\d+$", line.strip())
            ]
            court_cases_count = len(rows)

    sanctions_remark = "Clear (OFAC/BIS/EU/UK)"
    m_sanc = re.search(
        r"Sanctions\s*\n\s*Start Date[^\n]*\n([\s\S]*?)(?:Legal Actions\s*\n\s*Start Date|Legal Actions\b|Historical And Legal Events|Legal Status and Historical Events|FINANCIAL INFORMATION|\bLegend\b|\Z)",
        events_text,
        re.IGNORECASE,
    )
    if m_sanc:
        sanc_low = " ".join(m_sanc.group(1).lower().split())
        if any(phrase in sanc_low for phrase in _SANCTIONS_CLEAR_PHRASES):
            sanctions_remark = "Clear (OFAC/BIS/EU/UK)"
        elif any(phrase in sanc_low for phrase in _SANCTIONS_UNTRACED_PHRASES):
            sanctions_remark = "Pending Verification — Sanctions screening data unavailable"
        elif sanc_low and sanc_low not in ("-", "--"):
            sanctions_remark = "Alert — Sanctions entry requires manual review"

    return court_cases_count, sanctions_remark


def _extract_registry_details(full_text: str, sanctions_remark: str) -> Dict[str, str]:
    reg_no = _clean_field(_first_match(r"Registration Number\s*\n?\s*([^\n]+)", full_text))
    if not reg_no:
        reg_no = _clean_field(_first_match(r"Commercial\s*\n?\s*Register\s*\n?\s*([^\n]+)", full_text))

    vat_no = _clean_field(_first_match(r"Vat Number\s*\n?\s*([^\n]+)", full_text))
    if not vat_no:
        vat_no = _clean_field(_first_match(r"VAT Tax\s*\n?\s*Code\s*\n?\s*([^\n]+)", full_text))

    tin_no = _clean_field(_first_match(r"\bTIN:\s*([A-Z0-9-]+)", full_text))

    authority = _clean_field(_first_match(r"Issuing authority\s*\n?\s*([^\n]+)", full_text))
    if not authority:
        authority = _clean_field(_first_match(r"Responsible Register\s+([^\n]+)", full_text))

    return {
        "reg_no": reg_no,
        "vat_no": vat_no,
        "tin_no": tin_no,
        "authority": authority,
        "sanctions_remark": sanctions_remark,
    }


def parse_crif_skyminder_doc(doc: PdfDocument) -> Dict[str, Any]:
    """Parses a pre-loaded CRIF Global SkyMinder PdfDocument."""
    pages_text = doc.pages_text
    full_text = doc.full_text
    page1 = pages_text[0] if pages_text else full_text

    customer_name = _first_match(
        r"Company Name\s*\n\s*([^\n]+)",
        page1,
    )
    if not customer_name:
        customer_name = _first_match(
            r"Service:\s*[^\n]+\s*\n\s*([^\n]+?)\s*\n\s*(?:Active|Inactive|BUSINESS HIGHLIGHTS)",
            page1,
            flags=re.DOTALL | re.IGNORECASE,
        )
    customer_name = customer_name.upper()

    country = _clean_field(_first_match(r"Country/Jurisdiction\s*\n\s*([^\n]+)", page1))

    raw_form = _clean_field(_first_match(r"Normalised Legal Form\s*\n?\s*([^\n]+)", page1))
    if not raw_form:
        raw_form = _clean_field(
            extract_legal_form(
                pages_text,
                full_text,
                label_pattern=r"Legal Form",
                stop_pattern=r"Normalised Legal Form|Registration Date|Incorporation Date|Registration\b",
            )
        )
    type_of_company = normalize_company_type(raw_form)

    date_of_incorporation = ""
    raw_reg_date = _first_match(r"Registration Date\s*\n?\s*([^\n]+)", page1)
    if raw_reg_date and raw_reg_date not in ("-", "N/A"):
        date_of_incorporation = normalize_date(raw_reg_date)
    if not date_of_incorporation:
        iso_reg = _first_match(r"Registration\s+(\d{4}-\d{2}-\d{2})", full_text)
        if iso_reg:
            date_of_incorporation = normalize_date(iso_reg)
    if not date_of_incorporation:
        date_of_incorporation = _first_match(r"Incorporation Date\s+(\d{4})", full_text)

    registered_address = _first_match(
        r"Registered Address\s*\n?\s*(.*?)(?:\n\s*(?:Operating Address|Registration Number|Vat Number|Contact))",
        page1,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if not registered_address:
        registered_address = _first_match(
            r"Company Addresses.*?Registered address\s+([^\n]+)",
            full_text,
            flags=re.DOTALL | re.IGNORECASE,
        )
    if country and registered_address and country.lower() not in registered_address.lower():
        registered_address = f"{registered_address}, {country}"

    other_address = _first_match(
        r"Operating Address\s*\n?\s*(.*?)(?:\n\s*(?:Registration Number|Vat Number|Issuing authority|Contact|Registered address))",
        page1,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if not other_address:
        other_address = _first_match(
            r"Company Addresses.*?Operating address\s+([^\n]+)",
            full_text,
            flags=re.DOTALL | re.IGNORECASE,
        )
    if not other_address or other_address.upper() in ("N/A", "-"):
        other_address = "N/A"

    pre_legend_pages = []
    for page in pages_text:
        if re.match(r"^\s*Legend\b", page, re.IGNORECASE):
            break
        pre_legend_pages.append(page)
    events_text = "\n\n".join(pre_legend_pages) if pre_legend_pages else full_text

    nature_of_business = _extract_nature_of_business(full_text)
    crif_credit_limit = _extract_credit_limit(full_text)
    risk_score, risk_grade, risk_description = _extract_risk_metrics(full_text)
    court_cases_count, sanctions_remark = _extract_events_and_sanctions(events_text)
    registry_info = _extract_registry_details(full_text, sanctions_remark)

    bureau_source = "CRIF Global SkyMinder"
    kyc_docs = generate_kyc_checklist(
        type_of_company,
        gst_delay_days=0,
        bureau=bureau_source,
        country=country or "International",
        registry_info=registry_info,
    )

    return build_appraisal_payload(
        customer_name=customer_name,
        nature_of_business=nature_of_business,
        type_of_company=type_of_company,
        date_of_incorporation=date_of_incorporation,
        registered_address=registered_address,
        other_address=other_address,
        rubix_credit_limit_lakhs=0.0,
        crif_credit_limit=crif_credit_limit,
        risk_score=risk_score,
        risk_grade=risk_grade,
        risk_description=risk_description,
        court_cases_count=court_cases_count,
        bureau_source=bureau_source,
        kyc_documents=kyc_docs,
    )
