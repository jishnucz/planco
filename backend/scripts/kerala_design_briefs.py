"""Kerala design briefs A-J through the API: generation, unit handling, locked sizes, edits, undo / restore, exports,
DXF round trip. Writes kerala_design_briefs_results.json next to this script.

    python scripts/kerala_design_briefs.py
"""
from __future__ import annotations

import os

# deterministic and free by default: the offline assistant; set LIVE_AI=1 to use the key in backend/.env
if os.environ.get("LIVE_AI") != "1":
    os.environ["KBP_AI_PROVIDER"] = "offline"

import json
import math
import tempfile
from pathlib import Path

import ezdxf
from fastapi.testclient import TestClient

FT = 304.8
BRIEFS = [
    {"id": "A", "title": "Compact single-storey 2BHK", "say": "build a 2 bedroom house with 2 toilets on a 30 by 50 feet plot, road on the south 5 m wide",
     "setbacks": "front setback 1.8 m, rear setback 1 m, left setback 1 m, right setback 0.6 m", "floors": 1},
    {"id": "B", "title": "Single-storey 3BHK, attached baths", "say": "3 bedroom house with 3 attached toilets and 1 common toilet, plot 66 by 66 feet, road on the north 4 m wide", "floors": 1},
    {"id": "C", "title": "Contemporary double-storey 3BHK (metres)", "say": "3 bedroom two storey house with 3 toilets, plot 12 by 18 metres, road on the west 6 m wide", "floors": 2},
    {"id": "D", "title": "Double-storey 4BHK family home", "say": "4 bedroom two storey house with 4 toilets, plot 50 by 70 feet, road on the east 6 m", "floors": 2},
    {"id": "E", "title": "Kerala sloping tiled roof with verandah", "say": "build a 3 bedroom house with 2 toilets, plot 50 by 60 feet, road on the south 5 m wide",
     "roof": "hip", "floors": 1, "check": "sitout (verandah) present; hip roof drawn on elevation"},
    {"id": "F", "title": "Courtyard (nadumuttam) home", "say": "build a 3 bedroom house with a central open courtyard, 2 toilets, plot 60 by 60 feet, road on the south 6 m wide",
     "floors": 1, "expect_unsupported": "open-to-sky courtyard"},
    {"id": "G", "title": "Hybrid flat + sloping roof", "say": "build a 2 bedroom house with 2 toilets, plot 40 by 60 feet, road on the south 5 m wide",
     "roof": "gable", "floors": 1, "expect_unsupported": "one roof type per house (no mixed flat + sloping)"},
    {"id": "H", "title": "Narrow urban plot (20 ft frontage)", "say": "build a 2 bedroom two storey house with 2 toilets, plot 20 by 70 feet, road on the south 4 m wide",
     "setbacks": "front setback 1.8 m, rear setback 1 m, left setback 1 m, right setback 0.6 m", "floors": 2},
    {"id": "I", "title": "Irregular (5-sided) plot", "polygon": {"sides": [15000, 16000, 9000, 9500, 18000], "diagonals": [22000, 19000]},
     "say": "build a 3 bedroom house with 2 toilets", "floors": 1},
    {"id": "J", "title": "Multi-generational, ground-floor bedroom", "say": "4 bedroom two storey house with 4 toilets, plot 50 by 60 feet, road on the south 6 m, 2000 sq ft",
     "floors": 2, "check": "at least one bedroom with an attached toilet on the ground floor"},
    {"id": "K", "title": "Locked room sizes in feet-inches", "say": "build a 2 bedroom house with 2 toilets with master bedroom 12 feet 6 inches by 11 feet, kitchen 10 by 9 feet, "
     "plot 40 by 60 feet, road on the south 5 m wide", "floors": 1, "locked": {"Master Bedroom": (12.5 * FT, 11 * FT), "Kitchen": (10 * FT, 9 * FT)}},
]


def run():
    from app.geometry.derive import derive_model
    from app.geometry.validate import validate_model
    from app.main import create_app
    from app.model.schema import BuildingModel, Point
    from app.storage.db import Database
    td = Path(tempfile.mkdtemp())
    c = TestClient(create_app(Database(f"sqlite:///{(td / 't.db').as_posix()}", td / "files")))
    h = {"Authorization": "Bearer " + c.post("/api/auth/register", json={"email": "briefs@example.com", "password": "brief-pass-1", "name": "B"}).json()["token"]}
    out = []
    for b in BRIEFS:
        rec = {"id": b["id"], "title": b["title"], "said": b["say"]}
        p = c.post("/api/projects", json={"name": b["title"]}, headers=h).json()
        pid = p["id"]
        if "polygon" in b:  # irregular plot from measured sides + diagonals (the Easy-mode "any shape" route)
            shape = c.post("/api/survey/polygon", json=b["polygon"], headers=h).json()
            rec["plot"] = f"{len(shape['points'])} corners, {shape['area_m2']} m2, warnings: {shape['warnings']}"
            m = p["model"]
            m["plot"]["boundary"] = shape["points"]
            m["plot"]["road_side"] = "S"
            m["plot"]["road_width_m"] = 5.0
            p = c.put(f"/api/projects/{pid}/model", json={"model": m, "base_revision": p["revision"]}, headers=h).json()
        a = c.post(f"/api/projects/{pid}/assistant", json={"message": b["say"]}, headers=h).json()
        if not a["alternatives"] and b.get("setbacks") and a.get("proposed_plot"):
            cur = c.get(f"/api/projects/{pid}", headers=h).json()
            m = cur["model"]
            m["plot"] = a["proposed_plot"]
            m["requirements"].update({k: v for k, v in (a.get("requirement_updates") or {}).items() if k in m["requirements"]})
            c.put(f"/api/projects/{pid}/model", json={"model": m, "base_revision": cur["revision"]}, headers=h)
            a = c.post(f"/api/projects/{pid}/assistant", json={"message": b["setbacks"]}, headers=h).json()
            rec["note"] = "assumed setbacks did not fit; user-entered setbacks used: " + b["setbacks"]
        rec["designs"] = len(a["alternatives"])
        rec["reply"] = a["reply"][:400]
        if not a["alternatives"]:
            rec["result"] = "no design: " + " | ".join(a.get("conflicts", []) + a.get("questions", []))[:300]
            out.append(rec)
            continue
        alt = a["alternatives"][0]
        m = alt["model"]
        if b.get("roof"):
            m["building"]["roof"]["kind"] = b["roof"]
        cur = c.get(f"/api/projects/{pid}", headers=h).json()
        cur = c.put(f"/api/projects/{pid}/model", json={"model": m, "base_revision": cur["revision"], "action": "design chosen"}, headers=h).json()
        model = BuildingModel.model_validate(cur["model"])
        d = derive_model(model)
        iss = validate_model(model, d)
        rec["label"] = alt["label"]
        rec["floors"] = len(model.building.floors)
        rec["floors_ok"] = rec["floors"] == b["floors"]
        rec["builtup_sqft"] = round(d["totals"]["builtup"] / 1e6 * 10.7639)
        rec["plot_m"] = [round(v / 1000, 2) for v in _bbox(model.plot.boundary)]
        rec["geometry_errors"] = [i["message"] for i in iss if i["severity"] == "error"]
        rules = cur["analysis"]["rules"]["results"]
        rec["rules"] = {r["rule_id"]: (r["status"], r.get("indicative")) for r in rules if r["rule_id"]}
        rec["rooms_by_floor"] = [[r.name for r in f.rooms] for f in model.building.floors]
        rec["roof"] = model.building.roof.kind
        rec["sitout"] = any(r.type.value == "sitout" for r in model.building.floors[0].rooms)
        if b["id"] == "J":
            gf = model.building.floors[0].rooms
            rec["ground_floor_bedroom_with_toilet"] = any(r.type.value == "bedroom" and any(x.attached_to == r.id for x in gf) for r in gf)
        if b.get("locked"):
            rooms = {r["name"]: r for r in d["floors"][0]["rooms"]}
            rec["locked_sizes_mm"] = {n: {"asked": sorted(round(v) for v in want), "drawn": sorted([round(rooms[n]["clear_width"]), round(rooms[n]["clear_depth"])])}
                                      for n, want in b["locked"].items() if n in rooms}
        if b.get("expect_unsupported"):
            rec["unsupported"] = b["expect_unsupported"]
        # edits: resize, rename, undo, redo, version restore
        room = next(r for r in model.building.floors[0].rooms if r.type.value in ("living", "bedroom"))
        dr = next(r for r in d["floors"][0]["rooms"] if r["id"] == room.id)
        e1 = c.post(f"/api/projects/{pid}/ops", json={"ops": [{"op": "set_room_size", "room_id": room.id, "clear_x": dr["clear_width"] + FT,
                                                              "floor_id": model.building.floors[0].id}], "base_revision": cur["revision"], "strict": True}, headers=h).json()
        r1 = e1["results"][0]
        rec["edit_resize"] = {"ok": r1["ok"], "message": r1["message"][:160]}
        e2 = c.post(f"/api/projects/{pid}/ops", json={"ops": [{"op": "update_room", "room_id": room.id, "name": "Renamed Room",
                                                              "floor_id": model.building.floors[0].id}], "base_revision": e1["revision"], "strict": True}, headers=h).json()
        rec["edit_rename"] = e2["results"][0]["ok"]
        u = c.post(f"/api/projects/{pid}/undo", json={"base_revision": e2["revision"]}, headers=h).json()
        rec["undo_restores_name"] = any(r["name"] == room.name for r in u["model"]["building"]["floors"][0]["rooms"])
        rd = c.post(f"/api/projects/{pid}/redo", json={"base_revision": u["revision"]}, headers=h).json()
        rec["redo_reapplies"] = any(r["name"] == "Renamed Room" for r in rd["model"]["building"]["floors"][0]["rooms"])
        bad = c.post(f"/api/projects/{pid}/ops", json={"ops": [{"op": "set_room_size", "room_id": room.id, "clear_x": 200000,
                                                               "floor_id": model.building.floors[0].id}], "base_revision": rd["revision"], "strict": True}, headers=h).json()
        rec["impossible_edit_rejected"] = (not bad["results"][0]["ok"]) and bad["revision"] == rd["revision"]
        # exports and DXF round trip
        with tempfile.TemporaryDirectory() as t2:
            for kind in ("pdf", "dxf", "csv", "package"):
                art = c.post(f"/api/projects/{pid}/exports", json={"kind": kind, "units": "m" if kind == "dxf" else None}, headers=h)
                rec[f"export_{kind}"] = art.status_code
                if kind == "dxf" and art.status_code == 200:
                    data = c.get(f"/api/artifacts/{art.json()['id']}/download", headers=h).content
                    fp = Path(t2) / "x.dxf"
                    fp.write_bytes(data)
                    doc = ezdxf.readfile(fp)
                    final = BuildingModel.model_validate(c.get(f"/api/projects/{pid}", headers=h).json()["model"])
                    fd = derive_model(final)
                    want = sorted(round(r["clear_area"] / 1e6, 2) for r in fd["floors"][0]["rooms"])
                    labels = {t.dxf.text for t in doc.modelspace().query("TEXT")}
                    missing = [r["label"] for r in fd["floors"][0]["rooms"] if r["label"] not in labels]
                    rec["dxf_roundtrip"] = {"version": doc.dxfversion, "insunits": doc.header.get("$INSUNITS"), "room_size_labels_missing": missing,
                                            "layouts": [lay.name for lay in doc.layouts], "rooms": len(want)}
        out.append(rec)
    return out


def _bbox(pts):
    xs, ys = [p.x for p in pts], [p.y for p in pts]
    return [max(xs) - min(xs), max(ys) - min(ys)]


if __name__ == "__main__":
    res = run()
    Path(__file__).with_name("kerala_design_briefs_results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    for r in res:
        print(json.dumps({k: r.get(k) for k in ("id", "title", "designs", "label", "floors", "floors_ok", "builtup_sqft", "geometry_errors",
                                                 "edit_resize", "edit_rename", "undo_restores_name", "redo_reapplies", "impossible_edit_rejected",
                                                 "export_pdf", "export_dxf", "export_package", "dxf_roundtrip", "locked_sizes_mm",
                                                 "ground_floor_bedroom_with_toilet", "unsupported", "result", "roof", "sitout", "note")}))
