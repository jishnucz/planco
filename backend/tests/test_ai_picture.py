"""Lifelike pictures: the request to the image model keeps the house as drawn; errors become plain messages; offline, no call."""
import base64
import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.ai import render
from app.main import create_app
from app.storage.db import Database


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 20), "white").save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture()
def c(tmp_path):
    return TestClient(create_app(Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")))


def _project(c):
    t = c.post("/api/auth/register", json={"email": "pic@example.com", "password": "picture-pass-1", "name": "P"}).json()["token"]
    h = {"Authorization": f"Bearer {t}"}
    return h, c.post("/api/projects", json={"name": "P"}, headers=h).json()["id"]


def test_without_a_key_it_says_so(c, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    h, pid = _project(c)
    r = c.post(f"/api/projects/{pid}/ai-picture", json={"image_base64": base64.b64encode(_png()).decode()}, headers=h)
    assert r.status_code == 503 and "Gemini API key" in r.json()["detail"]


def test_the_request_keeps_the_house_and_returns_the_picture(c, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    sent = {}

    class Reply(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout):
        sent["url"], sent["body"] = req.full_url, json.loads(req.data)
        out = {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": base64.b64encode(b"\x89PNGfake").decode()}}]}}]}
        return Reply(json.dumps(out).encode())

    monkeypatch.setattr(render.urllib.request, "urlopen", fake_urlopen)
    h, pid = _project(c)
    r = c.post(f"/api/projects/{pid}/ai-picture", json={"image_base64": base64.b64encode(_png()).decode(), "style": "evening"}, headers=h)
    assert r.status_code == 200 and r.json()["image"].startswith("data:image/png;base64,") and "illustration" in r.json()["note"]
    prompt = sent["body"]["contents"][0]["parts"][1]["text"]
    assert "Keep EXACTLY" in prompt and "Do not add or remove floors" in prompt and "Dusk: a deep blue sky" in prompt and "stone cladding" in prompt
    assert sent["url"].endswith(f"/models/{render.DEFAULT_MODEL}:generateContent")


def test_not_a_png_is_refused(c, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    h, pid = _project(c)
    r = c.post(f"/api/projects/{pid}/ai-picture", json={"image_base64": base64.b64encode(b"GIF89a....").decode()}, headers=h)
    assert r.status_code == 422
