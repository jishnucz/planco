"""Site services in the open yard: well, septic tank, soak pit, rainwater (recharge) pit.

Positions are proposed automatically from the plot, the building footprint and the road side;
sizes are drafting defaults, not a sanitary or structural design. Distances between them are
reported so the engineer can check them against the applicable rules."""
from __future__ import annotations

import math
from typing import Optional

from shapely.geometry import LineString, Point as ShPoint, Polygon, box
from shapely.ops import nearest_points, unary_union

from app.geometry import core
from app.model.schema import BuildingModel, Point, RoomType, SiteService

# kind: (size_x, size_y, round, label)
DEFAULTS = {
    "well": (1500.0, 1500.0, True, "WELL"),
    "septic_tank": (1200.0, 2400.0, False, "SEPTIC TANK"),
    "soak_pit": (1200.0, 1200.0, True, "SOAK PIT"),
    "waste_pit": (1000.0, 1000.0, False, "WASTE PIT"),  # kitchen and washing water, as on local permit sets
    "rainwater_pit": (1000.0, 1000.0, False, "RAIN WATER PIT"),
    "swimming_pool": (8000.0, 4000.0, False, "SWIMMING POOL"),  # optional; a common family pool size
}
LABELS = {k: v[3] for k, v in DEFAULTS.items()}
ORDER = ["septic_tank", "well", "soak_pit", "waste_pit", "rainwater_pit", "swimming_pool"]  # septic tank first, the well as far from it as possible, then the soak pit
BOUNDARY_GAP = 600.0  # keep clear of the compound wall (rainwater pit)
RULE_GAP = {"well": 1200.0, "septic_tank": 1200.0, "soak_pit": 1200.0, "waste_pit": 1200.0}  # KPBR 2019 Rule 75(2)(ii) and (iv): 1.2 m from the plot boundaries
SITE_GAP = {"swimming_pool": 1500.0}  # from the boundary: drafting choice (room to walk round), not a rule value
POOL_FROM_SANITATION = 3000.0  # drafting choice: the pool well away from the septic tank and soak pit
BUILDING_GAP = 300.0  # clear of the house plinth (a well may stand close to the building: Rule 75(2)(iii))


def shape(sv: SiteService):
    if sv.round:
        return ShPoint(sv.center.x, sv.center.y).buffer(sv.size_x / 2, quad_segs=12)
    return box(sv.center.x - sv.size_x / 2, sv.center.y - sv.size_y / 2, sv.center.x + sv.size_x / 2, sv.center.y + sv.size_y / 2)


def _footprint(model: BuildingModel, derived: Optional[dict]):
    if derived is None:
        from app.geometry.derive import derive_model
        derived = derive_model(model)
    outs = [f["_shapes"]["outer"] for f in derived["floors"] if f.get("_shapes", {}).get("outer") is not None]
    return unary_union(outs) if outs else None


def _road_edge(plot_xy, side):
    idx = core.find_edge_by_side(plot_xy, side) if side else None
    if idx is None:
        return None
    from shapely.geometry import LineString
    a, b = core.edge(plot_xy, idx)
    return LineString([a, b])


def place_services(model: BuildingModel, kinds: list[str], derived: Optional[dict] = None) -> tuple[BuildingModel, list[str]]:
    """Return a copy of the model whose auto-placed services are exactly ``kinds`` (user-placed ones are kept),
    and notes on what could not be placed."""
    m = model.model_copy(deep=True)
    plot_xy = core.to_xy(m.plot.boundary)
    notes: list[str] = []
    if len(plot_xy) < 3:
        return m, ["Enter the plot first; services are placed in the open yard."]
    plot_xy = core.normalize_ccw(plot_xy)
    plot = Polygon(plot_xy)
    fp = _footprint(m, derived)
    free = plot.buffer(-BOUNDARY_GAP)
    if fp is not None and not fp.is_empty:
        free = free.difference(fp.buffer(BUILDING_GAP))
    road = _road_edge(plot_xy, m.plot.road_side)
    # keep the car's way in clear: the drive from the gate to the car porch, and the space in front of the gate
    from app.geometry.derive import derive_model
    from shapely.geometry import LineString as _Line
    pk = (derived or derive_model(m))["site"].get("works", {}).get("parking", {})
    if pk.get("driveway"):
        free = free.difference(Polygon(pk["driveway"]["polygon"]).buffer(600))
    if pk.get("gate"):  # nothing in front of the gate
        free = free.difference(_Line(pk["gate"]).buffer(2000))
    if pk.get("walkway"):
        free = free.difference(Polygon(pk["walkway"]["polygon"]).buffer(600))
    from app.geometry.site_works import entrance_zones
    dd = derived or derive_model(m)
    if dd["floors"]:  # never in front of a door or the sit-out steps
        for z in entrance_zones(dd["floors"][0], m.plot.road_side):  # incl. the whole approach from the road to the front door
            free = free.difference(z)
    keep = [s for s in m.plot.services if s.source == "user"]
    for s in keep:
        free = free.difference(shape(s).buffer(500))
    placed: list[SiteService] = list(keep)
    minx, miny, maxx, maxy = plot.bounds
    step = max(250.0, math.sqrt(plot.area / 6000))  # about 6000 grid points at most, so large plots stay quick
    grid = [(minx + i * step, miny + j * step) for i in range(int((maxx - minx) / step) + 1) for j in range(int((maxy - miny) / step) + 1)]
    for kind in ORDER:
        if kind not in kinds or any(s.kind == kind for s in keep):
            continue
        sx, sy, rnd, _ = DEFAULTS[kind]
        best, best_score = None, -math.inf
        orientations = [(sx, sy)] if rnd or sx == sy else [(sx, sy), (sy, sx)]
        others = {s.kind: shape(s) for s in placed}
        for x, y in (grid if kind != "swimming_pool" else grid[::2]):  # a coarser search for the big pool
            for w, d in orientations:
                cand = SiteService(kind=kind, center=Point(x=x, y=y), size_x=w, size_y=d, round=rnd)
                g = shape(cand)
                if not free.contains(g) or plot.exterior.distance(g) < max(RULE_GAP.get(kind, 0.0), SITE_GAP.get(kind, 0.0)) - 1:
                    continue
                rear = road.distance(g) if road is not None else 0.0
                near_house = fp.distance(g) if fp is not None else 0.0
                if kind == "septic_tank":
                    score = rear / 1000 - near_house / 3000  # rear yard, but not far from the toilets
                elif kind == "soak_pit":
                    t = others.get("septic_tank")
                    w_ = others.get("well")
                    score = (-abs(t.distance(g) - 1500) / 500 if t is not None else 0) + rear / 2000                         + (min(w_.distance(g), 10000) / 1000 if w_ is not None else 0)
                elif kind == "waste_pit":  # near the house (kitchen water), away from the well
                    w_ = others.get("well")
                    score = -near_house / 1000 + (min(w_.distance(g), 10000) / 1000 if w_ is not None else 0)
                elif kind == "well":
                    dirty = [others[k] for k in ("septic_tank", "soak_pit", "waste_pit") if k in others]
                    score = (min(o.distance(g) for o in dirty) / 1000 if dirty else 0) - near_house / 4000
                elif kind == "swimming_pool":  # back yard, clear of the septic tank and soak pit, not far from the house
                    dirty = [others[k] for k in ("septic_tank", "soak_pit", "waste_pit") if k in others]
                    if dirty and min(o.distance(g) for o in dirty) < POOL_FROM_SANITATION:
                        continue
                    score = rear / 1000 - near_house / 4000
                else:  # rainwater pit: close to the house to take the roof downpipes
                    dirty = [others[k] for k in ("septic_tank", "soak_pit", "waste_pit", "well") if k in others]
                    score = -near_house / 1000 + (min(min(o.distance(g) for o in dirty), 3000) / 1000 if dirty else 0)
                if score > best_score:
                    best, best_score = cand, score
        if best is None:
            size = f"{DEFAULTS[kind][0] / 1000:.1f}" + ("" if DEFAULTS[kind][2] else f" x {DEFAULTS[kind][1] / 1000:.1f}")
            gap = max(RULE_GAP.get(kind, 0.0), SITE_GAP.get(kind, 0.0), BOUNDARY_GAP)
            notes.append(f"No space for the {LABELS[kind].lower()} in the open yard ({size} m, {gap / 1000:.1f} m from the boundary, "
                         "clear of the house, doors, steps and the way in).")
            continue
        placed.append(best)
        free = free.difference(shape(best).buffer(500))
    m.plot.services = placed
    return m, notes


def service_report(model: BuildingModel) -> dict:
    """Derived drawing data for services plus measured distances (edge to edge, metres)."""
    items = []
    by_kind: dict[str, list] = {}
    for s in model.plot.services:
        g = shape(s)
        by_kind.setdefault(s.kind, []).append(g)
        items.append({"id": s.id, "kind": s.kind, "label": LABELS[s.kind], "round": s.round, "center": (s.center.x, s.center.y),
                      "size_x": s.size_x, "size_y": s.size_y, "polygon": [tuple(p) for p in list(g.exterior.coords)[:-1]],
                      "source": s.source})
    distances = []
    for a, b in (("well", "septic_tank"), ("well", "soak_pit"), ("well", "waste_pit"), ("septic_tank", "soak_pit")):
        if a in by_kind and b in by_kind:
            d = min(x.distance(y) for x in by_kind[a] for y in by_kind[b])
            distances.append({"from": a, "to": b, "m": round(d / 1000, 2)})
    plot_xy = core.to_xy(model.plot.boundary)
    boundary = {}
    if len(plot_xy) >= 3:
        ring = Polygon(plot_xy).exterior
        for s in model.plot.services:
            boundary.setdefault(s.kind, round(min(ring.distance(shape(s)) / 1000, 99.0), 2))
    return {"items": items, "distances": distances, "boundary_m": boundary}


# service plan lines, as on Kerala permit sets: drawn routes for the engineer to confirm, not a plumbing or electrical design
LINE_LABELS = {"drain": "DRAINAGE / SEWERAGE LINE", "rain": "RAINWATER PIPE", "electric": "ELECTRIC LINE"}
ROUTE_GAP = 450.0  # pipes run this far outside the walls when they go round the house
WET_TO = {RoomType.bath.value: "septic_tank", RoomType.kitchen.value: "soak_pit", RoomType.work_area.value: "soak_pit"}


def _arc(ring, d0: float, d1: float) -> list[tuple[float, float]]:
    """Points along a closed ring going forward from distance d0 to d1 (wrapping)."""
    L = ring.length
    if d1 < d0:
        d1 += L
    ds = sorted(ring.project(ShPoint(c)) for c in list(ring.coords)[:-1])
    mid = [d for d in ds + [x + L for x in ds] if d0 < d < d1]
    return [(p.x, p.y) for p in (ring.interpolate(d % L) for d in [d0, *mid, d1])]


def _route(house, a: tuple, target) -> list[tuple[float, float]]:
    """From a point on the house wall to the nearest edge of `target` (a shape outside); round the house, not through it."""
    b = nearest_points(target, ShPoint(a))[0]
    if LineString([a, (b.x, b.y)]).intersection(house.buffer(-50)).length < 1:
        return [a, (b.x, b.y)]
    ring = house.buffer(ROUTE_GAP, join_style=2).exterior
    da = ring.project(ShPoint(a))
    db = ring.project(nearest_points(ring, target)[0])
    one, two = _arc(ring, da, db), _arc(ring, db, da)[::-1]
    path = one if LineString(one).length <= LineString(two).length else two
    b = nearest_points(target, ShPoint(path[-1]))[0]
    return [a, *path, (b.x, b.y)]


def service_lines(model: BuildingModel, floors: list[dict], downpipes: list) -> list[dict]:
    """Drainage from toilets (septic tank) and kitchen / work area (soak pit), septic tank to soak pit, roof downpipes to
    the rainwater pit, and the electric line from the road frontage: [{"kind", "pts", "label"}]. Only what is placed."""
    if not floors or floors[0]["_shapes"]["outer"] is None or floors[0]["_shapes"]["outer"].is_empty:
        return []
    house = floors[0]["_shapes"]["outer"]
    house = max(getattr(house, "geoms", [house]), key=lambda g: g.area)
    wall = house.exterior
    tanks = {s.kind: shape(s) for s in model.plot.services}
    out: list[dict] = []
    done: list = []  # wet rooms already served: an upper-floor toilet above one drains down the same stack
    for f in floors:
        for r in f["rooms"]:
            to = WET_TO.get(r["type"])
            if to == "soak_pit" and "waste_pit" in tanks:
                to = "waste_pit"
            if not r.get("valid") or to not in tanks or len(r["polygon"]) < 3:
                continue
            room = Polygon(r["polygon"])
            if any(d[0] == to and d[1].contains(room.centroid) for d in done):
                continue
            done.append((to, room))
            on_wall = room.boundary.intersection(wall.buffer(400))  # the room's outside wall, if it has one
            near = nearest_points(on_wall if not on_wall.is_empty else room, tanks[to])[0]
            exit_ = wall.interpolate(wall.project(near))
            out.append({"kind": "drain", "pts": _route(house, (exit_.x, exit_.y), tanks[to]), "label": LINE_LABELS["drain"]})
    if "septic_tank" in tanks and "soak_pit" in tanks:
        a, _ = nearest_points(tanks["septic_tank"], tanks["soak_pit"])
        out.append({"kind": "drain", "pts": _route(house, (a.x, a.y), tanks["soak_pit"]), "label": LINE_LABELS["drain"]})
    if "rainwater_pit" in tanks:
        for p in downpipes:
            q = wall.interpolate(wall.project(ShPoint(p)))
            out.append({"kind": "rain", "pts": _route(house, (q.x, q.y), tanks["rainwater_pit"]), "label": LINE_LABELS["rain"]})
    plot_xy = core.to_xy(model.plot.boundary)
    if len(plot_xy) >= 3 and model.plot.road_side:
        xy = core.normalize_ccw(plot_xy)
        front = [LineString(core.edge(xy, i)) for i in range(len(xy)) if _faces(xy, i, model.plot.road_side)]
        if front:
            edge = min(front, key=lambda e: e.distance(house))
            b, a = nearest_points(edge, house)
            out.append({"kind": "electric", "pts": [(b.x, b.y), (a.x, a.y)], "label": LINE_LABELS["electric"]})
    return out


def _faces(xy, i: int, side: str) -> bool:
    """Plot edge i faces the given side (its outward normal within 45 degrees of it); xy is counter-clockwise."""
    (ax, ay), (bx, by) = core.edge(xy, i)
    nx, ny = by - ay, -(bx - ax)  # outward normal of a counter-clockwise ring
    sx, sy = {"S": (0, -1), "N": (0, 1), "E": (1, 0), "W": (-1, 0)}[side]
    return (nx * sx + ny * sy) > math.hypot(nx, ny) * math.cos(math.pi / 4)
