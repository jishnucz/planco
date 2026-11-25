"""Every API route, called by another signed-in user with the owner's real ids, and by nobody: none of them may hand over
or change the owner's data. New routes are covered automatically (the list comes from the app itself)."""
import base64
import re

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.main import create_app
from app.storage.db import Database

# open to everyone by design: sign-in, reference data, the gallery, and a shared plan (its link is the key)
PUBLIC = re.compile(r"^/api/(auth/(register|login|logout|forgot|reset|password)|health|jurisdictions|units/|survey/|ai/status|designs|shared/)")
PNG = base64.b64encode(bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cf00000003010100c9fe92ef0000000049454e44ae426082")).decode()


@pytest.fixture()
def world(tmp_path):
    c = TestClient(create_app(Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")))
    def user(email):
        tok = c.post("/api/auth/register", json={"email": email, "password": "owner-pass-1", "name": "N"}).json()["token"]
        return {"Authorization": f"Bearer {tok}"}
    a, b = user("owner@example.com"), user("other@example.com")
    p = c.post("/api/projects", json={"design": "compact-1bhk-30x55", "name": "Owner's house"}, headers=a).json()
    ids = {"project_id": p["id"], "code": "IN-KL", "ruleset_id": "kpbr-2019-a1", "n": "0", "ref_id": "REFxxxx", "provider": "gemini"}
    ids["version_id"] = str(c.post(f"/api/projects/{p['id']}/versions", json={"label": "v"}, headers=a).json()["id"])
    ids["artifact_id"] = c.post(f"/api/projects/{p['id']}/exports", json={"kind": "dxf"}, headers=a).json()["id"]
    ids["token"] = c.post(f"/api/projects/{p['id']}/share", headers=a).json()["token"]
    c.post(f"/api/shared/{ids['token']}/comments", json={"name": "Ravi", "text": "hello"})
    ids["comment_id"] = str(c.get(f"/api/projects/{p['id']}/comments", headers=a).json()[0]["id"])
    issue = c.post(f"/api/projects/{p['id']}/issues", json={"title": "Crack", "photos": [{"filename": "a.png", "content_base64": PNG}]}, headers=a)
    ids["issue_id"] = str(issue.json()["id"])
    return c, a, b, ids


def _calls(app, ids, with_ids_only=False):
    for r in app.routes:
        # with_ids_only: routes that point at someone's data by id (/api/account/... always acts on the caller's own account)
        if not isinstance(r, APIRoute) or PUBLIC.match(r.path) or (with_ids_only and ("{" not in r.path or r.path.startswith("/api/account/"))):
            continue
        path = re.sub(r"{(\w+)}", lambda m: ids[m.group(1)], r.path)
        for method in r.methods - {"HEAD", "OPTIONS"}:
            yield method, path


def test_another_user_gets_nothing_and_changes_nothing(world):
    c, a, b, ids = world
    before = c.get(f"/api/projects/{ids['project_id']}", headers=a).json()
    # every route that takes an id, called with the owner's ids (routes without one only ever see the caller's own data)
    leaks = [f"{m} {path} -> {r.status_code}" for m, path in _calls(c.app, ids, with_ids_only=True)
             for r in [c.request(m, path, headers=b, json={})] if r.status_code < 400]
    assert leaks == []
    export = c.get("/api/account/export", headers=b).text
    assert ids["project_id"] not in export and "Owner's house" not in export and "Ravi" not in export
    after = c.get(f"/api/projects/{ids['project_id']}", headers=a).json()
    assert after["revision"] == before["revision"] and after["model"] == before["model"]
    assert c.get(f"/api/projects/{ids['project_id']}/comments", headers=a).json()[0]["text"] == "hello"
    assert c.get(f"/api/shared/{ids['token']}").status_code == 200  # B could not stop the owner's share link


def test_nobody_signed_in_gets_nothing(world):
    c, _a, _b, ids = world
    open_ = [f"{m} {p} -> {r.status_code}" for m, p in _calls(c.app, ids) for r in [c.request(m, p, json={})] if r.status_code < 400]
    assert open_ == []


def test_a_shared_link_shows_the_plan_but_no_personal_details(world):
    c, a, _b, ids = world
    m = c.get(f"/api/projects/{ids['project_id']}", headers=a).json()["model"]
    m["project"]["client_name"] = "Secret Owner Name"
    m["plot"]["village"] = "Secretvillage"
    m["plot"]["survey_no"] = "123/45SECRET"
    r = c.put(f"/api/projects/{ids['project_id']}/model", json={"model": m, "base_revision": c.get(f"/api/projects/{ids['project_id']}", headers=a).json()["revision"]}, headers=a)
    assert r.status_code == 200, r.text
    shared = c.get(f"/api/shared/{ids['token']}").text
    for secret in ("Secret Owner Name", "Secretvillage", "123/45SECRET", "owner@example.com", "Ravi"):
        assert secret not in shared, secret
    assert c.get("/api/shared/" + "x" * len(ids["token"])).status_code == 404


def test_every_route_with_a_plan_or_file_id_checks_the_owner(world):
    """The calls above send empty bodies, so a route that needs a body stops at validation (422) before its owner check.
    This reads each such route's code instead: it must go through _project (404 unless the plan is the caller's), directly
    or through the helpers that call it. A new route that forgets the check fails here."""
    import inspect
    c, *_ = world
    owner_checks = ("_project(", "_step(", "_reference(")
    ids = ("{project_id}", "{artifact_id}")
    missing = [f"{sorted(r.methods)} {r.path}" for r in c.app.routes if isinstance(r, APIRoute) and any(i in r.path for i in ids)
               and not any(h in inspect.getsource(r.endpoint) for h in owner_checks)]
    assert missing == []
