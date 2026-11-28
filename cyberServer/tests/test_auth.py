import base64
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import auth
from app.database import get_connection
from app.main import app


class AuthConnection:
    def __init__(self):
        self.saved = []

    def execute(self, _query, params=()):
        self.saved.append(params)
        if "AS task_xp" in _query:
            return SimpleNamespace(
                fetchone=lambda: {
                    "balance": 0,
                    "task_xp": 0,
                    "achievement_xp": 0,
                }
            )
        return SimpleNamespace(fetchone=lambda: None)

    def commit(self):
        pass


def configure_auth(monkeypatch, key: bytes | None = None) -> bytes:
    encryption_key = key or bytes(range(32))
    values = {
        "DATABASE_URL": "postgresql://test:test@localhost/test",
        "SESSION_SECRET": "test-session-secret",
        "GOOGLE_CLIENT_ID": "test-client",
        "GOOGLE_CLIENT_SECRET": "test-client-secret",
        "GOOGLE_REDIRECT_URI": "http://localhost:8000/auth/callback",
        "GOOGLE_ALLOWED_EMAIL": "planner@example.test",
        "GOOGLE_TOKEN_ENCRYPTION_KEY": base64.b64encode(encryption_key).decode(),
        "NODE_ENV": "test",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    auth.get_auth_configuration.cache_clear()
    return encryption_key


def test_refresh_token_encryption_round_trips(monkeypatch):
    configure_auth(monkeypatch)

    encrypted = auth.encrypt_refresh_token("refresh-token")

    assert encrypted != "refresh-token"
    assert auth.decrypt_refresh_token(encrypted) == "refresh-token"


def test_auth_routes_persist_allowed_google_account(monkeypatch):
    configure_auth(monkeypatch)
    connection = AuthConnection()
    states = []

    class FakeFlow:
        credentials = SimpleNamespace(
            id_token="verified-id-token",
            refresh_token="fresh-refresh-token",
        )

        def authorization_url(self, **kwargs):
            states.append(kwargs["state"])
            return "https://accounts.example.test/authorize", kwargs["state"]

        def fetch_token(self, **_kwargs):
            pass

    monkeypatch.setattr(auth, "create_oauth_flow", FakeFlow)
    monkeypatch.setattr(
        auth,
        "verify_oauth2_token",
        lambda *_args: {
            "email": "planner@example.test",
            "email_verified": True,
        },
    )
    app.dependency_overrides[get_connection] = lambda: connection
    client = TestClient(app)

    try:
        started = client.get("/auth/google", follow_redirects=False)
        assert started.status_code == 302
        assert started.headers["location"] == "https://accounts.example.test/authorize"
        callback = client.get(
            "/auth/callback",
            params={
                "code": "authorization-code",
                "state": states[0],
            },
            follow_redirects=False,
        )
        assert callback.status_code == 302
        assert callback.headers["location"] == "/"
        assert any(saved for saved in connection.saved)
        session = client.get("/api/session", follow_redirects=False)
        assert session.status_code == 200
        assert session.json()["authenticated"] is True
        assert session.json()["email"] == "planner@example.test"
    finally:
        app.dependency_overrides.clear()

def test_callback_rejects_mismatched_state(monkeypatch):
    configure_auth(monkeypatch)
    connection = AuthConnection()
    app.dependency_overrides[get_connection] = lambda: connection
    client = TestClient(app)

    try:
        client.get("/auth/google", follow_redirects=False)
        response = client.get(
            "/auth/callback",
            params={"code": "authorization-code", "state": "wrong-state"},
            follow_redirects=False,
        )
        assert response.status_code == 302
        assert response.headers["location"].startswith("/?authError=")
        assert client.get("/api/session").json()["authenticated"] is False
    finally:
        app.dependency_overrides.clear()


