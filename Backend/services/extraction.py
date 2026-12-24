"""
Rule-based field extraction service for ClaimSync.

Extracts structured key fields from cleaned OCR text using regular expressions
and simple normalization, and flags missing or unreadable expected fields.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

# Common regex patterns for Indian insurance & identity documents
FIELD_PATTERNS: dict[str, list[str]] = {
    "policy_number": [
        r"(?:policy\s*(?:no|number|#)\.?\s*(?:reference|ref)?\s*[:\-]?\s*)([A-Z0-9][A-Z0-9\-\/]{4,30})",
        r"\b(POL[\-\/]?[A-Z0-9]{4,20})\b",
        r"\b(LIC[\-\/][A-Z0-9\-]{4,20})\b",
    ],
    "deceased_name": [
        r"(?:name\s+of\s+(?:the\s+)?deceased|deceased\s+name)\s*[:\-]?\s*([A-Za-z][A-Za-z\s\.]{2,60})",
    ],
    "policyholder_name": [
        r"(?:policy\s*holder(?:\s+name)?|life\s+assured(?:\s+name)?|insured\s+name)\s*[:\-]?\s*([A-Za-z][A-Za-z\s\.]{2,60})",
    ],
    "claimant_name": [
        r"(?:claimant(?:\s+name)?|name\s+of\s+claimant)\s*[:\-]?\s*([A-Za-z][A-Za-z\s\.]{2,60})",
    ],
    "nominee_name": [
        r"(?:nominee(?:\s+name)?|beneficiary(?:\s+name)?)\s*[:\-]?\s*([A-Za-z][A-Za-z\s\.]{2,60})",
    ],
    "full_name": [
        r"(?:full\s+name|name)\s*[:\-]?\s*([A-Za-z][A-Za-z\s\.]{2,60})",
    ],
    "account_holder_name": [
        r"(?:account\s+holder(?:\s+name)?|a\/c\s+holder)\s*[:\-]?\s*([A-Za-z][A-Za-z\s\.]{2,60})",
    ],
    "patient_name": [
        r"(?:patient(?:\s+name)?)\s*[:\-]?\s*([A-Za-z][A-Za-z\s\.]{2,60})",
    ],
    "date_of_death": [
        r"(?:date\s+of\s+death|died\s+on|dod)\s*[:\-]?\s*(\d{1,4}[\-\/\.]\d{1,2}[\-\/\.]\d{1,4})",
    ],
    "incident_date": [
        r"(?:incident\s+date|date\s+of\s+(?:incident|event))\s*[:\-]?\s*(\d{1,4}[\-\/\.]\d{1,2}[\-\/\.]\d{1,4})",
    ],
    "issue_date": [
        r"(?:date\s+of\s+issue|issue\s+date|issued\s+on)\s*[:\-]?\s*(\d{1,4}[\-\/\.]\d{1,2}[\-\/\.]\d{1,4})",
    ],
    "start_date": [
        r"(?:start\s+date|commencement\s+date|date\s+of\s+commencement)\s*[:\-]?\s*(\d{1,4}[\-\/\.]\d{1,2}[\-\/\.]\d{1,4})",
    ],
    "date_of_birth": [
        r"(?:date\s+of\s+birth|dob)\s*[:\-]?\s*(\d{1,4}[\-\/\.]\d{1,2}[\-\/\.]\d{1,4})",
    ],
    "admission_date": [
        r"(?:admission\s+date|date\s+of\s+admission)\s*[:\-]?\s*(\d{1,4}[\-\/\.]\d{1,2}[\-\/\.]\d{1,4})",
    ],
    "sum_assured": [
        r"(?:sum\s+assured)\s*[:\-]?\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d{1,2})?)",
    ],
    "claim_amount": [
        r"(?:claim\s+amount|amount\s+claimed)\s*[:\-]?\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d{1,2})?)",
    ],
    "registration_number": [
        r"(?:registration\s*(?:no|number)|reg\.?\s*no\.?)\s*[:\-]?\s*([A-Z0-9\-\/]{4,35})",
    ],
    "place_of_death": [
        r"(?:place\s+of\s+death)\s*[:\-]?\s*([A-Za-z][A-Za-z0-9\s,\.\-]{2,80})",
    ],
    "id_number": [
        r"\b([A-Z]{5}\d{4}[A-Z])\b",  # PAN format
        r"\b(\d{4}\s?\d{4}\s?\d{4})\b",  # Aadhaar-like 12-digit format
    ],
    "ifsc_code": [
        r"(?:ifsc(?:\s+code)?)\s*[:\-]?\s*([A-Z]{4}0[A-Z0-9]{6})",
        r"\b([A-Z]{4}0[A-Z0-9]{6})\b",
    ],
    "account_number": [
        r"(?:account\s*(?:no|number)|a\/c\s*no\.?)\s*[:\-]?\s*(\d{9,18})",
    ],
    "hospital_name": [
        r"(?:hospital(?:\s+name)?)\s*[:\-]?\s*([A-Za-z][A-Za-z0-9\s,\.\-]{2,80})",
    ],
    "diagnosis": [
        r"(?:diagnosis)\s*[:\-]?\s*([A-Za-z][A-Za-z0-9\s,\.\-\/]{2,100})",
    ],
}

DATE_FIELDS = {
    "date_of_death",
    "incident_date",
    "issue_date",
    "start_date",
    "date_of_birth",
    "admission_date",
}
AMOUNT_FIELDS = {"sum_assured", "claim_amount"}


@dataclass(frozen=True)
class ExtractedFieldItem:
    field_name: str
    field_value: str | None
    normalized_value: str | None
    extraction_method: str
    is_missing: bool
    is_unreadable: bool


def normalize_date_str(raw: str) -> str | None:
    """Convert common DD/MM/YYYY, DD-MM-YYYY, or YYYY-MM-DD strings to ISO YYYY-MM-DD."""
    cleaned = raw.strip().replace(".", "-").replace("/", "-")
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d-%m-%y", "%m-%d-%Y"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def normalize_field_value(field_name: str, raw_value: str) -> str:
    val = re.sub(r"\s+", " ", raw_value).strip(" :,-\t")
    if field_name == "policy_number":
        return val.upper().replace(" ", "")
    if field_name in DATE_FIELDS:
        iso = normalize_date_str(val)
        return iso if iso else val
    if field_name in AMOUNT_FIELDS:
        return val.replace(",", "")
    if field_name == "ifsc_code":
        return val.upper().replace(" ", "")
    if field_name == "id_number":
        return val.upper().replace(" ", "")
    return val


def _clean_captured_name_or_phrase(value: str) -> str:
    # Stop at newline or trailing labels that may appear on the same OCR line
    first_line = value.split("\n")[0].strip()
    return re.sub(r"\s+", " ", first_line).strip(" :,-.")


def extract_fields_from_text(
    text: str | None,
    expected_fields: list[str] | None = None,
    *,
    ocr_unreadable: bool = False,
) -> tuple[list[ExtractedFieldItem], list[str]]:
    """
    Extract configured fields from OCR text and report missing expected fields.
    Returns (list_of_extracted_items, list_of_missing_expected_field_names).
    """
    source = (text or "").strip()
    expected = list(expected_fields or [])
    candidate_names = list(dict.fromkeys(expected + list(FIELD_PATTERNS.keys())))

    results: list[ExtractedFieldItem] = []
    found_map: dict[str, str] = {}

    for field_name in candidate_names:
        patterns = FIELD_PATTERNS.get(field_name, [])
        raw_match: str | None = None
        if source and not ocr_unreadable:
            for pattern in patterns:
                flags = re.IGNORECASE | re.MULTILINE
                if field_name in ("policy_number", "ifsc_code"):
                    flags = re.IGNORECASE
                match = re.search(pattern, source, flags)
                if match:
                    raw_match = _clean_captured_name_or_phrase(match.group(1))
                    if raw_match:
                        break

        if raw_match:
            normalized = normalize_field_value(field_name, raw_match)
            found_map[field_name] = normalized
            results.append(
                ExtractedFieldItem(
                    field_name=field_name,
                    field_value=raw_match,
                    normalized_value=normalized,
                    extraction_method="regex",
                    is_missing=False,
                    is_unreadable=False,
                )
            )
        elif field_name in expected:
            results.append(
                ExtractedFieldItem(
                    field_name=field_name,
                    field_value=None,
                    normalized_value=None,
                    extraction_method="regex",
                    is_missing=not ocr_unreadable,
                    is_unreadable=ocr_unreadable,
                )
            )

    missing_expected = [f for f in expected if f not in found_map]
    return results, missing_expected


def to_field_dict(items: list[ExtractedFieldItem]) -> dict[str, Any]:
    """Convenience helper converting extracted field rows into a lookup dict."""
    return {
        item.field_name: item.normalized_value or item.field_value
        for item in items
        if not item.is_missing and not item.is_unreadable
    }
