"""Front elevation and Section A-A derived from the building model.

Both are 2D drawings in a vertical plane: ``h`` runs horizontally (mm), ``z`` is
height above ground (mm). They show what the model contains - wall and storey
heights, openings with sills and heads, slabs and an indicative roof - and
nothing more: foundations, reinforcement and structural members are NOT
designed; the section marks the foundation zone "as per structural design".
"""
from __future__ import annotations

import math
from typing import Optional

from app.model.schema import OPEN_ROOM_TYPES, BuildingModel, RoomType

SLAB = 150.0
FOUND_DEPTH = 1200.0  # only the extent of the "foundation as per structural design" note box


PILLAR, BEAM = 230.0, 300.0  # pillar width and beam depth of an open front bay (mm)


def slab_of(model: BuildingModel) -> float:
    """Roof / floor slab thickness: the one the user set, else the drafting default."""
    return model.building.roof.slab_thickness or SLAB


def _level_marks(levels: list[tuple[float, str]], x: float) -> tuple[list[dict], list[dict]]:
    """Level marks (+0.45 FFL ...) to the left of a section: a short line at each level and its value in metres."""
    lines, texts = [], []
    for z, label in levels:
        lines.append({"kind": "level", "a": (x, z), "b": (x + 900, z)})
        texts.append({"text": f"{'+' if z > 0 else '±'}{z / 1000:.2f} {label}".strip(), "at": (x + 450, z + 110), "size": 110})
    return lines, texts


def _view(road: Optional[str]):
    """Projection for an observer standing on the road looking at the house.
    Returns (h(x,y), depth(x,y), view direction into the house)."""
    road = road or "S"
    if road == "S":
        return (lambda x, y: x), (lambda x, y: y), (0.0, 1.0)
    if road == "N":
        return (lambda x, y: -x), (lambda x, y: -y), (0.0, -1.0)
    if road == "W":
        return (lambda x, y: -y), (lambda x, y: x), (1.0, 0.0)
    return (lambda x, y: y), (lambda x, y: -x), (-1.0, 0.0)  # E


def _level_dims(zs: list[float], x: float, min_gap: float = 400.0) -> list[dict]:
    """Vertical level dimensions; levels closer than ``min_gap`` to the previous one are merged so labels do not overlap."""
    kept = [zs[0]]
    for z in sorted(zs[1:]):
        if z - kept[-1] >= min_gap:
            kept.append(z)
        elif z == max(zs):
            kept[-1] = z  # always end at the top
    return [{"p1": (x, a), "p2": (x, b), "dir": (1.0, 0.0), "distance": 300, "value": b - a} for a, b in zip(kept, kept[1:])]


def _floor_levels(model: BuildingModel) -> list[tuple[float, float]]:
    """(floor level z, storey height) per floor, ground floor on the plinth."""
    out = []
    for i, f in enumerate(model.building.floors):
        z = model.building.plinth_height + (f.elevation if i else 0.0)
        out.append((z, f.floor_height))
    return out


def _roof_profile(model: BuildingModel, derived: dict, h_of, d_of) -> dict:
    """Indicative roof in view coordinates, consistent with the 3D preview."""
    rf = model.building.roof
    levels = _floor_levels(model)
    top_floor = derived["floors"][-1]
    z_top = levels[-1][0] + min(model.building.walls.height, levels[-1][1])
    pts = [p for rings in top_floor["footprint_rings"] for p in rings[0]]
    if not pts:
        return {"kind": rf.kind, "z_top": z_top}
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    o = rf.overhang
    x0, x1, y0, y1 = min(xs) - o, max(xs) + o, min(ys) - o, max(ys) + o
    along_x = (x1 - x0) >= (y1 - y0)
    half = ((y1 - y0) if along_x else (x1 - x0)) / 2
    rise = math.tan(math.radians(rf.pitch_deg)) * half
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    hs = [h_of(*c) for c in corners]
    ds = [d_of(*c) for c in corners]
    # ridge runs along x or y; in the view it is along h when it is perpendicular to the view direction
    ridge_along_h = abs(h_of(1, 0) - h_of(0, 0)) > 0.5 if along_x else abs(h_of(0, 1) - h_of(0, 0)) > 0.5
    tan = math.tan(math.radians(rf.pitch_deg))

    def height(x: float, y: float) -> float:
        """Roof surface above (x, y): eave level plus the slope times the distance to the nearest eave (the two long
        sides for a gable, all four for a hip). Outside the roof outline: nothing (None-like -1)."""
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            return -1.0
        d = min(y - y0, y1 - y) if along_x else min(x - x0, x1 - x)
        if rf.kind == "hip":
            d = min(d, min(x - x0, x1 - x) if along_x else min(y - y0, y1 - y))
        return z_top + tan * d

    return {"kind": rf.kind, "z_top": z_top, "rise": rise, "h": (min(hs), max(hs)), "d": (min(ds), max(ds)),
            "ridge_along_h": ridge_along_h, "half": half, "parapet": rf.parapet, "height": height, "box": (x0, y0, x1, y1)}


def front_elevation(model: BuildingModel, derived: dict) -> dict:
    slab = slab_of(model)
    h_of, d_of, view = _view(model.plot.road_side)
    levels = _floor_levels(model)
    lines, rects, texts, dims = [], [], [], []
    hmin = math.inf
    hmax = -math.inf
    for i, fd in enumerate(derived["floors"]):
        pts = [p for rings in fd["footprint_rings"] for p in rings[0]]
        if not pts:
            continue
        hs = [h_of(*p) for p in pts]
        a, b = min(hs), max(hs)
        hmin, hmax = min(hmin, a), max(hmax, b)
        z, H = levels[i]
        wall_h = min(model.building.walls.height, H)
        if i == 0:
            rects.append({"kind": "plinth", "h0": a, "z0": 0.0, "h1": b, "z1": z})
        # an open sit-out / porch at the front is an open bay (pillars, beam, the wall behind in shade), not a solid wall
        front = min(d_of(*p) for p in pts)
        bays = sorted((min(hs_), max(hs_)) for r in fd["rooms"] if r.get("valid") and RoomType(r["type"]) in OPEN_ROOM_TYPES
                      for hs_ in [[h_of(*q) for q in r["polygon"]]] if min(d_of(*q) for q in r["polygon"]) <= front + 300)
        x = a
        for b0, b1 in bays:
            if b0 > x + 1:
                rects.append({"kind": "wall", "h0": x, "z0": z, "h1": b0, "z1": z + wall_h})
            rects.append({"kind": "recess", "h0": b0, "z0": z, "h1": b1, "z1": z + wall_h - BEAM})
            for p0 in (b0, b1 - PILLAR):
                rects.append({"kind": "wall", "h0": p0, "z0": z, "h1": p0 + PILLAR, "z1": z + wall_h - BEAM})
            rects.append({"kind": "wall", "h0": b0, "z0": z + wall_h - BEAM, "h1": b1, "z1": z + wall_h})
            x = max(x, b1)
        if b > x + 1:
            rects.append({"kind": "wall", "h0": x, "z0": z, "h1": b, "z1": z + wall_h})
        rooms = {r["id"]: r for r in fd["rooms"]}
        for o in fd["openings"]:
            if not o.get("valid") or not o.get("inward") or o["kind"] == "opening":
                continue
            other = o.get("other_room")
            facing = (o["inward"][0] * view[0] + o["inward"][1] * view[1]) > 0.7
            exterior = other is None or (other in rooms and RoomType(rooms[other]["type"]) in OPEN_ROOM_TYPES)
            own_open = o["room_id"] in rooms and RoomType(rooms[o["room_id"]]["type"]) in OPEN_ROOM_TYPES
            if not (facing and (exterior or own_open)):
                continue
            h0, h1 = sorted((h_of(*o["start"]), h_of(*o["end"])))
            s = z + o["sill_height"]
            rects.append({"kind": o["kind"], "h0": h0, "z0": s, "h1": h1, "z1": min(s + o["height"], z + wall_h), "tag": o["tag"]})
    if not math.isfinite(hmin):
        return {"rects": [], "lines": [], "polys": [], "texts": [], "dims": [], "bounds": None}
    roof = _roof_profile(model, derived, h_of, d_of)
    polys = []
    z_top = roof["z_top"]
    # open terraces over lower floors (the floor above is smaller): their slab and parapet, as the 3D view and IFC show them
    from app.geometry.site_works import site_works
    for tr in site_works(model, derived["floors"])["roof"]["terraces"]:
        above = [d_of(*p) for rings in derived["floors"][tr["floor"] + 1]["footprint_rings"] for p in rings[0]]
        if not above or min(d_of(*p) for p in tr["rings"][0]) > min(above) - 100:
            continue  # a terrace behind or beside the floor above is hidden by it in this view
        zf, Hf = levels[tr["floor"]]
        zt = zf + min(model.building.walls.height, Hf)
        hs = [h_of(*p) for p in tr["rings"][0]]
        rects.append({"kind": "terrace", "h0": min(hs), "z0": zt, "h1": max(hs), "z1": zt + slab + 1000})  # slab + parapet, in front
    if roof["kind"] == "flat":
        top_hs = [h_of(*p) for rings in derived["floors"][-1]["footprint_rings"] for p in rings[0]] or [hmin, hmax]
        rects.append({"kind": "slab", "h0": min(top_hs), "z0": z_top, "h1": max(top_hs), "z1": z_top + slab})
        rects.append({"kind": "parapet", "h0": min(top_hs), "z0": z_top + slab, "h1": max(top_hs), "z1": z_top + slab + roof["parapet"]})
        z_roof = z_top + slab + roof["parapet"]
    else:
        h0, h1 = roof["h"]
        zr = z_top + roof["rise"]
        if roof["ridge_along_h"]:
            inset = roof["half"] if roof["kind"] == "hip" else 0.0
            polys.append({"kind": "roof", "pts": [(h0, z_top), (h1, z_top), (h1 - inset, zr), (h0 + inset, zr)]})
        else:
            mid = (h0 + h1) / 2
            polys.append({"kind": "roof", "pts": [(h0, z_top), (h1, z_top), (mid, zr)]})
        z_roof = zr
    lines.append({"kind": "ground", "a": (hmin - 1500, 0.0), "b": (hmax + 1500, 0.0)})
    # level dimensions on the right, as on hand-drawn permit sheets
    zs = [0.0] + [z for z, _ in levels] + [levels[-1][0] + min(model.building.walls.height, levels[-1][1])]
    zs += [z_roof] if z_roof > zs[-1] + 1 else []
    dims += _level_dims(zs, hmax + 800)
    texts.append({"text": "GL", "at": (hmin - 1300, 120.0), "size": 180})
    return {"rects": rects, "lines": lines, "polys": polys, "texts": texts, "dims": dims,
            "bounds": (hmin - 1500, -200.0, hmax + 1600, z_roof + 300)}


WAIST = 150.0  # waist slab under a flight, mm (drawn, not designed)


def _stair_profile(fd: dict, z: float, H: float, s_of, pos: float, vertical_cut: bool) -> list[dict]:
    """Each flight of a staircase the cut crosses, as open polylines in the section: the steps (rise = storey / risers,
    one more riser onto each landing, as in the 3D view), the waist slab under them, and the landings."""
    out = []
    for r in fd["rooms"]:
        st = r.get("stair")
        if not r.get("valid") or not st or not st.get("flights"):
            continue
        xs, ys = [p[0] for p in r["polygon"]], [p[1] for p in r["polygon"]]
        if not ((min(xs) < pos < max(xs)) if vertical_cut else (min(ys) < pos < max(ys))):
            continue
        flights = st["flights"]
        rise = H / max(sum(len(f) for f in flights), 2)
        n = 0
        for lines in flights:
            mids = [s_of((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in lines]
            n0 = n
            if len(mids) >= 2 and abs(mids[-1] - mids[0]) > 100:  # a flight seen end-on (across the cut) shows no profile
                pts = [(mids[0], z + n * rise)]
                for k in range(len(mids) - 1):
                    n += 1
                    pts += [(mids[k], z + n * rise), (mids[k + 1], z + n * rise)]
                out.append({"kind": "stair", "pts": pts, "closed": False})
                out.append({"kind": "stair", "pts": [(mids[0], z + n0 * rise - WAIST), (mids[-1], z + n * rise - WAIST)], "closed": False})
            else:
                n += max(len(mids) - 1, 0)
            n += 1  # the riser onto the landing (or the floor above)
        for ring in st.get("landings") or []:
            ss = [s_of(*q) for q in ring]
            if max(ss) - min(ss) > 100:
                zl = z + rise * (len(flights[0]))  # the first landing: after the first flight and its riser
                out.append({"kind": "stair", "pts": [(min(ss), zl), (max(ss), zl), (max(ss), zl - WAIST), (min(ss), zl - WAIST)], "closed": False})
    return out


def section_aa(model: BuildingModel, derived: dict) -> dict:
    """Vertical cut through the middle of the living room (or the building), front to back."""
    slab = slab_of(model)
    h_of, d_of, view = _view(model.plot.road_side)
    levels = _floor_levels(model)
    g = derived["floors"][0]
    rooms0 = [r for r in g["rooms"] if r.get("valid")]
    if not rooms0:
        return {"rects": [], "lines": [], "polys": [], "texts": [], "dims": [], "bounds": None, "cut": None}
    target = next((r for r in rooms0 if r["type"] == "living"), None) or max(rooms0, key=lambda r: r["clear_area"])
    cx, cy = target["label_pos"]
    road = model.plot.road_side or "S"
    vertical_cut = road in ("S", "N")  # the cut runs front-to-back
    allp = [p for rings in g["footprint_rings"] for p in rings[0]]
    if vertical_cut:
        cut = ((cx, min(p[1] for p in allp) - 1500), (cx, max(p[1] for p in allp) + 1500))
    else:
        cut = ((min(p[0] for p in allp) - 1500, cy), (max(p[0] for p in allp) + 1500, cy))
    s_of = d_of  # section horizontal axis: distance from the road side
    rects, lines, texts, dims, polys = [], [], [], [], []
    smin, smax = math.inf, -math.inf
    spans = []  # (lo, hi, top of walls) of each floor along the cut
    for i, fd in enumerate(derived["floors"]):
        z, H = levels[i]
        wall_h = min(model.building.walls.height, H - (slab if i < len(levels) - 1 else 0.0))
        fmin, fmax = math.inf, -math.inf
        cuts = []
        for w in fd["walls"]:
            (ax, ay), (bx, by) = w["a"], w["b"]
            if vertical_cut and abs(ay - by) < 1 and min(ax, bx) - 1 <= cx <= max(ax, bx) + 1:
                s = s_of(cx, ay)
            elif not vertical_cut and abs(ax - bx) < 1 and min(ay, by) - 1 <= cy <= max(ay, by) + 1:
                s = s_of(ax, cy)
            else:
                continue
            cuts.append((s, w))
        for s, w in cuts:
            t = w["thickness"]
            # an opening on this wall crossing the cut leaves a gap in the cut wall
            gap = None
            for o in fd["openings"]:
                if o.get("host_wall") != w["id"] or not o.get("start"):
                    continue
                (sx, sy), (ex, ey) = o["start"], o["end"]
                pos = cx if vertical_cut else cy
                lo, hi = (min(sx, ex), max(sx, ex)) if vertical_cut else (min(sy, ey), max(sy, ey))
                if lo <= pos <= hi:
                    gap = (o["sill_height"], o["sill_height"] + o["height"], o["kind"])
            segs = [(0.0, wall_h)] if gap is None else [(0.0, gap[0]), (min(gap[1], wall_h), wall_h)]
            for z0, z1 in segs:
                if z1 - z0 > 1:
                    rects.append({"kind": "cut-wall", "h0": s - t / 2, "z0": z + z0, "h1": s + t / 2, "z1": z + z1})
            if gap is not None and gap[2] in ("window", "ventilator"):
                lines.append({"kind": "glass", "a": (s, z + gap[0]), "b": (s, z + min(gap[1], wall_h))})
            smin, smax = min(smin, s - t / 2), max(smax, s + t / 2)
            fmin, fmax = min(fmin, s - t / 2), max(fmax, s + t / 2)
        # an open sit-out / porch the cut passes through has no wall at its open end: its floor and slab still run to
        # that end, with the edge beam the slab rests on
        for r in fd["rooms"]:
            if not math.isfinite(fmin) or not r.get("valid") or RoomType(r["type"]) not in OPEN_ROOM_TYPES:
                continue
            xs = [p[0] for p in r["polygon"]]
            ys = [p[1] for p in r["polygon"]]
            if not ((min(xs) < cx < max(xs)) if vertical_cut else (min(ys) < cy < max(ys))):
                continue
            ends = [s_of(cx, v) for v in (min(ys), max(ys))] if vertical_cut else [s_of(v, cy) for v in (min(xs), max(xs))]
            lo, hi = min(ends), max(ends)
            if lo < fmin - 1:
                rects.append({"kind": "slab-cut", "h0": lo, "z0": z + wall_h - BEAM, "h1": lo + PILLAR, "z1": z + wall_h})
                fmin = lo
            if hi > fmax + 1:
                rects.append({"kind": "slab-cut", "h0": hi - PILLAR, "z0": z + wall_h - BEAM, "h1": hi, "z1": z + wall_h})
                fmax = hi
            smin, smax = min(smin, fmin), max(smax, fmax)
        if math.isfinite(fmin):
            if i == 0:
                rects.append({"kind": "plinth-fill", "h0": fmin, "z0": 0.0, "h1": fmax, "z1": z})
            rects.append({"kind": "slab-cut", "h0": fmin, "z0": z + wall_h, "h1": fmax, "z1": z + wall_h + slab})
            spans.append((fmin, fmax, z + wall_h))
        # a staircase the cut passes through: its flights in profile (steps, waist slab) and landings, as drawn by hand
        if i < len(levels) - 1:
            polys += _stair_profile(fd, z, H, s_of, cx if vertical_cut else cy, vertical_cut)
        # room names along the cut (not over a staircase drawn in profile)
        for r in fd["rooms"]:
            if not r.get("valid") or (r.get("stair") and i < len(levels) - 1):
                continue
            xs = [p[0] for p in r["polygon"]]
            ys = [p[1] for p in r["polygon"]]
            inside = (min(xs) < cx < max(xs)) if vertical_cut else (min(ys) < cy < max(ys))
            if inside:
                mid = s_of(cx, (min(ys) + max(ys)) / 2) if vertical_cut else s_of((min(xs) + max(xs)) / 2, cy)
                room_w = ((max(ys) - min(ys)) if vertical_cut else (max(xs) - min(xs))) - 300
                name = r["name"].upper()
                size = min(160.0, room_w / (len(name) * 0.62))
                if size < 110 and " " in name:  # a narrow room: the name on two lines, as large as fits
                    cut_at = min((i for i, ch in enumerate(name) if ch == " "), key=lambda i: abs(i - len(name) / 2))
                    parts = [name[:cut_at], name[cut_at + 1:]]
                    size = min(160.0, room_w / (max(map(len, parts)) * 0.62))
                    for k, part in enumerate(parts):
                        texts.append({"text": part, "at": (mid, z + 1300 - k * size * 1.5), "size": max(size, 80.0)})
                else:
                    texts.append({"text": name, "at": (mid, z + 1200), "size": max(size, 80.0)})
    if not math.isfinite(smin):
        return {"rects": [], "lines": [], "polys": [], "texts": [], "dims": [], "bounds": None, "cut": cut}
    roof = _roof_profile(model, derived, h_of, d_of)
    z_top = roof["z_top"]
    z_roof = z_top + slab
    # parapets where a lower floor sticks out beyond the floor above (open terrace)
    for (lo, hi, zt), (ulo, uhi, _) in zip(spans, spans[1:]):
        if lo < ulo - 200:
            rects.append({"kind": "parapet-cut", "h0": lo, "z0": zt + slab, "h1": lo + 115, "z1": zt + slab + 1000})
        if hi > uhi + 200:
            rects.append({"kind": "parapet-cut", "h0": hi - 115, "z0": zt + slab, "h1": hi, "z1": zt + slab + 1000})
    tmin, tmax = (spans[-1][0], spans[-1][1]) if spans else (smin, smax)
    if roof["kind"] == "flat":
        rects.append({"kind": "parapet-cut", "h0": tmin, "z0": z_top + slab, "h1": tmin + 115, "z1": z_top + slab + roof["parapet"]})
        rects.append({"kind": "parapet-cut", "h0": tmax - 115, "z0": z_top + slab, "h1": tmax, "z1": z_top + slab + roof["parapet"]})
        z_roof = z_top + slab + roof["parapet"]
    else:
        # the roof surface along the cut line itself: a triangle, a trapezoid (hip ends) or a level line, as it really is there
        bx0, by0, bx1, by1 = roof["box"]
        n = 80
        if vertical_cut:
            samples = [(cx, by0 + (by1 - by0) * k / n) for k in range(n + 1)]
        else:
            samples = [(bx0 + (bx1 - bx0) * k / n, cy) for k in range(n + 1)]
        pts = [(s_of(x, y), roof["height"](x, y)) for x, y in samples]
        pts = sorted((p for p in pts if p[1] >= 0), key=lambda p: p[0])
        keep = [pts[0]] + [b for a, b, c in zip(pts, pts[1:], pts[2:])
                           if abs((b[1] - a[1]) * (c[0] - b[0]) - (c[1] - b[1]) * (b[0] - a[0])) > 1e-3 * (c[0] - a[0]) * 1000] + [pts[-1]]
        # a cut along a gable roof meets the gable end walls: they rise from the wall top to the roof
        polys.append({"kind": "roof-cut", "pts": keep, "closed": False})
        at = lambda sv: next((b[1] + (a[1] - b[1]) * (sv - b[0]) / (a[0] - b[0]) for a, b in zip(keep[1:], keep) if b[0] <= sv <= a[0]), z_top)  # noqa: E731
        for sv in (tmin + 57.5, tmax - 57.5):  # gable walls on the outer walls of the top floor
            if at(sv) > z_top + 1:
                rects.append({"kind": "cut-wall", "h0": sv - 57.5, "z0": z_top, "h1": sv + 57.5, "z1": at(sv)})
        z_roof = max(p[1] for p in pts)
    lines.append({"kind": "ground", "a": (smin - 1500, 0.0), "b": (smax + 1500, 0.0)})
    rects.append({"kind": "foundation-zone", "h0": smin - 300, "z0": -FOUND_DEPTH, "h1": smax + 300, "z1": 0.0})
    texts.append({"text": "FOUNDATION AS PER STRUCTURAL DESIGN (NOT DESIGNED BY THIS TOOL)", "at": ((smin + smax) / 2, -FOUND_DEPTH / 2), "size": 140})
    zs = [0.0]
    for i, (z, H) in enumerate(levels):  # each floor: floor level, underside of its slab
        zs += [z, z + min(model.building.walls.height, H - (slab if i < len(levels) - 1 else 0.0))]
    zs += [z_top + slab]
    zs += [z_roof] if z_roof > zs[-1] + 1 else []
    dims += _level_dims(sorted(set(round(z, 1) for z in zs)), smax + 800, min_gap=80.0)  # the slab is its own dimension
    marks = [(0.0, "GL")] + [(z, "FFL") for z, _ in levels] + [(z_top + slab, "ROOF")]
    ml, mt = _level_marks(marks, smin - 2600)
    lines += ml
    texts += mt
    return {"rects": rects, "lines": lines, "polys": polys, "texts": texts, "dims": dims, "cut": cut,
            "bounds": (smin - 2800, -FOUND_DEPTH - 200, smax + 1600, z_roof + 300)}


def roof_plan(model: BuildingModel, derived: dict) -> dict:
    """Roof outline, ridge / hip lines and slope arrows in plan mm (arrows point down the slope), plus a note. Same
    indicative roof as the elevation and 3D: a box over the top floor plus the overhang. Flat roofs fall to the corners."""
    rf = model.building.roof
    rings = [r[0] for r in derived["floors"][-1]["footprint_rings"]]
    pts = [p for r in rings for p in r]
    if not pts:
        return {}
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    if rf.kind == "flat":
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        corners = [min(pts, key=lambda p: f(p)) for f in (lambda p: p[0] + p[1], lambda p: -p[0] + p[1], lambda p: -p[0] - p[1], lambda p: p[0] - p[1])]
        arrows = [((cx + (x - cx) * 0.25, cy + (y - cy) * 0.25), (cx + (x - cx) * 0.75, cy + (y - cy) * 0.75)) for x, y in corners]
        return {"outlines": rings, "lines": [], "arrows": arrows, "note": "FLAT ROOF: SLOPE 1:100 TO CORNER OUTLETS (ASSUMED)"}
    o = rf.overhang
    x0, x1, y0, y1 = min(xs) - o, max(xs) + o, min(ys) - o, max(ys) + o
    along_x = (x1 - x0) >= (y1 - y0)
    if not along_x:  # work in a frame where the ridge runs along u, then map back
        x0, x1, y0, y1 = y0, y1, x0, x1
    half = (y1 - y0) / 2
    cy = (y0 + y1) / 2
    hip = rf.kind == "hip"
    r0, r1 = ((min(x0 + half, (x0 + x1) / 2), cy), (max(x1 - half, (x0 + x1) / 2), cy)) if hip else ((x0, cy), (x1, cy))
    lines = [(r0, r1)] + ([((x0, y0), r0), ((x0, y1), r0), ((x1, y0), r1), ((x1, y1), r1)] if hip else [])
    arrows = []
    for u in (x0 + (x1 - x0) * 0.3, x0 + (x1 - x0) * 0.7):
        arrows += [((u, cy - half * 0.2), (u, y0 + half * 0.25)), ((u, cy + half * 0.2), (u, y1 - half * 0.25))]
    if hip:
        arrows += [((x0 + half * 0.75, cy), (x0 + half * 0.3, cy)), ((x1 - half * 0.75, cy), (x1 - half * 0.3, cy))]
    box = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if not along_x:
        sw = lambda p: (p[1], p[0])  # noqa: E731
        box = [sw(p) for p in box]
        lines = [(sw(a), sw(b)) for a, b in lines]
        arrows = [(sw(a), sw(b)) for a, b in arrows]
    return {"outlines": [box], "lines": lines, "arrows": arrows, "note": f"{rf.kind.upper()} ROOF: {rf.pitch_deg:g} DEG SLOPE, EAVES {o:.0f} MM"}


WIND_DEG = {"N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SW": 225, "W": 270, "NW": 315}


def vertical_drawings(model: BuildingModel, derived: dict) -> dict:
    slab = slab_of(model)
    e = front_elevation(model, derived)
    s = section_aa(model, derived)
    roof = model.building.roof
    notes = [f"Heights assumed: plinth {model.building.plinth_height:.0f} mm, storey {model.building.floors[0].floor_height:.0f} mm, "
             f"slab {slab:.0f} mm, {'parapet ' + str(int(roof.parapet)) + ' mm' if roof.kind == 'flat' else roof.kind + ' roof at ' + str(roof.pitch_deg) + ' deg'}. "
             "Confirm all levels before submission."]
    # details of stair, as on local permit sets: width, risers and tread of the drawn layout
    st = next((r["stair"] for f in derived["floors"] for r in f["rooms"] if r.get("stair") and not r["stair"].get("stacked")), None)
    if st:
        notes.append(f"Stair: width {st['flight_width']:.0f} mm, {st['risers']} risers of {st['riser_height']:.0f} mm, "
                     f"tread {st['tread']:.0f} mm per storey (drafting layout; confirm).")
    return {"elevation": e, "section": s, "section_cut": s.get("cut"), "notes": notes}
