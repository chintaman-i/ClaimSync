"""
Customer / Policyholder management routes.

Provides both /api/customers and /api/policyholders aliases so the backend
matches both the module specification and Policyholders.jsx cleanly.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import get_db
from models import Policy, Policyholder, User, utc_now
from schemas import PolicyholderCreate, PolicyholderResponse, PolicyholderUpdate
from services.firebase_auth import STAFF_ROLES, get_current_user, require_staff
from utils.helpers import generate_holder_code

router = APIRouter(tags=["Customers / Policyholders"])


def _serialize_policyholder(db: Session, ph: Policyholder) -> PolicyholderResponse:
    active_count = (
        db.query(func.count(Policy.id))
        .filter(Policy.policyholder_id == ph.id, Policy.status == "ACTIVE")
        .scalar()
        or 0
    )
    resp = PolicyholderResponse.model_validate(ph)
    resp.active_policies = int(active_count)
    return resp


def _list_impl(
    search: str | None,
    current_user: User,
    db: Session,
) -> list[PolicyholderResponse]:
    query = db.query(Policyholder)
    if current_user.role_code not in STAFF_ROLES:
        query = query.filter(Policyholder.user_id == current_user.id)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(
            (Policyholder.full_name.ilike(pattern))
            | (Policyholder.holder_code.ilike(pattern))
            | (Policyholder.email.ilike(pattern))
            | (Policyholder.phone.ilike(pattern))
        )
    rows = query.order_by(Policyholder.created_at.desc()).all()
    return [_serialize_policyholder(db, ph) for ph in rows]


@router.get("/api/customers", response_model=list[PolicyholderResponse])
def list_customers(
    search: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PolicyholderResponse]:
    return _list_impl(search, current_user, db)


@router.get("/api/policyholders", response_model=list[PolicyholderResponse])
def list_policyholders_alias(
    search: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PolicyholderResponse]:
    return _list_impl(search, current_user, db)


@router.get("/api/customers/me", response_model=PolicyholderResponse)
def get_my_policyholder_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PolicyholderResponse:
    ph = db.query(Policyholder).filter(Policyholder.user_id == current_user.id).first()
    if ph is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No policyholder profile is linked to your account yet.",
        )
    return _serialize_policyholder(db, ph)


@router.post(
    "/api/customers",
    response_model=PolicyholderResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_customer(
    payload: PolicyholderCreate,
    _staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> PolicyholderResponse:
    if payload.user_id is not None:
        user = db.query(User).filter(User.id == payload.user_id).first()
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked user not found.")
        taken = db.query(Policyholder).filter(Policyholder.user_id == payload.user_id).first()
        if taken is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This user is already linked to another policyholder profile.",
            )

    now = utc_now()
    ph = Policyholder(
        holder_code=generate_holder_code(db),
        user_id=payload.user_id,
        full_name=payload.full_name.strip(),
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        email=payload.email,
        phone=payload.phone,
        address=payload.address,
        id_proof_type=payload.id_proof_type,
        id_proof_last4=payload.id_proof_last4,
        kyc_status=payload.kyc_status,
        created_at=now,
        updated_at=now,
    )
    db.add(ph)
    db.commit()
    db.refresh(ph)
    return _serialize_policyholder(db, ph)


@router.get("/api/customers/{policyholder_id}", response_model=PolicyholderResponse)
def get_customer(
    policyholder_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PolicyholderResponse:
    ph = db.query(Policyholder).filter(Policyholder.id == policyholder_id).first()
    if ph is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Policyholder not found.")
    if current_user.role_code not in STAFF_ROLES and ph.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    return _serialize_policyholder(db, ph)


@router.patch("/api/customers/{policyholder_id}", response_model=PolicyholderResponse)
def update_customer(
    policyholder_id: int,
    payload: PolicyholderUpdate,
    _staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> PolicyholderResponse:
    ph = db.query(Policyholder).filter(Policyholder.id == policyholder_id).first()
    if ph is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Policyholder not found.")

    updates = payload.model_dump(exclude_unset=True)
    if "user_id" in updates and updates["user_id"] is not None:
        user = db.query(User).filter(User.id == updates["user_id"]).first()
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked user not found.")
        taken = (
            db.query(Policyholder)
            .filter(Policyholder.user_id == updates["user_id"], Policyholder.id != ph.id)
            .first()
        )
        if taken is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This user is already linked to another policyholder profile.",
            )

    for key, value in updates.items():
        setattr(ph, key, value)
    ph.updated_at = utc_now()
    db.commit()
    db.refresh(ph)
    return _serialize_policyholder(db, ph)
