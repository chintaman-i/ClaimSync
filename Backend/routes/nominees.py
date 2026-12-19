"""
Nominee management routes.

Locks the parent policy row (SELECT ... FOR UPDATE) inside a transaction whenever
creating or updating a nominee so total share_percentage per policy never exceeds 100%.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from database import get_db
from models import Nominee, Policy, Policyholder, Role, User, utc_now
from schemas import ClaimantOptionResponse, NomineeCreate, NomineeResponse, NomineeUpdate
from services.firebase_auth import ROLE_CLAIMANT, STAFF_ROLES, get_current_user, require_staff
from utils.helpers import (
    ensure_policy_access,
    get_accessible_policy_ids,
    validate_nominee_share_total,
)

router = APIRouter(tags=["Nominees"])


def _is_policyholder_owner(db: Session, current_user: User, policy: Policy) -> bool:
    ph = (
        db.query(Policyholder)
        .filter(Policyholder.id == policy.policyholder_id, Policyholder.user_id == current_user.id)
        .first()
    )
    return ph is not None


@router.get("/api/nominees", response_model=list[NomineeResponse])
def list_nominees(
    policy_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Nominee]:
    query = db.query(Nominee)
    is_staff = current_user.role_code in STAFF_ROLES
    if policy_id is not None:
        policy = db.query(Policy).filter(Policy.id == policy_id).first()
        if policy is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Policy not found.",
            )
        ensure_policy_access(db, current_user, policy)
        query = query.filter(Nominee.policy_id == policy_id)
        if not is_staff and not _is_policyholder_owner(db, current_user, policy):
            # Nominee claimants only see their own nominee record(s) on a shared policy
            query = query.filter(Nominee.user_id == current_user.id)
    elif not is_staff:
        allowed_policy_ids = get_accessible_policy_ids(db, current_user)
        if not allowed_policy_ids:
            return []
        owned_policyholder = (
            db.query(Policyholder).filter(Policyholder.user_id == current_user.id).first()
        )
        owned_policy_ids = (
            [r[0] for r in db.query(Policy.id).filter(Policy.policyholder_id == owned_policyholder.id).all()]
            if owned_policyholder is not None
            else []
        )
        query = query.filter(Nominee.policy_id.in_(allowed_policy_ids))
        if owned_policy_ids:
            query = query.filter(
                (Nominee.policy_id.in_(owned_policy_ids)) | (Nominee.user_id == current_user.id)
            )
        else:
            query = query.filter(Nominee.user_id == current_user.id)

    return query.order_by(Nominee.policy_id, Nominee.is_primary.desc(), Nominee.id).all()


def _validate_linked_claimant_user(db: Session, user_id: int) -> User:
    """Ensure a nominee can only be linked to an existing, active CLAIMANT user."""
    user = (
        db.query(User)
        .options(joinedload(User.role))
        .filter(User.id == user_id)
        .first()
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked user not found.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot link a nominee to an inactive user account.",
        )
    if user.role_code != ROLE_CLAIMANT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Only users with the '{ROLE_CLAIMANT}' role may be linked to a nominee record "
                f"(selected account has role '{user.role_code}')."
            ),
        )
    return user


@router.get("/api/nominees/claimant-options", response_model=list[ClaimantOptionResponse])
def list_claimant_options(
    search: str | None = Query(default=None),
    _staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> list[User]:
    """Return active CLAIMANT accounts (id, full_name, email only) for nominee linking."""
    claimant_role = db.query(Role).filter(Role.role_code == ROLE_CLAIMANT).first()
    if claimant_role is None:
        return []
    query = db.query(User).filter(
        User.role_id == claimant_role.id,
        User.is_active.is_(True),
    )
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(
            (User.full_name.ilike(pattern)) | (User.email.ilike(pattern))
        )
    return query.order_by(User.full_name.asc(), User.email.asc()).all()


@router.get("/api/policies/{policy_id}/nominees", response_model=list[NomineeResponse])
def list_policy_nominees(
    policy_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Nominee]:
    policy = db.query(Policy).filter(Policy.id == policy_id).first()
    if policy is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Policy not found.")
    ensure_policy_access(db, current_user, policy)
    query = db.query(Nominee).filter(Nominee.policy_id == policy_id)
    if current_user.role_code not in STAFF_ROLES and not _is_policyholder_owner(
        db, current_user, policy
    ):
        query = query.filter(Nominee.user_id == current_user.id)
    return query.order_by(Nominee.is_primary.desc(), Nominee.id).all()


@router.post(
    "/api/nominees",
    response_model=NomineeResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_nominee(
    payload: NomineeCreate,
    _staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> Nominee:
    if payload.user_id is not None:
        _validate_linked_claimant_user(db, payload.user_id)

    # Locks parent policy row and checks SUM(share_percentage) <= 100.00%
    validate_nominee_share_total(db, payload.policy_id, payload.share_percentage)

    now = utc_now()
    nominee = Nominee(
        policy_id=payload.policy_id,
        user_id=payload.user_id,
        full_name=payload.full_name.strip(),
        relationship_to_insured=payload.relationship_to_insured.strip(),
        date_of_birth=payload.date_of_birth,
        phone=payload.phone,
        email=payload.email,
        address=payload.address,
        id_proof_type=payload.id_proof_type,
        id_proof_last4=payload.id_proof_last4,
        share_percentage=payload.share_percentage,
        is_primary=payload.is_primary,
        created_at=now,
        updated_at=now,
    )
    db.add(nominee)
    db.commit()
    db.refresh(nominee)
    return nominee


@router.patch("/api/nominees/{nominee_id}", response_model=NomineeResponse)
def update_nominee(
    nominee_id: int,
    payload: NomineeUpdate,
    _staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> Nominee:
    nominee = db.query(Nominee).filter(Nominee.id == nominee_id).first()
    if nominee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nominee not found.")

    updates = payload.model_dump(exclude_unset=True)
    if "user_id" in updates and updates["user_id"] is not None:
        _validate_linked_claimant_user(db, updates["user_id"])

    if "share_percentage" in updates and updates["share_percentage"] is not None:
        validate_nominee_share_total(
            db,
            nominee.policy_id,
            updates["share_percentage"],
            exclude_nominee_id=nominee.id,
        )

    for key, value in updates.items():
        setattr(nominee, key, value)
    nominee.updated_at = utc_now()
    db.commit()
    db.refresh(nominee)
    return nominee
