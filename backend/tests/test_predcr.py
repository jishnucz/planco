"""The K-SMART (PreDCR layer standard) DXF: closed shapes on the PreDCR layers, each named by a text inside it, in metres."""
import re

import ezdxf
from shapely.geometry import Point, Polygon

from app.demo import demo_model
from app.export.predcr import export_predcr


def test_predcr_dxf_follows_the_layer_standard(tmp_path):
    out = tmp_path / "ksmart.dxf"
    info = export_predcr(demo_model(), out)
    doc = ezdxf.readfile(out)
    assert doc.header["$INSUNITS"] == 6 and info["units"] == "m"
    msp = doc.modelspace()
    for layer in ("_Plot", "_MainRoad", "_PropWork", "_Floor", "_Room", "_Wall", "_Door", "_Window", "_Building", "_Section", "_FloorInSection"):
        assert any(True for _ in msp.query(f'LWPOLYLINE[layer=="{layer}"]')), layer
    # every shape except walls and the ground line is closed and has its own name written inside it, on its layer
    for e in msp.query("LWPOLYLINE"):
        layer = e.dxf.layer
        if layer == "_GroundLevel":
            continue
        assert e.closed, layer
        if layer == "_Wall":
            continue
        shape = Polygon([p[:2] for p in e.get_points("xy")]).buffer(1e-6)
        names = [t.dxf.text for t in msp.query(f'TEXT[layer=="{layer}"]') if shape.contains(Point(t.dxf.insert.x, t.dxf.insert.y))]
        assert names, f"no name inside a {layer} shape"
    texts = {layer: [t.dxf.text for t in msp.query(f'TEXT[layer=="{layer}"]')] for layer in ("_MainRoad", "_Door", "_Floor", "_Room")}
    assert all(re.fullmatch(r"\d+\.\d{2} m wd\. Main Road", t) for t in texts["_MainRoad"])
    assert texts["_Door"] and all(re.fullmatch(r"[A-Z]+\d*-\d\.\dmt\.", t) for t in texts["_Door"])
    assert "GROUND FLOOR PLAN" in texts["_Floor"]
    assert any("Bed" in t for t in texts["_Room"])
    plot = Polygon([p[:2] for p in next(iter(msp.query('LWPOLYLINE[layer=="_Plot"]'))).get_points("xy")])
    work = Polygon([p[:2] for p in next(iter(msp.query('LWPOLYLINE[layer=="_PropWork"]'))).get_points("xy")])
    assert plot.buffer(1e-6).contains(work)  # the proposed work sits inside the plot


def test_predcr_download_through_the_api(tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.storage.db import Database
    from tests.test_round3 import _auth
    client = TestClient(create_app(Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")))
    h = _auth(client, "predcr@example.com")
    p = client.post("/api/projects", json={"demo": True}, headers=h).json()
    art = client.post(f"/api/projects/{p['id']}/exports", json={"kind": "predcr"}, headers=h).json()
    assert art["filename"].endswith("_ksmart_predcr.dxf") and art["meta"]["units"] == "m" and art["meta"]["layers"]["_Room"] > 0
    data = client.get(f"/api/artifacts/{art['id']}/download", headers=h).content
    assert b"_PropWork" in data and b"GROUND FLOOR PLAN" in data

