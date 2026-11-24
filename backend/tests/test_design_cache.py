"""Gallery designs made when the server image is built are read from KBP_DESIGN_CACHE, not made again."""
import json

from app import designs


def test_designs_are_kept_where_the_image_build_put_them(tmp_path, monkeypatch):
    monkeypatch.setenv("KBP_DESIGN_CACHE", str(tmp_path))
    designs.design.cache_clear()
    first = designs.design("compact-1bhk-30x55")
    assert [p.name.split("-")[:3] for p in tmp_path.glob("*.json")] == [["compact", "1bhk", "30x55"]]
    designs.design.cache_clear()
    monkeypatch.setattr(designs, "_make", lambda t: (_ for _ in ()).throw(AssertionError("made again")))
    assert designs.design("compact-1bhk-30x55") == json.loads(json.dumps(first))
    designs.design.cache_clear()


def test_designs_taken_out_of_the_gallery_are_never_offered(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.storage.db import Database
    monkeypatch.setattr(designs, "design", lambda i: {"id": i, "title": i, "model": {}})  # no need to make them here
    monkeypatch.setattr(designs, "gallery", lambda: [{"id": t[0]} for t in designs.TEMPLATES if t[0] not in designs.HIDDEN])
    import app.main as main
    monkeypatch.setattr(main, "gallery_design", designs.design)
    monkeypatch.setattr(main, "gallery", designs.gallery)
    c = TestClient(create_app(Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "f")))
    for url in ("/api/designs", "/api/designs?limit=4", "/api/designs?limit=1"):
        ids = [d["id"] for d in c.get(url).json()]
        assert ids and not set(ids) & designs.HIDDEN, (url, ids)
    assert "3bhk-35x60-2f" in designs.HIDDEN  # the gabled one the owner asked to remove
