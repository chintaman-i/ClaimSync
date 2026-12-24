"""
Offline tests for Claimant self-service Policy Verification & Linking (POST /api/policies/link).
"""

from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main as main_module  # noqa: E402
from database import get_db  # noqa: E402
from models import Nominee, Policy, Policyholder, Role, User, utc_now  # noqa: E402
from services import firebase_auth  # noqa: E402


class LinkQuery:
    def __init__(self, rows: list[Any]):
        self._rows = list(rows)

    def options(self, *_a: Any) -> "LinkQuery":
        return self

    def with_for_update(self) -> "LinkQuery":
        return self

    def order_by(self, *_a: Any) -> "LinkQuery":
        return self

    def filter(self, *criteria: Any) -> "LinkQuery":
        rows = self._rows
        for c in criteria:
            left_str = str(c.left)
            op_name = getattr(c, "operator", None).__name__ if getattr(c, "operator", None) else "eq"
            if "lower(" in left_str:
                col_name = "policy_number"
                expected = str(c.right.value).lower()
                rows = [r for r in rows if str(getattr(r, col_name)).lower() == expected]
            elif op_name == "in_op":
                col_name = c.left.name
                vals = set(c.right.value or [])
                rows = [r for r in rows if getattr(r, col_name) in vals]
            else:
                col_name = c.left.name
                expected = c.right.value
                rows = [r for r in rows if getattr(r, col_name) == expected]
        return LinkQuery(rows)

    def all(self) -> list[Any]:
        return list(self._rows)

    def first(self) -> Any:
        return self._rows[0] if self._rows else None


class _ColLinkQuery(LinkQuery):
    def __init__(self, rows: list[Any], col_key: str):
        super().__init__(rows)
        self._col_key = col_key

    def filter(self, *criteria: Any) -> "_ColLinkQuery":
        q = super().filter(*criteria)
        return _ColLinkQuery(q._rows, self._col_key)

    def all(self) -> list[Any]:
        return [(getattr(r, self._col_key),) for r in self._rows]

    def first(self) -> Any:
        return (getattr(self._rows[0], self._col_key),) if self._rows else None


class LinkDB:
    def __init__(self):
        now = utc_now()
        self.roles = [
            Role(id=1, role_code="ADMIN", role_name="Admin"),
            Role(id=4, role_code="CLAIMANT", role_name="Claimant"),
        ]
        self.users = [
            User(id=1, firebase_uid="u-claimant-1", email="c1@example.com", full_name="C1", role_id=4, role=self.roles[1], is_active=True, created_at=now, updated_at=now),
            User(id=2, firebase_uid="u-claimant-2", email="c2@example.com", full_name="C2", role_id=4, role=self.roles[1], is_active=True, created_at=now, updated_at=now),
            User(id=3, firebase_uid="u-admin", email="adm@example.com", full_name="Adm", role_id=1, role=self.roles[0], is_active=True, created_at=now, updated_at=now),
        ]
        self.policyholders = [
            Policyholder(id=10, holder_code="PH-1", user_id=None, full_name="Asha Patel", date_of_birth=date(1985, 5, 20), phone="9876543210", kyc_status="VERIFIED", created_at=now, updated_at=now),
            Policyholder(id=11, holder_code="PH-2", user_id=None, full_name="No Dob User", date_of_birth=None, phone="9876543211", kyc_status="PENDING", created_at=now, updated_at=now),
            Policyholder(id=12, holder_code="PH-3", user_id=None, full_name="Nom Linked", date_of_birth=date(1980, 1, 1), phone="9876543212", kyc_status="VERIFIED", created_at=now, updated_at=now),
            Policyholder(id=13, holder_code="PH-4", user_id=None, full_name="Second Unlinked", date_of_birth=date(1982, 2, 2), phone="9876543213", kyc_status="VERIFIED", created_at=now, updated_at=now),
        ]
        self.policies = [
            Policy(id=100, policy_number="POL-LINK-1", policyholder_id=10, plan_name="Plan 1", policy_type="Term Life Plan", sum_assured=Decimal("500000.00"), start_date=date(2020, 1, 1), status="ACTIVE", created_at=now, updated_at=now),
            Policy(id=101, policy_number="POL-NODOB", policyholder_id=11, plan_name="Plan 2", policy_type="Term Life Plan", sum_assured=Decimal("500000.00"), start_date=date(2020, 1, 1), status="ACTIVE", created_at=now, updated_at=now),
            Policy(id=102, policy_number="POL-NOMLINK", policyholder_id=12, plan_name="Plan 3", policy_type="Term Life Plan", sum_assured=Decimal("500000.00"), start_date=date(2020, 1, 1), status="ACTIVE", created_at=now, updated_at=now),
            Policy(id=103, policy_number="POL-SECOND", policyholder_id=13, plan_name="Plan 4", policy_type="Term Life Plan", sum_assured=Decimal("500000.00"), start_date=date(2020, 1, 1), status="ACTIVE", created_at=now, updated_at=now),
        ]
        self.nominees = [
            Nominee(id=200, policy_id=102, user_id=2, full_name="Nom Two", relationship_to_insured="Spouse", share_percentage=Decimal("100.00"), is_primary=True, created_at=now, updated_at=now),
        ]

    def query(self, entity: Any) -> LinkQuery:
        if hasattr(entity, "key") and not hasattr(entity, "__table__"):
            model = entity.class_
            rows = self._rows_for(model)
            return LinkQuery([(getattr(r, entity.key),) for r in rows]) if False else _ColLinkQuery(rows, entity.key)
        return LinkQuery(self._rows_for(entity))

    def _rows_for(self, model: type[Any]) -> list[Any]:
        return {
            Role: self.roles,
            User: self.users,
            Policyholder: self.policyholders,
            Policy: self.policies,
            Nominee: self.nominees,
        }[model]

    def commit(self) -> None:
        return None

    def refresh(self, _obj: Any) -> None:
        return None


def _client(db: LinkDB, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    tokens = {
        "c1": {"uid": "u-claimant-1", "email": "c1@example.com"},
        "c2": {"uid": "u-claimant-2", "email": "c2@example.com"},
        "adm": {"uid": "u-admin", "email": "adm@example.com"},
    }
    monkeypatch.setattr(firebase_auth, "verify_firebase_token", lambda t: tokens[t])
    app = main_module.create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_policy_link_full_verification_and_guards(monkeypatch):
    db = LinkDB()
    with _client(db, monkeypatch) as c:
        # Unknown policy -> generic 400
        assert c.post("/api/policies/link", headers={"Authorization": "Bearer c1"}, json={
            "policy_number": "POL-GHOST",
            "policyholder_name": "Nobody",
            "date_of_birth": "1985-05-20",
            "phone": "9876543210",
        }).status_code == 400

        # Mismatched phone -> generic 400
        assert c.post("/api/policies/link", headers={"Authorization": "Bearer c1"}, json={
            "policy_number": "POL-LINK-1",
            "policyholder_name": "Asha Patel",
            "date_of_birth": "1985-05-20",
            "phone": "9999999999",
        }).status_code == 400

        # Missing DB DOB -> fails closed 400
        assert c.post("/api/policies/link", headers={"Authorization": "Bearer c1"}, json={
            "policy_number": "POL-NODOB",
            "policyholder_name": "No Dob User",
            "date_of_birth": "1985-05-20",
            "phone": "9876543211",
        }).status_code == 400

        # Claimants cannot create arbitrary policies via POST /api/policies
        assert c.post("/api/policies", headers={"Authorization": "Bearer c1"}, json={
            "policy_number": "POL-FAKE",
            "policyholder_id": 10,
            "plan_name": "Fake",
            "sum_assured": 100000,
            "start_date": "2020-01-01",
        }).status_code == 403

        # Valid match with +91 prefix and extra whitespace -> 200 OK & linked!
        ok = c.post("/api/policies/link", headers={"Authorization": "Bearer c1"}, json={
            "policy_number": "  pol-link-1 ",
            "policyholder_name": " asha   patel ",
            "date_of_birth": "1985-05-20",
            "phone": "+91 98765-43210",
        })
        assert ok.status_code == 200, ok.text
        assert db.policyholders[0].user_id == 1

        # Re-linking same policy -> 409 already linked to your account
        dup_self = c.post("/api/policies/link", headers={"Authorization": "Bearer c1"}, json={
            "policy_number": "POL-LINK-1",
            "policyholder_name": "Asha Patel",
            "date_of_birth": "1985-05-20",
            "phone": "9876543210",
        })
        assert dup_self.status_code == 409
        assert "already linked to your account" in dup_self.json()["detail"].lower()

        # Different user trying to link already-owned policy -> 409
        dup_other = c.post("/api/policies/link", headers={"Authorization": "Bearer c2"}, json={
            "policy_number": "POL-LINK-1",
            "policyholder_name": "Asha Patel",
            "date_of_birth": "1985-05-20",
            "phone": "9876543210",
        })
        assert dup_other.status_code == 409
        assert "another account" in dup_other.json()["detail"].lower()

        # User c1 already linked to PH-1 cannot link a second policyholder PH-4 -> 409
        second = c.post("/api/policies/link", headers={"Authorization": "Bearer c1"}, json={
            "policy_number": "POL-SECOND",
            "policyholder_name": "Second Unlinked",
            "date_of_birth": "1982-02-02",
            "phone": "9876543213",
        })
        assert second.status_code == 409

        # User c2 already linked as nominee on POL-NOMLINK -> 409
        nom_dup = c.post("/api/policies/link", headers={"Authorization": "Bearer c2"}, json={
            "policy_number": "POL-NOMLINK",
            "policyholder_name": "Nom Linked",
            "date_of_birth": "1980-01-01",
            "phone": "9876543212",
        })
        assert nom_dup.status_code == 409
        assert "nominee" in nom_dup.json()["detail"].lower()

        # Staff role rejected from claimant self-link endpoint
        assert c.post("/api/policies/link", headers={"Authorization": "Bearer adm"}, json={
            "policy_number": "POL-SECOND",
            "policyholder_name": "Second Unlinked",
            "date_of_birth": "1982-02-02",
            "phone": "9876543213",
        }).status_code == 403


def test_nominee_linking_and_role_separation():
    from unittest.mock import patch

    now = utc_now()
    r_claimant = Role(id=4, role_code="CLAIMANT", role_name="Claimant")
    u1 = User(id=1, firebase_uid="n1", email="n1@t.io", first_name="N", last_name="One", full_name="N One", role_id=4, role=r_claimant, is_active=True, created_at=now, updated_at=now)
    u2 = User(id=2, firebase_uid="n2", email="n2@t.io", first_name="N", last_name="Two", full_name="N Two", role_id=4, role=r_claimant, is_active=True, created_at=now, updated_at=now)

    ph1 = Policyholder(id=10, holder_code="PH-10", user_id=None, full_name="Ravi Rao", date_of_birth=date(1970, 3, 10), phone="9111111111", kyc_status="VERIFIED", created_at=now, updated_at=now)
    ph2 = Policyholder(id=20, holder_code="PH-20", user_id=None, full_name="Meera Iyer", date_of_birth=date(1975, 7, 20), phone="9222222222", kyc_status="VERIFIED", created_at=now, updated_at=now)
    p1 = Policy(id=100, policy_number="POL-NOM-1", policyholder_id=10, policyholder=ph1, plan_name="Plan 1", policy_type="Whole Life Plan", sum_assured=Decimal("1000000"), start_date=date(2020, 1, 1), status="ACTIVE", created_at=now, updated_at=now)
    p2 = Policy(id=200, policy_number="POL-NOM-2", policyholder_id=20, policyholder=ph2, plan_name="Plan 2", policy_type="Term Life Plan", sum_assured=Decimal("2000000"), start_date=date(2021, 1, 1), status="ACTIVE", created_at=now, updated_at=now)

    nom1a = Nominee(id=1001, policy_id=100, user_id=None, full_name="Sonia Rao", relationship_to_insured="Spouse", phone="9333333333", share_percentage=Decimal("60.00"), is_primary=True, created_at=now, updated_at=now)
    nom1b = Nominee(id=1002, policy_id=100, user_id=None, full_name="Sonia Rao", relationship_to_insured="Child", phone="9444444444", share_percentage=Decimal("40.00"), is_primary=False, created_at=now, updated_at=now)
    nom2 = Nominee(id=2001, policy_id=200, user_id=None, full_name="Sonia Rao", relationship_to_insured="Sibling", phone="9333333333", share_percentage=Decimal("100.00"), is_primary=True, created_at=now, updated_at=now)

    db = LinkDB()
    db.roles = [r_claimant]
    db.users = [u1, u2]
    db.policyholders = [ph1, ph2]
    db.policies = [p1, p2]
    db.nominees = [nom1a, nom1b, nom2]

    def override_db():
        yield db

    def fake_verify(token: str):
        return {"uid": token, "email": f"{token}@t.io"}

    main_module.app.dependency_overrides[get_db] = override_db
    try:
        with patch("services.firebase_auth.verify_firebase_token", side_effect=fake_verify):
            c = TestClient(main_module.app)

            amb = c.post("/api/policies/link", headers={"Authorization": "Bearer n1"}, json={
                "link_type": "NOMINEE",
                "policy_number": "POL-NOM-1",
                "policyholder_name": "Ravi Rao",
                "date_of_birth": "1970-03-10",
                "phone": "9111111111",
                "nominee_name": "Sonia Rao",
            })
            assert amb.status_code == 400
            assert "multiple nominee records" in amb.json()["detail"].lower()

            ok1 = c.post("/api/policies/link", headers={"Authorization": "Bearer n1"}, json={
                "link_type": "NOMINEE",
                "policy_number": "POL-NOM-1",
                "policyholder_name": "Ravi Rao",
                "date_of_birth": "1970-03-10",
                "phone": "9111111111",
                "nominee_name": "Sonia Rao",
                "nominee_phone": "9444444444",
            })
            assert ok1.status_code == 200, ok1.text
            assert ok1.json()["relationship"] == "NOMINEE"
            assert ok1.json()["nominee"]["id"] == 1002
            assert nom1b.user_id == 1
            assert nom1a.user_id is None
            assert ph1.user_id is None

            ok2 = c.post("/api/policies/link", headers={"Authorization": "Bearer n1"}, json={
                "link_type": "NOMINEE",
                "policy_number": "POL-NOM-2",
                "policyholder_name": "Meera Iyer",
                "date_of_birth": "1975-07-20",
                "phone": "9222222222",
                "nominee_name": "Sonia Rao",
            })
            assert ok2.status_code == 200, ok2.text
            assert nom2.user_id == 1
            assert ph2.user_id is None

            dup = c.post("/api/policies/link", headers={"Authorization": "Bearer n1"}, json={
                "link_type": "NOMINEE",
                "policy_number": "POL-NOM-2",
                "policyholder_name": "Meera Iyer",
                "date_of_birth": "1975-07-20",
                "phone": "9222222222",
                "nominee_name": "Sonia Rao",
            })
            assert dup.status_code == 409

            hijack = c.post("/api/policies/link", headers={"Authorization": "Bearer n2"}, json={
                "link_type": "NOMINEE",
                "policy_number": "POL-NOM-2",
                "policyholder_name": "Meera Iyer",
                "date_of_birth": "1975-07-20",
                "phone": "9222222222",
                "nominee_name": "Sonia Rao",
            })
            assert hijack.status_code == 409

            conv = c.post("/api/policies/link", headers={"Authorization": "Bearer n1"}, json={
                "link_type": "POLICYHOLDER",
                "policy_number": "POL-NOM-1",
                "policyholder_name": "Ravi Rao",
                "date_of_birth": "1970-03-10",
                "phone": "9111111111",
            })
            assert conv.status_code == 409
            assert "cannot convert" in conv.json()["detail"].lower()

            ph_ok = c.post("/api/policies/link", headers={"Authorization": "Bearer n2"}, json={
                "link_type": "POLICYHOLDER",
                "policy_number": "POL-NOM-1",
                "policyholder_name": "Ravi Rao",
                "date_of_birth": "1970-03-10",
                "phone": "9111111111",
            })
            assert ph_ok.status_code == 200
            assert ph_ok.json()["relationship"] == "POLICYHOLDER"
            ph_to_nom = c.post("/api/policies/link", headers={"Authorization": "Bearer n2"}, json={
                "link_type": "NOMINEE",
                "policy_number": "POL-NOM-1",
                "policyholder_name": "Ravi Rao",
                "date_of_birth": "1970-03-10",
                "phone": "9111111111",
                "nominee_name": "Sonia Rao",
                "nominee_phone": "9333333333",
            })
            assert ph_to_nom.status_code == 409

            u1_pols = c.get("/api/policies", headers={"Authorization": "Bearer n1"}).json()
            assert {p["policy_number"]: p["user_relationship"] for p in u1_pols} == {
                "POL-NOM-1": "NOMINEE",
                "POL-NOM-2": "NOMINEE",
            }
            u2_pols = c.get("/api/policies", headers={"Authorization": "Bearer n2"}).json()
            assert {p["policy_number"]: p["user_relationship"] for p in u2_pols} == {
                "POL-NOM-1": "POLICYHOLDER",
            }
    finally:
        main_module.app.dependency_overrides.clear()
