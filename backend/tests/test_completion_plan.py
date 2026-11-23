import pypdfium2 as P
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.storage.db import Database


@pytest.fixture()
def c(tmp_path):
    return TestClient(create_app(Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")))


def test_completion_plan_is_the_drawing_titled_for_completion(c, tmp_path):
    t = c.post("/api/auth/register", json={"email": "cp@example.com", "password": "completion-1", "name": "C"}).json()["token"]
    h = {"Authorization": f"Bearer {t}"}
    pid = c.post("/api/projects", json={"name": "House"}, headers=h).json()["id"]
    a = c.post(f"/api/projects/{pid}/exports", json={"kind": "pdf", "completion": True}, headers=h)
    assert a.status_code == 200 and "_completion_plan_" in a.json()["filename"]
    pdf = tmp_path / "c.pdf"
    pdf.write_bytes(c.get(f"/api/artifacts/{a.json()['id']}/download", headers=h).content)
    text = P.PdfDocument(str(pdf))[0].get_textpage().get_text_range()
    assert "COMPLETED RESIDENTIAL BUILDING (COMPLETION PLAN)" in text
    plain = c.post(f"/api/projects/{pid}/exports", json={"kind": "pdf"}, headers=h).json()
    assert "_completion_plan_" not in plain["filename"]
