"""
Offline unit tests for secure uploads, OpenCV preprocessing, rule-based
classification, regex field extraction, and FastAPI router registration.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main as main_module  # noqa: E402
from services.classification import classify_document  # noqa: E402
from services.extraction import extract_fields_from_text, normalize_date_str, to_field_dict  # noqa: E402
from services.ocr import extract_text_from_document, preprocess_image_for_ocr  # noqa: E402
from utils.file_handler import validate_magic_bytes  # noqa: E402


def test_all_expected_api_routes_registered():
    paths = set(main_module.app.openapi()["paths"].keys())
    for required in (
        "/api/health",
        "/api/auth/register",
        "/api/auth/me",
        "/api/customers",
        "/api/policyholders",
        "/api/policies",
        "/api/nominees",
        "/api/claim-types",
        "/api/document-types",
        "/api/claims",
        "/api/claims/review-queue",
        "/api/claims/{claim_identifier}",
        "/api/claims/{claim_identifier}/completeness",
        "/api/claims/{claim_identifier}/verification",
        "/api/claims/{claim_identifier}/status",
        "/api/documents",
        "/api/documents/upload",
        "/api/documents/{document_id}/ocr",
        "/api/verification/run",
        "/api/admin/users",
        "/api/users",
        "/api/admin/audit-logs",
        "/api/audit-logs",
        "/api/dashboard/summary",
        "/api/reports/summary",
    ):
        assert required in paths, f"Missing route: {required}"


def test_magic_byte_validation():
    assert validate_magic_bytes("pdf", b"%PDF-1.7 sample") is True
    assert validate_magic_bytes("pdf", b"not a pdf") is False
    assert validate_magic_bytes("jpg", b"\xff\xd8\xff\xe0rest") is True
    assert validate_magic_bytes("jpeg", b"\xff\xd8\xff\xe1rest") is True
    assert validate_magic_bytes("png", b"\x89PNG\r\n\x1a\nrest") is True
    assert validate_magic_bytes("png", b"MZ\x90\x00exe") is False


def test_rule_based_document_classification():
    death_text = (
        "Municipal Corporation - Death Certificate\n"
        "Name of Deceased: Rajesh Kulkarni\n"
        "Date of Death: 12/05/2026\n"
        "Place of Death: Pune\n"
        "Registration Number: DC-2026-9912\n"
        "Issued by Registrar of Births and Deaths"
    )
    res = classify_document(death_text)
    assert res.document_type_code == "DEATH_CERTIFICATE"
    assert res.method == "sklearn_tfidf_logreg"
    assert float(res.classification_confidence) >= 25.0

    policy_text = "Life Insurance Policy Schedule\nPolicy Number: POL-2026-1234\nSum Assured: 1000000\nPolicyholder: Rajesh"
    assert classify_document(policy_text).document_type_code == "POLICY_DOCUMENT"

    nominee_text = "Nominee Declaration Form\nPrimary Nominee: Meera\nShare Percentage: 100%\nCancelled Cheque IFSC SBIN0001234"
    assert classify_document(nominee_text).document_type_code == "NOMINEE_DOCUMENT"

    med_text = "Hospital Discharge Summary\nPatient Name: Arjun\nAdmission Date: 01/05/2026\nDiagnosis: Cardiac Evaluation"
    assert classify_document(med_text).document_type_code == "MEDICAL_RECORD"

    id_text = "Income Tax Department\nPermanent Account Number PAN Card ABCDE1234F\nFull Name: Meera\nDate of Birth: 01/01/1980"
    assert classify_document(id_text).document_type_code == "ID_PROOF"

    form_text = "Life Insurance Death Claim Form\nPolicy Number: POL-1\nClaimant Name: Meera\nClaim Amount: 500000\nDeclaration"
    assert classify_document(form_text).document_type_code == "CLAIM_FORM"


def test_field_extraction_and_missing_detection():
    text = (
        "Death Certificate\n"
        "Policy No: POL-2026-1234\n"
        "Name of Deceased: Rajesh Kulkarni\n"
        "Date of Death: 12/05/2026\n"
        "Registration Number: DC-2026-9912\n"
        "IFSC Code: SBIN0001234\n"
    )
    expected = ["deceased_name", "date_of_death", "place_of_death", "registration_number"]
    items, missing = extract_fields_from_text(text, expected)
    data = to_field_dict(items)
    assert data["policy_number"] == "POL-2026-1234"
    assert data["deceased_name"] == "Rajesh Kulkarni"
    assert data["date_of_death"] == "2026-05-12"
    assert data["registration_number"] == "DC-2026-9912"
    assert data["ifsc_code"] == "SBIN0001234"
    assert missing == ["place_of_death"]
    assert normalize_date_str("05-11-2025") == "2025-11-05"


def test_opencv_preprocessing_pipeline():
    img = Image.new("RGB", (400, 200), color="white")
    processed = preprocess_image_for_ocr(img)
    assert processed.ndim == 2
    assert max(processed.shape) >= 1400


def test_ocr_gracefully_handles_missing_file():
    out = extract_text_from_document("uploads/documents/does_not_exist_12345.png", "png")
    assert out.ocr_status == "FAILED"
    assert out.error_message is not None
