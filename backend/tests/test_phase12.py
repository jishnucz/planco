"""Phase 12: conversational edits, site entities, persistence, history, quantities,
comparison, CAD import and failure handling."""
import base64

import ezdxf
import pytest
from fastapi.testclient import TestClient

from app.ai.assistant import run_assistant
from app.ai.offline import parse_instruction
from app.ai.providers import OfflineProvider
from app.demo import demo_model
from app.export.dxf_export import export_dxf
from app.geometry.derive import derive_model
from app.geometry.operations import AddRoad, SetBoundaryDistance, SetPlotSize, UpdateRoad, apply_operation
from app.geometry.units import MM_PER_FOOT
from app.main import create_app
from app.quantities import compute_quantities
from app.storage.db import Database

FT = MM_PER_FOOT


def room(model, name):
    return next(r for f in derive_model(model)["floors"] for r in f["rooms"] if r["name"] == name)


# ---------------------------------------------------------------- conversational edits (engine level)
@pytest.mark.parametrize("cmd,op", [
    ("Increase the living room length to 15 feet.", "set_room_length_width"),
    ("Make bedroom two 10 feet wide and 12 feet long.", "set_room_length_width"),
    ("Move the kitchen next to the dining room.", "place_adjacent"),
    ("Move the main entrance to the north wall.", "move_main_entrance"),
    ("Add a road along the eastern side and set its width to 12 feet.", "add_road"),
    ("Change the road width to 12 feet.", "update_road"),
    ("Change the plot length from 50 feet to 60 feet.", "set_plot_size"),
    ("Move the building 3 feet away from the southern boundary.", "set_boundary_distance"),
    ("Add a staircase beside the living room.", "add_room_beside"),
])
def test_commands_map_to_single_operation(cmd, op):
    plan = parse_instruction(cmd)
    assert [o.op for o in plan.operations] == [op]


def test_history_and_generation_commands():
    assert parse_instruction("Undo the last change.").history_action == "undo"
    assert parse_instruction("Restore the previous version.").history_action == "restore_previous_version"
    assert parse_instruction("Create three alternative floor plans.").generate.count == 3


def test_ambiguous_road_asks_for_width():
    out = run_assistant(demo_model(), "Add a road along the eastern boundary.", [], OfflineProvider())
    assert out["questions"] and "width" in out["questions"][0]
    assert not any(o["ok"] for o in out["operations"])


def test_test_a_living_room_15_by_12():
    m = demo_model()
    out = run_assistant(m, "Change the living room to 15 by 12 feet", [], OfflineProvider())
    res = out["operations"][0]
    assert res["ok"], res["message"]
    from pydantic import TypeAdapter
    from app.geometry.operations import Operation
    after = apply_operation(m, TypeAdapter(Operation).validate_python(res["operation"]), strict=True).model
    liv = room(after, "Living")
    assert max(liv["clear_width"], liv["clear_depth"]) == pytest.approx(15 * FT, abs=1)
    assert min(liv["clear_width"], liv["clear_depth"]) == pytest.approx(12 * FT, abs=1)
    assert liv["clear_area"] / 1e6 == pytest.approx(15 * FT * 12 * FT / 1e6, abs=0.01)  # reported to 0.01 m²
    # unrelated rooms keep their size (only rooms sharing the moved walls may change, and are reported)
    changed = set(res["changed"])
    for r in derive_model(m)["floors"][0]["rooms"]:
        if r["id"] not in changed:
            r2 = room(after, r["name"])
            assert (round(r2["clear_width"]), round(r2["clear_depth"])) == (round(r["clear_width"]), round(r["clear_depth"]))


def test_test_b_road_geometry_and_export(tmp_path):
    m = demo_model()
    r = apply_operation(m, AddRoad(side="E", width=12 * FT), strict=True)
    assert r.ok
    roads = derive_model(r.model)["site"]["roads"]
    east = next(x for x in roads if x["side"] == "E")
    assert east["width"] == pytest.approx(12 * FT) and east["label"] == "3.66 M WIDE ROAD"
    xs = [p[0] for p in east["polygon"]]
    assert min(xs) == pytest.approx(12192, abs=1) and max(xs) == pytest.approx(12192 + 12 * FT, abs=1)
    path = tmp_path / "road.dxf"
    export_dxf(r.model, path, "m")
    msp = ezdxf.readfile(path).modelspace()
    assert len(msp.query('LWPOLYLINE[layer=="L-ROAD"]')) == 2
    assert any("3.66 M WIDE ROAD" in t.dxf.text for t in msp.query('TEXT[layer=="L-ROAD"]'))


def test_changing_primary_road_reports_conflicts():
    m = demo_model()
    r = apply_operation(m, UpdateRoad(side="N", primary=True), strict=True)
    assert r.ok  # a site fact is recorded...
    assert r.model.plot.road_side == "N"
    assert any(e["code"] == "beyond_setback_line" for e in r.new_errors)  # ...and the resulting conflict is reported
    assert "Resulting conflicts" in r.message


def test_test_e_impossible_edit_preserves_model():
    m = demo_model()
    before = m.model_dump()
    r = apply_operation(m, SetBoundaryDistance(side="S", distance=500), strict=True)
    assert not r.ok and "setback" in r.message
    assert m.model_dump() == before and r.model.model_dump() == before


def test_plot_resize_updates_site():
    m = demo_model()
    r = apply_operation(m, SetPlotSize(size_y=70 * FT), strict=True)
    assert r.ok and derive_model(r.model)["plot"]["area"] == pytest.approx(40 * FT * 70 * FT, rel=1e-6)


def test_test_h_quantities_follow_edits():
    m = demo_model()
    q0 = {i["id"]: i for i in compute_quantities(m)["items"]}
    out = run_assistant(m, "Change the living room to 15 by 12 feet", [], OfflineProvider())
    from pydantic import TypeAdapter
    from app.geometry.operations import Operation
    m2 = apply_operation(m, TypeAdapter(Operation).validate_python(out["operations"][0]["operation"]), strict=True).model
    q1 = {i["id"]: i for i in compute_quantities(m2)["items"]}
    assert q1["area-carpet"]["quantity"] != q0["area-carpet"]["quantity"]
    d2 = derive_model(m2)
    assert q1["area-carpet"]["quantity"] == pytest.approx(d2["totals"]["carpet"] / 1e6, abs=0.01)
    for i in q1.values():  # every line documents its method and unit
        assert i["unit"] and i["method"]
    assert "concrete" not in q1  # no concrete element defined -> no concrete quantity
    m2.building.roof.slab_thickness = 120
    q2 = {i["id"]: i for i in compute_quantities(m2)["items"]}
    assert q2["concrete-roof"]["quantity"] > 0


def test_ai_failure_preserves_drawing():
    class Broken:
        name = "broken"

        def plan(self, *a):
            raise ConnectionError("API key rejected")

    m = demo_model()
    before = m.model_dump()
    out = run_assistant(m, "Make the kitchen 10 by 10 ft", [], Broken())
    assert out.get("error") and "failed" in out["reply"] and out["operations"] == []
    assert m.model_dump() == before


# ---------------------------------------------------------------- API: history, persistence, comparison, import
def _client(tmp_path):
    db = Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")
    return TestClient(create_app(db)), db


def _login(c):
    r = c.post("/api/auth/register", json={"email": "p12@example.com", "password": "correct-horse-1", "name": "P12"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_server_undo_redo_and_restart_persistence(tmp_path):
    c, _ = _client(tmp_path)
    h = _login(c)
    p = c.post("/api/projects", json={"demo": True}, headers=h).json()
    liv = next(r for r in p["model"]["building"]["floors"][0]["rooms"] if r["type"] == "living")
    e1 = c.post(f"/api/projects/{p['id']}/ops", headers=h, json={"base_revision": p["revision"], "strict": True,
                                                                   "ops": [{"op": "set_room_size", "room_id": liv["id"], "clear_x": 4600}]}).json()
    assert e1["results"][0]["ok"] and e1["history"]["can_undo"]
    e2 = c.post(f"/api/projects/{p['id']}/ops", headers=h, json={"base_revision": e1["revision"], "strict": True,
                                                                   "ops": [{"op": "add_road", "side": "E", "width": 3657.6}]}).json()
    assert e2["results"][0]["ok"]
    u = c.post(f"/api/projects/{p['id']}/undo", headers=h, json={"base_revision": e2["revision"]}).json()
    assert len(u["model"]["plot"]["roads"]) == 0 and u["history"]["can_redo"]
    r = c.post(f"/api/projects/{p['id']}/redo", headers=h, json={"base_revision": u["revision"]}).json()
    assert len(r["model"]["plot"]["roads"]) == 2
    # "restart": a brand-new app + database object on the same files
    db2 = Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")
    c2 = TestClient(create_app(db2))
    again = c2.get(f"/api/projects/{p['id']}", headers=h).json()
    assert again["model"] == r["model"] and again["history"]["can_undo"]
    u2 = c2.post(f"/api/projects/{p['id']}/undo", headers=h, json={"base_revision": again["revision"]}).json()
    assert len(u2["model"]["plot"]["roads"]) == 0  # undo works after restart


def test_interrupted_save_is_rolled_back(tmp_path, monkeypatch):
    c, db = _client(tmp_path)
    h = _login(c)
    p = c.post("/api/projects", json={"demo": True}, headers=h).json()
    import app.main as main_mod
    original = main_mod.Revision

    class Exploding(original):  # fail inside the transaction, after the project row was modified
        def __init__(self, *a, **k):
            raise RuntimeError("disk full")

    monkeypatch.setattr(main_mod, "Revision", Exploding)
    with pytest.raises(RuntimeError):
        c.post(f"/api/projects/{p['id']}/ops", headers=h, json={"base_revision": p["revision"],
                                                                  "ops": [{"op": "add_road", "side": "E", "width": 3000}]})
    monkeypatch.setattr(main_mod, "Revision", original)
    after = c.get(f"/api/projects/{p['id']}", headers=h).json()
    assert after["revision"] == p["revision"] and after["model"] == p["model"]


def test_save_as_restore_previous_and_compare(tmp_path):
    c, _ = _client(tmp_path)
    h = _login(c)
    p = c.post("/api/projects", json={"demo": True}, headers=h).json()
    v = c.post(f"/api/projects/{p['id']}/versions", json={"label": "before road"}, headers=h).json()
    e = c.post(f"/api/projects/{p['id']}/ops", headers=h, json={"base_revision": p["revision"],
                                                                  "ops": [{"op": "add_road", "side": "E", "width": 3657.6}]}).json()
    cmp_ = c.get(f"/api/projects/{p['id']}/compare", params={"a": v["id"]}, headers=h).json()
    assert any(ch["kind"] == "road" and ch["change"] == "added" for ch in cmp_["changes"])
    assert "change" in cmp_["summary"] and cmp_["before"]["floors"] and cmp_["after"]["floors"]
    dup = c.post(f"/api/projects/{p['id']}/duplicate", json={"name": "Copy"}, headers=h).json()
    assert dup["id"] != p["id"] and dup["model"]["plot"]["roads"] == e["model"]["plot"]["roads"]
    back = c.post(f"/api/projects/{p['id']}/restore-previous", json={"base_revision": e["revision"]}, headers=h).json()
    assert back["model"]["plot"]["roads"] == [] and back["restored_version"]["label"] == "before road"
    assert back["history"]["can_undo"]  # restoring is itself undoable


def test_quantities_and_csv_export(tmp_path):
    c, _ = _client(tmp_path)
    h = _login(c)
    p = c.post("/api/projects", json={"demo": True}, headers=h).json()
    q = c.get(f"/api/projects/{p['id']}/quantities", headers=h).json()
    assert q["disclaimer"] and q["schedule"] and q["items"]
    art = c.post(f"/api/projects/{p['id']}/exports", json={"kind": "csv"}, headers=h).json()
    body = c.get(f"/api/artifacts/{art['id']}/download", headers=h).text
    assert body.startswith("PRELIMINARY ESTIMATE") and "Door / window schedule" in body


def test_test_j_dxf_import_edit_copy(tmp_path):
    # a stand-in for an existing drawing: lines in metres with $INSUNITS = 1 (as in many local files)
    doc = ezdxf.new()
    doc.header["$INSUNITS"] = 1
    msp = doc.modelspace()
    for a, b in (((0, 0), (7.36, 0)), ((7.36, 0), (7.36, 9.15)), ((7.36, 9.15), (0, 9.15)), ((0, 9.15), (0, 0))):
        msp.add_line(a, b)
    msp.add_text("APPLICANT NAME", dxfattribs={"insert": (1, 1), "height": 0.2})
    src = tmp_path / "existing.dxf"
    doc.saveas(src)
    original = src.read_bytes()
    c, _ = _client(tmp_path)
    h = _login(c)
    p = c.post("/api/projects", json={"demo": True}, headers=h).json()
    r = c.post(f"/api/projects/{p['id']}/references", headers=h,
               json={"filename": "existing.dxf", "content_base64": base64.b64encode(original).decode()}).json()
    info = r["import"]
    assert info["entity_counts"]["LINE"] == 4 and "metres" in info["units_note"]
    r = c.post(f"/api/projects/{p['id']}/references", headers=h,
               json={"filename": "existing.dxf", "content_base64": base64.b64encode(original).decode(), "units_to_mm": 1000}).json()
    ref = r["model"]["references"][-1]
    assert ref["extents_mm"][1][0] == pytest.approx(7360, abs=1)
    under = c.get(f"/api/projects/{p['id']}/references/{ref['id']}/underlay", headers=h).json()
    assert len(under["lines"]) == 4 and under["texts"][0]["text"] == "APPLICANT NAME"
    edited = c.post(f"/api/projects/{p['id']}/references/{ref['id']}/edit", headers=h,
                    json={"edits": [{"type": "replace_text", "find": "APPLICANT NAME", "replace": "NEW APPLICANT"}]}).json()
    assert edited["meta"]["original_unchanged"] and edited["meta"]["edits"][0]["entities_changed"] == 1
    out = tmp_path / "out.dxf"
    out.write_bytes(c.get(f"/api/artifacts/{edited['id']}/download", headers=h).content)
    assert [t.dxf.text for t in ezdxf.readfile(out).modelspace().query("TEXT")] == ["NEW APPLICANT"]
    assert src.read_bytes() == original
    bad = c.post(f"/api/projects/{p['id']}/references", headers=h, json={"filename": "x.dwg", "content_base64": base64.b64encode(b"AC1015xx").decode()})
    assert bad.status_code == 422


def test_concept_image_reports_unavailable_service(tmp_path):
    c, _ = _client(tmp_path)
    h = _login(c)
    p = c.post("/api/projects", json={"demo": True}, headers=h).json()
    r = c.post(f"/api/projects/{p['id']}/concept", json={"style": "traditional_kerala", "materials": "laterite, clay tiles"}, headers=h).json()
    assert r["available"] is False and "No image-generation service" in r["reason"]
    assert "1-storey" in r["prompt"] and "laterite" in r["prompt"] and "CONCEPTUAL" in r["label"]
