"""People's own AI keys: stored encrypted, never shown again, used only for their own requests, only with fixed services."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import config
from app.main import create_app
from app.storage.db import Database

KEY = "AIzaTestKey-1234567890-abcd"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "SECRET_KEY", "")
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "NVIDIA_API_KEY", "HF_TOKEN", "ANTHROPIC_API_KEY", "KBP_LLM_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("KBP_AI_PROVIDER", "auto")
    db = Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")
    c = TestClient(create_app(db))
    def user(email):
        tok = c.post("/api/auth/register", json={"email": email, "password": "key-pass-123", "name": "K"}).json()["token"]
        return {"Authorization": f"Bearer {tok}"}
    return c, db, user


def test_a_saved_key_is_encrypted_never_shown_and_used_only_for_its_owner(env, monkeypatch):
    c, db, user = env
    a, b = user("a@example.com"), user("b@example.com")
    assert c.get("/api/health", headers=a).json()["ai_provider"] == "offline"
    r = c.put("/api/account/ai", json={"provider": "gemini", "api_key": KEY}, headers=a)
    assert r.status_code == 200 and r.json()["saved"] == {"gemini": "…abcd"} and r.json()["use"] == "gemini"
    assert KEY not in r.text and KEY not in c.get("/api/account/ai", headers=a).text
    with db.engine.connect() as conn:  # not readable in the database either
        stored = conn.execute(text("select ai_keys from users where email = 'a@example.com'")).scalar()
    assert KEY not in str(stored) and "gemini" in str(stored)
    assert KEY not in c.get("/api/account/export", headers=a).text
    assert c.get("/api/account/export", headers=a).json()["account"]["ai_keys_saved"] == ["gemini"]
    # the owner's requests use it; another person's do not
    assert c.get("/api/health", headers=a).json()["ai_provider"].startswith("gemini")
    assert c.get("/api/health", headers=a).json()["vision"] is True
    # the dashboard's AI card and its Test button see the owner's key too (they said "no key" before)
    assert c.get("/api/ai/status", headers=a).json()["configured"] is True
    assert c.get("/api/ai/status", headers=b).json()["configured"] is False and c.get("/api/ai/status").json()["configured"] is False
    pinged = {}
    from app.ai import llm
    monkeypatch.setattr(llm.OpenAICompatible, "ping", lambda self: pinged.setdefault("key", self.cfg.api_key) and {"ok": True})
    assert c.post("/api/ai/test", headers=a).json()["ok"] is True and pinged["key"] == KEY
    assert c.post("/api/ai/test", headers=b).json()["provider"] == "offline"
    assert c.get("/api/health", headers=b).json()["ai_provider"] == "offline"
    assert c.get("/api/health").json()["ai_provider"] == "offline"
    seen = {}
    import app.main as main
    def fake(model, message, history, provider):
        from app.ai.llm import resolve
        seen["key"], seen["provider"] = resolve().api_key, provider.name
        return {"reply": "ok", "questions": [], "operations": [], "provider": provider.name}
    monkeypatch.setattr(main, "run_assistant", fake)
    pid = c.post("/api/projects", json={"name": "H"}, headers=a).json()["id"]
    c.post(f"/api/projects/{pid}/assistant", json={"message": "hello"}, headers=a)
    assert seen == {"key": KEY, "provider": seen["provider"]} and seen["provider"].startswith("gemini")
    from app.ai.llm import resolve
    assert resolve().provider == "offline"  # after the request, nothing of the key is left behind
    # removed: back to offline
    assert c.delete("/api/account/ai/gemini", headers=a).json()["saved"] == {}
    assert c.get("/api/health", headers=a).json()["ai_provider"] == "offline"


def test_only_fixed_services_and_a_public_copy_needs_its_secret(env, monkeypatch):
    c, _db, user = env
    a = user("c@example.com")
    for bad in ({"provider": "openai_compatible", "api_key": KEY}, {"provider": "openai", "api_key": KEY},
                {"provider": "gemini", "api_key": "has a space in it"}):
        assert c.put("/api/account/ai", json=bad, headers=a).status_code == 422, bad
    monkeypatch.setattr(config, "PUBLIC_COPY", True)  # a free host's disk is wiped: without KBP_SECRET_KEY keys are not kept
    assert c.put("/api/account/ai", json={"provider": "groq", "api_key": KEY}, headers=a).status_code == 503
    monkeypatch.setattr(config, "SECRET_KEY", "B0jrphAPOY7pg92AN0c9MN4yecczLMdwnx4OkA1KFUk=")  # Render's format
    assert c.put("/api/account/ai", json={"provider": "groq", "api_key": KEY}, headers=a).status_code == 200
    assert c.get("/api/health", headers=a).json()["ai_provider"].startswith("groq")


def test_a_claude_or_openrouter_key_is_used_for_its_owner_only(env, monkeypatch):
    c, _db, user = env
    a = user("claude@example.com")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-the-servers-own-key")  # must not be used for the person
    ck = "sk-ant-api03-person-own-key-1234"
    assert c.put("/api/account/ai", json={"provider": "anthropic", "api_key": ck}, headers=a).json()["use"] == "anthropic"
    assert c.get("/api/health", headers=a).json()["ai_provider"].startswith("anthropic")
    from app.main import userkeys
    from app.ai.llm import anthropic_client, using
    me = c.get("/api/account/ai", headers=a).json()
    assert [p["name"] for p in me["providers"] if p["id"] == "anthropic"] == ["Anthropic Claude"] and me["saved"] == {"anthropic": "…1234"}
    from app.storage.db import User
    from sqlalchemy import select
    with _db.Session() as s:
        stored = s.scalar(select(User).where(User.email == "claude@example.com")).ai_keys
    with using(userkeys.config_for(stored)):
        assert anthropic_client().api_key == ck  # the person's key reaches Claude
    assert anthropic_client().api_key == "sk-ant-the-servers-own-key"  # outside: the server's
    ok = c.put("/api/account/ai", json={"provider": "openrouter", "api_key": "sk-or-v1-person-key-5678"}, headers=a).json()
    assert ok["use"] == "openrouter"
    with _db.Session() as s:
        cfg = userkeys.config_for(s.scalar(select(User).where(User.email == "claude@example.com")).ai_keys)
    assert (cfg.provider, cfg.base_url, cfg.model) == ("openrouter", "https://openrouter.ai/api/v1", "openrouter/auto")
