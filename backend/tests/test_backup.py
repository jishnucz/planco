"""A backup brings back every account, plan, message and stored file, and never overwrites a database that is in use."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.admin import backup, restore
from app.main import create_app
from app.storage.db import Database, Feedback, Project, StoredFile, User


def test_backup_then_restore_into_an_empty_database(tmp_path):
    a = Database(f"sqlite:///{(tmp_path / 'a.db').as_posix()}", tmp_path / "fa")
    c = TestClient(create_app(a))
    h = {"Authorization": "Bearer " + c.post("/api/auth/register", json={"email": "b@example.com", "password": "backup-pass-1", "name": "B"}).json()["token"]}
    assert c.post("/api/projects", json={"name": "Kept"}, headers=h).status_code == 200
    assert c.post("/api/feedback", json={"text": "keep me", "page": "#/"}, headers=h).status_code == 200
    with a.Session() as s:
        s.add(StoredFile(key="u/1.png", data=b"\x89PNG\x00\xff"))
        s.commit()
    counts = backup(a, tmp_path / "b" / "x.json.gz")
    assert counts["users"] == 1 and counts["projects"] == 1

    b = Database(f"sqlite:///{(tmp_path / 'b.db').as_posix()}", tmp_path / "fb")
    restore(b, tmp_path / "b" / "x.json.gz")
    with b.Session() as s:
        assert s.scalar(select(User.email)) == "b@example.com" and s.scalar(select(Project.name)) == "Kept"
        assert s.get(StoredFile, "u/1.png").data == b"\x89PNG\x00\xff" and s.scalar(select(func.count(Feedback.id))) == 1
    assert TestClient(create_app(b)).post("/api/auth/login", json={"email": "b@example.com", "password": "backup-pass-1"}).status_code == 200
    with pytest.raises(SystemExit):
        restore(b, tmp_path / "b" / "x.json.gz")  # a database with accounts is never overwritten
