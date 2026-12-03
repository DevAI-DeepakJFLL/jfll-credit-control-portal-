"""Shared payload, normalization, and KYC helpers for credit bureau parsers."""
import re
from typing import Any, Dict, List, Optional


def format_credit_days(
    commercial_mode: str = "Both",
    iata_credit_days: str = "21 Days",
    ocean_credit_days: str = "30 Days",
) -> str:
    """Formats the display/approved credit period consistently with commercial mode."""
    iata = (iata_credit_days or "").strip() or "15 Days"
    ocean = (ocean_credit_days or "").strip() or "30 Days"
    if commercial_mode == "Air":
        return iata
    if commercial_mode == "Ocean":
        return ocean
    return f"Air: {iata} | Ocean: {ocean}"


def build_appraisal_payload(**overrides: Any) -> Dict[str, Any]:
    """Builds the canonical credit appraisal extraction payload with defaults."""
    payload: Dict[str, Any] = {
        "customer_name": "",
        "nature_of_business": "",
        "type_of_company": "Proprietorship",
        "date_of_incorporation": "",
        "registered_address": "",
        "other_address": "N/A",
        "contact_person_name": "",
        "contact_mobile": "",
        "contact_email": "",
        "contacts": [],
        "rubix_credit_limit_lakhs": 0.0,
        "crif_credit_limit": "₹ 0.00",
        "recommended_credit_days": 30,
        "approved_credit_days": "",
        "risk_score": 0,
        "risk_grade": "Rx5",
        "risk_description": "Above Average Counterparty Risk",
        "gst_delay_days": 0,
        "pf_delay_days": 0,
        "court_cases_count": 0,
        "external_rating": "Not Found",
        "bureau_source": "Rubix Data Sciences",
        "salesperson": "",
        "branch": "Mumbai Air Cargo",
        "commercial_mode": "Both",
        "iata_credit_days": "21 Days",
        "ocean_credit_days": "30 Days",
        "customs_duty_terms": "0 Days (Advance COD)",
        "sec_138_cheque": True,
        "caf_signed": True,
        "kyc_documents": [],
        "created_by": "Credit Analyst",
        "checked_by": "Manager - Credit Control",
        "approved_by": "Head of Credit / Director",
        "appraisal_date": "",
    }
    payload.update(overrides)
    if not payload["approved_credit_days"]:
        payload["approved_credit_days"] = format_credit_days(
            payload.get("commercial_mode", "Both"),
            payload.get("iata_credit_days", "21 Days"),
            payload.get("ocean_credit_days", "30 Days"),
        )
    return payload


def normalize_company_type(raw_form: str) -> str:
    """Normalizes multi-line or variant legal form strings into canonical UI enum labels."""
    cleaned = " ".join((raw_form or "").split())
    if not cleaned:
        return "Proprietorship"
    low = cleaned.lower()
    if "limited liability partnership" in low or re.search(r"\bllp\b", low):
        return "LLP"
    if any(tok in low for tok in ("private limited", "private company", "pvt ltd", "pvt. ltd")):
        return "PRIVATE LIMITED"
    if "public limited" in low or "public company" in low:
        return "Public Limited"
    if "partnership" in low:
        return "Partnership"
    if "proprietor" in low or "sole" in low:
        return "Proprietorship"
    return cleaned


def extract_legal_form(
    pages_text: List[str],
    full_text: str,
    label_pattern: str,
    stop_pattern: str,
) -> str:
    """Extracts a bounded legal form string from page 0, falling back to pages 0-1 only."""
    candidates: List[str] = []
    if pages_text:
        candidates.append(pages_text[0])
        if len(pages_text) > 1:
            candidates.append("\n".join(pages_text[:2]))
    elif full_text:
        candidates.append(full_text)

    same_line_stop = re.compile(
        rf"{label_pattern}[ \t]+([^\n]{{1,120}}?)(?=[ \t]+(?:{stop_pattern}))",
        re.IGNORECASE,
    )
    next_line_multi_stop = re.compile(
        rf"{label_pattern}[ \t]*\n[ \t]*([^\n]{{1,120}}(?:\n(?!\s*\n)[^\n]{{1,120}})?)[ \t]*(?=\n[ \t]*(?:{stop_pattern}))",
        re.IGNORECASE,
    )
    single_line = re.compile(
        rf"{label_pattern}(?:[ \t]+|[ \t]*\n[ \t]*)([^\n]{{1,120}})",
        re.IGNORECASE,
    )

    for text in candidates:
        match = (
            same_line_stop.search(text)
            or next_line_multi_stop.search(text)
            or single_line.search(text)
        )
        if match:
            return " ".join(match.group(1).split())
    return ""


def generate_kyc_checklist(
    type_of_company: str,
    gst_delay_days: int = 0,
    bureau: str = "Rubix",
    country: str = "India",
    registry_info: Optional[Dict[str, str]] = None,
) -> List[Dict[str, str]]:
    """Generates an Indian or international KYC compliance checklist based on jurisdiction."""
    country_norm = (country or "India").strip()
    if country_norm.lower() in ("", "india"):
        low_type = (type_of_company or "").strip().lower()
        is_corporate = "private limited" in low_type or "public limited" in low_type
        is_partnership = "partnership" in low_type or low_type == "llp" or bool(re.search(r"\bllp\b", low_type))

        kyc_docs = [
            {
                "document": "Permanent Account Number (PAN)",
                "status": "Available",
                "source": f"Income Tax / {bureau}",
                "remarks": "Active & Linked",
            },
            {
                "document": "GST Registration Certificate",
                "status": "Available",
                "source": f"GSTN Portal / {bureau}",
                "remarks": f"Active ({gst_delay_days} Days Delay)",
            },
        ]

        if is_corporate:
            kyc_docs.append({"document": "Tax Deduction Account (TAN)", "status": "Available", "source": "Income Tax Records", "remarks": "Active"})
            kyc_docs.append({"document": "Certificate of Incorporation (COI)", "status": "Available", "source": "MCA Master Data", "remarks": "Active Compliant"})
        elif is_partnership:
            kyc_docs.append({"document": "Tax Deduction Account (TAN)", "status": "Available", "source": "Statutory Records", "remarks": "Active"})
            kyc_docs.append({"document": "Certificate of Incorporation / Deed", "status": "Available", "source": "Registrar of Firms", "remarks": "Verified"})
        else:
            kyc_docs.append({"document": "Aadhaar Card", "status": "Available", "source": "UIDAI / Master Record", "remarks": "Proprietor Verified"})
            kyc_docs.append({"document": "Import Export Code (IEC) / Trade License", "status": "Available", "source": "DGFT / Trade Registry", "remarks": "Active on Portal"})
        return kyc_docs

    info = registry_info or {}
    reg_no = (info.get("reg_no") or "").strip()
    vat_no = (info.get("vat_no") or "").strip()
    tin_no = (info.get("tin_no") or "").strip()
    authority = (info.get("authority") or "").strip() or bureau
    sanctions_remark = (info.get("sanctions_remark") or "").strip() or "Clear (OFAC/BIS/EU/UK)"

    kyc_docs: List[Dict[str, str]] = []
    if reg_no:
        kyc_docs.append({
            "document": f"Certificate / Commercial Register ({reg_no})",
            "status": "Available",
            "source": authority,
            "remarks": f"Active ({country_norm})",
        })
    else:
        kyc_docs.append({
            "document": f"Commercial / Corporate Register ({country_norm})",
            "status": "Pending Verification",
            "source": authority,
            "remarks": "Verify local corporate registration",
        })

    if vat_no or tin_no:
        if vat_no and tin_no:
            tax_doc = f"VAT / Tax ID ({vat_no})"
            tax_remarks = f"VAT Registered; TIN: {tin_no}"
        elif vat_no:
            tax_doc = f"VAT / Tax ID ({vat_no})"
            tax_remarks = "VAT Registered"
        else:
            tax_doc = f"Tax Identification Number ({tin_no})"
            tax_remarks = "TIN Verified"
        kyc_docs.append({
            "document": tax_doc,
            "status": "Available",
            "source": f"{bureau} / Tax Registry",
            "remarks": tax_remarks,
        })

    sanctions_low = sanctions_remark.lower()
    if re.search(r"\b(?:alert|match|hit|listed)\b", sanctions_low):
        sanctions_status = "Alert"
    elif re.search(r"\b(?:pending verification|unavailable|untraced)\b", sanctions_low):
        sanctions_status = "Pending Verification"
    else:
        sanctions_status = "Available"
    kyc_docs.append({
        "document": "International Sanctions Screening",
        "status": sanctions_status,
        "source": bureau,
        "remarks": sanctions_remark,
    })
    kyc_docs.append({
        "document": "Incorporation Certificate & Signatory ID",
        "status": "Pending Verification",
        "source": "Customer Submission",
        "remarks": "Collect buyer COI & authorized signatory IDs",
    })
    return kyc_docs
