"""Geometric validation of a derived floor. Produces errors/warnings with the
exact reason and the entity ids involved. No values are adjusted here."""
from __future__ import annotations

from collections import defaultdict, deque

from shapely.geometry import Polygon
from shapely.ops import unary_union

from app.geometry import core
from app.geometry.derive import Issue, measured_setbacks
from app.model.schema import HUB_ROOM_TYPES, OPEN_ROOM_TYPES, BuildingModel, Floor, RoomType

OVERLAP_TOL_MM2 = 1_000.0  # 0.001 m²
MIN_CLEAR = {  # design sanity floor (mm), not a regulatory value
    RoomType.bedroom: 2100, RoomType.living: 2100, RoomType.dining: 1800, RoomType.kitchen: 1500,
    RoomType.bath: 900, RoomType.passage: 750, RoomType.staircase: 1500,
}


def validate_floor(model: BuildingModel, floor: Floor, derived: dict) -> list[Issue]:
    issues: list[Issue] = []
    rooms = {r.id: r for r in floor.rooms}
    polys: dict[str, Polygon] = {}

    for r in floor.rooms:
        xy = core.to_xy(r.polygon)
        if len(xy) < 3:
            issues.append(Issue("room_degenerate", "error", f"{r.name} has fewer than 3 vertices.", [r.id]))
            continue
        p = Polygon(xy)
        if not p.is_valid:
            issues.append(Issue("room_invalid_polygon", "error", f"{r.name} boundary is self-intersecting or invalid.", [r.id]))
            continue
        if p.area <= 0:
            issues.append(Issue("room_zero_area", "error", f"{r.name} has zero area.", [r.id]))
            continue
        if core.signed_area(xy) < 0:
            issues.append(Issue("room_orientation", "warning", f"{r.name} boundary is clockwise; it will be normalised.", [r.id]))
        for i in range(len(xy)):
            a, b = core.edge(xy, i)
            if core.edge_side_name(a, b) is None:
                issues.append(Issue("room_non_orthogonal", "info", f"{r.name} has a non-orthogonal edge; dimension chains cover orthogonal edges only.", [r.id]))
                break
        polys[r.id] = p

    ids = list(polys)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            inter = polys[a].intersection(polys[b]).area
            if inter > OVERLAP_TOL_MM2:
                issues.append(Issue("room_overlap", "error",
                                    f"{rooms[a].name} and {rooms[b].name} overlap by {inter / 1e6:.2f} m².", [a, b]))

    if polys:
        union = unary_union(list(polys.values()))
        parts = [union] if isinstance(union, Polygon) else list(getattr(union, "geoms", []))
        if len(parts) > 1:
            issues.append(Issue("rooms_disconnected", "error",
                                f"Rooms form {len(parts)} separate groups; the floor plan is not one connected footprint.", ids))
        for part in parts:
            for hole in getattr(part, "interiors", []):
                hp = Polygon(hole)
                if hp.area > OVERLAP_TOL_MM2:
                    c = hp.representative_point()
                    issues.append(Issue("room_gap", "error",
                                        f"Enclosed gap of {hp.area / 1e6:.2f} m² between rooms near ({c.x:.0f}, {c.y:.0f}) mm.", []))

    # plot containment
    plot_xy = core.to_xy(model.plot.boundary)
    outer = derived["_shapes"]["outer"]
    if len(plot_xy) >= 3 and outer is not None:
        plot = Polygon(plot_xy)
        if not plot.is_valid:
            issues.append(Issue("plot_invalid", "error", "Plot boundary polygon is self-intersecting or invalid.", []))
        elif not plot.buffer(1.0).contains(outer):
            outside = outer.difference(plot).area
            issues.append(Issue("building_outside_plot", "error", f"Building extends {outside / 1e6:.2f} m² outside the plot boundary.", []))

    # entered setbacks form a building line the design must stay inside
    sb = model.plot.setbacks
    measured = derived.get("_setbacks", {})
    if measured:
        for side in ("front", "rear", "left", "right"):
            req = getattr(sb, side)
            got = measured.get(side)
            if req is not None and got is not None and got + 1.0 < req:
                issues.append(Issue("beyond_setback_line", "error",
                                    f"Building is {got / 1000:.3f} m from the {side} boundary, inside the entered {req / 1000:.2f} m {side} setback.", []))

    # clear dimensions
    for r in derived["rooms"]:
        if not r.get("valid"):
            continue
        rt = RoomType(r["type"])
        minimum = MIN_CLEAR.get(rt)
        if minimum and min(r["clear_width"], r["clear_depth"]) < minimum:
            issues.append(Issue("room_too_narrow", "warning",
                                f"{r['name']} clear width {min(r['clear_width'], r['clear_depth']):.0f} mm is below the {minimum} mm design sanity limit.",
                                [r["id"]]))
        if "stair" in r and not r["stair"]["fits"]:
            s = r["stair"]
            issues.append(Issue("stair_does_not_fit", "warning",
                                f"{r['name']}: a dog-legged stair with {s['risers']} risers of {s['riser_height']:.0f} mm and {s['tread']:.0f} mm treads needs "
                                f"{s['required_length']:.0f} mm clear length and flights ≥ 750 mm wide; available {s['available_length']:.0f} mm, flight width {s['flight_width']:.0f} mm.",
                                [r["id"]]))

    # openings
    spans = defaultdict(list)
    for o in derived["openings"]:
        for iss in o.get("issues", []):
            issues.append(Issue(iss["code"], iss["severity"], iss["message"], iss["entity_ids"]))
        if o.get("host_wall"):
            spans[o["host_wall"]].append(o)
    for wall_id, ops in spans.items():
        for i, a in enumerate(ops):
            for b in ops[i + 1:]:
                a1 = sorted([a["start"], a["end"]])
                b1 = sorted([b["start"], b["end"]])
                la = core.edge_length(a1[0], a1[1])
                lb = core.edge_length(b1[0], b1[1])
                span = max(core.edge_length(a1[0], b1[1]), core.edge_length(b1[0], a1[1]))
                if span < la + lb - 1:
                    issues.append(Issue("openings_overlap", "error", f"Openings {a['tag']} and {b['tag']} overlap on the same wall.", [a["id"], b["id"]]))

    # door leaves that hit each other, a wall, or stand across another doorway (fixes are offered as suggestions)
    from app.geometry.doors import door_conflicts
    one = model.model_copy(update={"building": model.building.model_copy(update={"floors": [floor]})})
    for c in door_conflicts(one, [derived]):
        issues.append(Issue(c["code"], "warning", c["message"], c["opening_ids"]))

    # connectivity: doors / openings form a graph from the exterior
    graph: dict[str, set[str]] = defaultdict(set)
    for o in derived["openings"]:
        if not o.get("valid") or o["kind"] not in ("door", "opening"):
            continue
        a, b = o["room_id"], o.get("other_room") or "EXTERIOR"
        graph[a].add(b)
        graph[b].add(a)
    for e in derived["open_edges"]:  # open rooms (sit-out, porch) are reachable from outside
        if len(e["rooms"]) == 1:
            graph["EXTERIOR"].add(e["rooms"][0])
            graph[e["rooms"][0]].add("EXTERIOR")
        elif len(e["rooms"]) == 2:
            graph[e["rooms"][0]].add(e["rooms"][1])
            graph[e["rooms"][1]].add(e["rooms"][0])
    # upper floors are entered by the staircase coming up from below
    starts = ["EXTERIOR"] + ([r.id for r in floor.rooms if r.type == RoomType.staircase] if floor.level > 0 else [])
    seen = set(starts)
    q = deque(starts)
    while q:
        n = q.popleft()
        for m in graph[n]:
            if m not in seen:
                seen.add(m)
                q.append(m)
    for r in floor.rooms:
        if r.id not in polys:
            continue
        if r.type == RoomType.staircase and floor.level > 0:
            continue
        if r.id not in seen:
            issues.append(Issue("room_unreachable", "error", f"{r.name} cannot be reached from the {'staircase' if floor.level > 0 else 'entrance'} through doors or openings.", [r.id]))
        elif r.type == RoomType.bedroom:
            # bedrooms should not be reachable only through another bedroom
            nbrs = graph[r.id] - {r.id}
            if nbrs and all(n in rooms and rooms[n].type in (RoomType.bedroom, RoomType.bath) for n in nbrs):
                issues.append(Issue("bedroom_through_bedroom", "warning", f"{r.name} is only accessible through another private room.", [r.id]))
        if r.type == RoomType.bath and not r.attached_to:
            nbrs = graph[r.id]
            if nbrs and not any(n in rooms and rooms[n].type in HUB_ROOM_TYPES | {RoomType.work_area} for n in nbrs):
                issues.append(Issue("common_bath_access", "warning", f"Common bath {r.name} does not open onto a common area.", [r.id]))

    # ventilation presence (geometric only; quantity checks are in the rule engine)
    window_rooms = {o["room_id"] for o in derived["openings"] if o["kind"] in ("window", "ventilator") and o.get("valid")}
    for r in floor.rooms:
        if r.type in (RoomType.bedroom, RoomType.kitchen, RoomType.living, RoomType.bath, RoomType.dining, RoomType.study) and r.id not in window_rooms:
            issues.append(Issue("no_window", "warning", f"{r.name} has no window or ventilator.", [r.id]))
    return issues


def validate_model(model: BuildingModel, derived: dict) -> list[dict]:
    out = []
    for floor, fd in zip(model.building.floors, derived["floors"]):
        fd = dict(fd)
        outer = fd["_shapes"]["outer"]
        fd["_setbacks"] = measured_setbacks(core.to_xy(model.plot.boundary), outer, model.plot.road_side).get("relative", {})
        for iss in validate_floor(model, floor, fd):
            d = iss.as_dict()
            d["floor_id"] = floor.id
            out.append(d)
    if len(core.to_xy(model.plot.boundary)) < 3:
        out.append({"code": "plot_missing", "severity": "error", "message": "Plot boundary is not defined.", "entity_ids": [], "floor_id": None})
    else:  # parking access, roof / water-tank access, trees
        from app.geometry.site_works import works_issues
        for iss in works_issues(model, derived["floors"]):
            out.append({**iss, "floor_id": None})
    # architectural common sense (not building rules): critical = error, major / moderate = warning
    from app.geometry.plausibility import check as plausibility
    sev = {"critical": "error", "major": "warning", "moderate": "warning", "info": "info"}
    for f in plausibility(model, derived):
        out.append({**f, "severity": sev[f["level"]]})
    return out
