"""
Offline tests for Admin User Management APIs, RBAC, validation,
Firebase failure handling, and partial-failure rollback compensation.

No real Firebase calls and no live PostgreSQL writes occur in these tests.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from firebase_admin import auth as fb_auth

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main as main_module  # noqa: E402
from database import get_db  # noqa: E402
from models import Role, User, utc_now  # noqa: E402
from routes import admin as admin_routes  # noqa: E402
from services import firebase_auth  # noqa: E402


class FakeQuery:
    def __init__(self, rows: list[Any]):
        self._rows = list(rows)

    def options(self, *_args: Any) -> "FakeQuery":
        return self

    def with_for_update(self) -> "FakeQuery":
        return self

    def order_by(self, *_args: Any) -> "FakeQuery":
        return self

    def filter(self, *criteria: Any) -> "FakeQuery":
        rows = self._rows
        for criterion in criteria:
            # Handle simple OR expressions for search
            if criterion.__class__.__name__ == "BooleanClauseList":
                matched = []
                for r in rows:
                    for sub in criterion.clauses:
                        col_name = sub.left.name
                        val = getattr(r, col_name) or ""
                        needle = str(sub.right.value).strip("%").lower()
                        if needle in str(val).lower():
                            matched.append(r)
                            break
                rows = matched
                continue
            col_name = criterion.left.name
            op_name = getattr(criterion.operator, "__name__", "")
            if op_name == "is_":
                right_cls = criterion.right.__class__.__name__
                expected = True if right_cls == "True_" else (False if right_cls == "False_" else None)
                rows = [r for r in rows if getattr(r, col_name) is expected]
            elif op_name == "ilike":
                expected = criterion.right.value
                needle = str(expected).strip("%").lower()
                rows = [r for r in rows if needle in str(getattr(r, col_name) or "").lower()]
            else:
                expected = criterion.right.value
                rows = [r for r in rows if getattr(r, col_name) == expected]
        return FakeQuery(rows)

    def count(self) -> int:
        return len(self._rows)

    def first(self) -> Any:
        return self._rows[0] if self._rows else None

    def all(self) -> list[Any]:
        return list(self._rows)


class FakeAdminDB:
    def __init__(self, fail_on_commit: bool = False):
        self.fail_on_commit = fail_on_commit
        self.rolled_back = False
        self.roles = [
            Role(id=1, role_code="ADMIN", role_name="Admin", description="Admin"),
            Role(id=2, role_code="CLAIMS_OFFICER", role_name="Claims Officer", description="Officer"),
            Role(id=3, role_code="VERIFIER", role_name="Verifier", description="Verifier"),
            Role(id=4, role_code="CLAIMANT", role_name="Claimant", description="Claimant"),
        ]
        now = utc_now()
        self.users = [
            User(
                id=1,
                firebase_uid="uid-admin",
                email="admin1@example.com",
                first_name="Admin",
                last_name="One",
                full_name="Admin One",
                role_id=1,
                role=self.roles[0],
                is_active=True,
                created_at=now,
                updated_at=now,
            ),
            User(
                id=2,
                firebase_uid="uid-claimant",
                email="claimant1@example.com",
                first_name="Claimant",
                last_name="One",
                full_name="Claimant One",
                role_id=4,
                role=self.roles[3],
                is_active=True,
                created_at=now,
                updated_at=now,
            ),
            User(
                id=3,
                firebase_uid="uid-officer",
                email="officer1@example.com",
                first_name="Officer",
                last_name="One",
                full_name="Officer One",
                role_id=2,
                role=self.roles[1],
                is_active=True,
                created_at=now,
                updated_at=now,
            ),
            User(
                id=4,
                firebase_uid="uid-verifier",
                email="verifier1@example.com",
                first_name="Verifier",
                last_name="One",
                full_name="Verifier One",
                role_id=3,
                role=self.roles[2],
                is_active=True,
                created_at=now,
                updated_at=now,
            ),
        ]
        self._next_id = 5

    def query(self, model: type[Any]) -> FakeQuery:
        if model is Role:
            return FakeQuery(self.roles)
        if model is User:
            return FakeQuery(self.users)
        raise AssertionError(f"Unexpected query model: {model}")

    def add(self, obj: Any) -> None:
        if isinstance(obj, User):
            obj.id = self._next_id
            self._next_id += 1
            self.users.append(obj)

    def commit(self) -> None:
        if self.fail_on_commit:
            raise RuntimeError("Simulated DB commit failure")

    def rollback(self) -> None:
        self.rolled_back = True
        if self.users and self.users[-1].id >= 5:
            self.users.pop()

    def refresh(self, _obj: Any) -> None:
        return None


def _make_client(db: FakeAdminDB, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    tokens = {
        "tok-admin": {"uid": "uid-admin", "email": "admin1@example.com"},
        "tok-claimant": {"uid": "uid-claimant", "email": "claimant1@example.com"},
        "tok-officer": {"uid": "uid-officer", "email": "officer1@example.com"},
        "tok-verifier": {"uid": "uid-verifier", "email": "verifier1@example.com"},
    }
    monkeypatch.setattr(firebase_auth, "verify_firebase_token", lambda t: tokens[t])
    app = main_module.create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def _hdr(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


@pytest.mark.parametrize("non_admin_tok", ["tok-claimant", "tok-officer", "tok-verifier"])
def test_non_admin_roles_receive_403_on_all_user_management_apis(monkeypatch, non_admin_tok: str):
    db = FakeAdminDB()
    with _make_client(db, monkeypatch) as c:
        assert c.get("/api/admin/users", headers=_hdr(non_admin_tok)).status_code == 403
        assert c.get("/api/users", headers=_hdr(non_admin_tok)).status_code == 403
        assert c.get("/api/admin/roles", headers=_hdr(non_admin_tok)).status_code == 403
        assert (
            c.post(
                "/api/admin/users",
                headers=_hdr(non_admin_tok),
                json={"email": "new@example.com", "role_code": "CLAIMANT"},
            ).status_code
            == 403
        )
        assert (
            c.patch(
                "/api/admin/users/2/role",
                headers=_hdr(non_admin_tok),
                json={"role_code": "ADMIN"},
            ).status_code
            == 403
        )
        assert (
            c.patch(
                "/api/admin/users/2/status",
                headers=_hdr(non_admin_tok),
                json={"is_active": False},
            ).status_code
            == 403
        )


def test_unauthenticated_user_management_returns_401(monkeypatch):
    db = FakeAdminDB()
    with _make_client(db, monkeypatch) as c:
        assert c.get("/api/admin/users").status_code == 401
        assert c.post("/api/admin/users", json={"email": "x@example.com", "role_code": "CLAIMANT"}).status_code == 401


def test_admin_list_search_and_roles(monkeypatch):
    db = FakeAdminDB()
    with _make_client(db, monkeypatch) as c:
        roles = c.get("/api/admin/roles", headers=_hdr("tok-admin"))
        assert roles.status_code == 200
        assert [r["role_code"] for r in roles.json()] == [
            "ADMIN",
            "CLAIMS_OFFICER",
            "VERIFIER",
            "CLAIMANT",
        ]

        all_users = c.get("/api/admin/users", headers=_hdr("tok-admin"))
        assert all_users.status_code == 200
        assert len(all_users.json()) == 4

        searched = c.get("/api/admin/users?search=officer1", headers=_hdr("tok-admin"))
        assert searched.status_code == 200
        assert len(searched.json()) == 1
        assert searched.json()[0]["email"] == "officer1@example.com"


def test_admin_create_user_success_and_no_password_stored(monkeypatch):
    db = FakeAdminDB()
    captured_fb_call: dict[str, Any] = {}

    def _fake_create_fb(**kwargs):
        captured_fb_call.update(kwargs)
        return SimpleNamespace(uid="new-fb-uid-55")

    monkeypatch.setattr(admin_routes, "create_firebase_user", _fake_create_fb)

    with _make_client(db, monkeypatch) as c:
        res = c.post(
            "/api/admin/users",
            headers=_hdr("tok-admin"),
            json={
                "email": "new.verifier@example.com",
                "first_name": "Neha",
                "last_name": "Verma",
                "role_code": "VERIFIER",
                "initial_password": "TempPassword#123",
            },
        )
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["firebase_uid"] == "new-fb-uid-55"
        assert body["role_code"] == "VERIFIER"
        assert "password" not in body
        assert "initial_password" not in body
        assert "No invitation email" in body["message"]
        assert "Forgot password?" in body["message"]
        assert captured_fb_call["password"] == "TempPassword#123"
        # Confirm no password attribute on stored ORM User object
        created_orm = next(u for u in db.users if u.email == "new.verifier@example.com")
        assert not hasattr(created_orm, "password")
        assert not hasattr(created_orm, "password_hash")


def test_admin_create_user_invalid_role_and_duplicates(monkeypatch):
    db = FakeAdminDB()
    monkeypatch.setattr(
        admin_routes,
        "create_firebase_user",
        lambda **_kw: (_ for _ in ()).throw(fb_auth.EmailAlreadyExistsError("exists", None, None)),
    )

    with _make_client(db, monkeypatch) as c:
        # Invalid role
        r_bad_role = c.post(
            "/api/admin/users",
            headers=_hdr("tok-admin"),
            json={"email": "valid@example.com", "role_code": "SUPERUSER"},
        )
        assert r_bad_role.status_code == 400

        # Duplicate in PostgreSQL
        r_dup_db = c.post(
            "/api/admin/users",
            headers=_hdr("tok-admin"),
            json={"email": "claimant1@example.com", "role_code": "CLAIMANT"},
        )
        assert r_dup_db.status_code == 409

        # Duplicate in Firebase Auth
        r_dup_fb = c.post(
            "/api/admin/users",
            headers=_hdr("tok-admin"),
            json={"email": "already.in.fb@example.com", "role_code": "CLAIMANT"},
        )
        assert r_dup_fb.status_code == 409


def test_admin_create_user_firebase_failure_and_db_rollback(monkeypatch):
    # Case 1: Firebase unconfigured -> 503
    db1 = FakeAdminDB()
    monkeypatch.setattr(
        admin_routes,
        "create_firebase_user",
        lambda **_kw: (_ for _ in ()).throw(firebase_auth.FirebaseNotConfiguredError("missing")),
    )
    with _make_client(db1, monkeypatch) as c:
        assert (
            c.post(
                "/api/admin/users",
                headers=_hdr("tok-admin"),
                json={"email": "a@example.com", "role_code": "CLAIMANT"},
            ).status_code
            == 503
        )
        assert len(db1.users) == 4

    # Case 2: Unexpected Firebase failure -> 502
    db2 = FakeAdminDB()
    monkeypatch.setattr(
        admin_routes,
        "create_firebase_user",
        lambda **_kw: (_ for _ in ()).throw(RuntimeError("firebase down")),
    )
    with _make_client(db2, monkeypatch) as c:
        assert (
            c.post(
                "/api/admin/users",
                headers=_hdr("tok-admin"),
                json={"email": "b@example.com", "role_code": "CLAIMANT"},
            ).status_code
            == 502
        )
        assert len(db2.users) == 4

    # Case 3: DB failure AFTER Firebase user created -> rolls back Firebase user!
    db3 = FakeAdminDB(fail_on_commit=True)
    deleted_uids: list[str] = []
    monkeypatch.setattr(
        admin_routes,
        "create_firebase_user",
        lambda **_kw: SimpleNamespace(uid="orphan-uid-99"),
    )
    monkeypatch.setattr(
        admin_routes,
        "delete_firebase_user",
        lambda uid: deleted_uids.append(uid),
    )
    with _make_client(db3, monkeypatch) as c:
        res = c.post(
            "/api/admin/users",
            headers=_hdr("tok-admin"),
            json={"email": "rollback@example.com", "role_code": "VERIFIER"},
        )
        assert res.status_code == 500
        assert db3.rolled_back is True
        assert deleted_uids == ["orphan-uid-99"]
        assert "rolled back" in res.json()["detail"].lower()


def test_role_update_prevents_self_demotion_and_last_admin_removal(monkeypatch):
    db = FakeAdminDB()
    with _make_client(db, monkeypatch) as c:
        # Invalid role
        assert (
            c.patch(
                "/api/admin/users/2/role",
                headers=_hdr("tok-admin"),
                json={"role_code": "INVALID_ROLE"},
            ).status_code
            == 400
        )

        # Self-demotion blocked
        r_self = c.patch(
            "/api/admin/users/1/role",
            headers=_hdr("tok-admin"),
            json={"role_code": "CLAIMANT"},
        )
        assert r_self.status_code == 400
        assert "own ADMIN role" in r_self.json()["detail"]

        # Self-deactivation blocked
        assert (
            c.patch(
                "/api/admin/users/1/status",
                headers=_hdr("tok-admin"),
                json={"is_active": False},
            ).status_code
            == 400
        )

        # Promote user 2 to ADMIN, then verify demoting user 2 works since user 1 remains ADMIN
        r_prom = c.patch(
            "/api/admin/users/2/role",
            headers=_hdr("tok-admin"),
            json={"role_code": "ADMIN"},
        )
        assert r_prom.status_code == 200 and r_prom.json()["role_code"] == "ADMIN"

        r_dem = c.patch(
            "/api/admin/users/2/role",
            headers=_hdr("tok-admin"),
            json={"role_code": "CLAIMS_OFFICER"},
        )
        assert r_dem.status_code == 200 and r_dem.json()["role_code"] == "CLAIMS_OFFICER"
