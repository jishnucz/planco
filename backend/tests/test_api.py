"""End-to-end API tests, including the MVP acceptance path:
enter measurements -> generate -> edit -> validate -> export DXF/PDF -> reopen -> same result."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.storage.db import Database


@pytest.fixture()
def client(tmp_path):
    db = Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")
    return TestClient(create_app(db))


def signup(client, email="eng@example.com"):
    r = client.post("/api/auth/register", json={"email": email, "password": "correct-horse-1", "name": "Engineer"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_auth_required_and_project_isolation(client):
    assert client.get("/api/projects").status_code == 401
    h1, h2 = signup(client), signup(client, "other@example.com")
    pid = client.post("/api/projects", json={"name": "Mine"}, headers=h1).json()["id"]
    assert client.get(f"/api/projects/{pid}", headers=h2).status_code == 404
    assert client.post("/api/auth/login", json={"email": "eng@example.com", "password": "wrong-password"}).status_code == 401


def test_acceptance_flow(client):
    h = signup(client)
    p = client.post("/api/projects", json={"name": "Acceptance"}, headers=h).json()
    model = p["model"]
    # 1. measurements and requirements (40 ft x 60 ft plot, road on the south)
    W, D = 12192.0, 18288.0
    model["plot"].update({"boundary": [{"x": 0, "y": 0}, {"x": W, "y": 0}, {"x": W, "y": D}, {"x": 0, "y": D}],
                          "road_side": "S", "road_width_m": 6, "local_body_type": "panchayat",
                          "setbacks": {"front": 3000, "rear": 1500, "left": 1200, "right": 1000, "verified": False, "source": "test"}})
    model["requirements"].update({"bedrooms": 2, "attached_baths": 1, "common_baths": 1})
    r = client.put(f"/api/projects/{p['id']}/model", json={"model": model, "base_revision": p["revision"]}, headers=h)
    assert r.status_code == 200
    rev = r.json()["revision"]
    # 2. generate options
    g = client.post(f"/api/projects/{p['id']}/generate", json={"count": 2}, headers=h).json()
    assert g["alternatives"], g
    chosen = g["alternatives"][0]
    assert chosen["errors"] == 0
    r = client.put(f"/api/projects/{p['id']}/model", json={"model": chosen["model"], "base_revision": rev, "action": "generate.select"}, headers=h)
    proj = r.json()
    assert [i for i in proj["analysis"]["issues"] if i["severity"] == "error"] == []
    # 3. edit through the operation API
    living = next(rm for rm in proj["model"]["building"]["floors"][0]["rooms"] if rm["type"] == "living")
    r = client.post(f"/api/projects/{p['id']}/ops", json={"ops": [{"op": "update_room", "room_id": living["id"], "name": "Hall"}],
                                                          "base_revision": proj["revision"]}, headers=h)
    proj = r.json()
    assert proj["results"][0]["ok"]
    # stale revision is rejected
    stale = client.post(f"/api/projects/{p['id']}/ops", json={"ops": [], "base_revision": 1}, headers=h)
    assert stale.status_code == 409
    # 4. save a version and export
    v = client.post(f"/api/projects/{p['id']}/versions", json={"label": "Draft A"}, headers=h).json()
    dxf = client.post(f"/api/projects/{p['id']}/exports", json={"kind": "dxf"}, headers=h).json()
    pdf = client.post(f"/api/projects/{p['id']}/exports", json={"kind": "pdf"}, headers=h).json()
    assert dxf["meta"]["verification"]["errors"] == 0
    dxf_body = client.get(f"/api/artifacts/{dxf['id']}/download", headers=h).content
    assert b"SECTION" in dxf_body[:200] and b"$INSUNITS" in dxf_body
    body = client.get(f"/api/artifacts/{pdf['id']}/download", headers=h).content
    assert body.startswith(b"%PDF")
    # 5. reopen and reproduce the same result
    again = client.get(f"/api/projects/{p['id']}", headers=h).json()
    assert again["model"] == proj["model"]
    assert again["analysis"]["derived"] == proj["analysis"]["derived"]
    dxf2 = client.post(f"/api/projects/{p['id']}/exports", json={"kind": "dxf"}, headers=h).json()
    # DXF headers carry timestamps/GUIDs, so compare the re-opened content instead of bytes
    assert dxf2["meta"]["verification"]["entities_by_layer"] == dxf["meta"]["verification"]["entities_by_layer"]
    assert dxf2["meta"]["verification"]["extents"] == dxf["meta"]["verification"]["extents"]
    # 6. version restore + compare
    ver = client.get(f"/api/projects/{p['id']}/versions/{v['id']}", headers=h).json()
    assert ver["model"] == proj["model"]
    cmp_ = client.get(f"/api/projects/{p['id']}/compare", params={"a": v["id"]}, headers=h).json()
    assert cmp_["rooms"] == []
    review = again["analysis"]["review"]
    assert review["total"] >= 9 and "does not certify" in review["statement"]


def test_assistant_endpoint_offline(client, monkeypatch):
    monkeypatch.setenv("KBP_AI_PROVIDER", "offline")
    from app import config
    monkeypatch.setattr(config, "AI_PROVIDER", "offline")
    h = signup(client)
    p = client.post("/api/projects", json={"demo": True}, headers=h).json()
    r = client.post(f"/api/projects/{p['id']}/assistant", json={"message": "make the kitchen 10 by 10 ft"}, headers=h).json()
    assert r["provider"] == "offline" and len(r["operations"]) == 1
    hist = client.get(f"/api/projects/{p['id']}/chat", headers=h).json()
    assert [m["role"] for m in hist] == ["user", "assistant"]


def test_limits(client):
    h = signup(client)
    p = client.post("/api/projects", json={"name": "x"}, headers=h).json()
    model = p["model"]
    model["building"]["floors"] = [model["building"]["floors"][0]] * 7
    r = client.put(f"/api/projects/{p['id']}/model", json={"model": model, "base_revision": p["revision"]}, headers=h)
    assert r.status_code == 422
