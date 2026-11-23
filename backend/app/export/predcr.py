"""A DXF for K-SMART's automatic plan scrutiny (Kerala, AutoDCR), drawn to the PreDCR layer standard.

Source: "PreDCR User Manual" (SoftTech, Kerala edition; LSGD copy at
tmc.lsgkerala.gov.in/ml/system/files/2020-05/PreDCR_HelpManual_Kerala_0.pdf): one drawing at 1:1 in metres; the plot, the
proposed work, every floor and every room, door and window a closed LWPOLYLINE on its own layer with its name as TEXT inside
it; floors named like GROUND FLOOR PLAN; doors named with their height (D1-2.1mt.); roads named "6.00 m wd. Main Road".
Not drawn here: the dimension reference circle and the margins (PreDCR inserts those), sheet details (_OtherDetail).
It is a starting point: open it in AutoCAD with PreDCR and run "Verify the Current Drawing" before uploading to K-SMART.
"""
from __future__ import annotations

from pathlib import Path

import ezdxf
from shapely.geometry import Polygon
from shapely.ops import unary_union

from app.geometry.derive import derive_model
from app.model.schema import BuildingModel

LAYERS = {"_Plot": 3, "_MainRoad": 8, "_ExistingRoad": 8, "_Building": 6, "_PropWork": 1, "_Parking": 9, "_Floor": 4, "_ResiFAR": 5,
          "_Room": 2, "_StairCase": 40, "_Wall": 7, "_Door": 30, "_Window": 140, "_Terrace": 51, "_Section": 6, "_FloorInSection": 4,
          "_GroundLevel": 8}
FLOOR_NAMES = ["GROUND FLOOR", "FIRST FLOOR", "SECOND FLOOR", "THIRD FLOOR", "FOURTH FLOOR"]
M = 1 / 1000.0  # model millimetres to drawing metres
GAP = 8000.0  # mm between the site, the floor plans and the section


def export_predcr(model: BuildingModel, path: Path) -> dict:
    d = derive_model(model)
    doc = ezdxf.new("R2007")
    doc.header["$INSUNITS"] = 6  # metres
    for name, colour in LAYERS.items():
        doc.layers.add(name, color=colour)
    msp = doc.modelspace()
    counts = {k: 0 for k in LAYERS}

    def poly(layer: str, ring, dx: float = 0.0, dy: float = 0.0, name: str | None = None, h: float = 0.2):
        pts = [((x + dx) * M, (y + dy) * M) for x, y in ring]
        if len(pts) > 1 and pts[0] == pts[-1]:
            pts = pts[:-1]
        if len(pts) < 3:
            return
        msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})
        counts[layer] += 1
        if name:
            shape = Polygon(pts)
            c = (shape if shape.is_valid else shape.buffer(0)).representative_point()  # a point inside, also for L shapes
            msp.add_text(name, height=h, dxfattribs={"layer": layer, "insert": (c.x, c.y)})

    def rect(x0, y0, x1, y1):
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

    # the site: plot, roads, proposed work and parking where they are on the plot
    plot = [tuple(p) for p in d["plot"]["boundary"]]
    poly("_Plot", plot, name="PLOT")
    for r in d["site"].get("roads", []):
        if r.get("polygon") and r.get("width"):
            layer = "_MainRoad" if r.get("primary") else "_ExistingRoad"
            poly(layer, r["polygon"], name=f"{r['width'] / 1000:.2f} m wd. {'Main Road' if r.get('primary') else 'Road'}")
    ground = d["floors"][0] if d["floors"] else None
    if ground:
        foot = unary_union([Polygon(rings[0], rings[1:]) for rings in ground["footprint_rings"]])
        for g in getattr(foot, "geoms", [foot]):
            poly("_PropWork", list(g.exterior.coords), name="A-1")
        for r in ground["rooms"]:
            if r.get("valid") and r["type"] == "car_porch" and r.get("clear_rings"):
                poly("_Parking", r["clear_rings"][0][0], name="Parking")

    # floor plans, side by side to the right of the plot
    xs = [p[0] for p in plot] or [0.0]
    ox = max(xs) + GAP
    from app.geometry.site_works import site_works
    terraces = site_works(model, d["floors"])["roof"]["terraces"] if d["floors"] else []
    plan_boxes = []
    for i, fd in enumerate(d["floors"]):
        pts = [p for rings in fd["footprint_rings"] for p in rings[0]]
        if not pts:
            continue
        x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
        y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
        dx = ox - x0 + 1500
        name = (FLOOR_NAMES[i] if i < len(FLOOR_NAMES) else f"FLOOR {i}") + " PLAN"
        box = (ox, y0 - 1500, ox + (x1 - x0) + 3000, y1 + 1500)
        plan_boxes.append(box)
        poly("_Floor", rect(*box), name=name, h=0.35)
        for rings in fd["footprint_rings"]:
            poly("_ResiFAR", rings[0], dx, name="Residential")
        for rings in fd["wall_rings"]:
            for ring in rings:
                poly("_Wall", ring, dx)
        for r in fd["rooms"]:
            if not r.get("valid") or not r.get("clear_rings"):
                continue
            stair = r["type"] == "staircase"
            poly("_StairCase" if stair else "_Room", r["clear_rings"][0][0], dx, name="Staircase" if stair else r["name"])
        for o in fd["openings"]:
            if not o.get("valid") or not o.get("start") or not o.get("end") or not o.get("inward"):
                continue
            t = (o.get("thickness") or 230.0) / 2
            n = o["inward"]
            (ax, ay), (bx, by) = o["start"], o["end"]
            ring = [(ax - n[0] * t, ay - n[1] * t), (bx - n[0] * t, by - n[1] * t), (bx + n[0] * t, by + n[1] * t), (ax + n[0] * t, ay + n[1] * t)]
            if o["kind"] in ("door", "opening"):
                poly("_Door", ring, dx, name=f"{o.get('tag') or 'D'}-{o['height'] / 1000:.1f}mt.", h=0.15)
            else:
                poly("_Window", ring, dx, name=o.get("tag") or "W", h=0.15)
        for tr in terraces:  # an open terrace is drawn on the plan of the floor it belongs to (the floor above the roof slab)
            if tr["floor"] + 1 == i:
                poly("_Terrace", tr["rings"][0], dx, name="Terrace")
        ox = box[2] + GAP

    # a simple section: each floor from its level to the next, the ground line, all in a section poly
    levels, depth = [], 0.0
    for i, f in enumerate(model.building.floors):
        levels.append((model.building.plinth_height + (f.elevation if i else 0.0), f.floor_height))
    if d["floors"] and levels:
        pts = [p for rings in d["floors"][0]["footprint_rings"] for p in rings[0]]
        depth = (max(p[1] for p in pts) - min(p[1] for p in pts)) if pts else 8000.0
        sx, sy = max(xs) + GAP, (min(b[1] for b in plan_boxes) if plan_boxes else 0.0) - GAP - (levels[-1][0] + levels[-1][1] + 3000)
        top = levels[-1][0] + levels[-1][1]
        for i, (z, hgt) in enumerate(levels):
            poly("_FloorInSection", rect(sx, sy + z, sx + depth, sy + z + hgt), name=FLOOR_NAMES[i] if i < len(FLOOR_NAMES) else f"FLOOR {i}")
        poly("_Section", rect(sx - 2000, sy - 1500, sx + depth + 2000, sy + top + 1500), name="SECTION", h=0.35)
        msp.add_lwpolyline([((sx - 1500) * M, sy * M), ((sx + depth + 1500) * M, sy * M)], dxfattribs={"layer": "_GroundLevel"})
        counts["_GroundLevel"] += 1
        plan_boxes.append((sx - 2000, sy - 1500, sx + depth + 2000, sy + top + 1500))
    if plan_boxes:  # the building: a logical group around its floor plans and section
        poly("_Building", rect(min(b[0] for b in plan_boxes) - 1000, min(b[1] for b in plan_boxes) - 1000,
                               max(b[2] for b in plan_boxes) + 1000, max(b[3] for b in plan_boxes) + 1000), name="A", h=0.5)
    doc.saveas(path)
    return {"layers": {k: v for k, v in counts.items() if v}, "units": "m", "standard": "PreDCR (K-SMART AutoDCR), Kerala",
            "note": "Open in AutoCAD with PreDCR and run 'Verify the Current Drawing' before uploading; PreDCR adds margins and the "
                    "dimension reference circle."}
