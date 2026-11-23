"""DXF (and optional DWG) export with ezdxf.

Model space holds true-scale geometry in metres ($INSUNITS = 6, the common
practice in Kerala permit drawings) or millimetres ($INSUNITS = 4). The ground
floor is drawn at its real coordinates; upper floors and the site plan are
offset along +X; the front elevation and Section A-A sit above them. Paper space carries an A3 permit sheet (plan 1:100, site plan
1:200, title / applicant / joinery / area tables, signature boxes) and one
sheet per floor.

Geometry is built in millimetres and scaled once; DIMENSION entities are added
after scaling so they measure real drawing units.
"""
from __future__ import annotations

import math
import shutil
import tempfile
from pathlib import Path

import ezdxf
from ezdxf.enums import TextEntityAlignment
from ezdxf.math import Matrix44
from shapely.geometry import LineString
from shapely.ops import nearest_points

from app.export.sheet_data import declutter, sheet_content, sheet_layout, wrap
from app.geometry import core
from app.geometry.elevation import WIND_DEG, roof_plan, vertical_drawings
from app.geometry.units import format_length
from app.geometry.derive import derive_model
from app.jurisdictions import get_pack
from app.model.schema import BuildingModel

LAYERS = {
    # name: (ACI colour, lineweight in 1/100 mm, linetype, description)
    "L-PLOT": (1, 50, "CONTINUOUS", "Plot boundary"),
    "L-SETBACK": (6, 18, "DASHED", "Building line from entered setbacks"),
    "L-SITE": (7, 35, "CONTINUOUS", "Site plan"),
    "L-ROAD": (8, 25, "CONTINUOUS", "Roads (as entered by the user, not a verified survey)"),
    "L-ACCESS": (3, 35, "CONTINUOUS", "Gates and driveways"),
    "L-SERVICE": (5, 35, "CONTINUOUS", "Well, septic tank, soak pit, rainwater pit (proposed positions)"),
    "L-TREE": (3, 18, "CONTINUOUS", "Trees (canopy and trunk, indicative)"),
    "P-DRAN": (1, 35, "CONTINUOUS", "Drainage / sewerage line (route to confirm on site)"),
    "P-STRM": (5, 25, "DASHED", "Rainwater pipe from the roof downpipes"),
    "E-POWR": (3, 25, "DASHDOT", "Electric line from the road (supply point to confirm with the electricity board)"),
    "A-ROOF": (4, 18, "DASHED", "Roof outline, ridge, hips and slope arrows (indicative roof)"),
    "A-WALL": (7, 50, "CONTINUOUS", "Wall outlines"),
    "A-WALL-PATT": (8, 13, "CONTINUOUS", "Wall hatch"),
    "A-WALL-CNTR": (9, 9, "CENTER", "Wall centrelines"),
    "A-OPEN-EDGE": (8, 25, "CONTINUOUS", "Edges of open (unwalled) areas"),
    "A-DOOR": (3, 25, "CONTINUOUS", "Doors and swings"),
    "A-GLAZ": (4, 25, "CONTINUOUS", "Windows and ventilators"),
    "A-STRS": (5, 18, "CONTINUOUS", "Stairs"),
    "A-SANR": (6, 18, "CONTINUOUS", "Sanitary fixtures: WC, wash basin, sink (location only)"),
    "A-COLS": (2, 35, "CONTINUOUS", "Column placeholders (not structural design)"),
    "A-AREA": (9, 9, "CONTINUOUS", "Room clear-area boundaries"),
    "A-AREA-IDEN": (7, 18, "CONTINUOUS", "Room names, sizes and areas"),
    "A-DIMS": (2, 18, "CONTINUOUS", "Dimensions"),
    "A-ANNO-TEXT": (7, 18, "CONTINUOUS", "Annotations"),
    "A-ANNO-SYMB": (7, 25, "CONTINUOUS", "North arrow and symbols"),
    "A-ANNO-TTLB": (7, 35, "CONTINUOUS", "Title block and sheet border"),
    "A-ELEV": (7, 35, "CONTINUOUS", "Front elevation"),
    "A-SECT": (7, 50, "CONTINUOUS", "Section A-A (cut elements)"),
    "A-SECT-PATT": (8, 13, "CONTINUOUS", "Section fill"),
    "A-SECT-LINE": (1, 25, "CENTER", "Section cut line on plan"),
    "A-VPORT": (8, 9, "CONTINUOUS", "Viewport frames (not plotted)"),
}
SHEETS = [("A3", 420.0, 297.0), ("A2", 594.0, 420.0), ("A1", 841.0, 594.0)]
SCALES = [50, 75, 100, 125, 150, 200, 250, 300, 400, 500]
TB_W = 95.0  # title column width on paper, mm


class ExportUnavailable(RuntimeError):
    pass


def _setup(doc, k: float):
    metres = k != 1.0
    doc.units = 6 if metres else 4
    doc.header["$INSUNITS"] = 6 if metres else 4
    doc.header["$MEASUREMENT"] = 1
    doc.header["$LUNITS"] = 2
    for name, (color, lw, lt, desc) in LAYERS.items():
        if lt not in doc.linetypes:
            lt = "CONTINUOUS"
        layer = doc.layers.add(name, color=color, linetype=lt)
        layer.dxf.lineweight = lw
        layer.description = desc
    doc.layers.get("A-VPORT").dxf.plot = 0
    ds = doc.dimstyles.new("KBP-ARCH")
    ds.dxf.dimtxt = 180 * k
    ds.dxf.dimasz = 120 * k
    ds.dxf.dimtsz = 90 * k  # architectural ticks
    ds.dxf.dimexe = 100 * k
    ds.dxf.dimexo = 80 * k
    ds.dxf.dimgap = 50 * k
    ds.dxf.dimdec = 2 if metres else 0
    ds.dxf.dimzin = 1 if metres else 0  # metres: suppress the leading zero (".24"), as in local drawings
    ds.dxf.dimlunit = 2
    ds.dxf.dimtad = 1
    ds.dxf.dimclrd = 2
    ds.dxf.dimclre = 2
    ds.dxf.dimclrt = 2
    ds.dxf.dimtih = 0
    ds.dxf.dimtoh = 0
    if "Standard" in doc.styles:
        doc.styles.get("Standard").dxf.font = "arial.ttf"


def _poly(sp, pts, layer, closed=True, dx=0.0):
    return sp.add_lwpolyline([(x + dx, y) for x, y in pts], close=closed, dxfattribs={"layer": layer})


def _text(sp, text, pos, height, layer, align=TextEntityAlignment.MIDDLE_CENTER, rotation=0.0, dx=0.0):
    t = sp.add_text(text, height=height, dxfattribs={"layer": layer, "rotation": rotation})
    t.set_placement((pos[0] + dx, pos[1]), align=align)
    return t


def _vertical(msp, d: dict, ox: float, oy: float, dims: list, layer: str, units: str):
    """Elevation / section primitives: drawing (h, z) lands at model (h + ox, z + oy)."""
    def q(h, z):
        return (h + ox, z + oy)
    for r in d["rects"]:
        pts = [q(r["h0"], r["z0"]), q(r["h1"], r["z0"]), q(r["h1"], r["z1"]), q(r["h0"], r["z1"])]
        k = r["kind"]
        if k in ("cut-wall", "slab-cut", "parapet-cut", "plinth-fill"):
            hatch = msp.add_hatch(color=8 if k == "plinth-fill" else 250, dxfattribs={"layer": "A-SECT-PATT"})
            hatch.paths.add_polyline_path(pts, is_closed=True)
        lay = "L-SETBACK" if k == "foundation-zone" else ("A-GLAZ" if k in ("window", "ventilator") else
                                                          "A-DOOR" if k == "door" else layer)
        _poly(msp, pts, lay)
        if k in ("window", "ventilator"):
            mid = (r["h0"] + r["h1"]) / 2
            msp.add_line(q(mid, r["z0"]), q(mid, r["z1"]), dxfattribs={"layer": "A-GLAZ"})
    for pl in d["polys"]:
        _poly(msp, [q(*pt) for pt in pl["pts"]], layer, closed=pl.get("closed", True))
    for ln in d["lines"]:
        msp.add_line(q(*ln["a"]), q(*ln["b"]), dxfattribs={"layer": {"ground": layer, "level": "A-ANNO-SYMB"}.get(ln["kind"], "A-GLAZ")})
    for t in declutter(d["texts"]):
        _text(msp, t["text"], q(*t["at"]), t["size"], "A-ANNO-TEXT")
    for dm in d["dims"]:
        dims.append(({**dm, "p1": q(*dm["p1"]), "p2": q(*dm["p2"]), "kind": "vertical",
                      "text": format_length(dm["value"], units) if units == "ft-in" else None}, 0.0))


def _north_arrow(msp, at, angle_deg, size=1200.0):
    cx, cy = at
    a = math.radians(-angle_deg)  # north measured clockwise from sheet +Y

    def rot(x, y):
        return (cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a))

    msp.add_circle((cx, cy), size / 2, dxfattribs={"layer": "A-ANNO-SYMB"})
    tri = [rot(0, size / 2), rot(-size / 6, -size / 3), rot(0, -size / 6), rot(size / 6, -size / 3)]
    msp.add_lwpolyline(tri, close=True, dxfattribs={"layer": "A-ANNO-SYMB"})
    hatch = msp.add_hatch(color=7, dxfattribs={"layer": "A-ANNO-SYMB"})
    hatch.paths.add_polyline_path([tri[0], tri[1], tri[2]], is_closed=True)
    nx, ny = rot(0, size / 2 + 250)
    _text(msp, "N", (nx, ny), 250, "A-ANNO-SYMB")


def _floor_entities(msp, fd: dict, dx: float, dims: list):
    for rings in fd["wall_rings"]:
        for ring in rings:
            _poly(msp, ring[:-1], "A-WALL", dx=dx)
        hatch = msp.add_hatch(color=8, dxfattribs={"layer": "A-WALL-PATT"})
        hatch.set_pattern_fill("ANSI31", scale=20.0)
        hatch.paths.add_polyline_path([(x + dx, y) for x, y in rings[0][:-1]], is_closed=True, flags=1)
        for hole in rings[1:]:
            hatch.paths.add_polyline_path([(x + dx, y) for x, y in hole[:-1]], is_closed=True, flags=0)
    for w in fd["walls"]:
        msp.add_line((w["a"][0] + dx, w["a"][1]), (w["b"][0] + dx, w["b"][1]), dxfattribs={"layer": "A-WALL-CNTR"})
    for e in fd["open_edges"]:
        msp.add_line((e["a"][0] + dx, e["a"][1]), (e["b"][0] + dx, e["b"][1]), dxfattribs={"layer": "A-OPEN-EDGE"})
    for o in fd["openings"]:
        if "door" in o:
            d = o["door"]
            h = d["hinge"]
            msp.add_line((h[0] + dx, h[1]), (d["leaf_end"][0] + dx, d["leaf_end"][1]), dxfattribs={"layer": "A-DOOR"})
            a0, a1 = d["start_angle"], d["end_angle"]
            start, end = (a0, a1) if (a1 - a0) % 360 <= 180 else (a1, a0)
            msp.add_arc((h[0] + dx, h[1]), d["radius"], start, end, dxfattribs={"layer": "A-DOOR"})
        for gl in o.get("glass_lines", []):
            msp.add_line((gl[0][0] + dx, gl[0][1]), (gl[1][0] + dx, gl[1][1]), dxfattribs={"layer": "A-GLAZ"})
        if o.get("start") and o["kind"] != "opening":
            mx = (o["start"][0] + o["end"][0]) / 2
            my = (o["start"][1] + o["end"][1]) / 2
            nx, ny = o["inward"]
            off = (o.get("thickness", 230) / 2 + 220)
            _text(msp, o["tag"], (mx - nx * off, my - ny * off), 150, "A-DOOR" if o["kind"] == "door" else "A-GLAZ", dx=dx)
    from app.geometry.fixtures import floor_fixtures
    for fx in floor_fixtures(fd):
        x0, y0, x1, y1 = fx["box"]
        _poly(msp, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], "A-SANR", dx=dx)
        if fx["kind"] in ("wc", "basin"):
            msp.add_ellipse(((x0 + x1) / 2 + dx, (y0 + y1) / 2), major_axis=(max(x1 - x0, y1 - y0) * 0.32, 0) if x1 - x0 >= y1 - y0 else (0, max(x1 - x0, y1 - y0) * 0.32),
                            ratio=min(x1 - x0, y1 - y0) / max(x1 - x0, y1 - y0), dxfattribs={"layer": "A-SANR"})
        _text(msp, {"wc": "WC", "basin": "WB", "sink": "SINK"}[fx["kind"]], ((x0 + x1) / 2, (y0 + y1) / 2), 90, "A-SANR", dx=dx)
    for r in fd["rooms"]:
        if not r.get("valid"):
            continue
        for rings in r["clear_rings"]:
            _poly(msp, rings[0][:-1], "A-AREA", dx=dx)
        lx, ly = r["label_pos"]
        _text(msp, r["name"].upper(), (lx, ly + 230), 200, "A-AREA-IDEN", dx=dx)
        _text(msp, r["label"], (lx, ly), 150, "A-AREA-IDEN", dx=dx)
        _text(msp, r["area_label"], (lx, ly - 210), 130, "A-AREA-IDEN", dx=dx)
        if "stair" in r:
            s = r["stair"]
            for ln in s["tread_lines"] + s["gap_lines"]:
                msp.add_line((ln[0][0] + dx, ln[0][1]), (ln[1][0] + dx, ln[1][1]), dxfattribs={"layer": "A-STRS"})
            a = s["arrow"][0]
            msp.add_lwpolyline([(p[0] + dx, p[1]) for p in s["arrow"]], dxfattribs={"layer": "A-STRS"})
            _text(msp, "UP", (a[0], a[1] - 150), 120, "A-STRS", dx=dx)
    for c in fd["columns"]:
        x, y = c["position"]
        hx, hy = c["size_x"] / 2, c["size_y"] / 2
        _poly(msp, [(x - hx, y - hy), (x + hx, y - hy), (x + hx, y + hy), (x - hx, y + hy)], "A-COLS", dx=dx)
    for a in fd["annotations"]:
        _text(msp, a["text"], a["position"], a["height"], "A-ANNO-TEXT", align=TextEntityAlignment.LEFT, dx=dx)
    for dm in fd["dimensions"]:
        dims.append((dm, dx))


def _site_plan(msp, model: BuildingModel, derived: dict, dx: float, dims: list):
    plot = derived["plot"]["boundary"]
    if len(plot) < 3:
        return
    _poly(msp, plot, "L-PLOT", dx=dx)
    fd = derived["floors"][0]
    for rings in fd["footprint_rings"]:
        _poly(msp, rings[0][:-1], "L-SITE", dx=dx)
    outer = fd["_shapes"]["outer"]
    xy = core.normalize_ccw(plot)
    for i in range(len(xy)):
        a, b = core.edge(xy, i)
        L = core.edge_length(a, b)
        ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        dims.append(({"p1": a, "p2": b, "dir": (uy, -ux), "distance": 900, "value": L, "text": f"{L / 1000:.2f}", "kind": "site"}, dx))
        if outer is not None and not outer.is_empty:
            p, q = nearest_points(outer, LineString([a, b]))
            dist = p.distance(q)
            if dist > 1:
                dims.append(({"p1": (p.x, p.y), "p2": (q.x, q.y), "dir": (0.0, 0.0), "distance": 0, "value": dist,
                              "text": f"{dist / 1000:.2f}", "kind": "setback"}, dx))
    xs, ys = [p[0] for p in plot], [p[1] for p in plot]
    minx, miny, maxx, maxy = min(xs), min(ys), max(xs), max(ys)
    mid = {"S": ((minx + maxx) / 2, miny - 2200), "N": ((minx + maxx) / 2, maxy + 2200),
           "W": (minx - 2200, (miny + maxy) / 2), "E": (maxx + 2200, (miny + maxy) / 2)}
    road_sides = set()
    for rd in derived["site"]["roads"]:
        road_sides.add(rd["side"])
        if not rd.get("polygon"):
            continue
        _poly(msp, rd["polygon"], "L-ROAD", dx=dx)
        (lx, ly) = rd["label_pos"]
        _text(msp, rd["label"], (lx, ly), 300, "L-ROAD", rotation=rd["label_angle"], dx=dx)
    for ap in derived["site"]["access_points"]:
        msp.add_line((ap["a"][0] + dx, ap["a"][1]), (ap["b"][0] + dx, ap["b"][1]), dxfattribs={"layer": "L-ACCESS", "lineweight": 70})
        mx, my = (ap["a"][0] + ap["b"][0]) / 2, (ap["a"][1] + ap["b"][1]) / 2
        _text(msp, ap["kind"].upper(), (mx, my), 200, "L-ACCESS", dx=dx)
    works = derived["site"].get("works", {}).get("parking", {})
    if works.get("gate") and not derived["site"]["access_points"]:  # the gate the drive needs (proposed)
        (ax, ay), (bx, by) = works["gate"]
        msp.add_line((ax + dx, ay), (bx + dx, by), dxfattribs={"layer": "L-ACCESS", "lineweight": 70})
        _text(msp, "GATE (PROPOSED)", ((ax + bx) / 2, (ay + by) / 2), 200, "L-ACCESS", dx=dx)
    for key in ("driveway", "walkway"):
        if works.get(key):
            _poly(msp, works[key]["polygon"], "L-ACCESS", dx=dx)
    for t in derived["site"].get("trees", []):
        (tx, ty) = t["center"]
        msp.add_circle((tx + dx, ty), t["canopy"] * (0.55 if t["kind"] == "coconut" else 0.8), dxfattribs={"layer": "L-TREE"})
        msp.add_circle((tx + dx, ty), 150, dxfattribs={"layer": "L-TREE"})
    for sv in derived["site"].get("services", {}).get("items", []):
        cx, cy = sv["center"]
        if sv["round"]:
            msp.add_circle((cx + dx, cy), sv["size_x"] / 2, dxfattribs={"layer": "L-SERVICE"})
        else:
            _poly(msp, sv["polygon"], "L-SERVICE", dx=dx)
        _text(msp, sv["label"], (cx, cy - max(sv["size_x"], sv["size_y"]) / 2 - 300), 180, "L-SERVICE", dx=dx)
    layer_of = {"drain": "P-DRAN", "rain": "P-STRM", "electric": "E-POWR"}
    lines = derived["site"].get("service_lines", [])
    for ln in lines:
        _poly(msp, ln["pts"], layer_of[ln["kind"]], closed=False, dx=dx)
    # legend on the side away from the road: a sample of each line with its name
    ly = maxy + 3200 if model.plot.road_side != "N" else miny - 3200
    for k, ln in enumerate({ln["kind"]: ln for ln in lines}.values()):
        y = ly + (k * 500 if model.plot.road_side != "N" else -k * 500)
        _poly(msp, [(minx, y), (minx + 1500, y)], layer_of[ln["kind"]], closed=False, dx=dx)
        _text(msp, ln["label"], (minx + 1800, y), 180, layer_of[ln["kind"]], align=TextEntityAlignment.MIDDLE_LEFT, dx=dx)
    for side, label in model.plot.neighbours.items():
        if side in mid and side not in road_sides and label:
            _text(msp, label.upper(), mid[side], 220, "L-SITE", rotation=90 if side in ("W", "E") else 0, dx=dx)
    if outer is not None:
        c = outer.centroid
        _text(msp, "PROPOSED BUILDING", (c.x, c.y), 250, "L-SITE", dx=dx)
        roof = roof_plan(model, derived)
        for ring in roof.get("outlines", []):
            _poly(msp, list(ring), "A-ROOF", dx=dx)
        for a, b in roof.get("lines", []):
            msp.add_line((a[0] + dx, a[1]), (b[0] + dx, b[1]), dxfattribs={"layer": "A-ROOF", "linetype": "CONTINUOUS"})
        for a, b in roof.get("arrows", []):
            _arrow(msp, (a[0] + dx, a[1]), (b[0] + dx, b[1]), "A-ROOF")
        if roof:
            _text(msp, roof["note"], (c.x, c.y - 450), 160, "A-ROOF", dx=dx)
    from app.geometry.site_works import level_marks
    for text, at in level_marks(model.plot):
        _text(msp, text, at, 180, "L-SITE", dx=dx)
    _north_arrow(msp, (maxx + dx - 800, maxy - 800), model.plot.north_angle_deg)
    if model.plot.wind_from:
        a = math.radians(model.plot.north_angle_deg + WIND_DEG[model.plot.wind_from] + 180)
        cx, cy, r = maxx + dx - 800, maxy - 2700, 700
        _arrow(msp, (cx - math.sin(a) * r, cy - math.cos(a) * r), (cx + math.sin(a) * r, cy + math.cos(a) * r), "A-ANNO-SYMB", 300)
        _text(msp, f"WIND FROM {model.plot.wind_from}", (cx, cy - r - 300), 200, "A-ANNO-SYMB")


def _arrow(msp, a, b, layer, head=200.0):
    msp.add_line(a, b, dxfattribs={"layer": layer, "linetype": "CONTINUOUS"})
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    tri = [b, (b[0] - head * math.cos(ang - 0.4), b[1] - head * math.sin(ang - 0.4)), (b[0] - head * math.cos(ang + 0.4), b[1] - head * math.sin(ang + 0.4))]
    msp.add_hatch(color=7, dxfattribs={"layer": layer}).paths.add_polyline_path(tri, is_closed=True)


def _add_dims(msp, dims: list, k: float, units: str):
    for dm, dx in dims:
        p1 = ((dm["p1"][0] + dx) * k, dm["p1"][1] * k)
        p2 = ((dm["p2"][0] + dx) * k, dm["p2"][1] * k)
        L = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if L <= 0:
            continue
        ux, uy = (p2[0] - p1[0]) / L, (p2[1] - p1[1]) / L
        signed = (dm["dir"][0] * -uy + dm["dir"][1] * ux) * dm["distance"] * k
        # site-plan dimensions are read at 1:200, so they get larger text
        override = {"dimscale": 2.0} if dm.get("kind") in ("site", "setback") else None
        dim = msp.add_aligned_dim(p1=p1, p2=p2, distance=signed, dimstyle="KBP-ARCH", override=override,
                                  dxfattribs={"layer": "A-DIMS"})
        if units == "ft-in" and dm.get("kind") not in ("site", "setback"):
            dim.dimension.dxf.text = dm["text"]
        dim.render()


def _table(psp, x, y, widths, rows, h=4.6, size=2.0, header=True):
    """Draw a ruled table on paper; returns the y below it."""
    total = sum(widths)
    for i, row in enumerate(rows):
        psp.add_lwpolyline([(x, y), (x + total, y), (x + total, y - h), (x, y - h)], close=True, dxfattribs={"layer": "A-ANNO-TTLB"})
        cx = x
        for w, cell in zip(widths, row):
            psp.add_line((cx, y), (cx, y - h), dxfattribs={"layer": "A-ANNO-TTLB"})
            t = psp.add_text(str(cell), height=size, dxfattribs={"layer": "A-ANNO-TTLB"})
            t.set_placement((cx + 1.2, y - h / 2), align=TextEntityAlignment.MIDDLE_LEFT)
            cx += w
        y -= h
    return y


def _permit_column(psp, model, content, sw, sh, sheet_no, total, sheet_name):
    m = 10.0
    psp.add_lwpolyline([(m, m), (sw - m, m), (sw - m, sh - m), (m, sh - m)], close=True, dxfattribs={"layer": "A-ANNO-TTLB"})
    x0 = sw - m - TB_W
    psp.add_line((x0, m), (x0, sh - m), dxfattribs={"layer": "A-ANNO-TTLB"})
    x = x0 + 3
    y = sh - m - 6

    def line(text, size=2.2):
        nonlocal y
        t = psp.add_text(text, height=size, dxfattribs={"layer": "A-ANNO-TTLB"})
        t.set_placement((x, y), align=TextEntityAlignment.LEFT)
        y -= size * 1.75

    def rule():
        nonlocal y
        y -= 1
        psp.add_line((x0, y), (sw - m, y), dxfattribs={"layer": "A-ANNO-TTLB"})
        y -= 4

    line("TITLE", 2.0)
    for ln in wrap(content["title"], 46):
        line(ln, 2.2)
    rule()
    line("APPLICANT", 2.6)
    for ln in content["applicant"] or ["(applicant not entered)"]:
        line(ln, 2.2)
    rule()
    line("JOINERY DETAILS", 2.6)
    y = _table(psp, x, y + 1, [12, 38, 26, 10], [("MARK", "TYPE", "SIZE (W x H)", "NOS")] +
               [(a, b, c, str(d)) for a, b, c, d in content["joinery"]]) - 3
    rule()
    line("AREA DETAILS", 2.6)
    y = _table(psp, x, y + 1, [40, 23, 23], [("FLOOR", "BUILT-UP AREA", "FLOOR AREA")] + content["areas"]) - 3
    for s in content["summary"]:
        line(s, 2.2)
    rule()
    if content.get("specification"):
        line("SPECIFICATION", 2.6)
        for label, v in content["specification"]:
            for j, ln in enumerate(wrap(f"{label} : {v}", 54)):
                line(ln if j == 0 else "   " + ln, 1.9)
        rule()
    line("NOTES", 2.6)
    for i, n in enumerate(content["notes"], 1):
        for j, ln in enumerate(wrap(n, 54)):
            line((f"{i}. " if j == 0 else "   ") + ln, 1.9)
    # signature boxes and footer
    sig_top = m + 38
    psp.add_line((x0, sig_top), (sw - m, sig_top), dxfattribs={"layer": "A-ANNO-TTLB"})
    psp.add_line((x0 + TB_W / 2, sig_top), (x0 + TB_W / 2, m + 10), dxfattribs={"layer": "A-ANNO-TTLB"})
    psp.add_line((x0, m + 10), (sw - m, m + 10), dxfattribs={"layer": "A-ANNO-TTLB"})
    for i, s in enumerate(content["signatures"][:2]):
        for j, ln in enumerate(wrap(s, 22)):
            _text(psp, ln, (x0 + TB_W / 4 + i * TB_W / 2, m + 15 - j * 3), 1.8, "A-ANNO-TTLB")
        who = (content.get("signature_names") or ["", ""])[i]
        for j, ln in enumerate(wrap(who, 26)[:2]):
            _text(psp, ln, (x0 + TB_W / 4 + i * TB_W / 2, m + 22 - j * 2.6), 1.6, "A-ANNO-TTLB")
    _text(psp, f"SHEET : {sheet_no} OF {total}", (x0 + 3, m + 5), 2.2, "A-ANNO-TTLB", align=TextEntityAlignment.MIDDLE_LEFT)
    _text(psp, f"SHEET SIZE : {sheet_name}", (sw - m - 3, m + 5), 2.2, "A-ANNO-TTLB", align=TextEntityAlignment.MIDDLE_RIGHT)


def _fit_scale(ext_w, ext_h, avail_w, avail_h, preferred):
    for sc in [preferred] + [s for s in SCALES if s > preferred]:
        if ext_w / sc <= avail_w and ext_h / sc <= avail_h:
            return sc
    return SCALES[-1]


CAD_VERSIONS = {"R2000": "AutoCAD 2000-2003", "R2004": "AutoCAD 2004-2006", "R2007": "AutoCAD 2007-2009",
                "R2010": "AutoCAD 2010-2012", "R2013": "AutoCAD 2013-2017", "R2018": "AutoCAD 2018 and later"}


def export_dxf(model: BuildingModel, path: Path, units: str | None = None, version: str = "R2000", paper: str = "A3") -> dict:
    """``version`` is the DXF release; R2000 opens in AutoCAD 2000 and every later release (including 2007)."""
    if version not in CAD_VERSIONS:
        raise ValueError(f"Unsupported CAD version {version}")
    pack = get_pack(model.plot.jurisdiction) or get_pack("IN-KL")
    units = units or pack.defaults.get("dxf_units", "m")
    k = 0.001 if units == "m" else 1.0
    derived = derive_model(model)
    content = sheet_content(model, derived)
    disp = model.project.display_units
    doc = ezdxf.new(version, setup=True)
    _setup(doc, k)
    msp = doc.modelspace()
    plot = derived["plot"]["boundary"]
    if plot:
        xs, ys = [p[0] for p in plot], [p[1] for p in plot]
        pminx, pminy, pmaxx, pmaxy = min(xs), min(ys), max(xs), max(ys)
    else:
        pminx = pminy = 0.0
        pmaxx = pmaxy = 10000.0
    gap = 20000.0  # keeps neighbouring drawings out of each other's viewports
    step = (pmaxx - pminx) + gap
    dims: list = []
    offsets = []
    for i, fd in enumerate(derived["floors"]):
        dx = i * step
        offsets.append(dx)
        if plot:
            _poly(msp, plot, "L-PLOT", dx=dx)
        _floor_entities(msp, fd, dx, dims)
        _north_arrow(msp, (pmaxx + dx - 800, pmaxy - 800), model.plot.north_angle_deg)
    sb = model.plot.setbacks
    if plot and model.plot.road_side and len(plot) == 4 and all(getattr(sb, s) is not None for s in ("front", "rear", "left", "right")):
        rel = {"S": ("front", "rear", "left", "right"), "N": ("rear", "front", "right", "left"),
               "W": ("right", "left", "front", "rear"), "E": ("left", "right", "rear", "front")}[model.plot.road_side]
        s_, n_, w_, e_ = (getattr(sb, s) for s in rel)
        _poly(msp, [(pminx + w_, pminy + s_), (pmaxx - e_, pminy + s_), (pmaxx - e_, pmaxy - n_), (pminx + w_, pmaxy - n_)], "L-SETBACK")
    site_dx = len(derived["floors"]) * step
    _site_plan(msp, model, derived, site_dx, dims)
    vert = vertical_drawings(model, derived)
    vy = pmaxy + gap  # bottom of the elevation/section row
    vorigin = {}
    for j, key in enumerate(("elevation", "section")):
        b = vert[key]["bounds"]
        if b:
            ox, oy = pminx + j * step - b[0], vy - b[1]
            vorigin[key] = (ox + (b[0] + b[2]) / 2, oy + (b[1] + b[3]) / 2)
            _vertical(msp, vert[key], ox, oy, dims, "A-ELEV" if key == "elevation" else "A-SECT", disp)
    if vert["section_cut"]:
        (ax, ay), (bx, by) = vert["section_cut"]
        msp.add_line((ax, ay), (bx, by), dxfattribs={"layer": "A-SECT-LINE"})
        for px, py in ((ax, ay), (bx, by)):
            _text(msp, "A", (px, py), 350, "A-SECT-LINE")

    if k != 1.0:
        scale = Matrix44.scale(k, k, k)
        for e in list(msp):
            e.transform(scale)
    _add_dims(msp, dims, k, disp)

    # ---- paper space: A3 permit sheet + one sheet per floor
    total = 1 + len(derived["floors"])
    from app.export.pdf_export import PAPER
    sw, sh = PAPER[paper]
    draw_w = sw - 20 - TB_W
    lay = doc.layouts.new(f"{paper} PERMIT SHEET")
    lay.page_setup(size=(sw, sh), margins=(0, 0, 0, 0), units="mm")
    # the plan viewport frames the building (plus its dimension chains); the site plan frames the plot
    outer = derived["floors"][0]["_shapes"]["outer"]
    bminx, bminy, bmaxx, bmaxy = outer.bounds if outer is not None and not outer.is_empty else (pminx, pminy, pmaxx, pmaxy)
    plan_ext = ((bmaxx - bminx) + 4500, (bmaxy - bminy) + 4500)
    site_ext = ((pmaxx - pminx) + 7000, (pmaxy - pminy) + 9000)
    ext = lambda bb: (bb[2] - bb[0] + 2500, bb[3] - bb[1] + 800) if bb else None  # noqa: E731
    boxes = sheet_layout(draw_w - 4, sh - 24, plan_ext, site_ext, ext(vert["elevation"]["bounds"]),
                         ext(vert["section"]["bounds"]), content["plan_scale"], content["site_scale"])
    psc, ssc = boxes["plan"]["scale"], boxes["site"]["scale"]
    views = [("plan", ((bminx + bmaxx) / 2 + offsets[0] - 600, (bminy + bmaxy) / 2 - 600), f"{derived['floors'][0]['name'].upper()} PLAN"),
             ("site", ((pminx + pmaxx) / 2 + site_dx, (pminy + pmaxy) / 2 - 1500), "SITE PLAN")]
    views += [(key, vorigin[key], title) for key, title in (("elevation", "FRONT ELEVATION"), ("section", "SECTION A-A"))
              if key in boxes and key in vorigin]
    for key, (cx, cy), label in views:
        bx, by, bw, bh = boxes[key]["box"]
        scale_ = boxes[key]["scale"]
        vcx, vcy = 12 + bx + bw / 2, 12 + by + 14 + (bh - 14) / 2
        vp = lay.add_viewport(center=(vcx, vcy), size=(bw, bh - 14),
                              view_center_point=(cx * k, cy * k), view_height=(bh - 14) * scale_ * k)
        vp.dxf.layer = "A-VPORT"
        _text(lay, label, (vcx, 12 + by + 8), 3.5, "A-ANNO-TTLB")
        _text(lay, f"SCALE 1:{scale_}", (vcx, 12 + by + 3), 2.5, "A-ANNO-TTLB")
    from app.export.pdf_export import scale_note
    scales = {"PLAN": psc, "SITE PLAN": ssc}
    if "elevation" in boxes:
        scales["ELEVATION AND SECTION"] = boxes["elevation"]["scale"]
    content = {**content, "notes": scale_note(content["notes"], scales) + vert["notes"]}
    _permit_column(lay, model, content, sw, sh, 1, total, paper)
    for i, fd in enumerate(derived["floors"]):
        sc = _fit_scale(plan_ext[0] + 3000, plan_ext[1] + 3000, draw_w - 10, sh - 30, content["plan_scale"])
        fl = doc.layouts.new(f"{i + 2:02d} {fd['name']}"[:31])
        fl.page_setup(size=(sw, sh), margins=(0, 0, 0, 0), units="mm")
        vp = fl.add_viewport(center=(10 + draw_w / 2, sh / 2), size=(draw_w - 10, sh - 30),
                             view_center_point=(((pminx + pmaxx) / 2 + offsets[i]) * k, ((pminy + pmaxy) / 2 - 1000) * k),
                             view_height=(sh - 30) * sc * k)
        vp.dxf.layer = "A-VPORT"
        _text(fl, f"{fd['name'].upper()} PLAN - SCALE 1:{sc}", (10 + draw_w / 2, 16), 3.5, "A-ANNO-TTLB")
        _permit_column(fl, model, content, sw, sh, i + 2, total, paper)
    doc.set_modelspace_vport(height=((pmaxy - pminy) + gap + 8000) * k, center=((pminx + pmaxx) / 2 * k, (pminy + pmaxy) / 2 * k))
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(path)
    return {"path": str(path), "layers": list(LAYERS), "floors": len(derived["floors"]), "units": units, "version": version,
            "permit_sheet": {"plan_scale": psc, "site_scale": ssc, "views": [v[0] for v in views]}}


def dwg_available() -> bool:
    try:
        from ezdxf.addons import odafc
        return odafc.is_installed()
    except Exception:
        return False


def export_dwg(model: BuildingModel, path: Path, units: str | None = None, version: str = "R2000") -> dict:
    """DWG (AutoCAD 2000 format) via the free ODA File Converter, when installed."""
    if not dwg_available():
        raise ExportUnavailable("DWG export needs the ODA File Converter on the server (free only for non-commercial use - "
                                "check its licence). Easiest: download the DXF (AutoCAD 2000 format), open it in AutoCAD and use "
                                "Save As > DWG in the release you need.")
    from ezdxf.addons import odafc
    with tempfile.TemporaryDirectory() as tmp:
        dxf = Path(tmp) / (path.stem + ".dxf")
        info = export_dxf(model, dxf, units, version)
        out = Path(tmp) / (path.stem + ".dwg")
        odafc.convert(str(dxf), str(out), version=version, replace=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(out, path)
    info["path"] = str(path)
    return info


def verify_dxf(path: Path) -> dict:
    """Re-open an exported DXF and summarise what it contains."""
    doc = ezdxf.readfile(path)
    auditor = doc.audit()
    msp = doc.modelspace()
    by_layer: dict[str, int] = {}
    by_type: dict[str, int] = {}
    for e in msp:
        by_layer[e.dxf.layer] = by_layer.get(e.dxf.layer, 0) + 1
        by_type[e.dxftype()] = by_type.get(e.dxftype(), 0) + 1
    from ezdxf import bbox
    ext = bbox.extents(msp, fast=True)
    return {
        "dxfversion": doc.dxfversion, "insunits": doc.header.get("$INSUNITS"),
        "errors": len(auditor.errors), "fixes": len(auditor.fixes),
        "entities_by_layer": by_layer, "entities_by_type": by_type,
        "layouts": [lay.name for lay in doc.layouts],
        "extents": [list(ext.extmin)[:2], list(ext.extmax)[:2]] if ext.has_data else None,
    }


def export_svg(model: BuildingModel, path: Path, paper: str = "A3") -> dict:
    """The permit sheet as an SVG picture (black on white), drawn from the same DXF, for web pages, WhatsApp or printing."""
    import tempfile
    from ezdxf.addons.drawing import Frontend, RenderContext, config, layout, svg
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "sheet.dxf"
        export_dxf(model, src, "mm", paper=paper)
        doc = ezdxf.readfile(src)
    backend = svg.SVGBackend()
    cfg = config.Configuration(background_policy=config.BackgroundPolicy.WHITE, color_policy=config.ColorPolicy.BLACK)
    Frontend(RenderContext(doc), backend, config=cfg).draw_layout(doc.modelspace())
    w, h = {"A1": (841, 594), "A2": (594, 420), "A3": (420, 297), "A4": (297, 210)}.get(paper, (420, 297))  # landscape sheet
    page = layout.Page(w, h, layout.Units.mm, margins=layout.Margins.all(10))
    path.write_text(backend.get_string(page, settings=layout.Settings(fit_page=True)), encoding="utf-8")
    return {"media": "image/svg+xml"}
