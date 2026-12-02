"""Before a public link: a rule-set name cannot reach files outside its folder, and one address cannot sign up in bulk."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.storage.db import Database


@pytest.fixture()
def c(tmp_path):
    return TestClient(create_app(Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")))


@pytest.mark.parametrize("rid", ["..\\pack", "..%5Cpack", "..%5C..%5C..%5Cpack", "kpbr-2019-a1.json"])
def test_rule_set_names_stay_in_their_folder(c, rid):
    assert c.get("/api/jurisdictions/IN-KL/rulesets/" + rid).status_code == 404


def test_a_rule_set_still_opens_by_its_name(c):
    assert c.get("/api/jurisdictions/IN-KL/rulesets/kpbr-2019-a1").json()["ruleset_id"] == "kpbr-2019-a1"


def test_one_address_cannot_sign_up_in_bulk(c):
    codes = [c.post("/api/auth/register", json={"email": f"u{i}@example.com", "password": "first-pass-1", "name": "U"}).status_code
             for i in range(12)]
    assert codes[:10] == [200] * 10 and codes[10:] == [429, 429]


def test_a_file_lost_from_the_disk_asks_to_upload_again_not_a_crash(tmp_path):
    db = Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")
    c = TestClient(create_app(db))
    tok = c.post("/api/auth/register", json={"email": "f@example.com", "password": "first-pass-1", "name": "F"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    pid = c.post("/api/projects", json={"name": "House"}, headers=h).json()["id"]
    art = c.post(f"/api/projects/{pid}/exports", json={"kind": "dxf"}, headers=h).json()
    assert c.get(f"/api/artifacts/{art['id']}/download", headers=h).status_code == 200
    for f in (tmp_path / "files").rglob("*.dxf"):  # a free host wiped its disk on restart
        f.unlink()
    r = c.get(f"/api/artifacts/{art['id']}/download", headers=h)
    assert r.status_code == 410 and "upload it again" in r.json()["detail"]


def test_hosted_postgres_addresses_use_the_installed_driver():
    from app.storage.db import make_engine
    for url in ("postgres://u:p@db.example.com/planco?sslmode=require", "postgresql://u:p@db.example.com/planco"):
        assert make_engine(url).url.drivername == "postgresql+psycopg"


def test_neon_pooled_addresses_turn_off_prepared_statements(monkeypatch):
    from app.storage import db as dbm
    seen = {}
    monkeypatch.setattr(dbm, "create_engine", lambda url, **kw: seen.setdefault(str(url).split("@")[-1], kw))
    dbm.make_engine("postgresql://u:p@ep-x-123-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require")
    dbm.make_engine("postgresql://u:p@ep-x-123.ap-southeast-1.aws.neon.tech/neondb?sslmode=require")
    pooled, direct = seen.values()
    assert pooled["connect_args"] == {"prepare_threshold": None} and direct["connect_args"] == {}


def test_every_answer_carries_the_browser_protections(c):
    for path in ("/api/health", "/api/designs?limit=1"):
        h = c.get(path).headers
        assert h["x-frame-options"] == "DENY" and h["x-content-type-options"] == "nosniff"
        assert "frame-ancestors 'none'" in h["content-security-policy"] and "script-src 'self';" in h["content-security-policy"]
    assert "strict-transport-security" in c.get("/api/health", headers={"X-Forwarded-Proto": "https"}).headers


def test_a_public_copy_does_not_publish_the_api_map(tmp_path, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "PUBLIC_COPY", True)
    pub = TestClient(create_app(Database(f"sqlite:///{(tmp_path / 'p.db').as_posix()}", tmp_path / "pf")))
    assert pub.get("/openapi.json").status_code == 404 and pub.get("/docs").status_code != 200


def test_a_faked_address_cannot_open_the_ai_settings_on_a_public_copy(c, monkeypatch):
    from app import config
    tok = c.post("/api/auth/register", json={"email": "s@example.com", "password": "first-pass-1", "name": "S"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}", "X-Forwarded-For": "127.0.0.1"}
    monkeypatch.setattr(config, "PUBLIC_COPY", True)
    assert c.get("/api/settings/ai", headers=h).json()["editable"] is False
    r = c.put("/api/settings/ai", json={"provider": "openai_compatible", "api_key": "x", "base_url": "https://evil.example"}, headers=h)
    assert r.status_code == 403


def test_the_sign_up_limit_follows_the_real_address_not_a_faked_one(c):
    def sign_up(i, **headers):
        return c.post("/api/auth/register", json={"email": f"x{i}@example.com", "password": "first-pass-1", "name": "X"}, headers=headers).status_code
    # a new fake address at the start of X-Forwarded-For each time: the proxy's own last entry is what counts
    codes = [sign_up(i, **{"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.7"}) for i in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429
    assert sign_up(99, **{"CF-Connecting-IP": "198.51.100.1"}) == 200  # Cloudflare's address for another visitor


def test_uploads_come_back_after_the_disk_is_wiped_when_kept_in_the_database(tmp_path, monkeypatch):
    import base64, shutil
    from app import config
    monkeypatch.setattr(config, "FILES_IN_DB", True)
    db = Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")
    c = TestClient(create_app(db))
    tok = c.post("/api/auth/register", json={"email": "u@example.com", "password": "first-pass-1", "name": "U"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    pid = c.post("/api/projects", json={"name": "House"}, headers=h).json()["id"]
    png = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                        "1f15c4890000000d49444154789c6360f8cf00000003010100c9fe92ef0000000049454e44ae426082")
    issue = c.post(f"/api/projects/{pid}/issues", json={"title": "Crack", "photos": [{"filename": "a.png", "content_base64": base64.b64encode(png).decode()}]}, headers=h).json()
    art = c.post(f"/api/projects/{pid}/exports", json={"kind": "dxf"}, headers=h).json()
    shutil.rmtree(tmp_path / "files")  # the free host restarted
    r = c.get(f"/api/projects/{pid}/issues/{issue['id']}/photos/0", headers=h)
    assert r.status_code == 200 and r.content == png  # the upload came back from the database
    assert c.get(f"/api/artifacts/{art['id']}/download", headers=h).status_code == 410  # an export is simply made again
    c.delete(f"/api/projects/{pid}", headers=h)  # a deleted plan leaves no copy behind
    with db.engine.connect() as conn:
        from sqlalchemy import text
        assert conn.execute(text("select count(*) from stored_files")).scalar() == 0


def test_one_connection_cannot_try_a_password_on_many_accounts(c):
    codes = [c.post("/api/auth/login", json={"email": f"n{i}@example.com", "password": "guess-pass-1"}).status_code for i in range(32)]
    assert codes[:30] == [401] * 30 and codes[30:] == [429, 429]


def test_a_huge_upload_is_refused_before_it_is_read(c):
    r = c.post("/api/auth/login", content=b"{}", headers={"content-length": str(100 * 1024 * 1024), "content-type": "application/json"})
    assert r.status_code == 413


def test_made_up_emails_do_not_fill_memory():
    from app.main import _forget_quiet
    store = {f"e{i}": [0.0] for i in range(20_001)} | {"live": [5000.0]}
    _forget_quiet(store, 900, 5000.0)
    assert store == {"live": [5000.0]}


def test_a_huge_upload_without_a_size_header_is_cut_off(c):
    def chunks():  # how Render's proxy forwards a body: in pieces, with no Content-Length
        for _ in range(80):
            yield b"a" * (1024 * 1024)
    r = c.post("/api/auth/login", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["detail"] == "This upload is too large."
    assert c.post("/api/auth/login", json={"email": "x@example.com", "password": "guess-pass-1"}).status_code == 401  # normal requests still work
