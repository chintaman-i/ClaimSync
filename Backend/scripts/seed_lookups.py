"""
Idempotent seed script for ClaimSync static lookup tables.

Seeds:
1. roles                            (SUPER_ADMIN, ADMIN, CLAIMS_OFFICER, VERIFIER, CLAIMANT)
2. claim_types                      (DEATH, MATURITY, CRITICAL_ILLNESS)
3. document_types                   (DEATH_CERTIFICATE, POLICY_DOCUMENT, ID_PROOF,
                                     CLAIM_FORM, BANK_PROOF, MEDICAL_RECORD)
4. claim_type_document_requirements (mandatory/optional checklist per claim type)

Usage (run manually ONLY after database tables exist):
    cd D:\\ClaimSync\\ClaimSync\\Backend
    .\\venv\\Scripts\\python.exe -m scripts.seed_lookups

Note: This script is NOT executed automatically by the application.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import get_session_local  # noqa: E402
from models import (  # noqa: E402
    ClaimType,
    ClaimTypeDocumentRequirement,
    DocumentType,
    Role,
)

ROLE_SEEDS: list[dict[str, str]] = [
    {
        "role_code": "SUPER_ADMIN",
        "role_name": "Super Admin",
        "description": "Full system-level administration, ADMIN account management, and system configuration.",
    },
    {
        "role_code": "ADMIN",
        "role_name": "Admin",
        "description": "Operational administration, employee and claimant management, master data, and final claim decisions.",
    },
    {
        "role_code": "CLAIMS_OFFICER",
        "role_name": "Claims Officer",
        "description": "Claim intake, officer assignment, review queue, and final human decisions.",
    },
    {
        "role_code": "VERIFIER",
        "role_name": "Verifier",
        "description": "Document inspection, OCR review, and AI-assisted verification review.",
    },
    {
        "role_code": "CLAIMANT",
        "role_name": "Claimant",
        "description": "Policyholder or eligible nominee self-service claim registration and tracking.",
    },
]

CLAIM_TYPE_SEEDS: list[dict[str, str]] = [
    {
        "code": "DEATH",
        "name": "Death Claim",
        "description": "Life insurance death benefit claim filed by an eligible nominee or representative.",
    },
    {
        "code": "MATURITY",
        "name": "Maturity Claim",
        "description": "Benefit claim upon completion of the policy term.",
    },
    {
        "code": "CRITICAL_ILLNESS",
        "name": "Critical Illness",
        "description": "Benefit claim for covered critical illness diagnosis.",
    },
]

DOCUMENT_TYPE_SEEDS: list[dict[str, Any]] = [
    {
        "code": "DEATH_CERTIFICATE",
        "name": "Death Certificate",
        "description": "Official death certificate issued by a municipal or government authority.",
        "expected_fields": [
            "deceased_name",
            "date_of_death",
            "place_of_death",
            "registration_number",
            "issue_date",
        ],
    },
    {
        "code": "POLICY_DOCUMENT",
        "name": "Policy Document",
        "description": "Original or copy of the life insurance policy bond/schedule.",
        "expected_fields": [
            "policy_number",
            "policyholder_name",
            "sum_assured",
            "start_date",
            "nominee_name",
        ],
    },
    {
        "code": "ID_PROOF",
        "name": "Identity Proof",
        "description": "Government-issued photo ID proof of the claimant/nominee.",
        "expected_fields": ["full_name", "id_number", "date_of_birth"],
    },
    {
        "code": "CLAIM_FORM",
        "name": "Claim Form",
        "description": "Completed and signed insurance claim submission form.",
        "expected_fields": [
            "policy_number",
            "claimant_name",
            "claim_amount",
            "incident_date",
        ],
    },
    {
        "code": "BANK_PROOF",
        "name": "Bank Proof",
        "description": "Cancelled cheque or bank passbook copy for settlement verification.",
        "expected_fields": ["account_holder_name", "account_number", "ifsc_code"],
    },
    {
        "code": "MEDICAL_RECORD",
        "name": "Medical Record",
        "description": "Hospital summary, physician statement, or diagnostic report.",
        "expected_fields": ["patient_name", "diagnosis", "hospital_name", "admission_date"],
    },
]

REQUIREMENT_SEEDS: list[dict[str, Any]] = [
    # Death Claim checklist
    {"claim_type": "DEATH", "doc_type": "DEATH_CERTIFICATE", "is_mandatory": True, "order": 1},
    {"claim_type": "DEATH", "doc_type": "POLICY_DOCUMENT", "is_mandatory": True, "order": 2},
    {"claim_type": "DEATH", "doc_type": "CLAIM_FORM", "is_mandatory": True, "order": 3},
    {"claim_type": "DEATH", "doc_type": "ID_PROOF", "is_mandatory": True, "order": 4},
    {"claim_type": "DEATH", "doc_type": "BANK_PROOF", "is_mandatory": True, "order": 5},
    {"claim_type": "DEATH", "doc_type": "MEDICAL_RECORD", "is_mandatory": False, "order": 6},
    # Maturity Claim checklist
    {"claim_type": "MATURITY", "doc_type": "POLICY_DOCUMENT", "is_mandatory": True, "order": 1},
    {"claim_type": "MATURITY", "doc_type": "CLAIM_FORM", "is_mandatory": True, "order": 2},
    {"claim_type": "MATURITY", "doc_type": "ID_PROOF", "is_mandatory": True, "order": 3},
    {"claim_type": "MATURITY", "doc_type": "BANK_PROOF", "is_mandatory": True, "order": 4},
    # Critical Illness checklist
    {"claim_type": "CRITICAL_ILLNESS", "doc_type": "POLICY_DOCUMENT", "is_mandatory": True, "order": 1},
    {"claim_type": "CRITICAL_ILLNESS", "doc_type": "CLAIM_FORM", "is_mandatory": True, "order": 2},
    {"claim_type": "CRITICAL_ILLNESS", "doc_type": "ID_PROOF", "is_mandatory": True, "order": 3},
    {"claim_type": "CRITICAL_ILLNESS", "doc_type": "MEDICAL_RECORD", "is_mandatory": True, "order": 4},
    {"claim_type": "CRITICAL_ILLNESS", "doc_type": "BANK_PROOF", "is_mandatory": True, "order": 5},
]


def seed_lookups(db: Session) -> dict[str, int]:
    """
    Insert missing lookup records without duplicating existing ones.
    Returns counts of newly created rows per table.
    """
    created = {
        "roles": 0,
        "claim_types": 0,
        "document_types": 0,
        "claim_type_document_requirements": 0,
    }

    for item in ROLE_SEEDS:
        existing = db.query(Role).filter(Role.role_code == item["role_code"]).first()
        if existing is None:
            db.add(Role(**item))
            created["roles"] += 1

    claim_type_map: dict[str, ClaimType] = {}
    for item in CLAIM_TYPE_SEEDS:
        existing = db.query(ClaimType).filter(ClaimType.code == item["code"]).first()
        if existing is None:
            existing = ClaimType(**item)
            db.add(existing)
            created["claim_types"] += 1
        claim_type_map[item["code"]] = existing

    doc_type_map: dict[str, DocumentType] = {}
    for item in DOCUMENT_TYPE_SEEDS:
        existing = db.query(DocumentType).filter(DocumentType.code == item["code"]).first()
        if existing is None:
            existing = DocumentType(**item)
            db.add(existing)
            created["document_types"] += 1
        doc_type_map[item["code"]] = existing

    db.flush()

    for req in REQUIREMENT_SEEDS:
        ct = claim_type_map[req["claim_type"]]
        dt = doc_type_map[req["doc_type"]]
        existing = (
            db.query(ClaimTypeDocumentRequirement)
            .filter(
                ClaimTypeDocumentRequirement.claim_type_id == ct.id,
                ClaimTypeDocumentRequirement.document_type_id == dt.id,
            )
            .first()
        )
        if existing is None:
            db.add(
                ClaimTypeDocumentRequirement(
                    claim_type_id=ct.id,
                    document_type_id=dt.id,
                    is_mandatory=req["is_mandatory"],
                    display_order=req["order"],
                )
            )
            created["claim_type_document_requirements"] += 1

    db.commit()
    return created


def main() -> None:
    session_factory = get_session_local()
    with session_factory() as db:
        summary = seed_lookups(db)
    print("Seed completed (idempotent). Created rows:", summary)


if __name__ == "__main__":
    main()
