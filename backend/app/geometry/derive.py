"""Deterministic derivation of drawing geometry from the canonical model.

Walls are not stored: they are derived from room centreline polygons. Every
collinear group of room edges is split at all edge endpoints; each elementary
interval is classified by the rooms on either side (exterior / interior / open
edge) and consecutive intervals with the same classification are merged into
one wall. This guarantees there are never duplicate or overlapping walls and
that walls always follow room edits.
"""
from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from shapely.geometry import LineString, MultiPolygon, Point as SPoint, Polygon
from shapely.ops import unary_union

from app.geometry import core
from app.geometry.units import format_area, format_length
from app.model.schema import OPEN_ROOM_TYPES, BuildingModel, Floor, Opening, Room, RoomType

RISER_DESIGN_MAX = 190.0  # design default used to lay out stair treads (not a regulatory value)
TREAD_DESIGN = 250.0


# ----------------------------------------------------------------------------
# data containers (plain dicts are produced for the API via .as_dict())
# ----------------------------------------------------------------------------
@dataclass
class Issue:
    code: str
    severity: str  # "error" | "warning" | "info"
    message: str
    entity_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"code": self.code, "severity": self.severity, "message": self.message, "entity_ids": self.entity_ids}


@dataclass
class Wall:
    id: str
    a: tuple[float, float]
    b: tuple[float, float]
    thickness: float
    kind: str  # exterior | interior
    pos_room: Optional[str]
    neg_room: Optional[str]
    line_key: tuple
    t0: float
    t1: float
    ext_a: float = 0.0
    ext_b: float = 0.0

    def rooms(self) -> set[str]:
        return {r for r in (self.pos_room, self.neg_room) if r}


@dataclass
class _Interval:
    t0: float
    t1: float
    room_id: str
    side: int  # +1 if room interior is on +normal side


def _line_key(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    flipped = False
    if ux < -1e-9 or (abs(ux) <= 1e-9 and uy < 0):
        ux, uy = -ux, -uy
        flipped = True
    nx, ny = -uy, ux
    c = nx * a[0] + ny * a[1]
    angle = round(math.degrees(math.atan2(uy, ux)) * 100)
    key = (angle, round(c * 2) / 2)
    return key, (ux, uy), (nx, ny), flipped


def _param(p, d):
    return p[0] * d[0] + p[1] * d[1]


def _point_on_line(key_dir, key_n, c, t):
    (ux, uy), (nx, ny) = key_dir, key_n
    return (ux * t + nx * c, uy * t + ny * c)


def _wall_id(level: int, key: tuple, t0: float, t1: float) -> str:
    h = hashlib.sha1(f"{level}|{key}|{round(t0)}|{round(t1)}".encode()).hexdigest()[:8]
    return f"W-{h}"


VERANDAH_MAX = 3000.0  # KPBR 2019 Rule 41(3): a window onto a verandah up to 3 m wide counts as open to the external air


def is_verandah(room: Optional[Room], wall_t: float = 0.0) -> bool:
    """A sit-out narrow enough for its windows to count as opening to the air (clear depth from centreline size)."""
    if room is None or room.type != RoomType.sitout:
        return False
    xs, ys = zip(*room_xy(room))
    return min(max(xs) - min(xs), max(ys) - min(ys)) - wall_t <= VERANDAH_MAX


def room_xy(room: Room) -> list[tuple[float, float]]:
    return core.to_xy(room.polygon)


# ----------------------------------------------------------------------------
# walls
# ----------------------------------------------------------------------------
def derive_walls(floor: Floor, ext_t: float, int_t: float) -> tuple[list[Wall], list[dict], dict]:
    """Return (walls, open_edges, lines) where lines maps line-key -> geometry info."""
    rooms = {r.id: r for r in floor.rooms}
    lines: dict[tuple, dict] = {}
    for room in floor.rooms:
        xy = room_xy(room)
        if len(xy) < 3:
            continue
        for i in range(len(xy)):
            a, b = core.edge(xy, i)
            if core.edge_length(a, b) < core.EPS:
                continue
            key, d, n, flipped = _line_key(a, b)
            info = lines.setdefault(key, {"dir": d, "n": n, "c": key[1], "intervals": []})
            ta, tb = _param(a, d), _param(b, d)
            side = -1 if flipped else 1  # CCW interior lies left of a->b
            info["intervals"].append(_Interval(min(ta, tb), max(ta, tb), room.id, side))

    walls: list[Wall] = []
    open_edges: list[dict] = []
    for key, info in lines.items():
        ivs: list[_Interval] = info["intervals"]
        cuts = sorted({round(v, 3) for iv in ivs for v in (iv.t0, iv.t1)})
        segments = []  # (u, v, pos, neg)
        for u, v in zip(cuts, cuts[1:]):
            if v - u < core.EPS:
                continue
            mid = (u + v) / 2
            pos = [iv.room_id for iv in ivs if iv.side > 0 and iv.t0 - 1e-6 <= mid <= iv.t1 + 1e-6]
            neg = [iv.room_id for iv in ivs if iv.side < 0 and iv.t0 - 1e-6 <= mid <= iv.t1 + 1e-6]
            if not pos and not neg:
                continue  # gap between non-touching edges on the same line
            segments.append((u, v, pos[0] if pos else None, neg[0] if neg else None))
        info["segments"] = segments

        merged: list[list] = []
        for u, v, p, q in segments:
            pe = p is not None and rooms[p].type not in OPEN_ROOM_TYPES
            qe = q is not None and rooms[q].type not in OPEN_ROOM_TYPES
            if not pe and not qe:
                kind, t = "open", 0.0
            elif pe and qe:
                kind, t = "interior", int_t
            else:
                kind, t = "exterior", ext_t
            if merged and abs(merged[-1][1] - u) < 1e-6 and merged[-1][2:] == [kind, t, p, q]:
                merged[-1][1] = v
            else:
                merged.append([u, v, kind, t, p, q])
        for u, v, kind, t, p, q in merged:
            a = _point_on_line(info["dir"], info["n"], info["c"], u)
            b = _point_on_line(info["dir"], info["n"], info["c"], v)
            if kind == "open":
                open_edges.append({"a": a, "b": b, "rooms": [r for r in (p, q) if r]})
            else:
                walls.append(Wall(_wall_id(floor.level, key, u, v), a, b, t, kind, p, q, key, u, v))

    # end extensions so that corners and T-junctions close cleanly
    for w in walls:
        for end in ("a", "b"):
            pt = SPoint(getattr(w, end))
            ext = 0.0
            for other in walls:
                if other is w or other.line_key == w.line_key:
                    continue
                if LineString([other.a, other.b]).distance(pt) < core.EPS:
                    ext = max(ext, other.thickness / 2)
            setattr(w, "ext_" + end, ext)
    return walls, open_edges, lines


def wall_polygon(w: Wall) -> Polygon:
    d = core.unit(w.a, w.b)
    a = (w.a[0] - d[0] * w.ext_a, w.a[1] - d[1] * w.ext_a)
    b = (w.b[0] + d[0] * w.ext_b, w.b[1] + d[1] * w.ext_b)
    return LineString([a, b]).buffer(w.thickness / 2, cap_style=2, join_style=2)


# ----------------------------------------------------------------------------
# openings
# ----------------------------------------------------------------------------
def resolve_opening(op: Opening, rooms: dict[str, Room], walls: list[Wall], lines: dict, tag: str = "") -> dict:
    """Locate an opening on its host wall and build its drawing primitives."""
    issues: list[Issue] = []
    result: dict = {"id": op.id, "kind": op.kind, "tag": op.tag or tag, "room_id": op.room_id, "width": op.width,
                    "height": op.height, "sill_height": op.sill_height, "valid": False}
    room = rooms.get(op.room_id)
    if room is None:
        issues.append(Issue("opening_room_missing", "error", f"Opening {op.tag or op.id} refers to a missing room.", [op.id]))
        result["issues"] = [i.as_dict() for i in issues]
        return result
    xy = room_xy(room)
    if not 0 <= op.edge < len(xy):
        issues.append(Issue("opening_edge_missing", "error", f"Opening {op.tag or op.id} refers to edge {op.edge} which {room.name} does not have.", [op.id, room.id]))
        result["issues"] = [i.as_dict() for i in issues]
        return result
    a, b = core.edge(xy, op.edge)
    length = core.edge_length(a, b)
    d = core.unit(a, b)
    inward = (-d[1], d[0])  # left of CCW edge = into the room
    s = (a[0] + d[0] * op.offset, a[1] + d[1] * op.offset)
    e = (s[0] + d[0] * op.width, s[1] + d[1] * op.width)
    result.update({"start": s, "end": e, "inward": inward})
    if op.width <= 0:
        issues.append(Issue("opening_width", "error", f"Opening {op.tag or op.id} has a non-positive width.", [op.id]))
    if op.offset < -1e-6 or op.offset + op.width > length + 1e-6:
        issues.append(Issue("opening_outside_edge", "error",
                            f"Opening {op.tag or op.id} ({op.width:.0f} mm at offset {op.offset:.0f} mm) does not fit the {length:.0f} mm edge of {room.name}.",
                            [op.id, room.id]))

    key, kd, _, _ = _line_key(a, b)
    ts, te = sorted((_param(s, kd), _param(e, kd)))
    on_line = [w for w in walls if w.line_key == key and w.t1 > ts + 1e-6 and w.t0 < te - 1e-6]
    covered = sum(min(w.t1, te) - max(w.t0, ts) for w in on_line)
    host: Optional[Wall] = None
    if len(on_line) == 1 and covered >= (te - ts) - 1e-3:
        host = on_line[0]
    elif not on_line or covered < (te - ts) - 1e-3:
        issues.append(Issue("opening_no_wall", "error", f"Opening {op.tag or op.id} on {room.name} is not fully on a wall.", [op.id, room.id]))
    else:
        issues.append(Issue("opening_spans_junction", "error", f"Opening {op.tag or op.id} on {room.name} spans more than one wall segment (crosses a junction).", [op.id, room.id]))

    if host is not None:
        result["host_wall"] = host.id
        result["thickness"] = host.thickness
        other = host.neg_room if host.pos_room == room.id else host.pos_room
        result["other_room"] = other
        # junction clearance: walls meeting this host line within the opening span
        host_line = LineString([host.a, host.b])
        for w in walls:
            if w.line_key == key:
                continue
            for pt in (w.a, w.b):
                tp = _param(pt, kd)
                if host_line.distance(SPoint(pt)) < core.EPS and ts - w.thickness / 2 < tp < te + w.thickness / 2:
                    issues.append(Issue("opening_at_junction", "error",
                                        f"Opening {op.tag or op.id} overlaps the junction with another wall; keep it at least {w.thickness / 2:.0f} mm clear of the wall centreline.",
                                        [op.id, w.id]))
                    break
        if op.kind == "window" and host.kind == "interior" and not is_verandah(rooms.get(other), host.thickness):
            issues.append(Issue("window_interior_wall", "warning", f"Window {op.tag or op.id} is on an interior wall of {room.name}.", [op.id]))
        t = host.thickness
        if op.kind == "door":
            sign = 1 if op.swing == "in" else -1
            nrm = (inward[0] * sign, inward[1] * sign)
            hinge_c, free_c = (s, e) if op.hinge == "start" else (e, s)
            hinge = (hinge_c[0] + nrm[0] * t / 2, hinge_c[1] + nrm[1] * t / 2)
            closed = (free_c[0] + nrm[0] * t / 2, free_c[1] + nrm[1] * t / 2)
            leaf_end = (hinge[0] + nrm[0] * op.width, hinge[1] + nrm[1] * op.width)
            a0 = math.degrees(math.atan2(closed[1] - hinge[1], closed[0] - hinge[0]))
            a1 = math.degrees(math.atan2(leaf_end[1] - hinge[1], leaf_end[0] - hinge[0]))
            result["door"] = {"hinge": hinge, "closed": closed, "leaf_end": leaf_end, "radius": op.width,
                              "start_angle": a0, "end_angle": a1}
        if op.kind in ("window", "ventilator"):
            glass = []
            for k in (-1, 1):
                off = k * t / 6
                glass.append([(s[0] + inward[0] * off, s[1] + inward[1] * off), (e[0] + inward[0] * off, e[1] + inward[1] * off)])
            result["glass_lines"] = glass
        result["cut"] = LineString([s, e]).buffer(t / 2 + 1, cap_style=2)
    result["issues"] = [i.as_dict() for i in issues]
    result["valid"] = not any(i.severity == "error" for i in issues)
    return result


def compute_tags(floor: Floor) -> dict[str, str]:
    """Schedule marks per opening id, grouped by kind and size. Existing tags are kept."""
    groups: dict[tuple, str] = {}
    used: dict[str, set] = {"door": set(), "window": set(), "ventilator": set(), "opening": set()}
    prefix = {"door": "D", "window": "W", "ventilator": "V", "opening": "OP"}
    out: dict[str, str] = {}
    for op in floor.openings:
        if op.tag:
            groups.setdefault((op.kind, round(op.width), round(op.height)), op.tag)
            used[op.kind].add(op.tag)
            out[op.id] = op.tag
    counter = {k: 0 for k in prefix}
    for op in sorted(floor.openings, key=lambda o: (o.kind, -o.width, -o.height, o.id)):
        if op.tag:
            continue
        k = (op.kind, round(op.width), round(op.height))
        if k not in groups:
            while True:
                counter[op.kind] += 1
                tag = f"{prefix[op.kind]}{counter[op.kind]}"
                if tag not in used[op.kind]:
                    break
            used[op.kind].add(tag)
            groups[k] = tag
        out[op.id] = groups[k]
    return out


def assign_tags(floor: Floor) -> None:
    """Persist computed schedule marks onto openings that have none."""
    for op_id, tag in compute_tags(floor).items():
        for op in floor.openings:
            if op.id == op_id and not op.tag:
                op.tag = tag


# ----------------------------------------------------------------------------
# rooms, stairs, dimensions
# ----------------------------------------------------------------------------
def _largest(geom) -> Optional[Polygon]:
    if geom.is_empty:
        return None
    if isinstance(geom, Polygon):
        return geom
    polys = [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]
    return max(polys, key=lambda p: p.area) if polys else None


def _rings(geom) -> list[list[list[tuple[float, float]]]]:
    """Polygon(s) -> list of [exterior, *holes] coordinate rings."""
    if geom is None or geom.is_empty:
        return []
    polys = [geom] if isinstance(geom, Polygon) else [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]
    out = []
    for p in polys:
        out.append([list(map(tuple, p.exterior.coords))] + [list(map(tuple, r.coords)) for r in p.interiors])
    return out


def stair_geometry(clear: Polygon, floor_height: float, entry: Optional[tuple[float, float]] = None, swap_side: bool = False,
                   kind: str = "u") -> dict:
    """Stair in the clear area, starting next to ``entry`` (the stair room's door / opening).

    ``u`` (dog-legged, the default): two flights side by side; the second arrives back at the entry end, beside the
    first (``arrival``, walking in ``exit_dir``). Length the flights do not need is a floor-level lobby at that end.
    ``l``: the first flight along the long side, a quarter landing, the second along the far wall.
    ``straight``: one flight from the entry end; you arrive at the far end.
    ``flights`` lists each flight's tread lines in walking order, ``rails`` the end of each line on the open side,
    ``landings`` the landing outlines; ``well`` is the part the floor above leaves open."""
    minx, miny, maxx, maxy = clear.bounds
    w, h = maxx - minx, maxy - miny
    risers = max(2, math.ceil(floor_height / RISER_DESIGN_MAX))
    T = TREAD_DESIGN
    f1 = math.ceil(risers / 2)
    treads = f1 - 1
    along_y = h >= w
    if entry is not None and kind not in ("l", "straight"):
        # run the flights towards the wall with the doorway, so it opens onto the foot of the stair or the lobby,
        # not onto the side of the steps, when the stair fits that way round
        door_on_y_wall = min(abs(entry[1] - miny), abs(entry[1] - maxy)) < min(abs(entry[0] - minx), abs(entry[0] - maxx))
        run, across = (h, w) if door_on_y_wall else (w, h)
        if run + 1e-6 >= treads * T + min((across - 100) / 2, 1200.0) and min((across - 100) / 2, 1200.0) >= 750:
            along_y = door_on_y_wall
    long_side, short_side = (h, w) if along_y else (w, h)

    def P(t, s):  # t along the long side from its start, s across it
        return (minx + s, miny + t) if along_y else (minx + t, miny + s)

    def rect(t0, t1, s0, s1):
        return [P(t0, s0), P(t1, s0), P(t1, s1), P(t0, s1)]

    if kind == "straight":
        flight_w = min(short_side, 1200.0)
        required = (risers - 1) * T  # one tread line per riser: the last riser steps onto the floor above
        top = min(required, long_side)
        lobby = 0.0
        a = [[P(k * T, 0), P(k * T, flight_w)] for k in range(risers) if k * T <= long_side]
        flights, rails, landings = [a], [1], []
        lines, gap = list(a), []
        arrow = [P(100, flight_w / 2), P(top, flight_w / 2)]
        well = rect(0, top, 0, flight_w)
        arrival, ex = P(top + 300, flight_w / 2), (0.0, 1.0)
        fits = long_side + 1e-6 >= required + 600 and flight_w >= 750  # 600: room to step off at the top
    elif kind == "l":
        flight_w = min(short_side / 2, 1200.0)
        # as many treads along the far wall as it takes (up to half), leaving 600 mm there to step off; the rest first
        lb = max(2, min(int((short_side - flight_w - 600) // T) + 1, risers // 2))
        la = risers - lb  # tread lines in the first flight
        required = (la - 1) * T + flight_w
        lobby = max(0.0, long_side - required)
        # end of the first flight: the quarter landing runs from here to te + flight_w (cut short when it does not fit)
        te = min(lobby + (la - 1) * T, max(0.0, long_side - flight_w))
        a = [[P(lobby + k * T, 0), P(lobby + k * T, flight_w)] for k in range(la) if lobby + k * T <= te + 1e-6]
        b = [[P(te, flight_w + k * T), P(te + flight_w, flight_w + k * T)] for k in range(lb) if flight_w + k * T <= short_side]
        s_end = min(flight_w + (lb - 1) * T, short_side)
        flights, rails = [a, b], [1, 0]
        landings = [rect(te, te + flight_w, 0, flight_w)]
        lines, gap = a + b, []
        arrow = [P(lobby + 100, flight_w / 2), P(te + flight_w / 2, flight_w / 2), P(te + flight_w / 2, s_end)]
        well = [P(lobby, 0), P(te + flight_w, 0), P(te + flight_w, s_end), P(te, s_end), P(te, flight_w), P(lobby, flight_w)]
        arrival, ex = P(te + flight_w / 2, s_end + 300), (1.0, 0.0)  # walking on across the room
        fits = long_side + 1e-6 >= required and short_side + 1e-6 >= flight_w + (lb - 1) * T + 600 and flight_w >= 750
    else:
        flight_w = min((short_side - 100) / 2, 1200.0)  # extra width becomes stairwell
        required = treads * T + flight_w
        lobby = max(0.0, long_side - required)
        run = treads * T
        lines = []
        for i in range(treads + 1):
            t = lobby + i * T
            if t > long_side:
                break
            lines.append([P(t, 0), P(t, flight_w)])
            lines.append([P(t, short_side - flight_w), P(t, short_side)])
        gap = [[P(lobby, short_side / 2 - 50), P(lobby + run, short_side / 2 - 50)],
               [P(lobby, short_side / 2 + 50), P(lobby + run, short_side / 2 + 50)]]
        arrow = [P(lobby + 100, flight_w / 2), P(lobby + run, flight_w / 2)]
        well = [P(lobby, 0), P(long_side, 0), P(long_side, short_side), P(lobby, short_side)]
        arrival, ex = P(lobby, short_side - flight_w / 2), (0.0, -1.0)
        flights, rails = [lines[0::2], lines[1::2][::-1]], [1, 0]
        end = lobby + (len(flights[0]) - 1) * T
        landings = [rect(end, long_side, 0, short_side)] if long_side - end > 300 else []
        fits = long_side + 1e-6 >= required and flight_w >= 750
    # ex is (across, along) in the local frame: turn it into x, y
    ex = (ex[0], ex[1]) if along_y else (ex[1], ex[0])
    # mirror so the first flight starts at the end and on the side nearest the entrance
    cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
    flip_long = entry is not None and ((entry[1] > cy) if along_y else (entry[0] > cx))
    flip_side = entry is not None and ((entry[0] > cx) if along_y else (entry[1] > cy))
    flip_side = flip_side != swap_side  # swap_side: the other flight first (so the arrival is on the other side)
    fx = flip_side if along_y else flip_long
    fy = flip_long if along_y else flip_side

    def mir(pt):
        return (2 * cx - pt[0] if fx else pt[0], 2 * cy - pt[1] if fy else pt[1])
    lines = [[mir(q) for q in ln] for ln in lines]
    flights = [[[mir(q) for q in ln] for ln in fl] for fl in flights]
    landings = [core.normalize_ccw([mir(q) for q in ring]) for ring in landings]
    gap = [[mir(q) for q in ln] for ln in gap]
    arrow = [mir(q) for q in arrow]
    well = core.normalize_ccw([mir(q) for q in well])
    arrival = mir(arrival)  # where you step off at the top
    exit_dir = (-ex[0] if fx else ex[0], -ex[1] if fy else ex[1])
    return {"kind": kind if kind in ("l", "straight") else "u", "tread_lines": lines, "gap_lines": gap, "arrow": arrow,
            "flights": flights, "rails": rails, "landings": landings, "risers": risers, "arrival": arrival,
            "exit_dir": exit_dir, "entry": entry, "well": well, "lobby": lobby,
            "riser_height": floor_height / risers, "tread": T, "flight_width": flight_w,
            "required_length": required, "available_length": long_side, "fits": fits}


def _dim(p1, p2, direction, distance, units, kind="auto", dim_id=None) -> dict:
    value = core.edge_length(p1, p2)
    return {"id": dim_id, "p1": p1, "p2": p2, "dir": direction, "distance": distance, "value": value,
            "text": format_length(value, units), "kind": kind}


def _chain(values: list[float], min_gap: float = 150.0) -> list[float]:
    vals = sorted(values)
    out: list[float] = []
    for v in vals:
        if not out or v - out[-1] > min_gap:
            out.append(v)
    return out


def _cross_thickness(walls: list[Wall], axis: str, v: float, at: float) -> float:
    """Thickness of a wall perpendicular to a footprint face, crossing it at ``v``.
    ``axis`` is the face direction ("x" for bottom/top faces)."""
    best = 0.0
    for w in walls:
        (ax, ay), (bx, by) = w.a, w.b
        if axis == "x" and abs(ax - bx) < 1 and abs(ax - v) < 1 and min(ay, by) - 1 <= at <= max(ay, by) + 1:
            best = max(best, w.thickness)
        if axis == "y" and abs(ay - by) < 1 and abs(ay - v) < 1 and min(ax, bx) - 1 <= at <= max(ax, bx) + 1:
            best = max(best, w.thickness)
    return best


def auto_dimensions(floor_rooms: list[Room], outer: Optional[Polygon], units: str,
                    walls: Optional[list[Wall]] = None, style: str = "faces") -> list[dict]:
    """Exterior dimension chains on all four faces plus overall dimensions.

    ``faces`` (Kerala drafting practice): each chain alternates wall thickness and
    clear internal size, e.g. .23 / 3.60 / .12 / 2.40 / .23. ``centreline``: stops
    at wall centrelines with the ends moved to the outer faces. Either way the
    chain adds up to the overall dimension."""
    if outer is None or outer.is_empty or not floor_rooms:
        return []
    walls = walls or []
    ominx, ominy, omaxx, omaxy = outer.bounds
    pts = [(p.x, p.y) for r in floor_rooms for p in r.polygon]
    cminx = min(x for x, _ in pts)
    cmaxx = max(x for x, _ in pts)
    cminy = min(y for _, y in pts)
    cmaxy = max(y for _, y in pts)
    dims: list[dict] = []

    def chain(values, lo, hi, axis, at, make):
        if style == "faces":
            stops = [lo, hi]
            for v in _chain(values, 1.0):
                t = _cross_thickness(walls, axis, v, at)
                stops += [v - t / 2, v + t / 2] if t else [v]
            stops = sorted(min(max(x, lo), hi) for x in stops)
        else:
            stops = [lo] + _chain([v for v in values if lo + 1 < v < hi - 1], 200.0) + [hi]
        clean = [stops[0]]
        for x in stops[1:]:
            if x - clean[-1] > 20:
                clean.append(x)
        clean[-1] = hi
        for a, b in zip(clean, clean[1:]):
            dims.append(make(a, b))

    chain([x for x, y in pts if abs(y - cminy) < 1], ominx, omaxx, "x", cminy, lambda a, b: _dim((a, ominy), (b, ominy), (0, -1), 700, units, "chain"))
    chain([x for x, y in pts if abs(y - cmaxy) < 1], ominx, omaxx, "x", cmaxy, lambda a, b: _dim((a, omaxy), (b, omaxy), (0, 1), 700, units, "chain"))
    chain([y for x, y in pts if abs(x - cminx) < 1], ominy, omaxy, "y", cminx, lambda a, b: _dim((ominx, a), (ominx, b), (-1, 0), 700, units, "chain"))
    chain([y for x, y in pts if abs(x - cmaxx) < 1], ominy, omaxy, "y", cmaxx, lambda a, b: _dim((omaxx, a), (omaxx, b), (1, 0), 700, units, "chain"))
    dims.append(_dim((ominx, ominy), (omaxx, ominy), (0, -1), 1400, units, "overall"))
    dims.append(_dim((ominx, ominy), (ominx, omaxy), (-1, 0), 1400, units, "overall"))
    return dims


# ----------------------------------------------------------------------------
# main entry
# ----------------------------------------------------------------------------
def derive_floor(model: BuildingModel, floor: Floor) -> dict:
    units = model.project.display_units
    ws = model.building.walls
    tags = compute_tags(floor)  # derivation never mutates the model
    rooms = {r.id: r for r in floor.rooms}
    walls, open_edges, lines = derive_walls(floor, ws.exterior_thickness, ws.interior_thickness)
    wall_polys = [wall_polygon(w) for w in walls]
    wall_union = unary_union(wall_polys) if wall_polys else Polygon()

    openings = [resolve_opening(op, rooms, walls, lines, tags.get(op.id, "")) for op in floor.openings]
    cuts = [o.pop("cut") for o in openings if "cut" in o]
    wall_cut = wall_union.difference(unary_union(cuts)) if cuts else wall_union

    room_out = []
    enclosed_polys, open_polys = [], []
    for r in floor.rooms:
        xy = room_xy(r)
        if len(xy) < 3:
            continue
        poly = Polygon(xy)
        if not poly.is_valid:
            room_out.append({"id": r.id, "name": r.name, "type": r.type.value, "polygon": xy, "valid": False,
                             "locked": r.locked, "attached_to": r.attached_to})
            continue
        (open_polys if r.type in OPEN_ROOM_TYPES else enclosed_polys).append(poly)
        clear_geom = poly.difference(wall_union)
        clear = _largest(clear_geom)
        cminx, cminy, cmaxx, cmaxy = clear.bounds if clear is not None else (0, 0, 0, 0)
        label = poly.representative_point() if clear is None else clear.representative_point()
        if clear is not None and core.is_axis_rect(xy):
            label = clear.centroid
        entry = {
            "id": r.id, "name": r.name, "type": r.type.value, "polygon": xy, "valid": True,
            "locked": r.locked, "attached_to": r.attached_to, "furniture_turn": r.furniture_turn,
            "floor_finish": r.floor_finish, "wall_colour": r.wall_colour,
            "is_rect": core.is_axis_rect(xy),
            "centerline_area": poly.area,
            "clear_area": clear_geom.area,
            "clear_rings": _rings(clear_geom),
            "clear_width": cmaxx - cminx, "clear_depth": cmaxy - cminy,
            "label_pos": (label.x, label.y),
            "label": f"{format_length(cmaxx - cminx, units)} x {format_length(cmaxy - cminy, units)}" + ("" if core.is_axis_rect(xy) else " overall"),
            "area_label": format_area(clear_geom.area, units),
        }
        if r.type == RoomType.staircase and clear is not None:
            top = floor.id == model.building.floors[-1].id
            if top and model.building.roof.kind != "flat":
                entry["stairwell"] = True  # sloped roof: nothing to climb to, the stair from below arrives here
            else:
                way_in = [o for o in openings if o.get("valid") and o["kind"] in ("door", "opening") and r.id in (o["room_id"], o.get("other_room"))]
                door_at = None
                if way_in:
                    (sx, sy), (ex, ey) = way_in[0]["start"], way_in[0]["end"]
                    door_at = ((sx + ex) / 2, (sy + ey) / 2)
                entry["stair"] = stair_geometry(clear, floor.floor_height, door_at, kind=r.stair_kind or "u")
        room_out.append(entry)

    enclosed_union = unary_union(enclosed_polys) if enclosed_polys else Polygon()
    enclosed_builtup = enclosed_union.buffer(ws.exterior_thickness / 2, join_style=2) if not enclosed_union.is_empty else Polygon()
    open_union = unary_union(open_polys) if open_polys else Polygon()
    covered_open = open_union.difference(enclosed_builtup) if not open_union.is_empty else Polygon()
    all_union = unary_union(enclosed_polys + open_polys) if (enclosed_polys or open_polys) else Polygon()
    outer = unary_union([enclosed_builtup, covered_open]) if not all_union.is_empty else None

    user_dims = []
    for dm in floor.dimensions:
        p1, p2 = (dm.p1.x, dm.p1.y), (dm.p2.x, dm.p2.y)
        d = core.unit(p1, p2)
        user_dims.append(_dim(p1, p2, (-d[1], d[0]), dm.offset, units, "user", dm.id))

    carpet = sum(r["clear_area"] for r in room_out if r.get("valid") and RoomType(r["type"]) not in OPEN_ROOM_TYPES)
    return {
        "floor_id": floor.id,
        "name": floor.name,
        "level": floor.level,
        "walls": [{"id": w.id, "a": w.a, "b": w.b, "thickness": w.thickness, "kind": w.kind,
                   "rooms": sorted(w.rooms())} for w in walls],
        "wall_rings": _rings(wall_cut),
        "open_edges": open_edges,
        "openings": openings,
        "rooms": room_out,
        "dimensions": auto_dimensions(floor.rooms, outer, units, walls, model.project.dimension_style) + user_dims,
        "annotations": [{"id": a.id, "position": (a.position.x, a.position.y), "text": a.text, "height": a.height} for a in floor.annotations],
        "columns": [{"id": c.id, "position": (c.position.x, c.position.y), "size_x": c.size_x, "size_y": c.size_y,
                     "placeholder": c.placeholder} for c in floor.columns],
        "furniture": [{"id": f.id, "kind": f.kind, "position": (f.position.x, f.position.y), "rotation_deg": f.rotation_deg}
                      for f in floor.furniture],
        "footprint_rings": _rings(outer) if outer is not None else [],
        "areas": {
            "enclosed_builtup": enclosed_builtup.area,
            "covered_open": covered_open.area,
            "total_builtup": enclosed_builtup.area + covered_open.area,
            "carpet": carpet,
        },
        "_shapes": {"wall_union": wall_union, "outer": outer, "enclosed_union": enclosed_union, "all_union": all_union,
                    "walls": walls, "lines": lines},
    }


RELATIVE_SIDES = {  # road side -> {sheet side: relative side}
    "S": {"S": "front", "N": "rear", "W": "left", "E": "right"},
    "N": {"N": "front", "S": "rear", "E": "left", "W": "right"},
    "W": {"W": "front", "E": "rear", "N": "left", "S": "right"},
    "E": {"E": "front", "W": "rear", "S": "left", "N": "right"},
}


def measured_setbacks(plot_xy: list[tuple[float, float]], outer, road_side: Optional[str]) -> dict:
    """Minimum distance from the building's outer face to plot edges on each side."""
    if len(plot_xy) < 3 or outer is None or outer.is_empty:
        return {}
    xy = core.normalize_ccw(plot_xy)
    by_side: dict[str, float] = {}
    for i in range(len(xy)):
        a, b = core.edge(xy, i)
        d = core.unit(a, b)
        nx, ny = d[1], -d[0]  # outward normal of a CCW edge
        side = max((("E", nx), ("W", -nx), ("N", ny), ("S", -ny)), key=lambda t: t[1])[0]
        dist = outer.distance(LineString([a, b]))
        by_side[side] = min(by_side.get(side, math.inf), dist)
    avg = average_setbacks(xy, outer)
    out = {"sheet": by_side, "average_sheet": avg}
    if road_side:
        out["relative"] = {RELATIVE_SIDES[road_side][k]: v for k, v in by_side.items()}
        out["average"] = {RELATIVE_SIDES[road_side][k]: v for k, v in avg.items()}
    return out


def average_setbacks(plot_xy: list[tuple[float, float]], outer, samples: int = 40) -> dict:
    """Average yard on each side: the yard's area divided by its width (Kerala building rules TABLE 4 note), measured as the
    mean distance from the building's outermost face to the plot boundary straight out across the building's width."""
    import shapely
    plot = Polygon(plot_xy)
    if not plot.is_valid:
        plot = plot.buffer(0)
    bx0, by0, bx1, by1 = outer.bounds
    far = 1e8
    out: dict[str, float] = {}
    for side, (ux, uy) in (("N", (0, 1)), ("S", (0, -1)), ("E", (1, 0)), ("W", (-1, 0))):
        lo, hi = (bx0, bx1) if ux == 0 else (by0, by1)
        ds = []
        for k in range(samples):
            s = lo + (hi - lo) * (k + 0.5) / samples
            line = LineString([(s, -far), (s, far)]) if ux == 0 else LineString([(-far, s), (far, s)])
            b, p = outer.intersection(line), plot.intersection(line)
            if b.is_empty or p.is_empty:
                continue
            bmax = max(x * ux + y * uy for x, y in shapely.get_coordinates(b))
            pmax = max(x * ux + y * uy for x, y in shapely.get_coordinates(p))
            if pmax > bmax:
                ds.append(pmax - bmax)
        if ds:
            out[side] = sum(ds) / len(ds)
    return out


def derive_site(model: BuildingModel) -> dict:
    """Roads as strips outside the plot side they run along, and access points on the boundary."""
    from app.geometry.operations import implicit_roads

    xy = core.normalize_ccw(core.to_xy(model.plot.boundary)) if len(model.plot.boundary) >= 3 else []
    roads, access = [], []
    for r in implicit_roads(model):
        idx = core.find_edge_by_side(xy, r.side) if xy else None
        if idx is None:
            roads.append({"id": r.id, "name": r.name, "side": r.side, "width": r.width, "primary": r.primary, "source": r.source, "polygon": None})
            continue
        a, b = core.edge(xy, idx)
        d = core.unit(a, b)
        out = (d[1], -d[0])  # outward normal of a CCW edge
        ext = 3000.0  # draw the road a little beyond the plot corners
        w = r.width or 1000.0
        p0 = (a[0] - d[0] * ext, a[1] - d[1] * ext)
        p1 = (b[0] + d[0] * ext, b[1] + d[1] * ext)
        poly = [p0, p1, (p1[0] + out[0] * w, p1[1] + out[1] * w), (p0[0] + out[0] * w, p0[1] + out[1] * w)]
        mid = ((a[0] + b[0]) / 2 + out[0] * w / 2, (a[1] + b[1]) / 2 + out[1] * w / 2)
        label = f"{r.width / 1000:.2f} M WIDE ROAD" if r.width else "ROAD (width not recorded)"
        roads.append({"id": r.id, "name": r.name, "side": r.side, "width": r.width, "primary": r.primary, "source": r.source,
                      "polygon": poly, "edge": [a, b], "label": label, "label_pos": mid,
                      "label_angle": math.degrees(math.atan2(d[1], d[0])) % 180})
    for ap in model.plot.access_points:
        idx = core.find_edge_by_side(xy, ap.side) if xy else None
        if idx is None:
            continue
        a, b = core.edge(xy, idx)
        d = core.unit(a, b)
        s0 = (a[0] + d[0] * ap.offset, a[1] + d[1] * ap.offset)
        s1 = (s0[0] + d[0] * ap.width, s0[1] + d[1] * ap.width)
        access.append({"id": ap.id, "kind": ap.kind, "side": ap.side, "a": s0, "b": s1, "width": ap.width})
    from app.geometry.services import service_report
    return {"roads": roads, "access_points": access, "boundary_source": model.plot.boundary_source, "services": service_report(model)}


def _stack_stairs(model: BuildingModel, floors: list[dict]) -> None:
    """A stair over the stair of the floor below continues it: the same flights, one storey higher. Each flight then has
    a full storey of headroom over the one below, and the climb goes on from the landing where you arrive, instead of
    the upper flights starting from that floor's own door and running the other way over the lower ones."""
    for lo, hi, fl in zip(floors, floors[1:], model.building.floors[1:]):
        for r in hi["rooms"]:
            if not r.get("stair") or not r.get("clear_rings"):
                continue
            up = Polygon(r["clear_rings"][0][0])
            for q in lo["rooms"]:
                st = q.get("stair")
                if st and q.get("clear_rings") and up.intersection(Polygon(q["clear_rings"][0][0])).area >= 0.9 * up.area:
                    # shortcut: a straight stair stacks the same way round (no switchback); fine while the arrival end has floor
                    r["stair"] = {**stair_geometry(up, fl.floor_height, st["entry"], kind=st.get("kind", "u")), "stacked": True}
                    break


def derive_model(model: BuildingModel) -> dict:
    floors = [derive_floor(model, f) for f in model.building.floors]
    _stack_stairs(model, floors)
    plot_xy = core.to_xy(model.plot.boundary)
    plot_area = Polygon(plot_xy).area if len(plot_xy) >= 3 else 0.0
    total = sum(f["areas"]["total_builtup"] for f in floors)
    outer_all = unary_union([f["_shapes"]["outer"] for f in floors if f["_shapes"]["outer"] is not None]) if floors else None
    from app.geometry.site_works import site_works, tree_report
    site = derive_site(model)
    site["works"] = site_works(model, floors)
    site["trees"] = tree_report(model)
    from app.geometry.services import service_lines
    site["service_lines"] = service_lines(model, floors, site["works"]["roof"]["downpipes"])
    return {
        "floors": floors,
        "site": site,
        "plot": {"boundary": plot_xy, "area": plot_area,
                 "setbacks_measured": measured_setbacks(plot_xy, outer_all, model.plot.road_side)},
        "totals": {"builtup": total, "carpet": sum(f["areas"]["carpet"] for f in floors),
                   "ground_coverage": floors[0]["areas"]["total_builtup"] if floors else 0.0,
                   "far": (total / plot_area) if plot_area else None,
                   "coverage_ratio": (floors[0]["areas"]["total_builtup"] / plot_area) if plot_area and floors else None},
    }


def strip_private(derived: dict) -> dict:
    """Remove shapely objects so the result is JSON serialisable."""
    out = dict(derived)
    out["floors"] = [{k: v for k, v in f.items() if not k.startswith("_")} for f in derived["floors"]]
    return out
