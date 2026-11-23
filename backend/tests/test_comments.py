"""Clients comment on a shared plan without signing in; only the owner reads and clears them; they go with the plan."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.storage.db import Database


@pytest.fixture()
def env(tmp_path):
    db = Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")
    return TestClient(create_app(db))


def _owner_with_shared_plan(c):
    tok = c.post("/api/auth/register", json={"email": "owner@example.com", "password": "first-pass-1", "name": "Owner"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    pid = c.post("/api/projects", json={"name": "House"}, headers=h).json()["id"]
    share = c.post(f"/api/projects/{pid}/share", headers=h).json()["token"]
    return h, pid, share


def test_a_client_comments_and_only_the_owner_reads_and_clears_it(env):
    c = env
    h, pid, share = _owner_with_shared_plan(c)
    assert c.post(f"/api/shared/{share}/comments", json={"name": "Ravi", "text": "Kitchen a bit bigger please"}).status_code == 200
    got = c.get(f"/api/projects/{pid}/comments", headers=h).json()
    assert [(x["author"], x["text"]) for x in got] == [("Ravi", "Kitchen a bit bigger please")]
    # another account cannot read them
    other = c.post("/api/auth/register", json={"email": "x@example.com", "password": "first-pass-1", "name": "X"}).json()["token"]
    assert c.get(f"/api/projects/{pid}/comments", headers={"Authorization": f"Bearer {other}"}).status_code == 404
    assert "Kitchen a bit bigger" in str(c.get("/api/account/export", headers=h).json())
    c.delete(f"/api/projects/{pid}/comments/{got[0]['id']}", headers=h)
    assert c.get(f"/api/projects/{pid}/comments", headers=h).json() == []


def test_comments_need_a_live_link_and_some_text_and_are_limited(env):
    c = env
    h, pid, share = _owner_with_shared_plan(c)
    assert c.post(f"/api/shared/{share}/comments", json={"text": "   "}).status_code == 422
    assert c.post(f"/api/shared/{share}/comments", json={"text": "x" * 1001}).status_code == 422
    assert c.post("/api/shared/not-a-real-link-at-all/comments", json={"text": "hi"}).status_code == 404
    codes = [c.post(f"/api/shared/{share}/comments", json={"text": f"note {i}"}).status_code for i in range(21)]
    assert codes[-1] == 429 and codes.count(200) == 18  # 20 per hour per address (two tries above counted)
    c.delete(f"/api/projects/{pid}/share", headers=h)
    assert c.post(f"/api/shared/{share}/comments", json={"text": "hi"}).status_code in (404, 429)
