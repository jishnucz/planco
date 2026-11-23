"""Realistic Kerala test matrix: each case is generated (or built), validated, rule-checked and exported; files are re-opened.

    python scripts/kerala_case_matrix.py [out_dir]

Writes CASE_MATRIX.md and case_matrix.json in out_dir (default: the repository root). No AI service is used.
Plot sizes are typical Kerala plots (1 cent = 40.4686 m2). Expected results are stated per case; the script records
what actually happened and marks each case pass / fail. Nothing is assumed to work because a file was written.
"""
from __future__ import annotations

import json
import math
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ezdxf  # noqa: E402
import ifcopenshell  # noqa: E402
import ifcopenshell.validate  # noqa: E402

from app.designs import _brief  # noqa: E402
from app.export.dxf_export import export_dxf  # noqa: E402
from app.export.ifc_export import export_ifc, verify_ifc  # noqa: E402
from app.export.pdf_export import export_pdf  # noqa: E402
from app.geometry.derive import derive_model  # noqa: E402
from app.geometry.generator import generate_with_fallback  # noqa: E402
from app.geometry.services import place_services  # noqa: E402
from app.geometry.site_works import place_trees  # noqa: E402
from app.geometry.validate import validate_model  # noqa: E402
from app.model.schema import BuildingModel, Point, Room, RoomType, SiteTree  # noqa: E402
from app.rules.engine import evaluate_rules  # noqa: E402

FT = 304.8
CENT = 40.4686


def brief(w, d, side, road, beds, att, com, floors, porch, roof, extra=()):
    return _brief(("case", "case", (w, d), side, road, beds, att, com, floors, porch, roof, extra))


def generated(m):
    res, note = generate_with_fallback(m, count=1, seed=11)
    if not res.models:
        return None, (res.conflicts or res.questions or [note])[0]
    g = res.models[0]
    g, _ = place_services(g, ["well", "septic_tank", "soak_pit", "rainwater_pit"])
    g, _ = place_trees(g)
    g.plot.local_body_type = "panchayat"
    g.plot.district = "Thrissur"
    return g, note


def case_irregular():
    m = brief(40, 60, "S", 5.0, 2, 1, 1, 1, False, "flat")
    # a real-world style trapezoid: road side 40 ft, rear 34 ft, depth 60 ft
    m.plot.boundary = [Point(x=0, y=0), Point(x=40 * FT, y=0), Point(x=37 * FT, y=60 * FT), Point(x=3 * FT, y=60 * FT)]
    return generated(m)


def case_steep():
    m = brief(45, 70, "E", 6.0, 3, 3, 0, 2, True, "flat")
    g, note = generated(m)
    if g is not None:
        g.plot.road_level_mm = -1800.0  # road 1.8 m below the site (sloping site)
    return g, note


def case_blocked():
    g, note = generated(brief(40, 60, "S", 4.0, 2, 1, 1, 1, True, "flat"))
    if g is not None:
        dw = derive_model(g)["site"]["works"]["parking"]["driveway"]
        if dw:
            xs, ys = [p[0] for p in dw["polygon"]], [p[1] for p in dw["polygon"]]
            g.plot.trees.append(SiteTree(kind="coconut", center=Point(x=sum(xs) / len(xs), y=sum(ys) / len(ys)), source="user"))
    return g, note


def case_no_roof_access():
    m = brief(35, 55, "S", 4.0, 2, 1, 1, 1, False, "flat")
    m.requirements.staircase = False
    return generated(m)


def case_compact():
    m = brief(30, 50, "S", 4.0, 2, 1, 1, 1, False, "flat")
    m.requirements.staircase = False  # a stair does not fit on 3.4 cents with the rooms; the roof-access warning must appear
    return generated(m)


def case_missing():
    m = BuildingModel()
    m.plot.boundary = [Point(x=0, y=0), Point(x=12000, y=0), Point(x=12000, y=18000), Point(x=0, y=18000)]
    m.requirements.bedrooms = 2  # road side and width not given
    res, note = generate_with_fallback(m, count=1, seed=11)
    return (res.models[0] if res.models else None), (res.questions or res.conflicts or [note])[0] if not res.models else note


def case_invalid():
    g, note = generated(brief(35, 55, "S", 4.0, 2, 1, 1, 1, False, "flat"))
    if g is not None:  # push a room on top of its neighbour
        r = g.building.floors[0].rooms[0]
        r.polygon = [Point(x=p.x + 1500, y=p.y + 1500) for p in r.polygon]
    return g, note


CASES = [
    ("compact-2bhk", "Compact 2-bedroom, single storey, 30 x 50 ft (3.4 cents), road S 4 m, no internal stair (too small for one)",
     case_compact, {"ok": True, "codes": ["roof_no_access"], "codes_absent": ["room_overlap"]}),
    ("3bhk-single", "3-bedroom single storey, 45 x 60 ft (6.2 cents), road N 5 m",
     lambda: generated(brief(45, 60, "N", 5.0, 3, 2, 1, 1, False, "flat")), {"ok": True}),
    ("4bhk-two-storey", "4-bedroom two storey, 50 x 70 ft (8 cents), road E 6 m",
     lambda: generated(brief(50, 70, "E", 6.0, 4, 3, 1, 2, False, "hip")), {"ok": True, "floors": 2}),
    ("kerala-sloped", "Kerala tiled hip roof, 3-bedroom with pooja room, 45 x 60 ft",
     lambda: generated(brief(45, 60, "S", 4.0, 3, 2, 1, 1, False, "hip", ("prayer",))), {"ok": True, "codes": ["tank_needs_support"]}),
    ("flat-tank", "Flat roof with overhead tank and stair to the terrace, 35 x 55 ft",
     lambda: generated(brief(35, 55, "S", 4.0, 2, 1, 1, 1, False, "flat")), {"ok": True, "tank_reachable": True}),
    ("sitout-porch", "Sit-out and car porch, 40 x 60 ft, road S 5 m",
     lambda: generated(brief(40, 60, "S", 5.0, 2, 1, 1, 1, True, "flat")), {"ok": True, "driveway": True, "codes_absent": ["parking_no_access", "parking_small"]}),
    ("irregular-plot", "Trapezoid plot: 40 ft frontage, 34 ft rear, 60 ft deep",
     case_irregular, {"ok": True}),
    ("narrow-frontage", "Narrow frontage 25 x 80 ft (4.6 cents), road S 3 m",
     lambda: generated(brief(25, 80, "S", 3.0, 2, 1, 1, 1, False, "flat")), {"ok": True}),
    ("sloping-site", "Road 1.8 m below the site, car porch: drive slope",
     case_steep, {"ok": True, "codes": ["driveway_too_steep"]}),
    ("blocked-parking", "Tree standing in the drive to the car porch",
     case_blocked, {"ok": True, "codes": ["parking_blocked"]}),
    ("no-roof-access", "Single storey flat roof without a staircase (tank cleaning)",
     case_no_roof_access, {"ok": True, "codes": ["roof_no_access"]}),
    ("missing-info", "Plot without road side or width",
     case_missing, {"ok": False}),
    ("invalid-layout", "A room pushed onto its neighbour",
     case_invalid, {"ok": True, "codes": ["room_overlap"]}),
]


def run(out_dir: Path):
    rows = []
    tmp = Path(tempfile.mkdtemp())
    for cid, title, make, expect in CASES:
        t0 = time.time()
        row = {"id": cid, "case": title, "expected": expect, "checks": {}, "failures": []}
        try:
            m, note = make()
        except Exception as exc:  # noqa: BLE001 - report, do not hide
            m, note = None, f"{type(exc).__name__}: {exc}"
        row["note"] = note
        row["generated"] = m is not None
        if m is None:
            row["status"] = "pass" if not expect.get("ok") else "fail"
            if expect.get("ok"):
                row["failures"].append(f"no design: {note}")
            rows.append(row)
            continue
        d = derive_model(m)
        issues = validate_model(m, d)
        codes = sorted({i["code"] for i in issues})  # errors, warnings and notes (e.g. tank_needs_support is a note)
        row["codes"] = codes
        row["errors"] = sorted({i["code"] for i in issues if i["severity"] == "error"})
        row["floors"] = len(m.building.floors)
        row["builtup_m2"] = round(d["totals"]["builtup"] / 1e6, 1)
        row["plot_cents"] = round(d["plot"]["area"] / 1e6 / CENT, 2)
        works = d["site"]["works"]
        row["driveway"] = bool(works["parking"]["driveway"])
        row["tank"] = works["roof"]["tank"]
        rules = evaluate_rules(m, d)
        row["rules"] = {k: v for k, v in rules["counts"].items()}
        for f, fn in (("pdf", lambda p: export_pdf(m, p)), ("dxf", lambda p: export_dxf(m, p)), ("ifc", lambda p: export_ifc(m, p))):
            p = tmp / f"{cid}.{f}"
            try:
                fn(p)
                if f == "dxf":
                    doc = ezdxf.readfile(p)
                    auditor = doc.audit()
                    row["checks"]["dxf"] = f"reopened, {len(doc.modelspace())} entities, audit errors {len(auditor.errors)}"
                elif f == "ifc":
                    v = verify_ifc(p)
                    lg = ifcopenshell.validate.json_logger()
                    ifcopenshell.validate.validate(ifcopenshell.open(str(p)), lg)
                    row["checks"]["ifc"] = f"{v['products_with_geometry']} products, geometry failures {len(v['geometry_failures'])}, schema errors {len(lg.statements)}"
                    if v["geometry_failures"] or lg.statements:
                        row["failures"].append("IFC invalid")
                else:
                    row["checks"]["pdf"] = f"{p.stat().st_size // 1024} KB"
            except Exception as exc:  # noqa: BLE001
                row["failures"].append(f"{f} export: {type(exc).__name__}: {exc}")
        # compare with what the case expects
        for c in expect.get("codes", []):
            if c not in codes:
                row["failures"].append(f"expected {c}")
        for c in expect.get("codes_absent", []):
            if c in codes:
                row["failures"].append(f"unexpected {c}")
        if expect.get("floors") and row["floors"] != expect["floors"]:
            row["failures"].append(f"floors {row['floors']}")
        if expect.get("driveway") and not row["driveway"]:
            row["failures"].append("no driveway")
        if expect.get("tank_reachable") and not (row["tank"] and row["tank"]["reachable"]):
            row["failures"].append("tank not reachable")
        if not expect.get("codes") and row["errors"] and cid != "invalid-layout":
            row["failures"].append("geometry errors: " + ", ".join(row["errors"]))
        if not expect.get("ok"):
            row["failures"].append("a design was produced although information is missing")
        row["status"] = "fail" if row["failures"] else "pass"
        row["seconds"] = round(time.time() - t0, 1)
        rows.append(row)
        print(f"{cid:18s} {row['status']:4s} {row.get('codes', [])} {row['failures']}", flush=True)
    (out_dir / "case_matrix.json").write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    lines = ["# Kerala test matrix (generated by `backend/scripts/kerala_case_matrix.py`)", "",
             "Each case is generated by the layout engine (no AI), validated, checked against the KPBR rule pack, and exported to PDF, "
             "DXF and IFC; the DXF is re-opened and audited with ezdxf, the IFC geometry is rebuilt and schema-validated with IfcOpenShell.", "",
             "| Case | Expected | Result | Plot | Built-up | Warnings / errors found | Exports | Status |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        exp = ", ".join(f"{k}={v}" for k, v in r["expected"].items())
        res = "no design: " + str(r["note"])[:120] if not r["generated"] else f"{r.get('floors')} floor(s)"
        lines.append(f"| {r['case']} | {exp} | {res} | {r.get('plot_cents', '-')} cents | {r.get('builtup_m2', '-')} m² | "
                     f"{', '.join(r.get('codes', [])) or '-'} | {'; '.join(r['checks'].values()) or '-'} | **{r['status']}**"
                     + (f" ({'; '.join(r['failures'])})" if r["failures"] else "") + " |")
    passed = sum(r["status"] == "pass" for r in rows)
    lines += ["", f"**{passed} of {len(rows)} cases pass.**"]
    (out_dir / "CASE_MATRIX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rows


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "docs" / "reports"
    rows = run(out)
    print(sum(r["status"] == "pass" for r in rows), "of", len(rows), "pass")
