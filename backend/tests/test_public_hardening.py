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
