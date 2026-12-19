"""
Admin, staff user management, assignment, audit log, and dashboard summary routes.

Provides frontend-compatible aliases (/api/users, /api/audit-logs, /api/reports/summary,
/api/dashboard/summary) alongside /api/admin/* paths.

Security rules for user management:
- Every user-management endpoint enforces ADMIN role on the backend (HTTP 403 otherwise).
- Passwords are NEVER stored in PostgreSQL or logged.
- Partial Firebase/PostgreSQL creation failures are rolled back cleanly so orphaned
  accounts are not left behind.
- Self-demotion, self-deactivation, and removing/deactivating the last active ADMIN
  are strictly prevented.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from firebase_admin import auth as fb_auth
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from database import get_db
from models import (
    Claim,
    ClaimStatusHistory,
    Document,
    OcrResult,
    Role,
    User,
    VerificationResult,
    utc_now,
)
from schemas import (
    AdminUserCreateRequest,
    AdminUserCreateResponse,
    AdminUserRoleUpdateRequest,
    AdminUserStatusUpdateRequest,
    ClaimAssignRequest,
    FollowupCreateRequest,
    RoleResponse,
    UserAuthResponse,
)
from services.classification import load_evaluation_report
from services.firebase_auth import (
    ROLE_ADMIN,
    STAFF_ROLES,
    FirebaseNotConfiguredError,
    create_firebase_user,
    delete_firebase_user,
    get_current_user,
    get_role_by_code,
    require_admin,
    require_assignment_role,
    require_staff,
)
from utils.helpers import get_accessible_claim_ids, get_claim_by_identifier

router = APIRouter(tags=["Admin & Reporting"])
audit_logger = logging.getLogger("claimsync.admin_audit")


def _count_active_admins(db: Session, *, for_update: bool = False) -> int:
    admin_role = get_role_by_code(db, ROLE_ADMIN)
    if admin_role is None:
        return 0
    query = db.query(User).filter(
        User.role_id == admin_role.id,
        User.is_active.is_(True),
    )
    if for_update:
        # Lock rows in PostgreSQL to prevent concurrent last-admin removal
        rows = query.with_for_update().all()
        return len(rows)
    return int(query.count())


def _list_users_impl(
    db: Session,
    role_filter: str | None,
    search: str | None = None,
) -> list[User]:
    query = db.query(User).options(joinedload(User.role))
    if role_filter and role_filter.upper() not in ("ALL", "ALL ROLES"):
        mapping = {
            "ADMIN": "ADMIN",
            "CLAIMS OFFICER": "CLAIMS_OFFICER",
            "CLAIMS_OFFICER": "CLAIMS_OFFICER",
            "VERIFIER": "VERIFIER",
            "REVIEWER": "VERIFIER",
            "CLAIMANT": "CLAIMANT",
        }
        code = mapping.get(role_filter.strip().upper(), role_filter.strip().upper())
        role = get_role_by_code(db, code)
        if role is None:
            return []
        query = query.filter(User.role_id == role.id)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(
            (User.email.ilike(pattern)) | (User.full_name.ilike(pattern))
        )

    return query.order_by(User.id.asc()).all()


@router.get("/api/admin/roles", response_model=list[RoleResponse])
def admin_list_roles(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[Role]:
    return db.query(Role).order_by(Role.id.asc()).all()


@router.get("/api/roles", response_model=list[RoleResponse])
def list_roles_alias(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[Role]:
    return db.query(Role).order_by(Role.id.asc()).all()


@router.get("/api/admin/staff", response_model=list[UserAuthResponse])
def list_staff_users(
    _staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> list[User]:
    """List active staff accounts (ADMIN, CLAIMS_OFFICER, VERIFIER) for claim assignment."""
    roles = db.query(Role).filter(Role.role_code.in_(STAFF_ROLES)).all()
    role_ids = [r.id for r in roles]
    if not role_ids:
        return []
    return (
        db.query(User)
        .options(joinedload(User.role))
        .filter(User.role_id.in_(role_ids), User.is_active.is_(True))
        .order_by(User.full_name.asc())
        .all()
    )


@router.get("/api/admin/users", response_model=list[UserAuthResponse])
def admin_list_users(
    role: str | None = Query(default=None),
    search: str | None = Query(default=None),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[User]:
    return _list_users_impl(db, role, search)


@router.get("/api/users", response_model=list[UserAuthResponse])
def list_users_alias(
    role: str | None = Query(default=None),
    search: str | None = Query(default=None),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[User]:
    return _list_users_impl(db, role, search)


@router.post(
    "/api/admin/users",
    response_model=AdminUserCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def admin_create_user(
    payload: AdminUserCreateRequest,
    current_admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminUserCreateResponse:
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a valid email address.",
        )

    role = get_role_by_code(db, payload.role_code.upper())
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role '{payload.role_code}'. Must match an existing role in the database.",
        )

    existing_db_user = db.query(User).filter(User.email == email).first()
    if existing_db_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists in PostgreSQL.",
        )

    full_name = " ".join(
        part for part in (payload.first_name.strip(), payload.last_name.strip()) if part
    ) or email.split("@")[0]

    # Step 1: Create account in Firebase Authentication (never store password in PostgreSQL)
    try:
        fb_user = create_firebase_user(
            email=email,
            display_name=full_name,
            password=payload.initial_password,
            phone_number=payload.phone if payload.phone and payload.phone.startswith("+") else None,
        )
    except FirebaseNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except fb_auth.EmailAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists in Firebase Authentication.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid user details for Firebase Authentication: {exc}",
        ) from exc
    except Exception as exc:
        audit_logger.warning(
            "admin_create_user firebase_error actor_id=%s email=%s error=%s",
            current_admin.id,
            email,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not create Firebase Authentication account ({type(exc).__name__}).",
        ) from exc

    # Step 2: Insert PostgreSQL user record; roll back Firebase user if DB insert fails
    now = utc_now()
    new_user = User(
        firebase_uid=str(fb_user.uid),
        email=email,
        first_name=payload.first_name,
        last_name=payload.last_name,
        full_name=full_name,
        phone=payload.phone,
        role_id=role.id,
        role=role,
        is_active=True,
        last_login_at=None,
        created_at=now,
        updated_at=now,
    )
    try:
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
    except Exception as exc:
        db.rollback()
        try:
            delete_firebase_user(str(fb_user.uid))
            rollback_note = "Corresponding Firebase account was rolled back."
        except Exception as cleanup_exc:
            audit_logger.error(
                "admin_create_user firebase_rollback_failed uid=%s error=%s",
                fb_user.uid,
                type(cleanup_exc).__name__,
            )
            rollback_note = "Warning: manual cleanup of the Firebase account may be required."
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database error while creating user ({type(exc).__name__}). {rollback_note}",
        ) from exc

    audit_logger.info(
        "admin_user_created actor_id=%s actor_email=%s target_id=%s target_email=%s role=%s",
        current_admin.id,
        current_admin.email,
        new_user.id,
        new_user.email,
        role.role_code,
    )

    msg = (
        f"User created with role {role.role_code}. "
        "No invitation email was sent automatically; the user can set or reset their "
        "password anytime using 'Forgot password?' on the ClaimSync login page."
    )
    return AdminUserCreateResponse(
        **UserAuthResponse.model_validate(new_user).model_dump(),
        message=msg,
    )


@router.patch("/api/admin/users/{user_id}/role", response_model=UserAuthResponse)
def update_user_role(
    user_id: int,
    payload: AdminUserRoleUpdateRequest,
    current_admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> User:
    target = (
        db.query(User).options(joinedload(User.role)).filter(User.id == user_id).first()
    )
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    role = get_role_by_code(db, payload.role_code.upper())
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role '{payload.role_code}'. Must match an existing role in the database.",
        )

    old_role_code = target.role_code
    new_role_code = role.role_code

    if target.id == current_admin.id and new_role_code != ROLE_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot remove their own ADMIN role.",
        )

    if old_role_code == ROLE_ADMIN and new_role_code != ROLE_ADMIN and target.is_active:
        if _count_active_admins(db, for_update=True) <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot demote the last active ADMIN account.",
            )

    target.role_id = role.id
    target.role = role
    target.updated_at = utc_now()
    db.commit()
    db.refresh(target)

    audit_logger.info(
        "admin_user_role_updated actor_id=%s actor_email=%s target_id=%s target_email=%s old_role=%s new_role=%s",
        current_admin.id,
        current_admin.email,
        target.id,
        target.email,
        old_role_code,
        new_role_code,
    )
    return target


@router.patch("/api/admin/users/{user_id}/status", response_model=UserAuthResponse)
def update_user_active_status(
    user_id: int,
    payload: AdminUserStatusUpdateRequest,
    current_admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> User:
    if user_id == current_admin.id and not payload.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot deactivate their own account.",
        )
    target = (
        db.query(User).options(joinedload(User.role)).filter(User.id == user_id).first()
    )
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if target.role_code == ROLE_ADMIN and target.is_active and not payload.is_active:
        if _count_active_admins(db, for_update=True) <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot deactivate the last active ADMIN account.",
            )

    target.is_active = payload.is_active
    target.updated_at = utc_now()
    db.commit()
    db.refresh(target)

    audit_logger.info(
        "admin_user_status_updated actor_id=%s actor_email=%s target_id=%s target_email=%s is_active=%s",
        current_admin.id,
        current_admin.email,
        target.id,
        target.email,
        target.is_active,
    )
    return target


@router.patch("/api/admin/claims/{claim_identifier}/assign")
def assign_claim_officer(
    claim_identifier: str,
    payload: ClaimAssignRequest,
    current_user: User = Depends(require_assignment_role),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    claim = get_claim_by_identifier(db, claim_identifier)
    officer: User | None = None
    if payload.assigned_officer_id is not None:
        officer = (
            db.query(User)
            .options(joinedload(User.role))
            .filter(User.id == payload.assigned_officer_id)
            .first()
        )
        if officer is None or not officer.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Assigned officer not found or inactive.",
            )
        if officer.role_code not in STAFF_ROLES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Claims may only be assigned to staff users (ADMIN, CLAIMS_OFFICER, VERIFIER).",
            )

    now = utc_now()
    claim.assigned_officer_id = officer.id if officer else None
    claim.updated_at = now
    db.add(
        ClaimStatusHistory(
            claim_id=claim.id,
            changed_by_user_id=current_user.id,
            previous_status=claim.status,
            new_status=claim.status,
            action=(
                f"Assigned to {officer.full_name}" if officer else "Officer unassigned"
            ),
            actor_role=current_user.role_code,
            remarks=payload.remarks,
            is_ai_note=False,
            created_at=now,
        )
    )
    db.commit()
    return {
        "claim_id": claim.id,
        "claim_number": claim.claim_number,
        "assigned_officer_id": claim.assigned_officer_id,
        "assigned_officer_name": officer.full_name if officer else None,
    }


def _audit_logs_impl(db: Session, search: str | None) -> list[dict[str, Any]]:
    rows = (
        db.query(ClaimStatusHistory)
        .options(
            joinedload(ClaimStatusHistory.claim),
            joinedload(ClaimStatusHistory.changed_by),
        )
        .order_by(ClaimStatusHistory.created_at.desc())
        .limit(200)
        .all()
    )
    q = (search or "").strip().lower()
    out: list[dict[str, Any]] = []
    for h in rows:
        actor = "AI Verification" if h.is_ai_note else (h.changed_by.full_name if h.changed_by else "System")
        target = h.claim.claim_number if h.claim else str(h.claim_id)
        if q and not (
            q in actor.lower() or q in h.action.lower() or q in target.lower()
        ):
            continue
        out.append(
            {
                "id": h.id,
                "timestamp": h.created_at.isoformat(),
                "dateIso": h.created_at.date().isoformat(),
                "actor": actor,
                "actor_role": h.actor_role,
                "action": h.action,
                "target": target,
                "details": h.remarks or f"{h.previous_status or 'NEW'} → {h.new_status}",
                "is_ai_note": h.is_ai_note,
            }
        )
    return out


@router.get("/api/admin/audit-logs")
def admin_audit_logs(
    search: str | None = Query(default=None),
    _staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return _audit_logs_impl(db, search)


@router.get("/api/audit-logs")
def audit_logs_alias(
    search: str | None = Query(default=None),
    _staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return _audit_logs_impl(db, search)


def _summary_impl(db: Session, current_user: User) -> dict[str, Any]:
    query = db.query(Claim).options(joinedload(Claim.policyholder))
    is_staff = current_user.role_code in STAFF_ROLES
    if not is_staff:
        allowed_claim_ids = get_accessible_claim_ids(db, current_user)
        claims = (
            query.filter(Claim.id.in_(allowed_claim_ids)).order_by(Claim.created_at.desc()).all()
            if allowed_claim_ids
            else []
        )
    else:
        claims = query.order_by(Claim.created_at.desc()).all()

    total = len(claims)
    pending = sum(1 for c in claims if c.status in ("DRAFT", "SUBMITTED", "PENDING_DOCUMENTS"))
    under_review = sum(1 for c in claims if c.status in ("UNDER_REVIEW", "ADDITIONAL_INFO_REQUIRED"))
    approved = sum(1 for c in claims if c.status == "APPROVED")
    rejected = sum(1 for c in claims if c.status == "REJECTED")
    settled = sum(1 for c in claims if c.status == "SETTLED")
    completed = approved + rejected + settled
    flagged = sum(1 for c in claims if c.has_suspicious_flags)
    missing_docs_total = sum(int(c.missing_document_count or 0) for c in claims)
    claims_with_missing = sum(1 for c in claims if (c.missing_document_count or 0) > 0)

    turnarounds = [
        (c.reviewed_at - c.submitted_at).total_seconds() / 86400.0
        for c in claims
        if c.submitted_at is not None and c.reviewed_at is not None
    ]
    avg_turnaround = round(sum(turnarounds) / len(turnarounds), 1) if turnarounds else 0.0

    avg_completeness = (
        round(sum(float(c.completeness_score) for c in claims) / total, 1) if total > 0 else 0.0
    )

    if is_staff:
        avg_ocr = (
            db.query(func.avg(OcrResult.ocr_confidence))
            .filter(OcrResult.is_latest.is_(True), OcrResult.ocr_confidence.isnot(None))
            .scalar()
        )
        ocr_status_rows = (
            db.query(OcrResult.ocr_status, func.count(OcrResult.id))
            .filter(OcrResult.is_latest.is_(True))
            .group_by(OcrResult.ocr_status)
            .all()
        )
    elif claims:
        claim_ids = [c.id for c in claims]
        avg_ocr = (
            db.query(func.avg(OcrResult.ocr_confidence))
            .join(Document, Document.id == OcrResult.document_id)
            .filter(
                Document.claim_id.in_(claim_ids),
                OcrResult.is_latest.is_(True),
                OcrResult.ocr_confidence.isnot(None),
            )
            .scalar()
        )
        ocr_status_rows = (
            db.query(OcrResult.ocr_status, func.count(OcrResult.id))
            .join(Document, Document.id == OcrResult.document_id)
            .filter(
                Document.claim_id.in_(claim_ids),
                OcrResult.is_latest.is_(True),
            )
            .group_by(OcrResult.ocr_status)
            .all()
        )
    else:
        avg_ocr = None
        ocr_status_rows = []
    avg_ocr_val = round(float(avg_ocr), 1) if avg_ocr is not None else 0.0
    ocr_status_counts = {str(st): int(cnt) for st, cnt in ocr_status_rows}

    def pct(n: int) -> int:
        return round((n / total) * 100) if total > 0 else 0

    recent = [
        {
            "id": c.claim_number,
            "db_id": c.id,
            "holder": c.policyholder.full_name if c.policyholder else "—",
            "submitted": c.submitted_at.date().isoformat() if c.submitted_at else "Draft",
            "status": c.status,
            "completeness": f"{float(c.completeness_score):.0f}%",
        }
        for c in claims[:6]
    ]

    ml_report = load_evaluation_report() if current_user.role_code in STAFF_ROLES else None

    return {
        "total_claims": total,
        "pending_claims": pending,
        "under_review_claims": under_review,
        "approved_claims": approved,
        "rejected_claims": rejected,
        "settled_claims": settled,
        "completed_claims": completed,
        "flagged_claims": flagged,
        "missing_documents_total": missing_docs_total,
        "claims_with_missing_docs": claims_with_missing,
        "avgTurnaroundDays": str(avg_turnaround),
        "completenessAvg": f"{avg_completeness}%",
        "ocrAccuracy": f"{avg_ocr_val}%",
        "ocr_status_breakdown": ocr_status_counts,
        "status_breakdown": [
            {"label": "Approved / Settled", "percent": pct(approved + settled), "color": "#16a34a"},
            {"label": "Under review", "percent": pct(under_review), "color": "#0d9488"},
            {"label": "Pending", "percent": pct(pending), "color": "#d97706"},
            {"label": "Rejected", "percent": pct(rejected), "color": "#dc2626"},
        ],
        "recent_claims": recent,
        "ml_evaluation": ml_report,
    }


@router.get("/api/followups")
def list_followups(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """
    Live follow-ups & pending-document requests derived from existing 15 tables
    (claims, verification_results, claim_status_history) — no schema change required.
    """
    claim_q = db.query(Claim).options(
        joinedload(Claim.assigned_officer),
        joinedload(Claim.policyholder),
    )
    if current_user.role_code not in STAFF_ROLES:
        allowed_claim_ids = get_accessible_claim_ids(db, current_user)
        if not allowed_claim_ids:
            return []
        claim_q = claim_q.filter(Claim.id.in_(allowed_claim_ids))

    claims = claim_q.order_by(Claim.updated_at.desc()).all()
    items: list[dict[str, Any]] = []

    for c in claims:
        owner = c.assigned_officer.full_name if c.assigned_officer else "Unassigned"
        missing_rows = (
            db.query(VerificationResult)
            .filter(
                VerificationResult.claim_id == c.id,
                VerificationResult.verification_status.in_(["MISSING", "MISMATCH", "DUPLICATE", "UNREADABLE"]),
            )
            .all()
        )
        for vr in missing_rows:
            is_resolved = c.status in ("APPROVED", "REJECTED", "SETTLED") or vr.is_human_reviewed
            items.append(
                {
                    "id": f"vr-{vr.id}",
                    "claimId": c.claim_number,
                    "title": f"{vr.check_name}: {vr.extracted_value or vr.explanation or 'Action required'}",
                    "category": vr.check_category,
                    "owner": owner,
                    "dueDate": (c.submitted_at.date().isoformat() if c.submitted_at else "—"),
                    "status": "Resolved" if is_resolved else "Open",
                }
            )

        note_rows = (
            db.query(ClaimStatusHistory)
            .options(joinedload(ClaimStatusHistory.changed_by))
            .filter(
                ClaimStatusHistory.claim_id == c.id,
                ClaimStatusHistory.action == "Follow-up requested",
            )
            .order_by(ClaimStatusHistory.created_at.desc())
            .all()
        )
        for h in note_rows:
            items.append(
                {
                    "id": f"hist-{h.id}",
                    "claimId": c.claim_number,
                    "title": h.remarks or h.action,
                    "category": "manual_followup",
                    "owner": h.changed_by.full_name if h.changed_by else owner,
                    "dueDate": h.created_at.date().isoformat(),
                    "status": "Resolved" if c.status in ("APPROVED", "REJECTED", "SETTLED") else "Open",
                }
            )

    return items


@router.post("/api/followups", status_code=status.HTTP_201_CREATED)
def create_followup(
    payload: FollowupCreateRequest,
    current_user: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Record a follow-up request on a claim in claim_status_history."""
    claim = get_claim_by_identifier(db, payload.claim_id)
    now = utc_now()
    detail = payload.title.strip()
    if payload.due_date:
        detail = f"{detail} (Due: {payload.due_date.isoformat()})"
    if payload.remarks and payload.remarks.strip():
        detail = f"{detail} — {payload.remarks.strip()}"

    entry = ClaimStatusHistory(
        claim_id=claim.id,
        changed_by_user_id=current_user.id,
        previous_status=claim.status,
        new_status=claim.status,
        action="Follow-up requested",
        actor_role=current_user.role_code,
        remarks=detail,
        is_ai_note=False,
        created_at=now,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return {
        "id": f"hist-{entry.id}",
        "claimId": claim.claim_number,
        "title": detail,
        "owner": current_user.full_name,
        "dueDate": payload.due_date.isoformat() if payload.due_date else now.date().isoformat(),
        "status": "Open",
    }


@router.get("/api/reports/ml-evaluation")
def get_ml_evaluation_report(
    _staff: User = Depends(require_staff),
) -> dict[str, Any]:
    """Return actual held-out evaluation metrics from scripts/train_classifier.py."""
    report = load_evaluation_report()
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ML evaluation report not found. Run scripts/train_classifier.py first.",
        )
    return report


@router.get("/api/dashboard/summary")
def dashboard_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _summary_impl(db, current_user)


@router.get("/api/reports/summary")
def reports_summary(
    current_user: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _summary_impl(db, current_user)


@router.get("/api/admin/reports/summary")
def admin_reports_summary(
    current_user: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _summary_impl(db, current_user)


# ---------------------------------------------------------------------------
# ADMIN-only System Settings (runtime-scoped; approved 15-table schema has no
# system_settings table, so OCR/follow-up behavior and DB schema remain untouched).
# ---------------------------------------------------------------------------
_RUNTIME_SETTINGS: dict[str, int] = {
    "ocr_confidence_threshold": 75,
    "auto_followup_days": 7,
}


@router.get("/api/settings")
def get_system_settings(
    _admin: User = Depends(require_admin),
) -> dict[str, Any]:
    return {
        **_RUNTIME_SETTINGS,
        "persistence": "runtime_only",
        "note": "Preferences are stored in server memory (no system_settings table in the 15-table schema).",
    }


@router.put("/api/settings")
def update_system_settings(
    payload: dict[str, Any],
    current_admin: User = Depends(require_admin),
) -> dict[str, Any]:
    ocr_raw = payload.get("ocr_confidence_threshold", _RUNTIME_SETTINGS["ocr_confidence_threshold"])
    followup_raw = payload.get("auto_followup_days", _RUNTIME_SETTINGS["auto_followup_days"])
    try:
        ocr_val = int(ocr_raw)
        followup_val = int(followup_raw)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Settings values must be whole numbers.",
        ) from exc
    if not (0 <= ocr_val <= 100):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OCR confidence threshold must be between 0 and 100.",
        )
    if not (1 <= followup_val <= 90):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Follow-up reminder days must be between 1 and 90.",
        )
    _RUNTIME_SETTINGS["ocr_confidence_threshold"] = ocr_val
    _RUNTIME_SETTINGS["auto_followup_days"] = followup_val
    audit_logger.info(
        "admin_settings_updated actor_id=%s actor_email=%s ocr_threshold=%s followup_days=%s",
        current_admin.id,
        current_admin.email,
        ocr_val,
        followup_val,
    )
    return {
        **_RUNTIME_SETTINGS,
        "persistence": "runtime_only",
        "message": "Preferences saved for the current server session.",
    }
