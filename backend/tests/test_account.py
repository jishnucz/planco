"""Sessions and account safety: sign out everywhere, password change, the shared demo account."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app, seed_demo_user
from app.storage.db import Database


@pytest.fixture()
def db(tmp_path):
    return Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")


@pytest.fixture()
def client(db):
    return TestClient(create_app(db))


def _signin(c, email="acc@example.com", password="account-pass-1"):
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    if r.status_code == 401:
        r = c.post("/api/auth/register", json={"email": email, "password": password, "name": "A"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_password_change_signs_out_the_other_devices_only(client):
    phone, laptop = _signin(client), _signin(client)
    assert client.post("/api/auth/password", json={"current": "account-pass-1", "new": "account-pass-2"}, headers=laptop).status_code == 200
    assert client.get("/api/auth/me", headers=laptop).status_code == 200
    assert client.get("/api/auth/me", headers=phone).status_code == 401


def test_sign_out_everywhere(client):
    a, b = _signin(client), _signin(client)
    assert client.post("/api/auth/logout-all", headers=a).json() == {"ok": True}
    assert client.get("/api/auth/me", headers=a).status_code == 401
    assert client.get("/api/auth/me", headers=b).status_code == 401


def test_the_shared_demo_account_cannot_be_changed(client, db):
    seed_demo_user(db)
    h = _signin(client, "demo@example.com", "demo-password")
    assert client.get("/api/auth/me", headers=h).json()["demo"] is True
    assert client.post("/api/auth/password", json={"current": "demo-password", "new": "locked-out-1"}, headers=h).status_code == 403
    assert client.put("/api/profile", json={"name": "Someone"}, headers=h).status_code == 403
    assert client.post("/api/auth/logout-all", headers=h).status_code == 403
    assert client.post("/api/auth/login", json={"email": "demo@example.com", "password": "demo-password"}).status_code == 200


def test_profile_needs_a_name(client):
    h = _signin(client)
    assert client.put("/api/profile", json={"name": "  "}, headers=h).status_code == 422
    assert client.get("/api/profile", headers=h).json()["demo"] is False


def test_too_many_wrong_passwords_wait(client):
    _signin(client, "guess@example.com", "right-pass-1")
    for _ in range(4):
        assert client.post("/api/auth/login", json={"email": "guess@example.com", "password": "nope-nope"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "guess@example.com", "password": "right-pass-1"})
    assert r.status_code == 429 and "Wait 15 minutes" in r.json()["detail"]
    assert client.post("/api/auth/login", json={"email": "other@example.com", "password": "x" * 9}).status_code == 401  # others unaffected
