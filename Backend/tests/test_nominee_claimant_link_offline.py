"""
Offline tests for Admin -> Nominees -> Link to Registered Claimant dropdown & backend validation.
"""

from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main as main_module  # noqa: E402
from database import get_db  # noqa: E402
from models import Nominee, Policy, Role, User, utc_now  # noqa: E402


class _NomQuery:
    def __init__(self, rows: list[Any]):
        self._rows = list(rows)

    def options(self, *_a: Any) -> "_NomQuery":
        return self

    def order_by(self, *_a: Any) -> "_NomQuery":
        return self

    def with_for_update(self) -> "_NomQuery":
        return self

    def filter(self, *criteria: Any) -> "_NomQuery":
        rows = self._rows
        for expr in criteria:
            cls = type(expr).__name__
            if cls == "BooleanClauseList":
                # OR across full_name / email ilike
                def _match_any(obj, clauses=expr.clauses) -> bool:
                    for cl in clauses:
                        pat = str(cl.right.value).strip("%").lower()
                        if pat in str(getattr(obj, cl.left.name) or "").lower():
                            return True
                    return False

                rows = [r for r in rows if _match_any(r)]
                continue
            key = expr.left.name
            right = expr.right
            if type(right).__name__ == "True_":
                rows = [r for r in rows if getattr(r, key) is True]
            elif type(right).__name__ == "False_":
                rows = [r for r in rows if getattr(r, key) is False]
            elif getattr(expr, "operator", None).__name__ == "ne":
                rows = [r for r in rows if getattr(r, key) != right.value]
            else:
                rows = [r for r in rows if getattr(r, key) == right.value]
        return _NomQuery(rows)

    def all(self) -> list[Any]:
        return list(self._rows)

    def first(self) -> Any:
        return self._rows[0] if self._rows else None

    def scalar(self) -> Any:
        return sum((Decimal(str(r.share_percentage)) for r in self._rows), Decimal("0.00"))


class _NomDB:
    def __init__(self):
        now = utc_now()
        self.roles = [
            Role(id=1, role_code="ADMIN", role_name="Admin"),
            Role(id=2, role_code="CLAIMS_OFFICER", role_name="Claims Officer"),
            Role(id=4, role_code="CLAIMANT", role_name="Claimant"),
        ]
        self.users = [
            User(id=1, firebase_uid="u-adm", email="admin@t.io", first_name="A", last_name="Admin", full_name="Alice Admin", role_id=1, role=self.roles[0], is_active=True, created_at=now, updated_at=now),
            User(id=2, firebase_uid="u-off", email="off@t.io", first_name="O", last_name="Officer", full_name="Omar Officer", role_id=2, role=self.roles[1], is_active=True, created_at=now, updated_at=now),
            User(id=14, firebase_uid="u-smith", email="smith@gmail.com", first_name="John", last_name="Smith", full_name="John Smith", phone="9000000001", role_id=4, role=self.roles[2], is_active=True, created_at=now, updated_at=now),
            User(id=15, firebase_uid="u-priya", email="priya@example.test", first_name="Priya", last_name="Kulkarni", full_name="Priya Kulkarni", phone="9000000002", role_id=4, role=self.roles[2], is_active=True, created_at=now, updated_at=now),
            User(id=16, firebase_uid="u-inact", email="inactive@example.test", first_name="Inactive", last_name="User", full_name="Inactive User", role_id=4, role=self.roles[2], is_active=False, created_at=now, updated_at=now),
        ]
        self.policies = [
            Policy(id=5, policy_number="LIC-TEST-001", policyholder_id=1, plan_name="Plan", policy_type="Whole Life Plan", sum_assured=Decimal("1000000"), start_date=date(2020, 1, 1), status="ACTIVE", created_at=now, updated_at=now),
        ]
        self.nominees: list[Nominee] = []
        self._next_id = 1

    def query(self, entity: Any) -> _NomQuery:
        model = entity.class_ if hasattr(entity, "class_") else entity
        if "sum" in str(entity).lower():
            return _NomQuery(self.nominees)
        return _NomQuery(
            {
                Role: self.roles,
                User: self.users,
                Policy: self.policies,
                Nominee: self.nominees,
            }[model]
        )

    def add(self, obj: Any) -> None:
        if isinstance(obj, Nominee):
            obj.id = self._next_id
            self._next_id += 1
            self.nominees.append(obj)

    def commit(self) -> None:
        return None

    def refresh(self, _obj: Any) -> None:
        return None


def test_claimant_options_and_nominee_user_role_validation():
    db = _NomDB()

    def override_db():
        yield db

    def fake_verify(token: str):
        return {"uid": token}

    main_module.app.dependency_overrides[get_db] = override_db
    try:
        with patch("services.firebase_auth.verify_firebase_token", side_effect=fake_verify):
            c = TestClient(main_module.app)
            hdr = lambda tok: {"Authorization": f"Bearer {tok}"}

            # 1. CLAIMANT cannot list claimant options (403)
            assert c.get("/api/nominees/claimant-options", headers=hdr("u-smith")).status_code == 403

            # 2. ADMIN gets ONLY active CLAIMANT accounts with minimal safe fields
            opts_res = c.get("/api/nominees/claimant-options", headers=hdr("u-adm"))
            assert opts_res.status_code == 200
            opts = opts_res.json()
            assert {o["email"] for o in opts} == {"smith@gmail.com", "priya@example.test"}
            for o in opts:
                assert set(o.keys()) == {"id", "full_name", "email"}

            # 3. Search by name or email works (and CLAIMS_OFFICER staff can use it too)
            by_name = c.get("/api/nominees/claimant-options?search=priya", headers=hdr("u-off")).json()
            assert [o["id"] for o in by_name] == [15]
            by_email = c.get("/api/nominees/claimant-options?search=smith@", headers=hdr("u-adm")).json()
            assert [o["id"] for o in by_email] == [14]

            # 4. Creating nominee linked to valid CLAIMANT stores user_id=14
            ok_linked = c.post("/api/nominees", headers=hdr("u-adm"), json={
                "policy_id": 5,
                "full_name": "John Smith",
                "relationship_to_insured": "Spouse",
                "share_percentage": 50,
                "is_primary": True,
                "user_id": 14,
            })
            assert ok_linked.status_code == 201, ok_linked.text
            assert ok_linked.json()["user_id"] == 14

            # 5. Creating unregistered nominee (user_id=None) still works
            ok_unreg = c.post("/api/nominees", headers=hdr("u-adm"), json={
                "policy_id": 5,
                "full_name": "Unregistered Relative",
                "relationship_to_insured": "Child",
                "share_percentage": 50,
                "is_primary": False,
                "user_id": None,
            })
            assert ok_unreg.status_code == 201, ok_unreg.text
            assert ok_unreg.json()["user_id"] is None

            # 6. Linking ADMIN account as nominee rejected (400)
            bad_admin = c.post("/api/nominees", headers=hdr("u-adm"), json={
                "policy_id": 5,
                "full_name": "Bad Admin",
                "relationship_to_insured": "Other",
                "share_percentage": 10,
                "user_id": 1,
            })
            assert bad_admin.status_code == 400
            assert "CLAIMANT" in bad_admin.json()["detail"]

            # 7. Linking inactive CLAIMANT rejected (400)
            bad_inact = c.post("/api/nominees", headers=hdr("u-adm"), json={
                "policy_id": 5,
                "full_name": "Bad Inactive",
                "relationship_to_insured": "Other",
                "share_percentage": 10,
                "user_id": 16,
            })
            assert bad_inact.status_code == 400

            # 8. Invalid nonexistent user_id rejected (404)
            bad_missing = c.post("/api/nominees", headers=hdr("u-adm"), json={
                "policy_id": 5,
                "full_name": "Ghost",
                "relationship_to_insured": "Other",
                "share_percentage": 10,
                "user_id": 99999,
            })
            assert bad_missing.status_code == 404

            # 9. PATCH nominee to ADMIN user_id also rejected (400)
            patch_bad = c.patch(f"/api/nominees/{ok_unreg.json()['id']}", headers=hdr("u-adm"), json={"user_id": 1})
            assert patch_bad.status_code == 400
    finally:
        main_module.app.dependency_overrides.clear()
