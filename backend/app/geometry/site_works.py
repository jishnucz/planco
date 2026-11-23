"""Site works derived from the model: ground and road levels, the car porch floor, the driveway from the road through
the gate to the porch, trees, and roof access to the overhead water tank.

Everything here is computed from the canonical model (rooms, plot, road side, services, trees), so the 2D plan,
the 3D view, the checks and the exports agree. Thresholds are drafting defaults, not rule values; they are named
below so an engineer can change them.
"""
from __future__ import annotations

import math
from typing import Optional

from shapely.geometry import LineString, Point as ShPoint, Polygon, box
from shapely.ops import unary_union

from app.geometry import core
from app.model.schema import BuildingModel, Point, RoomType, SiteTree

PORCH_RISE = 150.0          # car porch floor above the ground (drive) level, mm; the house plinth stays at plinth_height
MIN_PORCH = (2730.0, 5500.0)  # clear width x length: KPBR 2019 Rule 29(1) bay of 15 m2, at least 5.5 m long
MIN_DRIVE_WIDTH = 2700.0    # drive / gate opening for a car
MAX_DRIVE_SLOPE = 1 / 8     # steepest comfortable driveway (drafting default, configurable)
TANK_D, TANK_STAND, TANK_CLEAR = 1100.0, 1200.0, 750.0  # 1000 litre tank, its stand, working space around it (mm)
STAIR_CABIN_H = 2400.0
WALK_W = 1500.0             # walkway and pedestrian gate from the road to the entrance      # head room over the staircase on a flat roof ("mumty")

# kind: (canopy radius, clearance from the house, clearance from the boundary, height) in mm
TREES = {  # decoration only: placed where there is real room, never squeezed in
    # (canopy radius as drawn in 3D, clear distance from the house, from the boundary, height) in mm; the house distance
    # keeps the canopy (fronds for a palm) about 0.6 m off walls, windows and the sit-out
    "coconut": (3500.0, 3500.0, 1000.0, 8000.0),
    "mango": (4300.0, 5000.0, 2600.0, 6500.0),
    "frangipani": (2000.0, 2600.0, 800.0, 3200.0),
}


def _road_edge(plot_xy, side):
    idx = core.find_edge_by_side(plot_xy, side) if side and len(plot_xy) >= 3 else None
    return None if idx is None else core.edge(plot_xy, idx)


def _outward(a, b):
    d = core.unit(a, b)
    return (d[1], -d[0])  # outward normal of a CCW edge


def parking(model: BuildingModel, derived_floors: list[dict], plot_xy) -> dict:
    """Porch level, driveway and gate for each car porch, and the problems found."""
    out = {"porch_floor_mm": PORCH_RISE, "road_level_mm": model.plot.road_level_mm or 0.0,
           "road_level_assumed": model.plot.road_level_mm is None, "driveway": None, "gate": None, "walkway": None, "issues": [], "porch_ids": []}
    if not derived_floors or len(plot_xy) < 3:
        return out
    f0 = derived_floors[0]
    porches = [r for r in f0["rooms"] if r.get("valid") and r["type"] == RoomType.car_porch.value]
    out["porch_ids"] = [r["id"] for r in porches]
    if not porches:
        _walkway(out, f0, plot_xy, _road_edge(plot_xy, model.plot.road_side))
        return out
    plot = Polygon(plot_xy)
    road = _road_edge(plot_xy, model.plot.road_side)
    porch = porches[0]
    clear = Polygon(porch["clear_rings"][0][0]) if porch.get("clear_rings") else Polygon(porch["polygon"])
    cw, cd = sorted([porch["clear_width"], porch["clear_depth"]])
    if cw < MIN_PORCH[0] or cd < MIN_PORCH[1]:
        out["issues"].append({"code": "parking_small", "severity": "warning", "entity_ids": [porch["id"]],
                              "message": f"{porch['name']} is {cw / 1000:.2f} x {cd / 1000:.2f} m clear; a car needs about "
                                         f"{MIN_PORCH[0] / 1000:.2f} x {MIN_PORCH[1] / 1000:.1f} m (15 m², 5.5 m long: KPBR 2019 Rule 29(1))."})
    # obstacles a car cannot drive through: the rest of the house, wells, tanks, pits, trees
    house = f0["_shapes"]["outer"]
    others = house.difference(Polygon(porch["polygon"]).buffer(150, join_style=2)) if house is not None else Polygon()
    from app.geometry.services import shape as service_shape
    blocks = unary_union([others] + [service_shape(s) for s in model.plot.services]
                         + [ShPoint(t.center.x, t.center.y).buffer(300) for t in model.plot.trees])
    best = None
    for e in f0["open_edges"]:
        if porch["id"] not in e["rooms"]:
            continue
        a, b = tuple(e["a"]), tuple(e["b"])
        if math.dist(a, b) < MIN_DRIVE_WIDTH - 1:
            continue
        d = core.unit(a, b)
        n = (-d[1], d[0])
        c = clear.centroid
        if (a[0] - c.x) * n[0] + (a[1] - c.y) * n[1] < 0:
            n = (-n[0], -n[1])  # away from the porch
        reach = 60000.0
        strip = Polygon([a, b, (b[0] + n[0] * reach, b[1] + n[1] * reach), (a[0] + n[0] * reach, a[1] + n[1] * reach)])
        lane = strip.intersection(plot)
        if lane.is_empty:
            continue
        lane = min(getattr(lane, "geoms", [lane]), key=lambda g: g.distance(LineString([a, b])))
        blocked = lane.intersection(blocks).area > 0.02 * lane.area
        to_road = road is not None and lane.distance(LineString(road)) < 50 and abs(n[0] * _outward(*road)[0] + n[1] * _outward(*road)[1]) > 0.7
        score = (2 if to_road else 0) + (0 if blocked else 1)
        if best is None or score > best[0]:
            best = (score, lane, to_road, blocked, a, b, n)
    if best is None:
        out["issues"].append({"code": "parking_no_access", "severity": "warning", "entity_ids": [porch["id"]],
                              "message": f"{porch['name']} has no open side wide enough ({MIN_DRIVE_WIDTH / 1000:.1f} m) for a car to drive in."})
        return out
    _, lane, to_road, blocked, a, b, n = best
    length = lane.area / max(math.dist(a, b), 1.0)  # depth of the lane from the porch to the boundary
    ring = list(lane.exterior.coords)[:-1]
    out["driveway"] = {"polygon": ring, "from_porch": [a, b], "direction": n, "length_mm": length}
    if not to_road:
        out["issues"].append({"code": "parking_no_access", "severity": "warning", "entity_ids": [porch["id"]],
                              "message": f"The open side of {porch['name']} does not face the road, so a car has to turn in the yard. "
                                         "Check the turning path, or turn the porch to the road."})
    if blocked:
        out["issues"].append({"code": "parking_blocked", "severity": "warning", "entity_ids": [porch["id"]],
                              "message": f"Something stands in the drive to {porch['name']} (part of the house, a well, tank, pit or tree)."})
    if to_road and road is not None:
        # the gate: where the drive meets the road boundary (an existing gate on that edge is used when it overlaps)
        line = LineString(road)
        hit = lane.intersection(line.buffer(30))
        s = sorted(((p[0] - road[0][0]) * core.unit(*road)[0] + (p[1] - road[0][1]) * core.unit(*road)[1]) for p in (hit.exterior.coords if hasattr(hit, "exterior") else []))
        if s:
            u = core.unit(*road)
            g0, g1 = s[0], s[-1]
            out["gate"] = [(road[0][0] + u[0] * g0, road[0][1] + u[1] * g0), (road[0][0] + u[0] * g1, road[0][1] + u[1] * g1)]
        drop = PORCH_RISE - (model.plot.road_level_mm or 0.0)
        depth = length
        slope = abs(drop) / depth if depth > 0 else 0
        out["driveway"]["slope"] = slope
        out["driveway"]["length_mm"] = depth
        if slope > MAX_DRIVE_SLOPE:
            out["issues"].append({"code": "driveway_too_steep", "severity": "warning", "entity_ids": [porch["id"]],
                                  "message": f"The drive falls {abs(drop) / 1000:.2f} m over {depth / 1000:.1f} m (1 in {1 / slope:.1f}); "
                                             f"steeper than 1 in {1 / MAX_DRIVE_SLOPE:.0f}. A longer ramp or a lower porch is needed."})
    return out


def _walkway(out: dict, f0: dict, plot_xy, road) -> None:
    """No car porch: a walkway and a pedestrian gate from the road straight to the sit-out (or living room)."""
    target = next((r for t in ("sitout", "living") for r in f0["rooms"] if r.get("valid") and r["type"] == t), None)
    if target is None or road is None:
        return
    line = LineString(road)
    room = Polygon(target["polygon"])
    u = core.unit(*road)
    inward = (-_outward(*road)[0], -_outward(*road)[1])
    g = line.interpolate(line.project(room.centroid))
    depth = room.distance(line)
    if depth < 300:
        return
    a = (g.x - u[0] * WALK_W / 2, g.y - u[1] * WALK_W / 2)
    b = (g.x + u[0] * WALK_W / 2, g.y + u[1] * WALK_W / 2)
    walk = Polygon([a, b, (b[0] + inward[0] * depth, b[1] + inward[1] * depth), (a[0] + inward[0] * depth, a[1] + inward[1] * depth)])
    walk = walk.intersection(Polygon(plot_xy))
    if walk.is_empty or walk.geom_type != "Polygon":
        return
    out["walkway"] = {"polygon": list(walk.exterior.coords)[:-1], "to_room": target["id"]}
    out["gate"] = [a, b]


def _outside_corners(outer, off: float = 150.0) -> list[tuple[float, float]]:
    """Points just outside the convex corners of the walls, where a down pipe can be fixed to the wall (an L-shaped house
    has empty ground at its bounding-box corners)."""
    out = []
    for g in getattr(outer, "geoms", [outer]):
        pts = list(g.exterior.coords)[:-1]
        for i, (x, y) in enumerate(pts):
            (ax, ay), (bx, by) = pts[i - 1], pts[(i + 1) % len(pts)]
            ux, uy = x - ax, y - ay
            vx, vy = x - bx, y - by
            lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
            if lu < 1 or lv < 1:
                continue
            p = (x + (ux / lu + vx / lv) * off, y + (uy / lu + vy / lv) * off)
            if abs(ux * vy - uy * vx) / (lu * lv) > 0.5 and not g.buffer(1).contains(ShPoint(p)):  # a real corner, pointing out
                out.append(p)
    return out


def roof_access(model: BuildingModel, derived_floors: list[dict]) -> dict:
    """Stair cabin over the staircase on a flat roof, the overhead tank beside it with working space, and down pipes."""
    out = {"kind": model.building.roof.kind, "stair_cabin": None, "tank": None, "access": "none", "issues": [], "downpipes": [], "terraces": []}
    if not derived_floors:
        return out
    # parts of a lower floor not covered by the floor above get their own flat roof (terrace) with a parapet
    for i in range(len(derived_floors) - 1):
        lo, hi = derived_floors[i]["_shapes"]["outer"], derived_floors[i + 1]["_shapes"]["outer"]
        if lo is None:
            continue
        bare = lo.difference(hi) if hi is not None else lo
        for g in getattr(bare, "geoms", [bare]):
            if g.area > 1e6 and min(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1]) > 500:  # ignore slivers
                out["terraces"].append({"floor": i, "rings": [list(g.exterior.coords)] + [list(r.coords) for r in g.interiors]})
    top = derived_floors[-1]
    outer = top["_shapes"]["outer"]
    if outer is None or outer.is_empty:
        return out
    stairs = [r for r in top["rooms"] if r.get("valid") and r["type"] == RoomType.staircase.value]
    # rainwater down pipes: the two back corners, or the corners nearest a rainwater pit
    minx, miny, maxx, maxy = outer.bounds
    corners = _outside_corners(outer)
    pit = next((s for s in model.plot.services if s.kind == "rainwater_pit"), None)
    road = {"S": (0, -1), "N": (0, 1), "E": (1, 0), "W": (-1, 0)}.get(model.plot.road_side or "S", (0, -1))
    cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
    toward_road = lambda p: (p[0] - cx) * road[0] + (p[1] - cy) * road[1]  # noqa: E731
    if pit is not None:  # back corners first (not on the front facade), the ones nearest the rainwater pit
        corners.sort(key=lambda p: (toward_road(p) > 0, math.dist(p, (pit.center.x, pit.center.y))))
    else:
        corners.sort(key=toward_road)  # furthest from the road first
    out["downpipes"] = corners[:2]
    if model.building.roof.kind != "flat":
        out["issues"].append({"code": "tank_needs_support", "severity": "info", "entity_ids": [],
                              "message": "Sloped roof: there is no flat roof for the overhead water tank. Provide a tank stand or a small "
                                         "flat roof over the staircase, with access for cleaning (not drawn)."})
        return out
    if stairs:
        out["access"] = "stair"
        out["stair_cabin"] = {"polygon": stairs[0]["polygon"], "height": STAIR_CABIN_H, "room_id": stairs[0]["id"]}
    else:
        out["issues"].append({"code": "roof_no_access", "severity": "warning", "entity_ids": [],
                              "message": "No staircase reaches the roof, so the overhead water tank and the roof cannot be reached for "
                                         "cleaning without a ladder. Add a staircase to the roof, or ask the engineer to design a fixed ladder."})
    ext = model.building.walls.exterior_thickness
    free = outer.buffer(-(ext / 2 + 230 + TANK_CLEAR), join_style=2)  # inside the parapet, with room to walk round the tank
    cabin = Polygon(stairs[0]["polygon"]).buffer(ext / 2 + TANK_CLEAR, join_style=2) if stairs else None
    if cabin is not None:
        free = free.difference(cabin)
    door = None
    if stairs:  # the door is where the stair arrives; the space in front of it stays clear for walking out
        def door_for(st):
            ex = st.get("exit_dir", (0.0, -1.0))
            arr = st.get("arrival") or Polygon(stairs[0]["polygon"]).centroid.coords[0]
            dr = _cabin_door(stairs[0]["polygon"], outer, (arr[0] + ex[0] * 400, arr[1] + ex[1] * 400))
            return dr, (math.dist(arr, LineString(dr).centroid.coords[0]) if dr else 1e9)
        door, gap = door_for(stairs[0].get("stair") or {})
        if gap > 1500 and stairs[0].get("clear_rings"):
            # the stair arrives where both cabin walls face the parapet edge: start with the other flight, so it
            # arrives beside a wall that opens onto the roof. A stacked stair swaps on every floor of the stack, so the
            # flights stay one over the other.
            from app.geometry.derive import stair_geometry
            old = stairs[0]["stair"]
            alt = stair_geometry(Polygon(stairs[0]["clear_rings"][0][0]), model.building.floors[-1].floor_height,
                                 old.get("entry"), swap_side=True, kind=old.get("kind", "u"))
            alt_door, alt_gap = door_for(alt)
            if alt_gap < gap:
                stairs[0]["stair"], door = {**alt, **({"stacked": True} if old.get("stacked") else {})}, alt_door
                room, k = stairs[0], len(derived_floors) - 1
                while room["stair"].get("stacked") and k > 0:
                    k -= 1
                    room = next((q for q in derived_floors[k]["rooms"] if q.get("stair") and q.get("clear_rings")
                                 and Polygon(q["clear_rings"][0][0]).contains(ShPoint(*room["label_pos"]))), None)
                    if room is None:
                        break
                    st = room["stair"]
                    room["stair"] = {**stair_geometry(Polygon(room["clear_rings"][0][0]), model.building.floors[k].floor_height,
                                                      st.get("entry"), swap_side=True, kind=st.get("kind", "u")), **({"stacked": True} if st.get("stacked") else {})}
        out["stair_cabin"]["door"] = door
        if door:
            free = free.difference(LineString(door).buffer(DOOR_WALK))
    if stairs:
        # on the stair cabin roof: the highest point (best water pressure), straight over the cabin walls
        cab_roof = Polygon(stairs[0]["polygon"])
        spot = cab_roof.buffer(-(TANK_STAND / 2 + CABIN_EDGE), join_style=2)
        if not spot.is_empty:
            from shapely.ops import nearest_points
            p = nearest_points(spot, cab_roof.centroid)[0]
            out["tank"] = {"center": (p.x, p.y), "diameter": TANK_D, "stand": TANK_STAND, "stand_height": 450.0, "height": 1200.0,
                           "clearance_mm": round(cab_roof.boundary.distance(ShPoint(p.x, p.y)) - TANK_STAND / 2), "reachable": True,
                           "on_cabin": True, "base_mm": STAIR_CABIN_H + 150.0}
            out["issues"].append({"code": "tank_on_stair_cabin", "severity": "info", "entity_ids": [],
                                  "message": "The water tank stands on the stair cabin roof, the highest point, for the best water pressure. "
                                             "Provide a fixed ladder on the cabin wall to reach it for cleaning (not drawn), and check the "
                                             "cabin roof slab for the tank load (about 1.2 tonnes when full)."})
            return out
    centres = free.buffer(-TANK_STAND / 2, join_style=2)
    if centres.is_empty:
        out["issues"].append({"code": "tank_no_space", "severity": "warning", "entity_ids": [],
                              "message": f"No room on the roof for a {TANK_D / 1000:.1f} m tank with {TANK_CLEAR / 1000:.2f} m working space round it."})
        return out
    if stairs:
        target = Polygon(stairs[0]["polygon"]).centroid  # beside the cabin: a short pipe, reached from the cabin door
    else:
        # no stair cabin: the back corner on the right as seen from the road ("top right" on a plan with the road at
        # the bottom), over the walls rather than the middle of the slab
        back = (-road[0], -road[1])
        right = (back[1], -back[0])
        target = ShPoint(cx + (back[0] + right[0]) * 1e6, cy + (back[1] + right[1]) * 1e6)
    from shapely.ops import nearest_points
    p = nearest_points(centres, target)[0]
    clearance = min(outer.boundary.distance(ShPoint(p.x, p.y)) - TANK_STAND / 2,
                    (Polygon(stairs[0]["polygon"]).distance(ShPoint(p.x, p.y)) - TANK_STAND / 2) if stairs else 1e9)
    out["tank"] = {"center": (p.x, p.y), "diameter": TANK_D, "stand": TANK_STAND, "stand_height": 450.0, "height": 1200.0,
                   "clearance_mm": round(clearance), "reachable": bool(stairs)}
    return out


DOOR_WALK = 1500.0  # clear walkway in front of the stair cabin door (no tank there)
CABIN_EDGE = 600.0  # standing room round the tank stand on the stair cabin roof


def _cabin_door(poly, outer, toward) -> Optional[list]:
    """A 900 mm door in a stair cabin wall that opens onto the roof, as close as possible to ``toward`` (where the stair
    arrives). Walls facing the parapet edge are skipped. Returns [hinge end, other end]."""
    cab = Polygon(poly)
    c = cab.centroid
    best = None
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        L = math.dist(a, b)
        if L < 1100:
            continue
        d = core.unit(a, b)
        n = (-d[1], d[0])
        m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        if (m[0] - c.x) * n[0] + (m[1] - c.y) * n[1] < 0:
            n = (-n[0], -n[1])
        t = min(max((toward[0] - a[0]) * d[0] + (toward[1] - a[1]) * d[1], 550.0), L - 550.0)  # door centre along the wall
        q = (a[0] + d[0] * t, a[1] + d[1] * t)
        if not outer.contains(ShPoint(q[0] + n[0] * 700, q[1] + n[1] * 700)):
            continue  # that side faces the parapet edge, not the roof
        dist = LineString([a, b]).distance(ShPoint(toward))
        if best is None or dist < best[0] - 1:
            best = (dist, [(q[0] - d[0] * 450, q[1] - d[1] * 450), (q[0] + d[0] * 450, q[1] + d[1] * 450)])
    return best[1] if best else None


DOOR_CLEAR = 2000.0  # nothing outside within 2 m in front of an outside door (a path to walk on)
STEP_CLEAR = 3000.0  # ... or in front of the open sides of a sit-out / porch (where the steps are)


ROAD_DIR = {"S": (0.0, -1.0), "N": (0.0, 1.0), "E": (1.0, 0.0), "W": (-1.0, 0.0)}
APPROACH = 100_000.0  # "all the way to the road": the plot clips it


def entrance_zones(f0: dict, road_side: str | None = None) -> list:
    """Ground in front of every outside door and every open side of a sit-out or car porch, kept free of wells, tanks,
    pits and trees: people walk there, and a well in front of the front door is not how houses are built. With
    ``road_side``, the zones of the doors and sit-out sides that face the road run all the way to the road (the approach
    to the house), a little wider than the opening."""
    rd = ROAD_DIR.get(road_side or "")

    def reach(n, base: float) -> tuple[float, float]:  # (depth, extra width each side)
        return (APPROACH, 900.0) if rd and n[0] * rd[0] + n[1] * rd[1] > 0.5 else (base, 0.0)

    zones = []
    rooms = {r["id"]: r for r in f0["rooms"]}
    for o in f0["openings"]:
        if o["kind"] not in ("door", "opening") or o.get("other_room") or not o.get("start") or not o.get("inward"):
            continue
        (sx, sy), (ex, ey) = o["start"], o["end"]
        nx, ny = -o["inward"][0], -o["inward"][1]  # outwards
        d = core.unit((sx, sy), (ex, ey))
        depth, wide = reach((nx, ny), DOOR_CLEAR)
        a, b = (sx - d[0] * (750 + wide), sy - d[1] * (750 + wide)), (ex + d[0] * (750 + wide), ey + d[1] * (750 + wide))
        zones.append(Polygon([a, b, (b[0] + nx * depth, b[1] + ny * depth), (a[0] + nx * depth, a[1] + ny * depth)]))
    for e in f0["open_edges"]:
        rid = next((r for r in e["rooms"] if rooms.get(r, {}).get("type") in ("sitout", "car_porch")), None)
        if rid is None:
            continue
        a, b = tuple(e["a"]), tuple(e["b"])
        c = Polygon(rooms[rid]["polygon"]).centroid
        d = core.unit(a, b)
        n = (-d[1], d[0])
        if (a[0] - c.x) * n[0] + (a[1] - c.y) * n[1] < 0:
            n = (-n[0], -n[1])
        depth, wide = reach(n, STEP_CLEAR)
        a, b = (a[0] - d[0] * wide, a[1] - d[1] * wide), (b[0] + d[0] * wide, b[1] + d[1] * wide)
        zones.append(Polygon([a, b, (b[0] + n[0] * depth, b[1] + n[1] * depth), (a[0] + n[0] * depth, a[1] + n[1] * depth)]))
    return zones


def place_trees(model: BuildingModel, derived: Optional[dict] = None) -> tuple[BuildingModel, list[str]]:
    """Copy of the model with auto-placed trees (user-placed ones are kept): coconut palms in the yard corners,
    one mango tree in the back yard when there is room, frangipani beside the front gate."""
    from app.geometry.derive import derive_model
    m = model.model_copy(deep=True)
    plot_xy = core.normalize_ccw(core.to_xy(m.plot.boundary)) if len(m.plot.boundary) >= 3 else []
    if not plot_xy:
        return m, ["Enter the plot first; trees are placed in the open yard."]
    d = derived or derive_model(m)
    plot = Polygon(plot_xy)
    house = unary_union([f["_shapes"]["outer"] for f in d["floors"] if f["_shapes"]["outer"] is not None]) if d["floors"] else Polygon()
    from app.geometry.services import shape as service_shape
    keep = [t for t in m.plot.trees if t.source == "user"]
    taken = [service_shape(s).buffer(1200) for s in m.plot.services] + [ShPoint(t.center.x, t.center.y).buffer(TREES[t.kind][0]) for t in keep]
    if d["floors"]:
        taken += entrance_zones(d["floors"][0])
    pk = d["site"].get("works", {}).get("parking", {})
    if pk.get("driveway"):
        taken.append(Polygon(pk["driveway"]["polygon"]).buffer(900))
    if pk.get("gate"):
        taken.append(LineString(pk["gate"]).buffer(2500))
    if pk.get("walkway"):
        taken.append(Polygon(pk["walkway"]["polygon"]).buffer(800))
    road = _road_edge(plot_xy, m.plot.road_side)
    minx, miny, maxx, maxy = plot.bounds
    grid = [(minx + i * 500.0, miny + j * 500.0) for i in range(int((maxx - minx) / 500) + 1) for j in range(int((maxy - miny) / 500) + 1)]
    placed: list[SiteTree] = list(keep)
    notes = []

    def candidates(kind):
        canopy, from_house, from_edge, _ = TREES[kind]
        free = plot.buffer(-from_edge).difference(house.buffer(from_house) if not house.is_empty else Polygon())
        free = free.difference(unary_union(taken)) if taken else free
        return [ShPoint(x, y) for x, y in grid if free.contains(ShPoint(x, y))]

    def take(kind, score, n, spacing):
        for _ in range(n):
            pts = [p for p in candidates(kind) if all(p.distance(ShPoint(t.center.x, t.center.y)) >= spacing for t in placed)]
            if not pts:
                return
            p = max(pts, key=score)
            placed.append(SiteTree(kind=kind, center=Point(x=p.x, y=p.y), rotation_deg=(p.x * 7 + p.y * 3) % 360))
            taken.append(p.buffer(TREES[kind][0] * 0.8))

    back = (lambda p: LineString(road).distance(p)) if road else (lambda p: 0.0)
    corner = lambda p: -min(math.dist((p.x, p.y), c) for c in plot_xy)  # noqa: E731
    take("mango", lambda p: back(p) / 1000 + corner(p) / 4000, 1, 7000)
    take("coconut", lambda p: corner(p) / 1000 + back(p) / 6000, 4, 5000)
    take("frangipani", lambda p: -back(p) / 1000 + corner(p) / 3000, 2, 3000)
    if len(placed) == len(keep):
        notes.append("No open yard left for trees after the house, drive, gate and services.")
    m.plot.trees = placed
    return m, notes


def tree_report(model: BuildingModel) -> list[dict]:
    return [{"id": t.id, "kind": t.kind, "center": (t.center.x, t.center.y), "rotation_deg": t.rotation_deg,
             "canopy": TREES[t.kind][0], "height": TREES[t.kind][3], "source": t.source} for t in model.plot.trees]


def site_works(model: BuildingModel, derived_floors: list[dict]) -> dict:
    plot_xy = core.normalize_ccw(core.to_xy(model.plot.boundary)) if len(model.plot.boundary) >= 3 else []
    pk = parking(model, derived_floors, plot_xy)
    roof = roof_access(model, derived_floors)
    plinth_rings = []
    if derived_floors and derived_floors[0]["_shapes"]["outer"] is not None:
        f0 = derived_floors[0]
        cut = [Polygon(r["clear_rings"][0][0]) for r in f0["rooms"] if r.get("valid") and r["id"] in pk["porch_ids"] and r.get("clear_rings")]
        base = f0["_shapes"]["outer"].difference(unary_union(cut)) if cut else f0["_shapes"]["outer"]
        for g in getattr(base, "geoms", [base]):
            if g.area > 1:
                plinth_rings.append([list(g.exterior.coords)] + [list(i.coords) for i in g.interiors])
    return {"parking": pk, "roof": roof, "plinth_rings": plinth_rings,
            "levels": {"ground_mm": 0.0, "road_mm": model.plot.road_level_mm or 0.0, "road_assumed": model.plot.road_level_mm is None,
                       "back_mm": model.plot.back_level_mm or 0.0,
                       "plinth_mm": model.building.plinth_height, "porch_mm": PORCH_RISE}}


def works_issues(model: BuildingModel, derived_floors: list[dict]) -> list[dict]:
    w = site_works(model, derived_floors)
    issues = w["parking"]["issues"] + w["roof"]["issues"]
    plot_xy = core.to_xy(model.plot.boundary)
    pk = w["parking"]
    entry = [LineString(pk["gate"]).buffer(1500)] if pk.get("gate") else []
    if derived_floors:
        entry += entrance_zones(derived_floors[0], model.plot.road_side)
    entry += [Polygon(pk[k]["polygon"]) for k in ("driveway", "walkway") if pk.get(k)]
    if entry:  # the way in from the gate must stay clear of the well, tanks and pits
        from app.geometry.services import shape as service_shape
        way = unary_union(entry)
        for sv in model.plot.services:
            if service_shape(sv).intersects(way):
                issues.append({"code": "service_blocks_entrance", "severity": "warning", "entity_ids": [sv.id],
                               "message": f"The {sv.kind.replace('_', ' ')} is in front of the gate, the way in, a door or the sit-out steps; move it aside."})
    if len(plot_xy) >= 3:
        plot = Polygon(plot_xy)
        house = unary_union([f["_shapes"]["outer"] for f in derived_floors if f["_shapes"]["outer"] is not None]) if derived_floors else Polygon()
        for t in model.plot.trees:
            p = ShPoint(t.center.x, t.center.y)
            if not plot.contains(p):
                issues.append({"code": "tree_outside_plot", "severity": "error", "entity_ids": [t.id], "message": f"A {t.kind} tree is outside the plot."})
            elif not house.is_empty and house.buffer(300).contains(p):
                issues.append({"code": "tree_in_building", "severity": "error", "entity_ids": [t.id], "message": f"A {t.kind} tree stands inside the house."})
            elif w["parking"].get("driveway") and Polygon(w["parking"]["driveway"]["polygon"]).contains(p):
                issues.append({"code": "tree_on_driveway", "severity": "warning", "entity_ids": [t.id], "message": f"A {t.kind} tree stands on the drive."})
    return issues


def ground_level(plot, p) -> float:
    """Ground level (mm; the road side of the plot = 0) at point ``p``: an even slope from the road side up (or down) to
    ``back_level_mm`` at the far side. shortcut: one plane, no survey contours; enough for a sloping plot's earthwork and 3D."""
    b = plot.back_level_mm
    xy = [(q.x, q.y) for q in plot.boundary]
    if not b or len(xy) < 3:
        return 0.0
    x0, y0 = min(x for x, _ in xy), min(y for _, y in xy)
    x1, y1 = max(x for x, _ in xy), max(y for _, y in xy)
    t = {"S": (p[1] - y0) / ((y1 - y0) or 1), "N": (y1 - p[1]) / ((y1 - y0) or 1),
         "W": (p[0] - x0) / ((x1 - x0) or 1), "E": (x1 - p[0]) / ((x1 - x0) or 1)}[plot.road_side or "S"]
    return b * min(max(t, 0.0), 1.0)


def level_marks(plot) -> list[tuple[str, tuple[float, float]]]:
    """Ground level marks for the site plan: the road side and the back of the plot (nothing on a level plot)."""
    if not plot.back_level_mm or len(plot.boundary) < 3:
        return []
    xs, ys = [q.x for q in plot.boundary], [q.y for q in plot.boundary]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    cx, cy, k = (x0 + x1) / 2, (y0 + y1) / 2, 900
    qx, qy = x0 + (x1 - x0) / 4, y0 + (y1 - y0) / 4  # the road-side mark a quarter along, clear of the gate and path
    front, back = {"S": ((qx, y0 + k), (cx, y1 - k)), "N": ((qx, y1 - k), (cx, y0 + k)),
                   "W": ((x0 + k, qy), (x1 - k, cy)), "E": ((x1 - k, qy), (x0 + k, cy))}[plot.road_side or "S"]
    b = plot.back_level_mm / 1000
    return [("GL +0.00 (road side)", front), (f"GL {b:+.2f}", back)]
