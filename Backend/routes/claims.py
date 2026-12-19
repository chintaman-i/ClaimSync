"""
Claim registration, tracking, completeness, review queue, and status update routes.

Rules enforced:
- Claimants can only view/create/submit claims for policies where they are the
  linked policyholder or an eligible nominee (nominees auto-bound to their own record).
- Claims support DRAFT (submitted_at=NULL) and explicit transition to SUBMITTED.
- Final human decisions (APPROVED, REJECTED, SETTLED) require ADMIN or CLAIMS_OFFICER
  and record decided_by_user_id + decided_at. AI never sets final decisions.
- Every status transition logs an entry in claim_status_history.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from database import get_db
from models import (
    Claim,
    ClaimStatusHistory,
    ClaimType,
    Document,
    DocumentType,
    OcrResult,
    Policy,
    User,
    VerificationResult,
    utc_now,
)
from schemas import (
    ClaimCreate,
    ClaimDetailResponse,
    ClaimDraftUpdate,
    ClaimResponse,
    ClaimStatusHistoryResponse,
    ClaimStatusUpdateRequest,
    ClaimTypeResponse,
    DocumentSummaryResponse,
    DocumentTypeResponse,
    VerificationResultResponse,
)
from services.firebase_auth import (
    DECISION_ROLES,
    STAFF_ROLES,
    ensure_claim_access,
    get_current_user,
    require_staff,
    resolve_claim_submission_ownership,
)
from utils.helpers import (
    compute_claim_completeness,
    generate_claim_number,
    get_accessible_claim_ids,
    get_claim_by_identifier,
)

router = APIRouter(tags=["Claims"])

FINAL_DECISION_STATUSES = {"APPROVED", "REJECTED", "SETTLED"}


def _serialize_claim(claim: Claim) -> ClaimResponse:
    return ClaimResponse(
        id=claim.id,
        claim_number=claim.claim_number,
        policy_id=claim.policy_id,
        policy_number=claim.policy.policy_number if claim.policy else None,
        policyholder_id=claim.policyholder_id,
        policyholder_name=claim.policyholder.full_name if claim.policyholder else None,
        claimant_user_id=claim.claimant_user_id,
        nominee_id=claim.nominee_id,
        claim_type_id=claim.claim_type_id,
        claim_type_name=claim.claim_type.name if claim.claim_type else None,
        assigned_officer_id=claim.assigned_officer_id,
        assigned_officer_name=claim.assigned_officer.full_name if claim.assigned_officer else None,
        incident_date=claim.incident_date,
        claim_amount=claim.claim_amount,
        description=claim.description,
        intake_notes=claim.intake_notes,
        status=claim.status,
        priority=claim.priority,
        completeness_score=claim.completeness_score,
        missing_document_count=claim.missing_document_count,
        has_suspicious_flags=claim.has_suspicious_flags,
        admin_remarks=claim.admin_remarks,
        decided_by_user_id=claim.decided_by_user_id,
        decided_at=claim.decided_at,
        decision_reason=claim.decision_reason,
        submitted_at=claim.submitted_at,
        reviewed_at=claim.reviewed_at,
        created_at=claim.created_at,
    )


def _serialize_doc_summary(
    db: Session,
    doc: Document,
    *,
    allowed_claim_ids: set[int] | None = None,
) -> DocumentSummaryResponse:
    latest_ocr = (
        db.query(OcrResult)
        .filter(OcrResult.document_id == doc.id, OcrResult.is_latest.is_(True))
        .first()
    )
    doc_type = doc.classified_document_type or doc.declared_document_type
    cls_conf = doc.analysis.classification_confidence if doc.analysis else None
    dup_ref_id = doc.duplicate_of_document_id
    if dup_ref_id is not None and allowed_claim_ids is not None:
        ref_claim_id = (
            db.query(Document.claim_id).filter(Document.id == dup_ref_id).scalar()
        )
        if ref_claim_id not in allowed_claim_ids:
            dup_ref_id = None
    return DocumentSummaryResponse(
        id=doc.id,
        claim_id=doc.claim_id,
        claim_number=doc.claim.claim_number if doc.claim else None,
        original_filename=doc.original_filename,
        file_extension=doc.file_extension,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        sha256_hash=doc.sha256_hash,
        declared_document_type_id=doc.declared_document_type_id,
        classified_document_type_id=doc.classified_document_type_id,
        document_type_name=doc_type.name if doc_type else "Unknown",
        ocr_status=doc.ocr_status,
        ocr_confidence=latest_ocr.ocr_confidence if latest_ocr else None,
        classification_confidence=cls_conf,
        is_duplicate=doc.is_duplicate,
        duplicate_of_document_id=dup_ref_id,
        is_suspicious=doc.is_suspicious,
        uploaded_at=doc.uploaded_at,
    )


@router.get("/api/claim-types", response_model=list[ClaimTypeResponse])
def list_claim_types(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ClaimType]:
    return db.query(ClaimType).filter(ClaimType.is_active.is_(True)).order_by(ClaimType.id).all()


@router.get("/api/document-types", response_model=list[DocumentTypeResponse])
def list_document_types(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentType]:
    return (
        db.query(DocumentType)
        .filter(DocumentType.is_active.is_(True))
        .order_by(DocumentType.id)
        .all()
    )


@router.get("/api/claims/review-queue", response_model=list[ClaimResponse])
def get_review_queue(
    priority: str | None = Query(default=None),
    _staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> list[ClaimResponse]:
    queue_statuses = ("SUBMITTED", "PENDING_DOCUMENTS", "UNDER_REVIEW", "ADDITIONAL_INFO_REQUIRED")
    query = (
        db.query(Claim)
        .options(
            joinedload(Claim.policy),
            joinedload(Claim.policyholder),
            joinedload(Claim.claim_type),
            joinedload(Claim.assigned_officer),
        )
        .filter(Claim.status.in_(queue_statuses))
    )
    if priority and priority.upper() != "ALL":
        query = query.filter(Claim.priority == priority.upper())
    rows = query.order_by(Claim.has_suspicious_flags.desc(), Claim.submitted_at.asc().nullslast()).all()
    return [_serialize_claim(c) for c in rows]


@router.get("/api/claims", response_model=list[ClaimResponse])
def list_claims(
    claim_status: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ClaimResponse]:
    query = db.query(Claim).options(
        joinedload(Claim.policy),
        joinedload(Claim.policyholder),
        joinedload(Claim.claim_type),
        joinedload(Claim.assigned_officer),
    )
    if current_user.role_code not in STAFF_ROLES:
        allowed_claim_ids = get_accessible_claim_ids(db, current_user)
        if not allowed_claim_ids:
            return []
        query = query.filter(Claim.id.in_(allowed_claim_ids))

    if claim_status and claim_status.upper() != "ALL":
        query = query.filter(Claim.status == claim_status.upper())

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(Claim.claim_number.ilike(pattern))

    rows = query.order_by(Claim.created_at.desc()).all()
    return [_serialize_claim(c) for c in rows]


@router.post("/api/claims", response_model=ClaimResponse, status_code=status.HTTP_201_CREATED)
def create_claim(
    payload: ClaimCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClaimResponse:
    # Resolve policy_id from either policy_id or policy_number
    target_policy_id = payload.policy_id
    if target_policy_id is None:
        if not payload.policy_number:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide either policy_id or policy_number.",
            )
        policy_lookup = (
            db.query(Policy)
            .filter(func.lower(Policy.policy_number) == payload.policy_number.strip().lower())
            .first()
        )
        if policy_lookup is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Policy not found.")
        target_policy_id = policy_lookup.id

    # Strict server-side ownership & nominee binding check
    policy, policyholder_id, nominee_id = resolve_claim_submission_ownership(
        db, current_user, target_policy_id, payload.nominee_id
    )

    if payload.claim_amount > policy.sum_assured:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Claim amount ({payload.claim_amount}) exceeds policy sum assured ({policy.sum_assured}).",
        )

    # Resolve claim type
    if payload.claim_type_id is not None:
        claim_type = db.query(ClaimType).filter(ClaimType.id == payload.claim_type_id).first()
    else:
        code = (payload.claim_type_code or "DEATH").strip().upper()
        claim_type = db.query(ClaimType).filter(ClaimType.code == code).first()
    if claim_type is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim type not found.")

    now = utc_now()
    initial_status = "SUBMITTED" if payload.submit_immediately else "DRAFT"
    claim = Claim(
        claim_number=generate_claim_number(db, now),
        policy_id=policy.id,
        policyholder_id=policyholder_id,
        claimant_user_id=current_user.id,
        nominee_id=nominee_id,
        claim_type_id=claim_type.id,
        incident_date=payload.incident_date,
        claim_amount=payload.claim_amount,
        description=payload.description,
        intake_notes=payload.intake_notes,
        status=initial_status,
        priority="NORMAL",
        submitted_at=now if payload.submit_immediately else None,
        created_at=now,
        updated_at=now,
    )
    db.add(claim)
    db.flush()

    compute_claim_completeness(db, claim)

    db.add(
        ClaimStatusHistory(
            claim_id=claim.id,
            changed_by_user_id=current_user.id,
            previous_status=None,
            new_status=initial_status,
            action="Claim submitted" if payload.submit_immediately else "Draft created",
            actor_role=current_user.role_code,
            remarks=payload.intake_notes,
            is_ai_note=False,
            created_at=now,
        )
    )
    db.commit()
    db.refresh(claim)
    return _serialize_claim(claim)


@router.get("/api/claims/{claim_identifier}", response_model=ClaimDetailResponse)
def get_claim_detail(
    claim_identifier: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClaimDetailResponse:
    claim = get_claim_by_identifier(db, claim_identifier)
    ensure_claim_access(db, current_user, claim)

    docs = (
        db.query(Document)
        .options(
            joinedload(Document.claim),
            joinedload(Document.declared_document_type),
            joinedload(Document.classified_document_type),
            joinedload(Document.analysis),
        )
        .filter(Document.claim_id == claim.id)
        .order_by(Document.uploaded_at.desc())
        .all()
    )
    checks = (
        db.query(VerificationResult)
        .filter(VerificationResult.claim_id == claim.id)
        .order_by(VerificationResult.checked_at.desc(), VerificationResult.id.desc())
        .all()
    )
    history = (
        db.query(ClaimStatusHistory)
        .options(joinedload(ClaimStatusHistory.changed_by))
        .filter(ClaimStatusHistory.claim_id == claim.id)
        .order_by(ClaimStatusHistory.created_at.desc())
        .all()
    )

    allowed_claim_ids_set = (
        None
        if current_user.role_code in STAFF_ROLES
        else set(get_accessible_claim_ids(db, current_user))
    )
    base = _serialize_claim(claim).model_dump()
    return ClaimDetailResponse(
        **base,
        documents=[_serialize_doc_summary(db, d, allowed_claim_ids=allowed_claim_ids_set) for d in docs],
        verification_results=[VerificationResultResponse.model_validate(v) for v in checks],
        status_history=[
            ClaimStatusHistoryResponse(
                id=h.id,
                claim_id=h.claim_id,
                changed_by_user_id=h.changed_by_user_id,
                changed_by_name=h.changed_by.full_name if h.changed_by else "System",
                previous_status=h.previous_status,
                new_status=h.new_status,
                action=h.action,
                actor_role=h.actor_role,
                remarks=h.remarks,
                is_ai_note=h.is_ai_note,
                created_at=h.created_at,
            )
            for h in history
        ],
    )


@router.patch("/api/claims/{claim_id}", response_model=ClaimResponse)
def update_draft_claim(
    claim_id: int,
    payload: ClaimDraftUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClaimResponse:
    claim = get_claim_by_identifier(db, claim_id)
    ensure_claim_access(db, current_user, claim)
    if claim.status != "DRAFT":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only DRAFT claims can be edited directly.",
        )

    updates = payload.model_dump(exclude_unset=True)
    if "claim_amount" in updates and updates["claim_amount"] > claim.policy.sum_assured:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Claim amount exceeds policy sum assured.",
        )

    for key, value in updates.items():
        setattr(claim, key, value)
    claim.updated_at = utc_now()
    db.commit()
    db.refresh(claim)
    return _serialize_claim(claim)


@router.post("/api/claims/{claim_id}/submit", response_model=ClaimResponse)
def submit_draft_claim(
    claim_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClaimResponse:
    claim = get_claim_by_identifier(db, claim_id)
    ensure_claim_access(db, current_user, claim)
    if claim.status != "DRAFT":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only DRAFT claims can be submitted (current status: {claim.status}).",
        )

    now = utc_now()
    prev = claim.status
    claim.status = "SUBMITTED"
    claim.submitted_at = now
    claim.updated_at = now
    compute_claim_completeness(db, claim)

    db.add(
        ClaimStatusHistory(
            claim_id=claim.id,
            changed_by_user_id=current_user.id,
            previous_status=prev,
            new_status="SUBMITTED",
            action="Claim submitted",
            actor_role=current_user.role_code,
            remarks="Draft claim submitted for review.",
            is_ai_note=False,
            created_at=now,
        )
    )
    db.commit()
    db.refresh(claim)
    return _serialize_claim(claim)


@router.get("/api/claims/{claim_identifier}/completeness")
def get_claim_completeness(
    claim_identifier: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    claim = get_claim_by_identifier(db, claim_identifier)
    ensure_claim_access(db, current_user, claim)
    result = compute_claim_completeness(db, claim)
    db.commit()
    return result


@router.get(
    "/api/claims/{claim_identifier}/verification",
    response_model=list[VerificationResultResponse],
)
def get_claim_verification_results(
    claim_identifier: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[VerificationResult]:
    claim = get_claim_by_identifier(db, claim_identifier)
    ensure_claim_access(db, current_user, claim)
    return (
        db.query(VerificationResult)
        .filter(VerificationResult.claim_id == claim.id)
        .order_by(VerificationResult.checked_at.desc(), VerificationResult.id.desc())
        .all()
    )


@router.patch("/api/claims/{claim_identifier}/status", response_model=ClaimResponse)
def update_claim_status(
    claim_identifier: str,
    payload: ClaimStatusUpdateRequest,
    current_user: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> ClaimResponse:
    claim = get_claim_by_identifier(db, claim_identifier)
    new_status = payload.status.upper()

    # Final human decisions require ADMIN or CLAIMS_OFFICER (never VERIFIER / AI)
    if new_status in FINAL_DECISION_STATUSES and current_user.role_code not in DECISION_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Only {', '.join(DECISION_ROLES)} may make final claim decisions "
                f"(APPROVED, REJECTED, SETTLED)."
            ),
        )

    now = utc_now()
    prev_status = claim.status
    claim.status = new_status
    claim.reviewed_at = now
    claim.updated_at = now
    if claim.submitted_at is None:
        claim.submitted_at = now
    if payload.remarks:
        claim.admin_remarks = payload.remarks

    if new_status in FINAL_DECISION_STATUSES:
        claim.decided_by_user_id = current_user.id
        claim.decided_at = now
        claim.decision_reason = payload.decision_reason or payload.remarks

    db.add(
        ClaimStatusHistory(
            claim_id=claim.id,
            changed_by_user_id=current_user.id,
            previous_status=prev_status,
            new_status=new_status,
            action=f"Status changed to {new_status}",
            actor_role=current_user.role_code,
            remarks=payload.remarks or payload.decision_reason,
            is_ai_note=False,
            created_at=now,
        )
    )
    db.commit()
    db.refresh(claim)
    return _serialize_claim(claim)
