"""Send feedback: kept for the owner to read (python -m app.admin feedback), in the person's data download, gone with their account."""
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.admin import feedback
from app.main import create_app
from app.storage.db import Database


def test_feedback_is_kept_for_the_owner_and_goes_with_the_account(tmp_path):
    db = Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")
    c = TestClient(create_app(db))
    tok = c.post("/api/auth/register", json={"email": "f@example.com", "password": "first-pass-1", "name": "Fathima"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert c.post("/api/feedback", json={"text": "Please add a septic tank detail", "page": "#/p/x"}, headers=h).json() == {"ok": True}
    assert c.post("/api/feedback", json={"text": "  a "}, headers=h).status_code == 422
    assert c.post("/api/feedback", json={"text": "x" * 2001}, headers=h).status_code == 422
    lines = feedback(db)
    assert len(lines) == 1 and "Fathima <f@example.com>" in lines[0] and "septic tank" in lines[0]
    assert c.get("/api/account/export", headers=h).json()["feedback"][0]["text"] == "Please add a septic tank detail"
    codes = [c.post("/api/feedback", json={"text": f"idea {i}"}, headers=h).status_code for i in range(10)]
    assert codes[:9] == [200] * 9 and codes[9] == 429  # ten an hour
    assert c.post("/api/account/delete", json={"password": "first-pass-1"}, headers=h).status_code == 200
    with db.engine.connect() as conn:
        assert conn.execute(text("select count(*) from feedback")).scalar() == 0


def test_the_contact_form_reaches_the_owner_without_showing_their_address(tmp_path, monkeypatch):
    import threading
    from app import mail
    owner = "owner-inbox@example.org"
    monkeypatch.setenv("KBP_FEEDBACK_TO", owner)
    monkeypatch.setenv("KBP_SMTP_HOST", "smtp.example.org")
    sent = []
    monkeypatch.setattr(mail, "send_mail", lambda to, subject, body, reply_to=None: sent.append((to, subject, body, reply_to)) or True)

    class Now(threading.Thread):  # run the background send at once, for the test
        def start(self):
            self.run()
    monkeypatch.setattr(threading, "Thread", Now)
    db = Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")
    c = TestClient(create_app(db))
    ok = {"name": "Anil", "email": "anil@example.com", "message": "Can PlanCo draw a shop with a house above?"}
    r = c.post("/api/contact", json=ok)
    assert r.json() == {"ok": True} and owner not in r.text
    assert sent == [(owner, "PlanCo message: Anil", sent[0][2], "anil@example.com")] and "shop with a house above" in sent[0][2]
    assert c.post("/api/contact", json={**ok, "website": "http://spam.example"}).json() == {"ok": True}  # a robot: kept nowhere
    for bad in ({**ok, "email": "not-an-address"}, {**ok, "name": "Anil\r\nBcc: x@example.com"}, {**ok, "message": "hi"}):
        assert c.post("/api/contact", json=bad).status_code == 422, bad
    codes = [c.post("/api/contact", json=ok).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 200, 429]  # five an hour from one address
    with db.engine.connect() as conn:
        assert conn.execute(text("select count(*) from feedback where page = 'contact'")).scalar() == 5
    lines = feedback(db)
    assert "Anil <anil@example.com>  [contact]" in lines[0]
    # signed-in feedback is mailed too, with the person's own address to reply to
    tok = c.post("/api/auth/register", json={"email": "r@example.com", "password": "first-pass-1", "name": "Rema"}).json()["token"]
    c.post("/api/feedback", json={"text": "The 3D roof wall was invisible", "page": "#/p"}, headers={"Authorization": f"Bearer {tok}"})
    assert sent[-1][0] == owner and sent[-1][3] == "r@example.com" and "Rema" in sent[-1][1]
