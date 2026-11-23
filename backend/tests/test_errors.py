from fastapi.testclient import TestClient

import app.main as main
from app.main import create_app
from app.storage.db import Database


def test_a_crash_becomes_a_plain_message(tmp_path, monkeypatch):
    c = TestClient(create_app(Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")), raise_server_exceptions=False)
    t = c.post("/api/auth/register", json={"email": "err@example.com", "password": "error-pass-1", "name": "E"}).json()["token"]
    h = {"Authorization": f"Bearer {t}"}
    pid = c.post("/api/projects", json={"name": "P"}, headers=h).json()["id"]

    def boom(*a, **k):
        raise RuntimeError("simulated failure")
    monkeypatch.setattr(main, "compute_quantities", boom)
    r = c.get(f"/api/projects/{pid}/quantities", headers=h)
    assert r.status_code == 500
    detail = r.json()["detail"]
    assert "Something went wrong on the server (reference " in detail and "Nothing was changed" in detail
    assert "simulated failure" not in detail  # internals stay in the server log
