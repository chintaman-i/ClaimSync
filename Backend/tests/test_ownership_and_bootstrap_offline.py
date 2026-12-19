"""
Offline tests for policyholder/nominee ownership authorization,
bootstrap_admin safety rules, and seed_lookups idempotency.

No live PostgreSQL connection is opened; all tests use an in-memory FakeDB.
"""

from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from models import (  # noqa: E402
    Claim,
    ClaimType,
    ClaimTypeDocumentRequirement,
    DocumentType,
    Nominee,
    Policy,
    Policyholder,
    Role,
    User,
    utc_now,
)
from scripts.bootstrap_admin import BootstrapAdminError, promote_user_to_admin  # noqa: E402
from scripts.seed_lookups import seed_lookups  # noqa: E402
from services.firebase_auth import (  # noqa: E402
    ensure_claim_access,
    resolve_claim_submission_ownership,
)


class SimpleQuery:
    def __init__(self, rows: list[Any]):
        self._rows = list(rows)

    def options(self, *_args: Any) -> "SimpleQuery":
        return self

    def filter(self, *criteria: Any) -> "SimpleQuery":
        rows = self._rows
        for criterion in criteria:
            col_name = criterion.left.name
            expected = criterion.right.value
            rows = [r for r in rows if getattr(r, col_name) == expected]
        return SimpleQuery(rows)

    def first(self) -> Any:
        return self._rows[0] if self._rows else None

    def all(self) -> list[Any]:
        return list(self._rows)


class InMemoryDB:
    """In-memory DB double supporting all models exercised in these unit tests."""

    def __init__(self):
        self._tables: dict[type[Any], list[Any]] = {
            Role: [],
            User: [],
            Policyholder: [],
            Policy: [],
            Nominee: [],
            Claim: [],
            ClaimType: [],
            DocumentType: [],
            ClaimTypeDocumentRequirement: [],
        }
        self._next_ids: dict[type[Any], int] = {m: 1 for m in self._tables}

    def query(self, model: type[Any]) -> SimpleQuery:
        return SimpleQuery(self._tables[model])

    def add(self, obj: Any) -> None:
        model = type(obj)
        if getattr(obj, "id", None) is None:
            obj.id = self._next_ids[model]
            self._next_ids[model] += 1
        self._tables[model].append(obj)

    def flush(self) -> None:
        return None

    def commit(self) -> None:
        return None

    def refresh(self, _obj: Any) -> None:
        return None


def _build_ownership_fixture():
    db = InMemoryDB()
    seed_lookups(db)
    claimant_role = db.query(Role).filter(Role.role_code == "CLAIMANT").first()
    officer_role = db.query(Role).filter(Role.role_code == "CLAIMS_OFFICER").first()
    now = utc_now()

    u_holder = User(
        firebase_uid="uid-holder",
        email="holder@example.com",
        first_name="Raj",
        last_name="K",
        full_name="Raj K",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    u_nominee = User(
        firebase_uid="uid-nominee",
        email="nominee@example.com",
        first_name="Meera",
        last_name="K",
        full_name="Meera K",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    u_other = User(
        firebase_uid="uid-other",
        email="other@example.com",
        first_name="Stranger",
        last_name="X",
        full_name="Stranger X",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    u_officer = User(
        firebase_uid="uid-officer",
        email="officer@example.com",
        first_name="Officer",
        last_name="One",
        full_name="Officer One",
        role_id=officer_role.id,
        role=officer_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    for u in (u_holder, u_nominee, u_other, u_officer):
        db.add(u)

    ph = Policyholder(
        holder_code="PH-001",
        user_id=u_holder.id,
        full_name="Raj K",
        kyc_status="VERIFIED",
        created_at=now,
        updated_at=now,
    )
    db.add(ph)

    policy_a = Policy(
        policy_number="POL-A-001",
        policyholder_id=ph.id,
        plan_name="Whole Life Shield",
        sum_assured=Decimal("1000000.00"),
        start_date=date(2020, 1, 1),
        status="ACTIVE",
        created_at=now,
        updated_at=now,
    )
    policy_b = Policy(
        policy_number="POL-B-002",
        policyholder_id=ph.id,
        plan_name="Term Secure",
        sum_assured=Decimal("500000.00"),
        start_date=date(2021, 1, 1),
        status="ACTIVE",
        created_at=now,
        updated_at=now,
    )
    db.add(policy_a)
    db.add(policy_b)

    nominee_a = Nominee(
        policy_id=policy_a.id,
        user_id=u_nominee.id,
        full_name="Meera K",
        relationship_to_insured="Spouse",
        share_percentage=Decimal("100.00"),
        is_primary=True,
        created_at=now,
        updated_at=now,
    )
    db.add(nominee_a)

    claim_a = Claim(
        claim_number="CLM-2026-00001",
        policy_id=policy_a.id,
        policyholder_id=ph.id,
        claimant_user_id=u_nominee.id,
        nominee_id=nominee_a.id,
        claim_type_id=1,
        claim_amount=Decimal("1000000.00"),
        status="DRAFT",
        priority="NORMAL",
        completeness_score=Decimal("0.00"),
        missing_document_count=0,
        has_suspicious_flags=False,
        created_at=now,
        updated_at=now,
    )
    db.add(claim_a)

    return db, u_holder, u_nominee, u_other, u_officer, ph, policy_a, policy_b, nominee_a, claim_a


def test_seed_lookups_is_idempotent():
    db = InMemoryDB()
    first = seed_lookups(db)
    assert first == {
        "roles": 4,
        "claim_types": 3,
        "document_types": 6,
        "claim_type_document_requirements": 15,
    }
    second = seed_lookups(db)
    assert all(count == 0 for count in second.values())


def test_policyholder_and_nominee_submission_ownership():
    db, u_holder, u_nominee, u_other, u_officer, ph, policy_a, policy_b, nominee_a, _ = (
        _build_ownership_fixture()
    )

    # Policyholder submitting against own policy succeeds
    pol, resolved_ph_id, resolved_nom_id = resolve_claim_submission_ownership(
        db, u_holder, policy_a.id
    )
    assert pol.id == policy_a.id
    assert resolved_ph_id == ph.id
    assert resolved_nom_id is None

    # Eligible nominee submitting against Policy A is auto-bound to their own nominee record
    pol, resolved_ph_id, resolved_nom_id = resolve_claim_submission_ownership(
        db, u_nominee, policy_a.id
    )
    assert pol.id == policy_a.id
    assert resolved_ph_id == ph.id
    assert resolved_nom_id == nominee_a.id

    # Eligible nominee cannot spoof another nominee_id
    with pytest.raises(HTTPException) as exc:
        resolve_claim_submission_ownership(
            db, u_nominee, policy_a.id, requested_nominee_id=nominee_a.id + 99
        )
    assert exc.value.status_code == 403

    # Nominee on Policy A cannot submit a claim on Policy B
    with pytest.raises(HTTPException) as exc:
        resolve_claim_submission_ownership(db, u_nominee, policy_b.id)
    assert exc.value.status_code == 403

    # Unrelated claimant is rejected with 403
    with pytest.raises(HTTPException) as exc:
        resolve_claim_submission_ownership(db, u_other, policy_a.id)
    assert exc.value.status_code == 403

    # Staff can submit/create on existing policy
    pol, resolved_ph_id, _ = resolve_claim_submission_ownership(db, u_officer, policy_b.id)
    assert pol.id == policy_b.id
    assert resolved_ph_id == ph.id


def test_claim_access_authorization():
    db, u_holder, u_nominee, u_other, u_officer, _, _, _, _, claim_a = _build_ownership_fixture()
    ensure_claim_access(db, u_holder, claim_a)
    ensure_claim_access(db, u_nominee, claim_a)
    ensure_claim_access(db, u_officer, claim_a)
    with pytest.raises(HTTPException) as exc:
        ensure_claim_access(db, u_other, claim_a)
    assert exc.value.status_code == 403


def test_bootstrap_admin_safety_rules():
    db = InMemoryDB()
    seed_lookups(db)
    claimant_role = db.query(Role).filter(Role.role_code == "CLAIMANT").first()
    now = utc_now()

    u1 = User(
        firebase_uid="uid-1",
        email="one@example.com",
        first_name="One",
        last_name="A",
        full_name="One A",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    u2 = User(
        firebase_uid="uid-2",
        email="two@example.com",
        first_name="Two",
        last_name="B",
        full_name="Two B",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    u_inactive = User(
        firebase_uid="uid-3",
        email="inactive@example.com",
        first_name="Off",
        last_name="C",
        full_name="Off C",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=False,
        created_at=now,
        updated_at=now,
    )
    for u in (u1, u2, u_inactive):
        db.add(u)

    # Missing explicit confirmation
    with pytest.raises(BootstrapAdminError, match="Explicit confirmation"):
        promote_user_to_admin(db, email="one@example.com", confirm=False)

    # Missing user
    with pytest.raises(BootstrapAdminError, match="not found"):
        promote_user_to_admin(db, email="ghost@example.com", confirm=True)

    # Inactive user
    with pytest.raises(BootstrapAdminError, match="inactive"):
        promote_user_to_admin(db, email="inactive@example.com", confirm=True)

    # Successful first bootstrap
    promoted = promote_user_to_admin(db, email="one@example.com", confirm=True)
    assert promoted.role_code == "ADMIN"

    # Refuses second ADMIN without --allow-additional
    with pytest.raises(BootstrapAdminError, match="already exists"):
        promote_user_to_admin(db, email="two@example.com", confirm=True)

    # Allows second ADMIN only with explicit allow_additional=True
    promoted_two = promote_user_to_admin(
        db, firebase_uid="uid-2", confirm=True, allow_additional=True
    )
    assert promoted_two.role_code == "ADMIN"


def test_bootstrap_admin_fails_without_seeded_roles():
    db = InMemoryDB()
    with pytest.raises(BootstrapAdminError, match="ADMIN"):
        promote_user_to_admin(db, email="one@example.com", confirm=True)
