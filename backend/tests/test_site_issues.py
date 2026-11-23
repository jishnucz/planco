"""Site problems for the supervisor: record with a photo, say where and who fixes it, move it to fixed, print a report."""
import base64
import io

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.storage.db import Database


@pytest.fixture()
def client(tmp_path):
    return TestClient(create_app(Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")))


def _auth(c, email="sup@example.com"):
    t = c.post("/api/auth/register", json={"email": email, "password": "supervisor-pass-1", "name": "Raghavan"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


def _jpg():
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (180, 120, 90)).save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode()


def test_record_a_problem_with_a_photo_assign_it_fix_it_and_print_the_report(client):
    h = _auth(client)
    pid = client.post("/api/projects", json={"name": "Thomas house"}, headers=h).json()["id"]
    i = client.post(f"/api/projects/{pid}/issues", json={"title": "Crack in the lintel over the kitchen window", "location": "Ground Floor: Kitchen",
                    "details": "Hairline crack, about 40 cm.", "assigned_to": "Mason Babu",
                    "photos": [{"filename": "crack.jpg", "content_base64": _jpg()}]}, headers=h).json()
    assert i["number"] == 1 and i["status"] == "open" and i["photos"][0]["filename"] == "crack.jpg"
    assert client.get(f"/api/projects/{pid}/issues/{i['id']}/photos/0", headers=h).content[:3] == b"\xff\xd8\xff"
    for st, note in (("in_progress", "Babu started"), ("awaiting_inspection", "Repaired with polymer mortar"), ("resolved", "Checked on site")):
        i = client.patch(f"/api/projects/{pid}/issues/{i['id']}", json={"status": st, "note": note}, headers=h).json()
    assert i["status"] == "resolved" and [x["status"] for x in i["history"]] == ["open", "in_progress", "awaiting_inspection", "resolved"]
    assert i["history"][-1]["by"] == "Raghavan"
    pdf = client.get(f"/api/projects/{pid}/issues-report", headers=h)
    assert pdf.headers["content-type"] == "application/pdf"
    text = pdfium.PdfDocument(pdf.content)[0].get_textpage().get_text_range()
    assert "Crack in the lintel" in text and "Mason Babu" in text and "Fixed: 1" in text


def test_only_photos_are_accepted_and_other_peoples_projects_are_closed(client):
    h = _auth(client)
    pid = client.post("/api/projects", json={"name": "A"}, headers=h).json()["id"]
    bad = client.post(f"/api/projects/{pid}/issues", json={"title": "x", "photos": [{"filename": "a.exe", "content_base64": base64.b64encode(b"MZ\x90\x00").decode()}]}, headers=h)
    assert bad.status_code == 422
    assert client.post(f"/api/projects/{pid}/issues", json={"title": "  "}, headers=h).status_code == 422
    other = _auth(client, "other@example.com")
    assert client.get(f"/api/projects/{pid}/issues", headers=other).status_code in (403, 404)


def test_mark_the_approved_drawing_and_see_when_the_plan_changes_after_it(client):
    h = _auth(client)
    p = client.post("/api/projects", json={"name": "B"}, headers=h).json()
    v = client.post(f"/api/projects/{p['id']}/versions", json={"label": "Approved drawing", "kind": "approved"}, headers=h).json()
    vs = client.get(f"/api/projects/{p['id']}/versions", headers=h).json()
    assert vs[0]["id"] == v["id"] and vs[0]["kind"] == "approved" and vs[0]["same_as_current"]
    cur = client.get(f"/api/projects/{p['id']}", headers=h).json()
    m = cur["model"]
    m["project"]["name"] = "B changed"
    client.put(f"/api/projects/{p['id']}/model", json={"model": m, "base_revision": cur["revision"]}, headers=h)
    assert not client.get(f"/api/projects/{p['id']}/versions", headers=h).json()[0]["same_as_current"]


def test_plan_thumbnail_shows_the_walls_and_is_private(client):
    h = _auth(client)
    p = client.post("/api/projects", json={"name": "T", "design": "2bhk-35x55"}, headers=h).json()
    r = client.get(f"/api/projects/{p['id']}/thumbnail.svg", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml") and "<path" in r.text
    assert client.get(f"/api/projects/{p['id']}/thumbnail.svg", headers=_auth(client, "x@example.com")).status_code in (403, 404)
