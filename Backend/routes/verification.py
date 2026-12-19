"""
AI-assisted verification routes (decision-support only).

Never automatically approves or rejects any claim.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import get_db
from models import User, VerificationResult
from schemas import VerificationResultResponse
from services.firebase_auth import (
    ensure_claim_access,
    get_current_user,
    require_verification_role,
)
from services.verification import run_claim_verification
from utils.helpers import get_claim_by_identifier

router = APIRouter(prefix="/api/verification", tags=["Verification"])


class VerificationRunRequest(BaseModel):
    claim_id: str | int


@router.post("/run")
def run_verification(
    payload: VerificationRunRequest,
    current_user: User = Depends(require_verification_role),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    claim = get_claim_by_identifier(db, payload.claim_id)
    summary = run_claim_verification(
        db,
        claim,
        triggered_by_user_id=current_user.id,
        triggered_by_role=current_user.role_code,
    )
    rows = (
        db.query(VerificationResult)
        .filter(VerificationResult.claim_id == claim.id)
        .order_by(VerificationResult.id.asc())
        .all()
    )
    return {
        **summary,
        "results": [VerificationResultResponse.model_validate(r).model_dump() for r in rows],
    }


@router.get("/{claim_identifier}", response_model=list[VerificationResultResponse])
def get_verification_results(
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


@router.patch("/results/{result_id}/review", response_model=VerificationResultResponse)
def mark_verification_result_reviewed(
    result_id: int,
    _staff: User = Depends(require_verification_role),
    db: Session = Depends(get_db),
) -> VerificationResult:
    row = db.query(VerificationResult).filter(VerificationResult.id == result_id).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Verification result not found.",
        )
    row.is_human_reviewed = True
    db.commit()
    db.refresh(row)
    return row
