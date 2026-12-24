"""
Firebase Admin SDK token verification, RBAC, and ownership authorization helpers.

Canonical roles (stored in the `roles` lookup table):
- ADMIN          : System administration, staff role assignment, final oversight
- CLAIMS_OFFICER : Claim assignment, review queue, status updates & human decisions
- VERIFIER       : OCR / AI verification flag review
- CLAIMANT       : Policyholder or eligible nominee self-service claim tracking

Security rules:
- Never create fake Firebase credentials or bypass token verification.
- Never auto-promote the first registered user to ADMIN.
- Public registration always assigns CLAIMANT.
- CLAIMANT access/submission requires ownership as the policyholder or eligible nominee.
- If Firebase credentials are missing, protected endpoints fail closed with HTTP 503.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import firebase_admin
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from firebase_admin import auth as fb_auth
from firebase_admin import credentials
from sqlalchemy.orm import Session, joinedload

from database import get_db
from models import Claim, Nominee, Policy, Policyholder, Role, User

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=BACKEND_DIR / ".env")

ROLE_ADMIN = "ADMIN"
ROLE_CLAIMS_OFFICER = "CLAIMS_OFFICER"
ROLE_VERIFIER = "VERIFIER"
ROLE_CLAIMANT = "CLAIMANT"

VALID_ROLES = (ROLE_ADMIN, ROLE_CLAIMS_OFFICER, ROLE_VERIFIER, ROLE_CLAIMANT)
STAFF_ROLES = (ROLE_ADMIN, ROLE_CLAIMS_OFFICER, ROLE_VERIFIER)
DECISION_ROLES = (ROLE_ADMIN, ROLE_CLAIMS_OFFICER)
ASSIGNMENT_ROLES = (ROLE_ADMIN, ROLE_CLAIMS_OFFICER)
VERIFICATION_ROLES = (ROLE_ADMIN, ROLE_CLAIMS_OFFICER, ROLE_VERIFIER)

# Reads "Authorization: Bearer <token>" without raising an opaque default error.
bearer_scheme = HTTPBearer(auto_error=False)


class FirebaseNotConfiguredError(RuntimeError):
    """Raised when Firebase Admin SDK credentials are missing or invalid."""


def _resolve_credentials_path() -> Path | None:
    """Resolve FIREBASE_CREDENTIALS_PATH from Backend/.env relative to Backend/."""
    raw_path = os.getenv("FIREBASE_CREDENTIALS_PATH", "").strip()
    if not raw_path:
        return None
    path = Path(raw_path)
    if not path.is_absolute():
        path = BACKEND_DIR / path
    return path


def is_firebase_configured() -> bool:
    """Return True if a Firebase service-account JSON file path is set and exists."""
    cred_path = _resolve_credentials_path()
    return cred_path is not None and cred_path.is_file()


def initialize_firebase() -> firebase_admin.App:
    """
    Lazily initialize Firebase Admin SDK using the local service-account JSON.

    Never falls back to fake credentials or disables verification.
    """
    if firebase_admin._apps:
        return firebase_admin.get_app()

    cred_path = _resolve_credentials_path()
    if cred_path is None:
        raise FirebaseNotConfiguredError(
            "FIREBASE_CREDENTIALS_PATH is not set in Backend/.env. "
            "Place your Firebase Admin service-account JSON locally and configure its path. "
            "Real authentication cannot be verified until credentials are provided."
        )
    if not cred_path.is_file():
        raise FirebaseNotConfiguredError(
            "The file specified by FIREBASE_CREDENTIALS_PATH was not found. "
            "Verify the path in Backend/.env."
        )

    project_id = os.getenv("FIREBASE_PROJECT_ID", "").strip() or None
    options = {"projectId": project_id} if project_id else None
    cred = credentials.Certificate(str(cred_path))
    return firebase_admin.initialize_app(cred, options=options)


def verify_firebase_token(id_token: str) -> dict[str, Any]:
    """Verify a Firebase ID token and return decoded claims."""
    initialize_firebase()
    return fb_auth.verify_id_token(id_token)


def create_firebase_user(
    *,
    email: str,
    display_name: str | None = None,
    password: str | None = None,
    phone_number: str | None = None,
) -> Any:
    """
    Create a Firebase Authentication user via Firebase Admin SDK.

    Never stores passwords in PostgreSQL and never exposes credentials.
    Raises FirebaseNotConfiguredError if Firebase Admin SDK is unconfigured.
    """
    initialize_firebase()
    kwargs: dict[str, Any] = {
        "email": email,
        "email_verified": False,
        "disabled": False,
    }
    if display_name:
        kwargs["display_name"] = display_name
    if password:
        kwargs["password"] = password
    if phone_number:
        kwargs["phone_number"] = phone_number
    return fb_auth.create_user(**kwargs)


def delete_firebase_user(uid: str) -> None:
    """Delete a Firebase Auth user (used only for rollback on partial creation failure)."""
    initialize_firebase()
    fb_auth.delete_user(uid)


def get_firebase_claims(
    http_credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any]:
    """Extract and verify the Bearer Firebase ID token from Authorization header."""
    if http_credentials is None or http_credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header. Expected: Bearer <Firebase ID token>.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = http_credentials.credentials.strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Empty Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        decoded = verify_firebase_token(token)
    except FirebaseNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except fb_auth.ExpiredIdTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firebase ID token has expired. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except fb_auth.RevokedIdTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firebase ID token has been revoked. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except (fb_auth.InvalidIdTokenError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Firebase ID token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not verify Firebase ID token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if not decoded.get("uid"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Verified token is missing the required 'uid' claim.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return decoded


def get_role_by_code(db: Session, role_code: str) -> Role | None:
    """Fetch a Role record by its canonical uppercase role_code."""
    return db.query(Role).filter(Role.role_code == role_code).first()


def get_current_user(
    claims: dict[str, Any] = Depends(get_firebase_claims),
    db: Session = Depends(get_db),
) -> User:
    """Return the authenticated, active User from PostgreSQL with Role eagerly loaded."""
    firebase_uid = str(claims["uid"])
    user = (
        db.query(User)
        .options(joinedload(User.role))
        .filter(User.firebase_uid == firebase_uid)
        .first()
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User profile is not synced with the backend yet. Call POST /api/auth/register first.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This user account is inactive. Contact an administrator.",
        )
    return user


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    """Build a FastAPI dependency restricting an endpoint to specific canonical role codes."""
    invalid = [role for role in allowed_roles if role not in VALID_ROLES]
    if invalid:
        raise ValueError(f"Unsupported role(s) in require_roles: {invalid}")

    def _check_role(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role_code not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Access denied. Role '{current_user.role_code}' is not permitted "
                    f"for this action. Required: {', '.join(allowed_roles)}."
                ),
            )
        return current_user

    return _check_role


# Reusable RBAC dependencies
require_admin = require_roles(ROLE_ADMIN)
require_claims_officer = require_roles(ROLE_CLAIMS_OFFICER)
require_verifier = require_roles(ROLE_VERIFIER)
require_claimant = require_roles(ROLE_CLAIMANT)
require_staff = require_roles(*STAFF_ROLES)
require_assignment_role = require_roles(*ASSIGNMENT_ROLES)
require_verification_role = require_roles(*VERIFICATION_ROLES)
require_decision_role = require_roles(*DECISION_ROLES)
require_any_user = require_roles(*VALID_ROLES)


# ---------------------------------------------------------------------------
# Policyholder & Nominee ownership checks (enforced server-side)
# ---------------------------------------------------------------------------
def resolve_claim_submission_ownership(
    db: Session,
    current_user: User,
    policy_id: int,
    requested_nominee_id: int | None = None,
) -> tuple[Policy, int, int | None]:
    """
    Authorize claim creation/submission and resolve consistent (policy, policyholder_id, nominee_id).

    Rules:
    - Policy must exist.
    - For CLAIMANT users:
        1. If the linked policyholder has policyholders.user_id == current_user.id, allow.
           If requested_nominee_id is provided, confirm it belongs to this policy.
        2. Otherwise, check nominees where nominees.policy_id == policy_id AND
           nominees.user_id == current_user.id. If found, bind claims.nominee_id to THAT
           nominee's record (rejecting any mismatched requested_nominee_id).
        3. Otherwise raise HTTP 403.
    - For STAFF users (ADMIN, CLAIMS_OFFICER, VERIFIER):
        Policy exists and any requested_nominee_id must belong to this policy.
    """
    policy = db.query(Policy).filter(Policy.id == policy_id).first()
    if policy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Policy not found.",
        )

    if current_user.role_code in STAFF_ROLES:
        if requested_nominee_id is not None:
            nominee = (
                db.query(Nominee)
                .filter(Nominee.id == requested_nominee_id, Nominee.policy_id == policy.id)
                .first()
            )
            if nominee is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Selected nominee does not belong to this policy.",
                )
            return policy, policy.policyholder_id, nominee.id
        return policy, policy.policyholder_id, None

    # CLAIMANT path 1: authenticated user is the linked policyholder
    policyholder = (
        db.query(Policyholder).filter(Policyholder.id == policy.policyholder_id).first()
    )
    if policyholder is not None and policyholder.user_id == current_user.id:
        if requested_nominee_id is not None:
            nominee = (
                db.query(Nominee)
                .filter(Nominee.id == requested_nominee_id, Nominee.policy_id == policy.id)
                .first()
            )
            if nominee is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Selected nominee does not belong to this policy.",
                )
            return policy, policyholder.id, nominee.id
        return policy, policyholder.id, None

    # CLAIMANT path 2: authenticated user is an eligible nominee on this policy
    eligible_nominees = (
        db.query(Nominee)
        .filter(Nominee.policy_id == policy.id, Nominee.user_id == current_user.id)
        .all()
    )
    if eligible_nominees:
        if len(eligible_nominees) == 1:
            only_nominee = eligible_nominees[0]
            if requested_nominee_id is not None and requested_nominee_id != only_nominee.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Nominee claimants may only submit claims bound to their own nominee record.",
                )
            return policy, policy.policyholder_id, only_nominee.id

        # Multiple nominee records belong to this claimant on the same policy:
        # never guess the first row — require explicit selection.
        if requested_nominee_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Multiple nominee records are linked to your account for this policy. "
                    "Please select the specific nominee record."
                ),
            )
        matched = next((n for n in eligible_nominees if n.id == requested_nominee_id), None)
        if matched is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Nominee claimants may only submit claims bound to their own nominee record.",
            )
        return policy, policy.policyholder_id, matched.id

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=(
            "Access denied. You must be the policy's linked policyholder or an "
            "eligible nominee on this policy to submit a claim."
        ),
    )


def ensure_claim_access(
    db: Session,
    current_user: User,
    claim: Claim,
) -> None:
    """
    Ensure the authenticated user is allowed to view/interact with a claim.

    - Staff roles (ADMIN, CLAIMS_OFFICER, VERIFIER) are permitted.
    - CLAIMANT must be:
        1. the policy's linked policyholder (policyholders.user_id == current_user.id), OR
        2. the specific eligible nominee bound to claim.nominee_id, OR
        3. an eligible nominee on claim.policy_id who submitted the claim themselves
           when claim.nominee_id is NULL.
      One nominee on a shared policy can NEVER access another nominee's claim.
    """
    if current_user.role_code in STAFF_ROLES:
        return

    policyholder = (
        db.query(Policyholder).filter(Policyholder.id == claim.policyholder_id).first()
    )
    if policyholder is not None and policyholder.user_id == current_user.id:
        return

    eligible_nominees = (
        db.query(Nominee)
        .filter(Nominee.policy_id == claim.policy_id, Nominee.user_id == current_user.id)
        .all()
    )
    if eligible_nominees:
        eligible_ids = {n.id for n in eligible_nominees}
        if claim.nominee_id in eligible_ids:
            return
        if claim.nominee_id is None and claim.claimant_user_id == current_user.id:
            return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Access denied. You are not authorized to access this claim.",
    )
