from datetime import timedelta
from hashlib import sha256
from types import SimpleNamespace

import pytest
from conftest import TOKEN, TestRedactor, submit
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from test_api import complete

from app.accounts import new_account
from app.config import Settings
from app.main import create_app
from app.models import AccountLogin, CaptureSession, utcnow
from app.schema_upgrade import initialize_schema
from app.streaming import Peer


@pytest.fixture
def env_accounts(tmp_path, request):
    cfg = Settings(
        _env_file=None, database_url=f"sqlite:///{tmp_path / 'accounts_test.db'}",
        app_token=TOKEN, auth_mode="accounts", ai_mode="demo", auto_initialize=True,
        allow_account_signup=getattr(request, "param", False),
        media_dir=tmp_path / "media", audit_dir=tmp_path / "logs",
    )
    app = create_app(cfg, start_worker=False, start_cleanup=False, redactor=TestRedactor())
    with TestClient(app, base_url="https://testserver") as client:
        with app.state.factory.begin() as db:
            for username, role in (("alice", "user"), ("bob", "user"), ("monitor", "admin")):
                db.add(new_account(username, "test-account-pass-" + username, role))
            db.add(CaptureSession(consent="allowed"))
        yield app, client, cfg


def sign_in(client, name):
    response = client.post("/auth/login", json={"username": name, "password": "test-account-pass-" + name})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def capture(client, app, headers, image, *, share=False):
    client.headers.update(headers)
    identifier = client.post("/sessions").json()["id"]
    assert client.post(f"/sessions/{identifier}/consent", json={
        "decision": "allow", "admin_view_allowed": share,
    }).status_code == 200
    photo = submit(client, image, identifier).json()
    assert complete(app)
    return identifier, photo["id"]


def test_only_owners_and_consented_administrators_can_access_memory_or_video(env_accounts, image_bytes, monkeypatch):
    app, client, _ = env_accounts
    assert client.get("/auth/mode").json() == {"mode": "accounts"}
    assert client.get("/status", headers={"Authorization": "Bearer " + TOKEN}).status_code == 401
    alice, bob, admin = (sign_in(client, name) for name in ("alice", "bob", "monitor"))
    private, private_photo = capture(client, app, alice, image_bytes)
    shared, shared_photo = capture(client, app, alice, image_bytes, share=True)
    answer = client.post("/questions", json={"analysis_id": shared_photo, "question": "What is here?"}).json()

    for headers in (bob, admin):
        assert client.get(f"/sessions/{private}", headers=headers).status_code == 404
        assert client.get(f"/analyses/{private_photo}/image", headers=headers).status_code == 404
    assert client.get("/history?recent=true", headers=bob).json()["items"] == []
    assert {row["id"] for row in client.get("/sessions", headers=admin).json()["items"]} == {shared}
    assert client.get("/auth/users", headers=bob).status_code == 403
    assert len(client.get("/auth/users", headers=admin).json()["items"]) == 3
    assert client.get(f"/sessions/{shared}", headers=admin).json()["can_manage"] is False
    assert client.get(f"/analyses/{shared_photo}/image", headers=admin).status_code == 200
    assert client.get(f"/sessions/{shared}/questions", headers=admin).json()["items"][0]["id"] == answer["id"]
    assert client.post("/speech-text", headers=bob, json={"question_id": answer["id"]}).status_code == 404
    assert client.post("/speech-text", headers=admin, json={"question_id": answer["id"]}).status_code == 200
    assert client.post("/questions", headers=admin, json={"analysis_id": shared_photo, "question": "What is here?"}).status_code == 404
    assert client.post("/questions", headers=bob, json={"session_id": private, "question": "What is here?"}).status_code == 404
    assert client.patch(f"/analyses/{shared_photo}", headers=admin, json={"saved": True}).status_code == 404
    assert client.delete(f"/analyses/{shared_photo}", headers=admin).status_code == 404
    assert client.delete(f"/sessions/{shared}", headers=admin).status_code == 404
    assert client.post(f"/sessions/{shared}/stop", headers=admin).status_code == 404
    assert client.post(f"/sessions/{private}/consent", headers=bob, json={"decision": "deny"}).status_code == 404

    async def offer(identifier, body, *, actor):
        return {"role": body.role, "actor": actor.role}
    monkeypatch.setattr(app.state.hub, "offer", offer)
    offer_body = {"sdp": "sample", "role": "viewer"}
    assert client.post(f"/sessions/{private}/webrtc", headers=admin, json=offer_body).status_code == 404
    assert client.post(f"/sessions/{shared}/webrtc", headers=bob, json=offer_body).status_code == 404
    assert client.post(f"/sessions/{shared}/webrtc", headers=admin, json=offer_body).json()["actor"] == "admin"
    offer_body["role"] = "publisher"
    assert client.post(f"/sessions/{shared}/webrtc", headers=admin, json=offer_body).status_code == 404

    assert client.delete(f"/sessions/{shared}", headers=alice).status_code == 200
    assert client.get(f"/analyses/{shared_photo}/image", headers=admin).status_code == 404
    assert client.get("/sessions", headers=admin).json()["items"] == []


def test_login_expiry_logout_and_https(env_accounts, monkeypatch):
    monkeypatch.setattr("app.accounts.time", SimpleNamespace(monotonic=lambda: 10.0))
    app, client, _ = env_accounts
    assert client.post("/auth/register", json={}).status_code == 404
    assert client.post("http://testserver/auth/login", json={}).status_code == 403
    invalid = client.post("/auth/login", json={"username": "alice", "password": "bad"})
    assert invalid.status_code == 401
    assert invalid.json() == {"detail": "Invalid username or password."}

    alice = sign_in(client, "alice")
    other_login = sign_in(client, "alice")
    with app.state.factory() as db:
        raw = alice["Authorization"].split()[1]
        assert all(row.id != raw for row in db.scalars(select(AccountLogin)))
    class Viewer:
        closed = False

        async def close(self):
            self.closed = True

    viewer = Viewer()
    digest = sha256(alice["Authorization"].split()[1].encode()).hexdigest()
    app.state.hub.peers[viewer] = Peer("viewed-session", "viewer", None, digest)
    assert client.post("/auth/logout", headers=alice).status_code == 204
    assert viewer.closed
    assert client.get("/status", headers=alice).status_code == 401
    assert client.get("/status", headers=other_login).status_code == 200
    with app.state.factory.begin() as db:
        db.scalar(select(AccountLogin)).expires_at = utcnow() - timedelta(seconds=1)
    assert client.get("/status", headers=other_login).status_code == 401

    for _ in range(2):
        assert client.post("/auth/login", json={"username": "alice", "password": "bad"}).status_code == 401
    assert client.post("/auth/login", json={"username": "alice", "password": "bad"}).status_code == 429


@pytest.mark.parametrize("env_accounts", [True], indirect=True)
def test_browser_signup_creates_regular_users_with_the_existing_login_limits(env_accounts, monkeypatch):
    monkeypatch.setattr("app.accounts.time", SimpleNamespace(monotonic=lambda: 10.0))
    _, client, _ = env_accounts
    password = "test-only-long-password"
    details = {"username": " New.User ", "password": password}
    assert client.get("/auth/mode").json() == {"mode": "accounts", "signup_enabled": True}
    assert client.post("http://testserver/auth/register", json=details).status_code == 403
    assert client.post("/auth/register", json=details | {"role": "admin"}).status_code == 422
    assert client.post("/auth/register", json=details | {"password": "a" * 2048}).status_code == 413
    assert client.post("/auth/register", json=details | {"password": "short"}).status_code == 422

    created = client.post("/auth/register", json=details)
    assert created.status_code == 201
    assert created.json() == {"username": "new.user"}
    assert client.post("/auth/register", json=details | {"username": "NEW.USER"}).status_code == 409

    login = client.post("/auth/login", json={"username": "new.user", "password": password})
    assert login.status_code == 200
    assert login.json()["role"] == "user"
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    assert client.get("/status", headers=headers).status_code == 200
    assert client.get("/auth/users", headers=headers).status_code == 403
    assert client.post("/auth/register", json=details | {"username": "invalid!"}).status_code == 422
    assert client.post("/auth/register", json=details | {"username": "other-user"}).status_code == 429


def test_legacy_mode_cannot_access_account_owned_rows(env_accounts, image_bytes):
    app, client, cfg = env_accounts
    identifier, photo = capture(client, app, sign_in(client, "alice"), image_bytes)
    legacy = create_app(cfg.model_copy(update={"auth_mode": "legacy"}), start_worker=False, start_cleanup=False)
    with TestClient(legacy, headers={"Authorization": "Bearer " + TOKEN}) as previous:
        assert previous.get(f"/sessions/{identifier}").status_code == 404
        assert previous.get(f"/analyses/{photo}/image").status_code == 404
        assert previous.get("/history?recent=true").json()["items"] == []
        assert len(previous.get("/sessions").json()["items"]) == 1


def test_schema_upgrade_preserves_existing_capture_sessions(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE capture_sessions (id VARCHAR(36) PRIMARY KEY, created_at DATETIME)")
        connection.exec_driver_sql("INSERT INTO capture_sessions VALUES ('older', '2025-01-01')")
    initialize_schema(engine)
    initialize_schema(engine)
    with engine.connect() as connection:
        assert connection.exec_driver_sql(
            "SELECT id, owner_id, admin_view_allowed FROM capture_sessions"
        ).one() == ("older", None, 0)
    assert any(fk["referred_table"] == "accounts" for fk in inspect(engine).get_foreign_keys("capture_sessions"))
    engine.dispose()
