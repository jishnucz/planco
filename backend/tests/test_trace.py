"""Tracing a drawing yourself (no AI): keep the picture, solve room positions from the traced boxes and written sizes."""
import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.storage.db import Database


@pytest.fixture()
def c(tmp_path):
    return TestClient(create_app(Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")))


def _h(c):
    t = c.post("/api/auth/register", json={"email": "trace@example.com", "password": "trace-pass-1", "name": "T"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


def _png() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


# U08 (the 9-room hand sketch written in centimetres) as a user traces it: boxes on the photo and the sizes written in each room
TRACED = [("Kitchen", "kitchen", 2.94, 4.38, [215, 122, 556, 385]), ("Dining", "dining", 2.94, 2.94, [556, 165, 740, 380]),
          ("Bedroom 1", "bedroom", 2.94, 2.94, [228, 385, 435, 592]), ("Drawing", "living", 2.94, 4.38, [435, 380, 740, 592]),
          ("Sit out", "sitout", 2.94, 1.74, [740, 372, 845, 597]), ("Bedroom 2", "bedroom", 2.94, 2.94, [235, 592, 448, 790]),
          ("Toilet", "bath", 2.94, 1.2, [448, 592, 532, 800]), ("Bedroom 3", "bedroom", 2.94, 2.94, [532, 592, 735, 800]),
          ("Porch", "sitout", 2.94, 1.74, [735, 597, 845, 795])]


def test_keep_the_picture_without_ai(c):
    h = _h(c)
    p = c.post("/api/projects", json={"name": "Trace"}, headers=h).json()
    r = c.post(f"/api/projects/{p['id']}/source", json={"filename": "sketch.png", "content_base64": _png()}, headers=h)
    assert r.status_code == 200 and r.json()["source_id"]
    arts = c.get(f"/api/projects/{p['id']}", headers=h).json()["artifacts"]
    assert any(a["kind"] == "source" and a["filename"] == "sketch.png" for a in arts)
    pdf = base64.b64encode(b"%PDF-1.4 x").decode()
    assert c.post(f"/api/projects/{p['id']}/source", json={"filename": "plan.pdf", "content_base64": pdf}, headers=h).status_code == 422


def test_traced_rooms_get_positions_and_build(c):
    h = _h(c)
    reading = {"kind": "floor_plan", "units_seen": "metres", "confidence": "high", "house": {"width_m": 9.78, "depth_m": 10.02},
               "rooms": [{"name": n, "type": t, "width_m": w, "length_m": l_, "as_written": f"{w} x {l_}", "box": b} for n, t, w, l_, b in TRACED]}
    out = c.post("/api/review-reading?traced=true", json=reading, headers=h).json()
    assert out["confidence"] == "high"  # four 2.94 x 2.94 rooms the user typed are not "invented repeats"
    assert all(r["x_m"] is not None and r["y_m"] is not None for r in out["rooms"])
    by = {r["name"]: r for r in out["rooms"]}
    assert by["Kitchen"]["x_m"] < by["Bedroom 1"]["x_m"] < by["Bedroom 2"]["x_m"]  # left, middle and right columns kept
    assert by["Sit out"]["y_m"] < by["Drawing"]["y_m"] < by["Bedroom 1"]["y_m"]  # front to back kept (y grows away from the front)
    p = c.post("/api/projects", json={"name": "Trace"}, headers=h).json()
    built = c.post(f"/api/projects/{p['id']}/apply-reading", json={"reading": out, "build_rooms": True, "base_revision": p["revision"]}, headers=h)
    assert built.status_code == 200
    assert len(built.json()["model"]["building"]["floors"][0]["rooms"]) == 9
