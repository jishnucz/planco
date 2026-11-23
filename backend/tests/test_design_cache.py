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
