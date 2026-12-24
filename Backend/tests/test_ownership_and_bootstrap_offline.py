"""
Offline tests for policyholder/nominee ownership authorization,
bootstrap_admin safety rules, and seed_lookups idempotency.

No live PostgreSQL connection is opened; all tests use an in-memory FakeDB.
"""

from __future__ import annotations

import sys
import threading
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
    AuditLog,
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
from scripts.bootstrap_super_admin import (  # noqa: E402
    BootstrapSuperAdminError,
    promote_user_to_super_admin,
)
from scripts.seed_lookups import seed_lookups  # noqa: E402
from services.firebase_auth import (  # noqa: E402
    ensure_claim_access,
    resolve_claim_submission_ownership,
)


class SimpleQuery:
    def __init__(self, rows: list[Any], db: "InMemoryDB | None" = None, model: type[Any] | None = None):
        self._rows = list(rows)
        self._db = db
        self._model = model
        self._for_update = False

    def options(self, *_args: Any) -> "SimpleQuery":
        return self

    def with_for_update(self) -> "SimpleQuery":
        self._for_update = True
        if self._db is not None and self._model is not None:
            self._db._record_event(f"for_update:{self._model.__name__}")
            self._db._acquire_row_lock(self._model)
        return self

    def filter(self, *criteria: Any) -> "SimpleQuery":
        rows = self._rows
        for criterion in criteria:
            left_str = str(criterion.left)
            if "lower(" in left_str:
                # Handle func.lower(User.email) == clean_email
                inner_col = list(criterion.left.clauses)[0].name
                expected = str(criterion.right.value).lower()
                rows = [r for r in rows if str(getattr(r, inner_col) or "").lower() == expected]
            else:
                col_name = criterion.left.name
                expected = criterion.right.value
                rows = [r for r in rows if getattr(r, col_name) == expected]
        next_q = SimpleQuery(rows, db=self._db, model=self._model)
        next_q._for_update = self._for_update
        return next_q

    def first(self) -> Any:
        if self._db is not None and self._model is not None:
            self._db._record_event(f"query:{self._model.__name__}")
        return self._rows[0] if self._rows else None

    def all(self) -> list[Any]:
        return list(self._rows)


class InMemoryDB:
    """In-memory DB double supporting all models exercised in these unit tests."""

    def __init__(self, *, fail_on_commit: bool = False):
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
            AuditLog: [],
        }
        self._next_ids: dict[type[Any], int] = {m: 1 for m in self._tables}
        self.fail_on_commit = fail_on_commit
        self.commit_count = 0
        self.rollback_count = 0
        self.events: list[str] = []
        self._pending_adds: list[tuple[type[Any], Any]] = []
        self._row_lock = threading.Lock()
        self._thread_local = threading.local()

    def _record_event(self, name: str) -> None:
        self.events.append(name)

    def _acquire_row_lock(self, model: type[Any]) -> None:
        if model is Role and not getattr(self._thread_local, "holds_role_lock", False):
            self._row_lock.acquire()
            self._thread_local.holds_role_lock = True

    def _release_row_lock(self) -> None:
        if getattr(self._thread_local, "holds_role_lock", False):
            self._thread_local.holds_role_lock = False
            self._row_lock.release()

    def query(self, model: type[Any]) -> SimpleQuery:
        return SimpleQuery(self._tables[model], db=self, model=model)

    def add(self, obj: Any) -> None:
        model = type(obj)
        if getattr(obj, "id", None) is None:
            obj.id = self._next_ids[model]
            self._next_ids[model] += 1
        self._tables[model].append(obj)
        self._pending_adds.append((model, obj))

    def flush(self) -> None:
        return None

    def commit(self) -> None:
        try:
            if self.fail_on_commit:
                raise RuntimeError("Simulated DB commit failure")
            self.commit_count += 1
            self._pending_adds.clear()
        finally:
            self._release_row_lock()

    def rollback(self) -> None:
        self.rollback_count += 1
        for model, obj in reversed(self._pending_adds):
            if obj in self._tables[model]:
                self._tables[model].remove(obj)
        self._pending_adds.clear()
        self._release_row_lock()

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
        "roles": 5,
        "claim_types": 3,
        "document_types": 6,
        "claim_type_document_requirements": 15,
    }
    role_codes = {r.role_code for r in db.query(Role).all()}
    assert role_codes == {
        "SUPER_ADMIN",
        "ADMIN",
        "CLAIMS_OFFICER",
        "VERIFIER",
        "CLAIMANT",
    }
    second = seed_lookups(db)
    assert all(count == 0 for count in second.values())
    assert len(db.query(Role).all()) == 5


def test_seed_lookups_adds_super_admin_without_changing_existing_role_ids():
    db = InMemoryDB()
    # Simulate pre-Phase-1 live roles table (IDs 1..4)
    db.add(Role(id=1, role_code="ADMIN", role_name="Admin"))
    db.add(Role(id=2, role_code="CLAIMS_OFFICER", role_name="Claims Officer"))
    db.add(Role(id=3, role_code="VERIFIER", role_name="Verifier"))
    db.add(Role(id=4, role_code="CLAIMANT", role_name="Claimant"))
    db._next_ids[Role] = 5

    result = seed_lookups(db)
    assert result["roles"] == 1
    by_code = {r.role_code: r.id for r in db.query(Role).all()}
    assert by_code == {
        "ADMIN": 1,
        "CLAIMS_OFFICER": 2,
        "VERIFIER": 3,
        "CLAIMANT": 4,
        "SUPER_ADMIN": 5,
    }
    second = seed_lookups(db)
    assert second["roles"] == 0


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


def test_bootstrap_super_admin_safety_rules():
    db = InMemoryDB()
    seed_lookups(db)
    claimant_role = db.query(Role).filter(Role.role_code == "CLAIMANT").first()
    now = utc_now()

    u1 = User(
        firebase_uid="uid-sa-1",
        email="owner1@example.com",
        first_name="Owner",
        last_name="One",
        full_name="Owner One",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    u2 = User(
        firebase_uid="uid-sa-2",
        email="owner2@example.com",
        first_name="Owner",
        last_name="Two",
        full_name="Owner Two",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    u_inactive = User(
        firebase_uid="uid-sa-inactive",
        email="inactive@example.com",
        first_name="Off",
        last_name="Line",
        full_name="Off Line",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=False,
        created_at=now,
        updated_at=now,
    )
    for u in (u1, u2, u_inactive):
        db.add(u)
    db.commit()

    with pytest.raises(BootstrapSuperAdminError, match="Explicit confirmation"):
        promote_user_to_super_admin(db, email="owner1@example.com", confirm=False)

    with pytest.raises(BootstrapSuperAdminError, match="not found"):
        promote_user_to_super_admin(db, email="ghost@example.com", confirm=True)

    with pytest.raises(BootstrapSuperAdminError, match="inactive"):
        promote_user_to_super_admin(db, email="inactive@example.com", confirm=True)

    # Clear previous events to verify lock ordering on actual promotion
    db.events.clear()
    # Case-insensitive email lookup succeeds
    promoted = promote_user_to_super_admin(db, email="OWNER1@EXAMPLE.COM", confirm=True)
    assert promoted.role_code == "SUPER_ADMIN"
    assert db.events[0] == "for_update:Role"
    assert db.events.index("for_update:Role") < db.events.index("query:User")

    logs = db.query(AuditLog).all()
    assert len(logs) == 1
    assert logs[0].event_type == "SUPER_ADMIN_BOOTSTRAPPED"
    assert logs[0].actor_role == "CLI_BOOTSTRAP"
    assert logs[0].target_id == str(u1.id)
    assert logs[0].event_metadata["previous_role_code"] == "CLAIMANT"
    assert logs[0].event_metadata["new_role_code"] == "SUPER_ADMIN"
    assert "password" not in (logs[0].event_metadata or {})
    assert "token" not in (logs[0].event_metadata or {})

    # Re-promoting an already-SUPER_ADMIN user is safe and writes NO duplicate audit row
    commits_before = db.commit_count
    rollbacks_before = db.rollback_count
    again = promote_user_to_super_admin(db, email="owner1@example.com", confirm=True)
    assert again.id == u1.id
    assert again.role_code == "SUPER_ADMIN"
    assert db.commit_count == commits_before
    assert db.rollback_count == rollbacks_before + 1
    assert len(db.query(AuditLog).all()) == 1

    # Refuses second SUPER_ADMIN without --allow-additional
    with pytest.raises(BootstrapSuperAdminError, match="already exists"):
        promote_user_to_super_admin(db, email="owner2@example.com", confirm=True)

    # Firebase UID lookup remains exact (case-sensitive)
    with pytest.raises(BootstrapSuperAdminError, match="not found"):
        promote_user_to_super_admin(
            db, firebase_uid="UID-SA-2", confirm=True, allow_additional=True
        )

    promoted_two = promote_user_to_super_admin(
        db, firebase_uid="uid-sa-2", confirm=True, allow_additional=True
    )
    assert promoted_two.role_code == "SUPER_ADMIN"
    assert len(db.query(AuditLog).all()) == 2


@pytest.mark.parametrize("bad_uid", [None, "", "   "])
def test_bootstrap_super_admin_rejects_missing_or_blank_firebase_uid(bad_uid: str | None):
    db = InMemoryDB()
    seed_lookups(db)
    claimant_role = db.query(Role).filter(Role.role_code == "CLAIMANT").first()
    now = utc_now()
    u = User(
        firebase_uid=bad_uid,  # type: ignore[arg-type]
        email="nouid@example.com",
        first_name="No",
        last_name="Uid",
        full_name="No Uid",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.add(u)
    db.commit()

    with pytest.raises(BootstrapSuperAdminError, match="Firebase UID"):
        promote_user_to_super_admin(db, email="nouid@example.com", confirm=True)
    assert u.role_code == "CLAIMANT"
    assert db.query(AuditLog).all() == []
    assert db.rollback_count >= 1


def test_bootstrap_super_admin_rolls_back_on_commit_failure():
    db = InMemoryDB(fail_on_commit=False)
    seed_lookups(db)
    claimant_role = db.query(Role).filter(Role.role_code == "CLAIMANT").first()
    now = utc_now()
    u = User(
        firebase_uid="uid-rollback",
        email="rollback@example.com",
        first_name="Roll",
        last_name="Back",
        full_name="Roll Back",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.add(u)
    db.commit()

    db.fail_on_commit = True
    with pytest.raises(BootstrapSuperAdminError, match="rolled back"):
        promote_user_to_super_admin(db, email="rollback@example.com", confirm=True)

    # Role must remain CLAIMANT and NO orphan audit log may exist
    assert u.role_id == claimant_role.id
    assert u.role_code == "CLAIMANT"
    assert db.query(AuditLog).all() == []
    assert db.rollback_count >= 1


def test_bootstrap_super_admin_concurrent_attempts_only_one_succeeds():
    db = InMemoryDB()
    seed_lookups(db)
    claimant_role = db.query(Role).filter(Role.role_code == "CLAIMANT").first()
    now = utc_now()

    u1 = User(
        firebase_uid="uid-race-1",
        email="race1@example.com",
        first_name="Race",
        last_name="One",
        full_name="Race One",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    u2 = User(
        firebase_uid="uid-race-2",
        email="race2@example.com",
        first_name="Race",
        last_name="Two",
        full_name="Race Two",
        role_id=claimant_role.id,
        role=claimant_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.add(u1)
    db.add(u2)
    db.commit()

    barrier = threading.Barrier(2)
    outcomes: list[tuple[str, str]] = []
    outcomes_lock = threading.Lock()

    def _worker(target_email: str) -> None:
        barrier.wait()
        try:
            promote_user_to_super_admin(db, email=target_email, confirm=True)
            with outcomes_lock:
                outcomes.append(("ok", target_email))
        except BootstrapSuperAdminError as exc:
            with outcomes_lock:
                outcomes.append(("err", str(exc)))

    t1 = threading.Thread(target=_worker, args=("race1@example.com",))
    t2 = threading.Thread(target=_worker, args=("race2@example.com",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    successes = [o for o in outcomes if o[0] == "ok"]
    failures = [o for o in outcomes if o[0] == "err"]
    assert len(successes) == 1
    assert len(failures) == 1
    assert "already exists" in failures[0][1]

    super_admins = [u for u in db.query(User).all() if u.role_code == "SUPER_ADMIN"]
    assert len(super_admins) == 1
    assert len(db.query(AuditLog).all()) == 1


def test_bootstrap_super_admin_fails_without_seeded_roles():
    db = InMemoryDB()
    with pytest.raises(BootstrapSuperAdminError, match="SUPER_ADMIN"):
        promote_user_to_super_admin(db, email="owner1@example.com", confirm=True)
