"""Unit tests for SA-28 authentication and administrator access control."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from app.auth.schemas import RegisterRequest
from app.auth.store import (
    DEFAULT_MEMORY_ADMIN_EMAIL,
    MemoryUserStore,
    get_user_store,
    reset_memory_store,
)
from app.core.config import Settings
from app.main import create_app

TEST_JWT_SECRET = "unit-test-jwt-secret-key-with-at-least-32-chars"
TEST_ADMIN_PASSWORD = "SmartCampusAdminTest2026!"
TEST_CANDIDATE_PASSWORD = "CandidatePassword2026!"


@pytest.fixture
def auth_client() -> TestClient:
    reset_memory_store(demo_admin_password=TEST_ADMIN_PASSWORD)
    settings = Settings(
        _env_file=None,
        auth_user_store="memory",
        jwt_secret_key=TEST_JWT_SECRET,
    )
    app = create_app(settings)
    return TestClient(app)


def test_admin_login_returns_jwt_and_admin_role(auth_client: TestClient) -> None:
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": DEFAULT_MEMORY_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str) and len(body["access_token"]) > 20
    assert body["user"]["email"] == DEFAULT_MEMORY_ADMIN_EMAIL
    assert body["user"]["role"] == "admin"
    assert "mot_de_passe_hash" not in body["user"]


def test_login_with_wrong_password_returns_401(auth_client: TestClient) -> None:
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": DEFAULT_MEMORY_ADMIN_EMAIL, "password": "wrong-password-123"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_me_requires_authentication_and_returns_current_user(auth_client: TestClient) -> None:
    unauthenticated = auth_client.get("/api/v1/auth/me")
    assert unauthenticated.status_code == 401

    login_res = auth_client.post(
        "/api/v1/auth/login",
        json={"email": DEFAULT_MEMORY_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
    )
    token = login_res.json()["access_token"]

    me_res = auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["email"] == DEFAULT_MEMORY_ADMIN_EMAIL
    assert me_res.json()["role"] == "admin"


def test_change_password_requires_current_password_and_authentication(
    auth_client: TestClient,
) -> None:
    unauthenticated = auth_client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": TEST_ADMIN_PASSWORD,
            "new_password": "NewAdminPassword2026!",
        },
    )
    assert unauthenticated.status_code == 401

    login_res = auth_client.post(
        "/api/v1/auth/login",
        json={"email": DEFAULT_MEMORY_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
    )
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

    incorrect_password = auth_client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={
            "current_password": "WrongCurrentPassword2026!",
            "new_password": "NewAdminPassword2026!",
        },
    )
    assert incorrect_password.status_code == 401

    changed = auth_client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={
            "current_password": TEST_ADMIN_PASSWORD,
            "new_password": "NewAdminPassword2026!",
        },
    )
    assert changed.status_code == 200

    old_login = auth_client.post(
        "/api/v1/auth/login",
        json={"email": DEFAULT_MEMORY_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
    )
    new_login = auth_client.post(
        "/api/v1/auth/login",
        json={
            "email": DEFAULT_MEMORY_ADMIN_EMAIL,
            "password": "NewAdminPassword2026!",
        },
    )
    assert old_login.status_code == 401
    assert new_login.status_code == 200


def test_admin_endpoints_reject_candidates_and_allow_admins(auth_client: TestClient) -> None:
    reg_res = auth_client.post(
        "/api/v1/auth/register",
        json={
            "nom": "Ben Salah",
            "prenom": "Amine",
            "email": "amine.candidate@example.test",
            "password": TEST_CANDIDATE_PASSWORD,
            "langue_preferee": "fr",
            "role": "admin",
        },
    )
    assert reg_res.status_code == 201
    candidate_data = reg_res.json()
    assert candidate_data["user"]["role"] == "candidat"

    candidate_headers = {"Authorization": f"Bearer {candidate_data['access_token']}"}
    forbidden_overview = auth_client.get("/api/v1/auth/admin/overview", headers=candidate_headers)
    assert forbidden_overview.status_code == 403
    assert forbidden_overview.json()["error"]["code"] == "FORBIDDEN"

    forbidden_users = auth_client.get("/api/v1/auth/admin/users", headers=candidate_headers)
    assert forbidden_users.status_code == 403

    admin_login = auth_client.post(
        "/api/v1/auth/login",
        json={"email": DEFAULT_MEMORY_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
    )
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    overview = auth_client.get("/api/v1/auth/admin/overview", headers=admin_headers)
    assert overview.status_code == 200
    assert overview.json()["total_users"] == 2
    assert overview.json()["total_admins"] == 1
    assert overview.json()["total_candidates"] == 1

    second_admin = auth_client.post(
        "/api/v1/auth/admin/users",
        headers=admin_headers,
        json={
            "nom": "Kallel",
            "prenom": "Admin",
            "email": "second.admin@example.test",
            "password": "SecondAdminPassword2026!",
        },
    )
    assert second_admin.status_code == 405

    users_list = auth_client.get("/api/v1/auth/admin/users", headers=admin_headers)
    assert users_list.status_code == 200
    assert len(users_list.json()) == 2


def test_forgot_and_reset_password_flow(auth_client: TestClient) -> None:
    reg_res = auth_client.post(
        "/api/v1/auth/register",
        json={
            "nom": "Trabelsi",
            "prenom": "Ines",
            "email": "ines.reset@example.test",
            "password": TEST_CANDIDATE_PASSWORD,
        },
    )
    assert reg_res.status_code == 201

    unknown_res = auth_client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "nobody@example.test"},
    )
    assert unknown_res.status_code == 404
    assert "Aucun compte" in unknown_res.json()["error"]["message"]

    forgot_res = auth_client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "ines.reset@example.test"},
    )
    assert forgot_res.status_code == 200
    dev_url = forgot_res.json()["dev_reset_url"]
    assert isinstance(dev_url, str) and "#token=" in dev_url
    token = dev_url.split("#token=")[1]

    new_password = "NewSecurePassword2026!"
    reset_res = auth_client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": new_password},
    )
    assert reset_res.status_code == 200

    # Token is single-use
    reuse_res = auth_client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": "AnotherPassword2026!"},
    )
    assert reuse_res.status_code == 400

    # Old password no longer works; new password logs in cleanly
    old_login = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "ines.reset@example.test", "password": TEST_CANDIDATE_PASSWORD},
    )
    assert old_login.status_code == 401

    new_login = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "ines.reset@example.test", "password": new_password},
    )
    assert new_login.status_code == 200
    assert new_login.json()["user"]["email"] == "ines.reset@example.test"


def test_forgot_password_uses_smtp_and_applies_working_temp_password(monkeypatch) -> None:
    reset_memory_store(demo_admin_password=TEST_ADMIN_PASSWORD)
    sent_messages: list[object] = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: int = 10) -> None:
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def starttls(self) -> None:
            pass

        def login(self, _user: str, _password: str) -> None:
            pass

        def send_message(self, msg) -> None:
            sent_messages.append(msg)

    monkeypatch.setattr("app.auth.mailer.smtplib.SMTP", FakeSMTP)
    settings = Settings(
        _env_file=None,
        auth_user_store="memory",
        jwt_secret_key=TEST_JWT_SECRET,
        smtp_host="smtp.example.test",
        smtp_port=587,
    )
    smtp_client = TestClient(create_app(settings))
    unknown_res = smtp_client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "unknown@example.test"},
    )
    assert unknown_res.status_code == 404

    res = smtp_client.post(
        "/api/v1/auth/forgot-password",
        json={"email": DEFAULT_MEMORY_ADMIN_EMAIL},
    )
    assert res.status_code == 200
    assert res.json()["dev_reset_url"] is None
    assert len(sent_messages) == 1
    assert sent_messages[0]["To"] == DEFAULT_MEMORY_ADMIN_EMAIL
    plain_body = sent_messages[0].get_body(preferencelist=("plain",)).get_content()
    html_body = sent_messages[0].get_body(preferencelist=("html",)).get_content()
    assert "#token=" in plain_body
    assert "#token=" in html_body
    assert "Smart-" in plain_body

    # Extract temporary password from the email body and verify it works immediately
    temp_line = [line for line in plain_body.splitlines() if line.startswith("Smart-")][0]

    old_login = smtp_client.post(
        "/api/v1/auth/login",
        json={"email": DEFAULT_MEMORY_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
    )
    assert old_login.status_code == 401

    temp_login = smtp_client.post(
        "/api/v1/auth/login",
        json={"email": DEFAULT_MEMORY_ADMIN_EMAIL, "password": temp_line},
    )
    assert temp_login.status_code == 200
    assert temp_login.json()["user"]["role"] == "admin"


def test_smtp_failure_in_production_preserves_existing_password(monkeypatch) -> None:
    reset_memory_store(demo_admin_password=TEST_ADMIN_PASSWORD)

    class FailingSMTP:
        def __init__(self, _host: str, _port: int, timeout: int = 10) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def starttls(self) -> None:
            pass

        def send_message(self, _msg) -> None:
            raise OSError("SMTP unavailable")

    monkeypatch.setattr("app.auth.mailer.smtplib.SMTP", FailingSMTP)
    settings = Settings(
        _env_file=None,
        environment="production",
        auth_user_store="memory",
        jwt_secret_key=TEST_JWT_SECRET,
        smtp_host="smtp.example.test",
        smtp_port=587,
    )
    smtp_client = TestClient(create_app(settings))
    res = smtp_client.post(
        "/api/v1/auth/forgot-password",
        json={"email": DEFAULT_MEMORY_ADMIN_EMAIL},
    )
    assert res.status_code == 503

    # Old password must remain valid because the email failed to send
    old_login = smtp_client.post(
        "/api/v1/auth/login",
        json={"email": DEFAULT_MEMORY_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
    )
    assert old_login.status_code == 200


def test_memory_store_persists_users_and_password_reset_across_restarts(tmp_path) -> None:
    store_file = tmp_path / "users.json"
    first = MemoryUserStore(demo_admin_password=TEST_ADMIN_PASSWORD, persist_path=store_file)
    first.register_candidate(
        RegisterRequest(
            nom="Ben Ali",
            prenom="Sarah",
            email="sarah.persist@example.test",
            password=TEST_CANDIDATE_PASSWORD,
        )
    )
    created = first.create_password_reset_token("sarah.persist@example.test", 30)
    assert created is not None
    _, token = created
    new_pw = "PersistedResetPass2026!"
    assert first.consume_password_reset_token(token, new_pw) is not None

    reloaded = MemoryUserStore(demo_admin_password=TEST_ADMIN_PASSWORD, persist_path=store_file)
    assert reloaded.authenticate("sarah.persist@example.test", TEST_CANDIDATE_PASSWORD) is None
    user = reloaded.authenticate("sarah.persist@example.test", new_pw)
    assert user is not None
    assert user.email == "sarah.persist@example.test"


def test_memory_store_uses_configured_persistence_path(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.auth.store._MEMORY_STORE", None)
    persist_path = tmp_path / "users.json"
    settings = Settings(
        _env_file=None,
        auth_user_store="memory",
        smartcampus_demo_admin_password=TEST_ADMIN_PASSWORD,
        smartcampus_memory_store_path=persist_path,
    )

    get_user_store(settings)

    assert persist_path.is_file()

