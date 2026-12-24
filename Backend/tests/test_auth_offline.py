"""
Offline tests for Firebase Authentication, auth routes, RBAC, and CORS.

Uses:
- FastAPI TestClient
- Mocked Firebase token verification (monkeypatching verify_firebase_token)
- An in-memory FakeSession supporting Role/User lookups (no live PostgreSQL needed)

Important: Mocks exist ONLY inside tests. Production code never uses fake credentials
or bypasses Firebase token verification.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from firebase_admin import auth as fb_auth

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main as main_module  # noqa: E402
from database import get_db  # noqa: E402
from models import Role, User, utc_now  # noqa: E402
from services import firebase_auth  # noqa: E402


class FakeQuery:
    """Minimal query helper supporting .options(...).filter(...).first()."""

    def __init__(self, rows: list[Any]):
        self._rows = list(rows)

    def options(self, *_args: Any) -> "FakeQuery":
        return self

    def filter(self, *criteria: Any) -> "FakeQuery":
        rows = self._rows
        for criterion in criteria:
            col_name = criterion.left.name
            expected = criterion.right.value
            rows = [row for row in rows if getattr(row, col_name) == expected]
        return FakeQuery(rows)

    def first(self) -> Any:
        return self._rows[0] if self._rows else None


class FakeAuthSession:
    """Minimal in-memory replacement for SQLAlchemy Session used only in auth tests."""

    def __init__(self, seed_roles: bool = True):
        self.roles: list[Role] = []
        self.users: list[User] = []
        self._next_user_id = 1
        if seed_roles:
            self.roles = [
                Role(id=1, role_code="ADMIN", role_name="Admin"),
                Role(id=2, role_code="CLAIMS_OFFICER", role_name="Claims Officer"),
                Role(id=3, role_code="VERIFIER", role_name="Verifier"),
                Role(id=4, role_code="CLAIMANT", role_name="Claimant"),
            ]

    def role_by_code(self, code: str) -> Role:
        return next(r for r in self.roles if r.role_code == code)

    def query(self, model: type[Any]) -> FakeQuery:
        if model is Role:
            return FakeQuery(self.roles)
        if model is User:
            return FakeQuery(self.users)
        raise AssertionError(f"Unexpected model query: {model}")

    def add(self, obj: Any) -> None:
        if isinstance(obj, User):
            if getattr(obj, "id", None) is None:
                obj.id = self._next_user_id
                self._next_user_id += 1
            if obj.role is None:
                obj.role = next(r for r in self.roles if r.id == obj.role_id)
            self.users.append(obj)

    def commit(self) -> None:
        return None

    def refresh(self, _obj: Any) -> None:
        return None


@pytest.fixture()
def fake_db():
    return FakeAuthSession(seed_roles=True)


@pytest.fixture()
def client(fake_db: FakeAuthSession, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("FIREBASE_CREDENTIALS_PATH", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    test_app = main_module.create_app()
    test_app.dependency_overrides[get_db] = lambda: fake_db
    with TestClient(test_app) as test_client:
        yield test_client
    test_app.dependency_overrides.clear()


def test_health_reports_unconfigured_without_crashing(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["firebase_configured"] is False
    assert body["database_configured"] is False


def test_missing_and_malformed_authorization_return_401(client: TestClient):
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.get("/api/auth/me", headers={"Authorization": "Basic abc123"}).status_code == 401
    )


def test_unconfigured_firebase_fails_closed_with_503(client: TestClient, monkeypatch):
    monkeypatch.setattr(firebase_auth.firebase_admin, "_apps", {})
    res = client.get("/api/auth/me", headers={"Authorization": "Bearer real-looking-token"})
    assert res.status_code == 503
    assert "FIREBASE_CREDENTIALS_PATH" in res.json()["detail"]


def test_invalid_expired_and_revoked_tokens_return_401(client: TestClient, monkeypatch):
    for exc in (
        fb_auth.InvalidIdTokenError("bad"),
        fb_auth.ExpiredIdTokenError("expired", cause=None),
        fb_auth.RevokedIdTokenError("revoked"),
    ):
        monkeypatch.setattr(firebase_auth, "verify_firebase_token", lambda _t, e=exc: (_ for _ in ()).throw(e))
        res = client.get("/api/auth/me", headers={"Authorization": "Bearer tok"})
        assert res.status_code == 401


def test_first_public_registration_always_assigns_claimant_never_admin(
    client: TestClient, fake_db: FakeAuthSession, monkeypatch
):
    assert fake_db.users == []  # Literally the very first user
    monkeypatch.setattr(
        firebase_auth,
        "verify_firebase_token",
        lambda _token: {
            "uid": "fb-first-user",
            "email": "first@example.com",
            "name": "First User",
        },
    )

    res = client.post(
        "/api/auth/register",
        headers={"Authorization": "Bearer valid-mock-token"},
        json={
            "email": "first@example.com",
            "first_name": "First",
            "last_name": "User",
            "phone": "9876543210",
            # Attempt privilege escalation via multiple field names
            "role": "ADMIN",
            "role_code": "ADMIN",
            "role_id": 1,
        },
    )
    assert res.status_code == 201
    data = res.json()
    assert data["role_code"] == "CLAIMANT"
    assert data["role_name"] == "Claimant"
    assert data["role_id"] == 4
    assert data["full_name"] == "First User"

    me_res = client.get("/api/auth/me", headers={"Authorization": "Bearer valid-mock-token"})
    assert me_res.status_code == 200
    assert me_res.json()["role_name"] == "Claimant"
    assert me_res.json()["role_code"] == "CLAIMANT"


def test_register_returns_503_if_roles_not_seeded(monkeypatch):
    empty_db = FakeAuthSession(seed_roles=False)
    monkeypatch.setattr(
        firebase_auth,
        "verify_firebase_token",
        lambda _t: {"uid": "uid-x", "email": "x@example.com"},
    )
    test_app = main_module.create_app()
    test_app.dependency_overrides[get_db] = lambda: empty_db
    with TestClient(test_app) as test_client:
        res = test_client.post(
            "/api/auth/register",
            headers={"Authorization": "Bearer tok"},
            json={"email": "x@example.com", "first_name": "X", "last_name": "Y"},
        )
    assert res.status_code == 503
    assert "CLAIMANT" in res.json()["detail"]


def test_register_is_idempotent_and_preserves_existing_admin_role(
    client: TestClient, fake_db: FakeAuthSession, monkeypatch
):
    admin_role = fake_db.role_by_code("ADMIN")
    now = utc_now()
    fake_db.users.append(
        User(
            id=1,
            firebase_uid="fb-uid-admin",
            email="admin@example.com",
            first_name="Admin",
            last_name="One",
            full_name="Admin One",
            role_id=admin_role.id,
            role=admin_role,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
    )
    monkeypatch.setattr(
        firebase_auth,
        "verify_firebase_token",
        lambda _t: {"uid": "fb-uid-admin", "email": "admin@example.com"},
    )
    res = client.post(
        "/api/auth/register",
        headers={"Authorization": "Bearer tok"},
        json={"email": "admin@example.com", "first_name": "Admin", "last_name": "One"},
    )
    assert res.status_code == 200
    assert res.json()["role_code"] == "ADMIN"
    assert res.json()["role_name"] == "Admin"


def test_register_conflict_when_email_owned_by_another_uid(
    client: TestClient, fake_db: FakeAuthSession, monkeypatch
):
    claimant_role = fake_db.role_by_code("CLAIMANT")
    now = utc_now()
    fake_db.users.append(
        User(
            id=1,
            firebase_uid="uid-existing",
            email="taken@example.com",
            first_name="A",
            last_name="B",
            full_name="A B",
            role_id=claimant_role.id,
            role=claimant_role,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
    )
    monkeypatch.setattr(
        firebase_auth,
        "verify_firebase_token",
        lambda _t: {"uid": "uid-new", "email": "taken@example.com"},
    )
    res = client.post(
        "/api/auth/register",
        headers={"Authorization": "Bearer token"},
        json={"email": "taken@example.com", "first_name": "X", "last_name": "Y"},
    )
    assert res.status_code == 409


def test_me_returns_404_if_unsynced_and_403_if_inactive(
    client: TestClient, fake_db: FakeAuthSession, monkeypatch
):
    monkeypatch.setattr(
        firebase_auth,
        "verify_firebase_token",
        lambda _t: {"uid": "unsynced-uid", "email": "new@example.com"},
    )
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer tok"}).status_code == 404

    claimant_role = fake_db.role_by_code("CLAIMANT")
    now = utc_now()
    fake_db.users.append(
        User(
            id=1,
            firebase_uid="inactive-uid",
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
    )
    monkeypatch.setattr(
        firebase_auth,
        "verify_firebase_token",
        lambda _t: {"uid": "inactive-uid", "email": "inactive@example.com"},
    )
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer tok"}).status_code == 403


@pytest.mark.parametrize(
    "role_code,expected",
    [
        ("CLAIMANT", {"claimant": 200, "verifier": 403, "decision": 403, "admin": 403}),
        ("VERIFIER", {"claimant": 403, "verifier": 200, "decision": 403, "admin": 403}),
        ("CLAIMS_OFFICER", {"claimant": 403, "verifier": 200, "decision": 200, "admin": 403}),
        ("ADMIN", {"claimant": 403, "verifier": 200, "decision": 200, "admin": 200}),
    ],
)
def test_rbac_matrix_across_canonical_roles(
    fake_db: FakeAuthSession, monkeypatch, role_code: str, expected: dict[str, int]
):
    role = fake_db.role_by_code(role_code)
    now = utc_now()
    fake_db.users.append(
        User(
            id=1,
            firebase_uid=f"uid-{role_code}",
            email=f"{role_code.lower()}@example.com",
            first_name=role_code,
            last_name="User",
            full_name=f"{role_code} User",
            role_id=role.id,
            role=role,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
    )
    monkeypatch.setattr(
        firebase_auth,
        "verify_firebase_token",
        lambda _t: {"uid": f"uid-{role_code}", "email": f"{role_code.lower()}@example.com"},
    )

    test_app = main_module.create_app()
    test_app.dependency_overrides[get_db] = lambda: fake_db

    @test_app.get("/_test/claimant")
    def _claimant(_u: User = Depends(firebase_auth.require_claimant)):
        return {"ok": True}

    @test_app.get("/_test/verification")
    def _ver(_u: User = Depends(firebase_auth.require_verification_role)):
        return {"ok": True}

    @test_app.get("/_test/decision")
    def _dec(_u: User = Depends(firebase_auth.require_decision_role)):
        return {"ok": True}

    @test_app.get("/_test/admin")
    def _adm(_u: User = Depends(firebase_auth.require_admin)):
        return {"ok": True}

    with TestClient(test_app) as test_client:
        headers = {"Authorization": "Bearer mock"}
        assert test_client.get("/_test/claimant", headers=headers).status_code == expected["claimant"]
        assert test_client.get("/_test/verification", headers=headers).status_code == expected["verifier"]
        assert test_client.get("/_test/decision", headers=headers).status_code == expected["decision"]
        assert test_client.get("/_test/admin", headers=headers).status_code == expected["admin"]


def test_cors_allows_configured_origin_and_blocks_unknown(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    test_app = main_module.create_app()
    with TestClient(test_app) as test_client:
        allowed = test_client.options(
            "/api/auth/me",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Authorization",
            },
        )
        assert allowed.status_code == 200
        assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

        blocked = test_client.options(
            "/api/auth/me",
            headers={
                "Origin": "https://untrusted.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert blocked.headers.get("access-control-allow-origin") is None
