"""
Shared helper utilities for ClaimSync backend.

Includes:
- Human-readable ID generation (claim_number, holder_code)
- Safe claim lookup by numeric id or claim_number
- Claim document completeness calculation using claim_type_document_requirements
- Policy/claim lookup helpers for RBAC ownership checks
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from models import (
    Claim,
    ClaimTypeDocumentRequirement,
    Document,
    DocumentType,
    Nominee,
    Policy,
    Policyholder,
    User,
)
from services.firebase_auth import STAFF_ROLES


def generate_claim_number(db: Session, when: datetime | None = None) -> str:
    """Generate a readable claim number like CLM-2026-00001."""
    now = when or datetime.now(timezone.utc)
    prefix = f"CLM-{now.year}-"
    existing_count = db.query(func.count(Claim.id)).scalar() or 0
    candidate_num = int(existing_count) + 1
    while True:
        candidate = f"{prefix}{candidate_num:05d}"
        exists = db.query(Claim.id).filter(Claim.claim_number == candidate).first()
        if exists is None:
            return candidate
        candidate_num += 1


def generate_holder_code(db: Session) -> str:
    """Generate a readable policyholder code like PH-00001."""
    existing_count = db.query(func.count(Policyholder.id)).scalar() or 0
    candidate_num = int(existing_count) + 1
    while True:
        candidate = f"PH-{candidate_num:05d}"
        exists = db.query(Policyholder.id).filter(Policyholder.holder_code == candidate).first()
        if exists is None:
            return candidate
        candidate_num += 1


def get_claim_by_identifier(db: Session, claim_identifier: str | int) -> Claim:
    """Look up a Claim by integer id or string claim_number."""
    ident = str(claim_identifier).strip()
    claim: Claim | None = None
    if ident.isdigit():
        claim = db.query(Claim).filter(Claim.id == int(ident)).first()
    if claim is None:
        claim = db.query(Claim).filter(Claim.claim_number == ident).first()
    if claim is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Claim '{ident}' not found.",
        )
    return claim


def get_accessible_policy_ids(db: Session, current_user: User) -> list[int]:
    """Return policy IDs a CLAIMANT user is authorized to view (as policyholder or nominee)."""
    policy_ids: set[int] = set()

    ph = db.query(Policyholder).filter(Policyholder.user_id == current_user.id).first()
    if ph is not None:
        rows = db.query(Policy.id).filter(Policy.policyholder_id == ph.id).all()
        policy_ids.update(r[0] for r in rows)

    nominee_rows = db.query(Nominee.policy_id).filter(Nominee.user_id == current_user.id).all()
    policy_ids.update(r[0] for r in nominee_rows)
    return sorted(policy_ids)


def get_accessible_claim_ids(db: Session, current_user: User) -> list[int]:
    """
    Return claim IDs a CLAIMANT user is strictly authorized to access.

    Rules (matching ensure_claim_access):
    - Linked policyholder (policyholders.user_id == current_user.id): claims on their policies.
    - Eligible nominee (nominees.user_id == current_user.id):
        * claims bound to THAT nominee record (claims.nominee_id == nominee.id), OR
        * un-bound claims (claims.nominee_id IS NULL) submitted by current_user themselves.
    A nominee CANNOT access another nominee's claim even on the same policy.
    """
    claim_ids: set[int] = set()

    ph = db.query(Policyholder).filter(Policyholder.user_id == current_user.id).first()
    if ph is not None:
        rows = db.query(Claim.id).filter(Claim.policyholder_id == ph.id).all()
        claim_ids.update(r[0] for r in rows)

    nominee_rows = (
        db.query(Nominee.id, Nominee.policy_id)
        .filter(Nominee.user_id == current_user.id)
        .all()
    )
    if nominee_rows:
        nominee_ids = [r[0] for r in nominee_rows]
        nominee_policy_ids = [r[1] for r in nominee_rows]
        bound_rows = db.query(Claim.id).filter(Claim.nominee_id.in_(nominee_ids)).all()
        claim_ids.update(r[0] for r in bound_rows)
        own_unbound_rows = (
            db.query(Claim.id)
            .filter(
                Claim.policy_id.in_(nominee_policy_ids),
                Claim.nominee_id.is_(None),
                Claim.claimant_user_id == current_user.id,
            )
            .all()
        )
        claim_ids.update(r[0] for r in own_unbound_rows)

    return sorted(claim_ids)


def ensure_policy_access(db: Session, current_user: User, policy: Policy) -> None:
    """Allow staff or the linked policyholder / eligible nominee for a policy."""
    if current_user.role_code in STAFF_ROLES:
        return
    if policy.id not in get_accessible_policy_ids(db, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. You are not authorized to access this policy.",
        )


def compute_claim_completeness(db: Session, claim: Claim) -> dict[str, Any]:
    """
    Compare uploaded documents against claim_type_document_requirements.

    Uses classified_document_type_id first, falling back to declared_document_type_id
    so claimants get immediate feedback even before OCR completes.
    Also updates claim.completeness_score and claim.missing_document_count in memory.
    """
    requirements = (
        db.query(ClaimTypeDocumentRequirement, DocumentType)
        .join(DocumentType, DocumentType.id == ClaimTypeDocumentRequirement.document_type_id)
        .filter(ClaimTypeDocumentRequirement.claim_type_id == claim.claim_type_id)
        .order_by(ClaimTypeDocumentRequirement.display_order)
        .all()
    )

    docs = db.query(Document).filter(Document.claim_id == claim.id).all()
    present_doc_type_ids: set[int] = set()
    docs_by_type: dict[int, list[Document]] = {}
    for doc in docs:
        effective_type_id = doc.classified_document_type_id or doc.declared_document_type_id
        if effective_type_id is not None:
            present_doc_type_ids.add(effective_type_id)
            docs_by_type.setdefault(effective_type_id, []).append(doc)

    checklist: list[dict[str, Any]] = []
    mandatory_total = 0
    mandatory_uploaded = 0
    missing_count = 0

    for req, doc_type in requirements:
        matched_docs = docs_by_type.get(doc_type.id, [])
        is_uploaded = len(matched_docs) > 0
        if req.is_mandatory:
            mandatory_total += 1
            if is_uploaded:
                mandatory_uploaded += 1
            else:
                missing_count += 1

        notes: list[str] = []
        if not is_uploaded:
            notes.append("Required document not uploaded yet." if req.is_mandatory else "Optional document.")
        else:
            if any(d.is_duplicate for d in matched_docs):
                notes.append("Duplicate upload flagged for human review.")
            if any(d.is_suspicious for d in matched_docs):
                notes.append("Suspicious indicator flagged for human review.")
            if all(d.ocr_status in ("FAILED", "UNREADABLE") for d in matched_docs):
                notes.append("OCR unreadable/failed; manual inspection recommended.")

        checklist.append(
            {
                "id": req.id,
                "document_type_id": doc_type.id,
                "code": doc_type.code,
                "name": doc_type.name,
                "mandatory": req.is_mandatory,
                "status": "Uploaded" if is_uploaded else "Missing",
                "notes": " ".join(notes) if notes else (req.notes or "Received"),
                "uploaded_count": len(matched_docs),
            }
        )

    score = (
        Decimal(round((mandatory_uploaded / mandatory_total) * 100, 2))
        if mandatory_total > 0
        else Decimal("100.00")
    )

    claim.completeness_score = score
    claim.missing_document_count = missing_count

    return {
        "claim_id": claim.id,
        "claim_number": claim.claim_number,
        "score": float(score),
        "requiredCount": mandatory_total,
        "uploadedCount": mandatory_uploaded,
        "missingCount": missing_count,
        "totalDocumentsAttached": len(docs),
        "checklist": checklist,
    }


def validate_nominee_share_total(
    db: Session,
    policy_id: int,
    new_share: Decimal,
    *,
    exclude_nominee_id: int | None = None,
) -> Decimal:
    """
    Lock the parent policy row and verify SUM(share_percentage) <= 100.00%.
    Prevents race conditions when two nominees are added/edited concurrently.
    """
    policy = db.query(Policy).filter(Policy.id == policy_id).with_for_update().first()
    if policy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Policy not found.",
        )

    query = db.query(func.coalesce(func.sum(Nominee.share_percentage), Decimal("0.00"))).filter(
        Nominee.policy_id == policy_id
    )
    if exclude_nominee_id is not None:
        query = query.filter(Nominee.id != exclude_nominee_id)

    current_total = Decimal(str(query.scalar() or "0.00"))
    projected = current_total + Decimal(str(new_share))
    if projected > Decimal("100.00"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Total nominee share cannot exceed 100%. "
                f"Current share total is {current_total}%, requested {new_share}% "
                f"(would equal {projected}%)."
            ),
        )
    return projected
