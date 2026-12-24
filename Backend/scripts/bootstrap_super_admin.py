"""
Secure one-time CLI procedure to promote an existing Firebase-synced user to SUPER_ADMIN.

Security design:
- CLI-only: never exposed as an HTTP endpoint.
- Never automatically promotes sam@gmail.com or any other existing account.
- Never auto-assigns SUPER_ADMIN to public registration.
- Requires the target user to already exist in PostgreSQL (synced via Firebase Auth),
  have a non-empty firebase_uid, and be active (is_active=True).
- Uses case-insensitive email lookup (func.lower(User.email)) and exact firebase_uid match.
- Locks the SUPER_ADMIN Role row with SELECT ... FOR UPDATE before checking existing
  SUPER_ADMIN accounts to prevent concurrent bootstrap races.
- Requires explicit --confirm flag before modifying any database row.
- Refuses to create a second SUPER_ADMIN unless --allow-additional is explicitly passed.
- Updates role and inserts the append-only AuditLog entry in a single transaction,
  rolling back cleanly on any failure.
- Never prints or stores passwords, Firebase tokens, or service-account credentials.

Usage (run manually ONLY after Phase 1 migration is applied, roles are seeded, and the
target account has already signed in via Firebase and synced via POST /api/auth/register):
    cd D:\\ClaimSync\\ClaimSync\\Backend
    .\\venv\\Scripts\\python.exe -m scripts.bootstrap_super_admin --email <EMAIL> --confirm
    # or:
    .\\venv\\Scripts\\python.exe -m scripts.bootstrap_super_admin --firebase-uid <UID> --confirm
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import get_session_local  # noqa: E402
from models import AuditLog, Role, User, utc_now  # noqa: E402


class BootstrapSuperAdminError(RuntimeError):
    """Raised when SUPER_ADMIN bootstrap safety checks fail."""


def promote_user_to_super_admin(
    db: Session,
    *,
    email: str | None = None,
    firebase_uid: str | None = None,
    confirm: bool = False,
    allow_additional: bool = False,
) -> User:
    """
    Safely promote one existing, active, Firebase-synced user to SUPER_ADMIN.

    Raises BootstrapSuperAdminError if any safety precondition is violated.
    """
    if not confirm:
        raise BootstrapSuperAdminError(
            "Explicit confirmation is required. Re-run with --confirm after verifying the target user."
        )

    clean_email = (email or "").strip().lower() or None
    clean_uid = (firebase_uid or "").strip() or None
    if bool(clean_email) == bool(clean_uid):
        raise BootstrapSuperAdminError(
            "Provide exactly one identifier: either --email or --firebase-uid."
        )

    # Acquire SELECT ... FOR UPDATE lock on the SUPER_ADMIN Role row first and hold it
    # until commit/rollback so concurrent CLI runs cannot bypass the one-SUPER_ADMIN rule.
    super_admin_role = (
        db.query(Role)
        .filter(Role.role_code == "SUPER_ADMIN")
        .with_for_update()
        .first()
    )
    if super_admin_role is None:
        db.rollback()
        raise BootstrapSuperAdminError(
            "The 'SUPER_ADMIN' role does not exist yet. Apply Phase 1 migration or run scripts.seed_lookups first."
        )

    try:
        query = db.query(User).options(joinedload(User.role))
        if clean_email:
            target = query.filter(func.lower(User.email) == clean_email).first()
        else:
            target = query.filter(User.firebase_uid == clean_uid).first()

        if target is None:
            raise BootstrapSuperAdminError(
                "Target user was not found in PostgreSQL. "
                "The user must sign in via Firebase and sync through POST /api/auth/register first."
            )

        if not isinstance(target.firebase_uid, str) or not target.firebase_uid.strip():
            raise BootstrapSuperAdminError(
                "Refusing to promote an account without a valid non-empty Firebase UID."
            )

        if not target.is_active:
            raise BootstrapSuperAdminError(
                "Refusing to promote an inactive user account to SUPER_ADMIN."
            )

        if target.role_id == super_admin_role.id:
            # Release the FOR UPDATE lock without creating a duplicate audit entry.
            db.rollback()
            return target

        existing_super_admin = (
            db.query(User).filter(User.role_id == super_admin_role.id).first()
        )
        if existing_super_admin is not None and not allow_additional:
            raise BootstrapSuperAdminError(
                "A SUPER_ADMIN account already exists. Initial bootstrap is one-time by default; "
                "pass --allow-additional only if you intentionally want another SUPER_ADMIN."
            )

        previous_role_id = target.role_id
        previous_role = target.role
        previous_role_code = target.role_code or None
        previous_updated_at = target.updated_at
        now = utc_now()

        target.role_id = super_admin_role.id
        target.role = super_admin_role
        target.updated_at = now

        db.add(
            AuditLog(
                actor_user_id=None,
                actor_role="CLI_BOOTSTRAP",
                event_type="SUPER_ADMIN_BOOTSTRAPPED",
                target_type="user",
                target_id=str(target.id),
                event_metadata={
                    "previous_role_code": previous_role_code,
                    "new_role_code": "SUPER_ADMIN",
                    "target_email": target.email,
                    "allow_additional": bool(allow_additional),
                },
                ip_address=None,
                created_at=now,
            )
        )
        try:
            db.commit()
        except Exception:
            # Restore in-memory state as well as rolling back the DB transaction
            # so a failed commit never leaves an uncommitted role mutation behind.
            target.role_id = previous_role_id
            target.role = previous_role
            target.updated_at = previous_updated_at
            raise

        # Commit already succeeded; refresh only to sync server-generated state.
        db.refresh(target)
        return target
    except BootstrapSuperAdminError:
        db.rollback()
        raise
    except Exception as exc:
        if db.in_transaction() if hasattr(db, "in_transaction") else True:
            db.rollback()
        raise BootstrapSuperAdminError(
            f"Database error during SUPER_ADMIN bootstrap ({type(exc).__name__}); transaction rolled back."
        ) from exc


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="One-time CLI procedure to promote an existing Firebase-synced user to SUPER_ADMIN."
    )
    identifier = parser.add_mutually_exclusive_group(required=True)
    identifier.add_argument("--email", help="Email of the existing synced user.")
    identifier.add_argument("--firebase-uid", help="Firebase UID of the existing synced user.")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Explicitly confirm promotion to SUPER_ADMIN.",
    )
    parser.add_argument(
        "--allow-additional",
        action="store_true",
        help="Allow promoting an additional SUPER_ADMIN even if one already exists.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    session_factory = get_session_local()
    try:
        with session_factory() as db:
            user = promote_user_to_super_admin(
                db,
                email=args.email,
                firebase_uid=args.firebase_uid,
                confirm=args.confirm,
                allow_additional=args.allow_additional,
            )
            print(
                f"User id={user.id} ({user.email}) now has role {user.role_code} ({user.role_name})."
            )
            return 0
    except BootstrapSuperAdminError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
