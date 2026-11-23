"""Forgotten passwords, share links for clients, downloading your data, deleting your account, the admin reset, and the
panchayat category limits."""
import logging
import re

import pytest
from fastapi.testclient import TestClient

from app import mail
from app.admin import reset_password as admin_reset
from app.main import create_app
from app.storage.db import Database


@pytest.fixture()
def env(tmp_path):
    db = Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")
    return TestClient(create_app(db)), db


def _register(c, email="owner@example.com", password="first-pass-1"):
    r = c.post("/api/auth/register", json={"email": email, "password": password, "name": "Owner"}).json()
    return {"Authorization": f"Bearer {r['token']}"}


def test_forgot_password_link_sets_a_new_password_once(env, monkeypatch):
    c, _ = env
    old = _register(c)
    sent = []
    monkeypatch.setattr(mail, "send_mail", lambda to, subject, body: sent.append((to, body)) or True)
    same = c.post("/api/auth/forgot", json={"email": "nobody@example.com"}).json()
    r = c.post("/api/auth/forgot", json={"email": "Owner@Example.com"}).json()
    assert r == same  # nobody can find out which emails have accounts
    assert len(sent) == 1 and sent[0][0] == "owner@example.com"
    token = re.search(r"#/reset/([\w-]+)", sent[0][1]).group(1)
    assert c.post("/api/auth/reset", json={"token": token, "password": "second-pass-2"}).status_code == 200
    assert c.get("/api/auth/me", headers=old).status_code == 401  # signed out everywhere
    assert c.post("/api/auth/login", json={"email": "owner@example.com", "password": "second-pass-2"}).status_code == 200
    assert c.post("/api/auth/reset", json={"token": token, "password": "third-pass-3"}).status_code == 400  # one use only


def test_without_a_mail_service_the_link_goes_to_the_server_log(env, monkeypatch, caplog):
    c, _ = env
    _register(c)
    monkeypatch.delenv("KBP_SMTP_HOST", raising=False)
    with caplog.at_level(logging.WARNING, logger="kbp"):
        c.post("/api/auth/forgot", json={"email": "owner@example.com"})
    assert any("#/reset/" in m for m in caplog.messages)


def test_a_shared_plan_opens_without_sign_in_and_without_personal_details(env):
    c, _ = env
    h = _register(c)
    p = c.post("/api/projects", json={"demo": True}, headers=h).json()
    m = p["model"]
    m["project"].update(applicant_name="K. Raman", applicant_address="Rose Villa, Thrissur", designer_name="Er. Anil")
    m["plot"].update(survey_number="123/4", village="Mundur")
    m["plot"]["location"]["lat"], m["plot"]["location"]["lng"] = 10.52, 76.21
    p = c.put(f"/api/projects/{p['id']}/model", json={"model": m, "base_revision": p["revision"]}, headers=h).json()
    token = c.post(f"/api/projects/{p['id']}/share", headers=h).json()["token"]
    assert c.get(f"/api/projects/{p['id']}", headers=h).json()["share_token"] == token
    shared = c.get(f"/api/shared/{token}").json()  # no sign-in
    pr, plot = shared["model"]["project"], shared["model"]["plot"]
    assert pr["applicant_name"] == pr["applicant_address"] == pr["designer_name"] == "" and plot["survey_number"] == plot["village"] == ""
    assert plot["location"]["lat"] is None and shared["derived"]["floors"][0]["rooms"]
    other = _register(c, "other@example.com")
    assert c.post(f"/api/projects/{p['id']}/share", headers=other).status_code == 404  # only the owner can share
    c.delete(f"/api/projects/{p['id']}/share", headers=h)
    assert c.get(f"/api/shared/{token}").status_code == 404


def test_download_my_data_then_delete_the_account(env):
    c, _ = env
    h = _register(c)
    p = c.post("/api/projects", json={"demo": True}, headers=h).json()
    data = c.get("/api/account/export", headers=h)
    assert "attachment" in data.headers["content-disposition"]
    assert data.json()["account"]["email"] == "owner@example.com" and data.json()["projects"][0]["id"] == p["id"]
    assert c.post("/api/account/delete", json={"password": "wrong-pass"}, headers=h).status_code == 403
    assert c.post("/api/account/delete", json={"password": "first-pass-1"}, headers=h).status_code == 200
    assert c.post("/api/auth/login", json={"email": "owner@example.com", "password": "first-pass-1"}).status_code == 401
    h2 = _register(c)  # the same email can sign up again: nothing was left behind
    assert c.get("/api/projects", headers=h2).json() == []


def test_admin_sets_a_temporary_password(env):
    c, db = env
    old = _register(c)
    temp = admin_reset(db, "owner@example.com")
    assert c.get("/api/auth/me", headers=old).status_code == 401
    assert c.post("/api/auth/login", json={"email": "owner@example.com", "password": temp}).status_code == 200


@pytest.mark.parametrize("cat,limit", [("I", 65), ("II", 60), (None, 60)])
def test_panchayat_category_sets_the_coverage_limit(cat, limit):
    from app.demo import demo_model
    from app.geometry.derive import derive_model
    from app.rules.engine import evaluate_rules
    m = demo_model()
    m.plot.local_body_type = "panchayat"
    m.plot.panchayat_category = cat
    cov = next(r for r in evaluate_rules(m, derive_model(m))["results"] if r["rule_id"] == "KBR-COVERAGE")
    assert f"maximum {limit}%" in cov["message"]
