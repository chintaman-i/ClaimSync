"""
Secure one-time CLI procedure to promote an existing Firebase-synced user to ADMIN.

Security design:
- CLI-only: never exposed as an HTTP endpoint.
- Never auto-assigns ADMIN to the first public registration.
- Requires the target user to already exist in PostgreSQL (synced via Firebase Auth).
- Requires explicit --confirm flag before modifying any database row.
- Refuses to create a second ADMIN unless --allow-additional is explicitly passed.
- Never prints or stores passwords, tokens, or Firebase credentials.

Usage (run manually ONLY after tables exist, roles are seeded, and the user has
already signed in once via Firebase and synced via POST /api/auth/register):
    cd D:\\ClaimSync\\ClaimSync\\Backend
    .\\venv\\Scripts\\python.exe -m scripts.bootstrap_admin --email admin@example.com --confirm
    # or:
    .\\venv\\Scripts\\python.exe -m scripts.bootstrap_admin --firebase-uid <UID> --confirm
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy.orm import Session, joinedload

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import get_session_local  # noqa: E402
from models import Role, User  # noqa: E402


class BootstrapAdminError(RuntimeError):
    """Raised when administrator bootstrap safety checks fail."""


def promote_user_to_admin(
    db: Session,
    *,
    email: str | None = None,
    firebase_uid: str | None = None,
    confirm: bool = False,
    allow_additional: bool = False,
) -> User:
    """
    Safely promote one existing, active, Firebase-synced user to ADMIN.

    Raises BootstrapAdminError if any safety precondition is violated.
    """
    if not confirm:
        raise BootstrapAdminError(
            "Explicit confirmation is required. Re-run with --confirm after verifying the target user."
        )

    clean_email = (email or "").strip().lower() or None
    clean_uid = (firebase_uid or "").strip() or None
    if bool(clean_email) == bool(clean_uid):
        raise BootstrapAdminError(
            "Provide exactly one identifier: either --email or --firebase-uid."
        )

    admin_role = db.query(Role).filter(Role.role_code == "ADMIN").first()
    if admin_role is None:
        raise BootstrapAdminError(
            "The 'ADMIN' role does not exist yet. Run scripts.seed_lookups first."
        )

    query = db.query(User).options(joinedload(User.role))
    if clean_email:
        target = query.filter(User.email == clean_email).first()
    else:
        target = query.filter(User.firebase_uid == clean_uid).first()

    if target is None:
        raise BootstrapAdminError(
            "Target user was not found in PostgreSQL. "
            "The user must sign in via Firebase and sync through POST /api/auth/register first."
        )

    if not target.is_active:
        raise BootstrapAdminError("Refusing to promote an inactive user account to ADMIN.")

    if target.role_id == admin_role.id:
        return target

    existing_admin = db.query(User).filter(User.role_id == admin_role.id).first()
    if existing_admin is not None and not allow_additional:
        raise BootstrapAdminError(
            "An ADMIN account already exists. Initial bootstrap is one-time by default; "
            "pass --allow-additional only if you intentionally want another administrator."
        )

    target.role_id = admin_role.id
    target.role = admin_role
    db.commit()
    db.refresh(target)
    return target


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="One-time CLI procedure to promote an existing Firebase-synced user to ADMIN."
    )
    identifier = parser.add_mutually_exclusive_group(required=True)
    identifier.add_argument("--email", help="Email of the existing synced user.")
    identifier.add_argument("--firebase-uid", help="Firebase UID of the existing synced user.")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Explicitly confirm promotion to ADMIN.",
    )
    parser.add_argument(
        "--allow-additional",
        action="store_true",
        help="Allow promoting an additional ADMIN even if one already exists.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    session_factory = get_session_local()
    try:
        with session_factory() as db:
            user = promote_user_to_admin(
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
    except BootstrapAdminError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
