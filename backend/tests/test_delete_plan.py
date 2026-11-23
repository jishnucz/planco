"""Deleting a plan removes all of it (undo history, chat, uploaded files), except files a copy of it still uses."""
import base64
import io

import ezdxf
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app.main import create_app
from app.storage.db import ChatMessage, Database, Revision


def _client(tmp_path):
    db = Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")
    c = TestClient(create_app(db))
    r = c.post("/api/auth/register", json={"email": "owner@example.com", "password": "correct-horse-1", "name": "Owner"})
    return c, db, {"Authorization": f"Bearer {r.json()['token']}"}


def _png() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def test_deleting_a_plan_removes_its_history_chat_and_files(tmp_path):
    c, db, h = _client(tmp_path)
    pid = c.post("/api/projects", json={"demo": True}, headers=h).json()["id"]
    assert c.post(f"/api/projects/{pid}/source", json={"filename": "sketch.png", "content_base64": _png()}, headers=h).status_code == 200
    with db.Session() as s:
        s.add(ChatMessage(project_id=pid, role="user", content={"text": "the owner's phone number"}))
        s.commit()
    folder = tmp_path / "files" / "projects" / pid
    assert folder.is_dir()
    assert c.delete(f"/api/projects/{pid}", headers=h).json()["ok"]
    with db.Session() as s:
        assert not s.scalars(select(Revision).where(Revision.project_id == pid)).all()
        assert not s.scalars(select(ChatMessage).where(ChatMessage.project_id == pid)).all()
    assert not folder.exists()


def test_files_a_copy_still_uses_are_kept(tmp_path):
    c, _, h = _client(tmp_path)
    p = c.post("/api/projects", json={"demo": True}, headers=h).json()
    doc = ezdxf.new()
    doc.modelspace().add_line((0, 0), (5, 0))
    f = tmp_path / "old.dxf"
    doc.saveas(f)
    r = c.post(f"/api/projects/{p['id']}/references", headers=h,
               json={"filename": "old.dxf", "content_base64": base64.b64encode(f.read_bytes()).decode(), "units_to_mm": 1000})
    assert r.status_code == 200, r.text
    copy = c.post(f"/api/projects/{p['id']}/duplicate", json={"name": "Copy"}, headers=h).json()
    assert c.delete(f"/api/projects/{p['id']}", headers=h).json()["ok"]
    assert (tmp_path / "files" / copy["model"]["references"][-1]["storage_key"]).is_file()
