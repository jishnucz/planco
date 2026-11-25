"""Deterministic layout generation for rectangular plots.

Approach (no fixed templates):
1. Build a room programme from the requirements (design-default sizes,
   overridden by user room requests, which become locked dimensions).
2. Size a rectangular footprint that fits inside the buildable area
   (plot minus setbacks, minus half the exterior wall).
3. Sample many slicing trees with a seeded RNG. Horizontal cuts order units
   front-to-rear by a zoning rank; vertical cuts are random. Composite units
   (bedroom + attached bath, sit-out + living, kitchen + work area) are split
   afterwards towards the side that best serves circulation and ventilation.
4. Reject candidates that violate hard circulation constraints, score the rest
   (area fit, proportions, exterior exposure, locked dimensions, preferences),
   and keep the best structurally distinct alternatives.
5. Transform into the plot frame, place doors/windows, then try to satisfy
   locked dimensions exactly with the same edge-move operations the editor uses.
   Any remaining deviation is reported, never hidden.

All cut positions are snapped to a modular grid (50 mm metric, 3 inch imperial).
"""
from __future__ import annotations

import copy
import math
import random
from dataclasses import dataclass, field
from typing import Optional

from shapely.geometry import Polygon as ShPolygon
from shapely.ops import unary_union

from app.geometry import core
from app.geometry.units import MM_PER_INCH, floor_to, round_to
from app.model.schema import (
    Assumption, BuildingModel, Floor, GenerationInfo, Point, Room, RoomRequest, RoomType,
)

# Design-default clear sizes (width, depth) in mm. These are drafting defaults, not regulations.
DEFAULT_CLEAR = {
    RoomType.sitout: (3000, 2100), RoomType.living: (4200, 3600), RoomType.dining: (3600, 3300),
    RoomType.kitchen: (3000, 2700), RoomType.work_area: (2400, 1800), RoomType.bedroom: (3600, 3300),
    RoomType.bath: (2400, 1500), RoomType.staircase: (2400, 4200), RoomType.store: (1800, 1500),
    RoomType.car_porch: (3000, 5800), RoomType.study: (3000, 3000), RoomType.prayer: (1800, 1500),
    RoomType.other: (3000, 3000),
}
MIN_CLEAR_GEN = {  # generator rejects narrower rooms (design sanity, not regulation)
    RoomType.bedroom: 2700, RoomType.living: 3000, RoomType.dining: 2400, RoomType.kitchen: 2100,
    RoomType.work_area: 1500, RoomType.bath: 1200, RoomType.staircase: 2100, RoomType.sitout: 1500,
    RoomType.store: 1200, RoomType.passage: 1000, RoomType.car_porch: 2700, RoomType.study: 2400,
    RoomType.prayer: 1200, RoomType.other: 1800,
}
RANK = {  # 0 = road side, 1 = rear
    "porch": 0.0, "entry": 0.05, "living": 0.15, "stair": 0.4, "dining": 0.5, "cbath": 0.6, "study": 0.4,
    "prayer": 0.45, "kitchen": 0.65, "store": 0.75, "passage": 0.7, "bed": 0.85, "other": 0.6,
}
HUB_UNITS = {"entry", "living", "dining", "passage"}
DOOR_CLEAR = 1350.0  # shared wall length needed for a 900 door with jambs


@dataclass
class Member:
    key: str
    type: RoomType
    name: str
    area: float  # centreline target area
    clear_w: Optional[float] = None
    clear_d: Optional[float] = None
    locked: bool = False


@dataclass
class Unit:
    kind: str
    primary: Member
    secondary: Optional[Member] = None

    @property
    def area(self) -> float:
        return self.primary.area + (self.secondary.area if self.secondary else 0.0)


@dataclass
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def w(self):
        return self.x1 - self.x0

    @property
    def d(self):
        return self.y1 - self.y0


@dataclass
class Candidate:
    rooms: list[tuple[Member, Rect, Optional[str]]]  # member, rect, attached-to member key
    score: float
    signature: frozenset
    footprint: Rect
    notes: list[str] = field(default_factory=list)


@dataclass
class GenerationResult:
    models: list[BuildingModel]
    conflicts: list[str]
    questions: list[str]


class Shape:
    """An orthogonal room made of a main rectangle plus extra rectangles (e.g. an
    L-shaped bedroom). Dimension properties refer to the main rectangle."""

    def __init__(self, rects: list[Rect]):
        self.rects = rects
        m = rects[0]
        self.x0, self.y0, self.x1, self.y1 = m.x0, m.y0, m.x1, m.y1

    @property
    def w(self):
        return self.x1 - self.x0

    @property
    def d(self):
        return self.y1 - self.y0


def _rl(x) -> list[Rect]:
    return x.rects if isinstance(x, Shape) else [x]


def _area(x) -> float:
    return sum(r.w * r.d for r in _rl(x))


def _shared_rect(a: Rect, b: Rect) -> float:
    if abs(a.x1 - b.x0) < 1 or abs(b.x1 - a.x0) < 1:
        return max(0.0, min(a.y1, b.y1) - max(a.y0, b.y0))
    if abs(a.y1 - b.y0) < 1 or abs(b.y1 - a.y0) < 1:
        return max(0.0, min(a.x1, b.x1) - max(a.x0, b.x0))
    return 0.0


def _shared(a, b) -> float:
    return sum(_shared_rect(x, y) for x in _rl(a) for y in _rl(b))


def _exterior_len(shape, fp: Rect) -> float:
    s = 0.0
    for r in _rl(shape):
        if abs(r.x0 - fp.x0) < 1: s += r.d
        if abs(r.x1 - fp.x1) < 1: s += r.d
        if abs(r.y0 - fp.y0) < 1: s += r.w
        if abs(r.y1 - fp.y1) < 1: s += r.w
    return s


def _onto_verandah(shape, rooms) -> bool:
    """Shares a wall long enough for a window with a sit-out (a verandah, KPBR 2019 Rule 41(3))."""
    return any(m.type == RoomType.sitout and min(r.w, r.d) <= 3000 + 230 and _shared(shape, r) >= 1200 for m, r, _ in rooms)


# ----------------------------------------------------------------------------
# programme
# ----------------------------------------------------------------------------
def build_programme(model: BuildingModel) -> tuple[list[Unit], list[str]]:
    req = model.requirements
    t = model.building.walls.interior_thickness
    notes: list[str] = []
    requests: dict[RoomType, list[RoomRequest]] = {}
    for rq in req.room_requests:
        requests.setdefault(rq.type, []).append(rq)

    def member(key: str, rtype: RoomType, name: str) -> Member:
        rq_list = requests.get(rtype, [])
        rq = rq_list.pop(0) if rq_list else None
        w, d = DEFAULT_CLEAR.get(rtype, (3000, 3000))
        locked = False
        if rq is not None:
            name = rq.name or name
            if rq.clear_width and rq.clear_depth:
                w, d, locked = rq.clear_width, rq.clear_depth, True
            elif rq.clear_width or rq.clear_depth:
                v = rq.clear_width or rq.clear_depth
                w = d = v
        area = (w + t) * (d + t)
        return Member(key, rtype, name, area, w if locked else None, d if locked else None, locked)

    units: list[Unit] = []
    if req.living:
        liv = member("living", RoomType.living, "Living")
        if req.sitout:
            units.append(Unit("entry", liv, member("sitout", RoomType.sitout, "Sit-out")))
        else:
            units.append(Unit("living", liv))
    elif req.sitout:
        notes.append("A sit-out without a living room is not supported by the generator; sit-out omitted.")
    if req.dining:
        units.append(Unit("dining", member("dining", RoomType.dining, "Dining")))
    if req.kitchen:
        k = member("kitchen", RoomType.kitchen, "Kitchen")
        units.append(Unit("kitchen", k, member("work", RoomType.work_area, "Work Area") if req.work_area else None))
    attached = min(req.attached_baths, req.bedrooms)
    if req.attached_baths > req.bedrooms:
        notes.append(f"{req.attached_baths} attached baths requested for {req.bedrooms} bedrooms; extra attached baths ignored.")
    for i in range(req.bedrooms):
        name = "Bedroom 1" if req.bedrooms > 1 else "Bedroom"
        name = f"Bedroom {i + 1}" if req.bedrooms > 1 else name
        bed = member(f"bed{i}", RoomType.bedroom, name)
        bath = member(f"bath{i}", RoomType.bath, f"Toilet {i + 1} (attached)") if i < attached else None
        units.append(Unit("bed", bed, bath))
    for i in range(req.common_baths):
        units.append(Unit("cbath", member(f"cbath{i}", RoomType.bath, "Common Toilet" if req.common_baths == 1 else f"Common Toilet {i + 1}")))
    if req.staircase or req.floors > 1:
        units.append(Unit("stair", member("stair", RoomType.staircase, "Staircase")))
    if req.store:
        units.append(Unit("store", member("store", RoomType.store, "Store")))
    if req.car_porch:
        units.append(Unit("porch", member("porch", RoomType.car_porch, "Car Porch")))
    for rtype in (RoomType.study, RoomType.prayer, RoomType.other):
        for rq in list(requests.get(rtype, [])):
            m = member(f"{rtype.value}{len(units)}", rtype, rq.name or rtype.value.title())
            units.append(Unit({RoomType.study: "study", RoomType.prayer: "prayer"}.get(rtype, "other"), m))
    for rtype, left in requests.items():
        for rq in left:
            notes.append(f"Room request '{rq.name or rtype.value}' did not match a room in the programme and was not used.")
    return units, notes


# ----------------------------------------------------------------------------
# slicing
# ----------------------------------------------------------------------------
def _child_penalty(units: list[Unit], w: float, d: float) -> float:
    if w <= 0 or d <= 0:
        return 99.0
    if len(units) == 1:
        u = units[0]
        ratio = max(w, d) / min(w, d)
        limit = 3.2 if u.secondary is not None else 1.7
        if u.primary.type in (RoomType.passage, RoomType.car_porch):
            limit = 6.0
        short_min = MIN_CLEAR_GEN.get(u.primary.type, 1500) + 115
        pen = max(0.0, ratio - limit) * 2.5
        if min(w, d) < short_min:
            pen += 6
        return pen
    # several units: avoid strips thinner than the smallest sensible room
    return 6.0 if min(w, d) < 2400 else 0.0


SMALL_AREA = 6.5e6  # units below this are stacked with another unit within a band
PASSAGE_DEPTH = 1200.0


def _ceil_to(v: float, module: float) -> float:
    return math.ceil(v / module - 1e-9) * module


def _need(u: Unit) -> float:
    return MIN_CLEAR_GEN.get(u.primary.type, 1500) + 115


def _need_width(u: Unit) -> float:
    """Minimum column width (local X) for a unit, honouring locked clear sizes."""
    if u.primary.locked:
        return u.primary.clear_w + 115
    return _need(u)


def _need_depth(u: Unit) -> float:
    """Minimum band depth (local Y) for a unit, honouring locked clear sizes."""
    if u.primary.locked:
        extra = MIN_CLEAR_GEN.get(u.secondary.type, 1200) + 115 if u.secondary is not None else 0.0
        return u.primary.clear_d + 115 + extra
    if u.primary.type == RoomType.car_porch:  # the car drives in from the road: a full parking bay deep (KPBR Rule 29(1))
        return 5500 + 115
    return _need(u)


def _columns(group: list[Unit], rng: Optional[random.Random], depth: float = 0.0) -> list[list[Unit]]:
    smalls = [u for u in group if u.area < SMALL_AREA and u.secondary is None]
    bigs = [u for u in group if u not in smalls]
    if rng:
        rng.shuffle(smalls)
    cols: list[list[Unit]] = []
    while len(smalls) >= 2:
        cols.append([smalls.pop(), smalls.pop()])
    if smalls:
        lone = smalls.pop()
        hosts = [u for u in bigs if u.secondary is None and u.kind in ("stair", "dining", "study", "other", "store")
                 and depth * u.area / (u.area + lone.area) >= _need(u) + 300
                 and depth * lone.area / (u.area + lone.area) >= _need(lone) - 300]
        if hosts:
            host = min(hosts, key=lambda u: u.area)
            bigs.remove(host)
            cols.append([host, lone])
        else:
            cols.append([lone])
    cols += [[u] for u in bigs]
    if rng:
        rng.shuffle(cols)
    return cols


def _band_penalty(group: list[Unit], width: float) -> float:
    area = sum(u.area for u in group)
    depth = area / width
    pen = 0.0
    if depth < 2800:
        pen += (2800 - depth) / 300
    if depth > 5600:
        pen += (depth - 5600) / 300
    for col in _columns(group, None, depth):
        cw = sum(u.area for u in col) / depth
        for u in col:
            ud = depth * u.area / sum(x.area for x in col)
            short, long_ = min(cw, ud), max(cw, ud)
            need = MIN_CLEAR_GEN.get(u.primary.type, 1500) + 115
            if short < need:
                pen += 3 + (need - short) / 300
            if u.secondary is not None:
                need_long = need + MIN_CLEAR_GEN.get(u.secondary.type, 1200) + 115
                if u.secondary.type == RoomType.sitout:
                    need_long = need + 1800  # sit-out strip across the front
                if long_ < need_long:
                    pen += 3 + (need_long - long_) / 300
            ratio = max(cw, ud) / max(min(cw, ud), 1)
            limit = 3.0 if u.secondary is not None else 1.8
            pen += max(0.0, ratio - limit) * 5
    return pen


def _waterfill(desired: list[float], mins: list[float], total: float) -> list[float]:
    """Sizes summing to ``total``, each >= its minimum, otherwise proportional to ``desired``."""
    if sum(mins) >= total:
        scale = total / max(sum(desired), 1e-9)
        return [d * scale for d in desired]
    fixed = [False] * len(desired)
    sizes = list(desired)
    for _ in range(len(desired) + 1):
        free_total = total - sum(m for m, f in zip(mins, fixed) if f)
        free_desired = sum(d for d, f in zip(desired, fixed) if not f)
        changed = False
        for i, d in enumerate(desired):
            if fixed[i]:
                sizes[i] = mins[i]
                continue
            sizes[i] = d * free_total / free_desired
            if sizes[i] < mins[i]:
                fixed[i] = True
                changed = True
        if not changed:
            break
    return [mins[i] if fixed[i] else sizes[i] for i in range(len(sizes))]


def _positions(start: float, sizes: list[float], module: float, end: float) -> list[float]:
    pos = [start]
    acc = start
    for size in sizes[:-1]:
        acc += size
        pos.append(round_to(acc, module))
    pos.append(end)
    return pos


def _partitions(n: int, k: int):
    from itertools import combinations
    for cuts in combinations(range(1, n), k - 1):
        yield list(cuts)


def _slice(units: list[Unit], rect: Rect, rng: random.Random, module: float, out: list[tuple[Unit, Rect]],
           memo: Optional[dict] = None):
    """Band slicing: rank-ordered bands from road to rear, columns within each
    band (small units stacked with a neighbour), optional corridor band."""
    passage = [u for u in units if u.kind == "passage"]
    order = sorted((u for u in units if u.kind != "passage"), key=lambda u: RANK.get(u.kind, 0.5) + rng.uniform(-0.12, 0.12))
    n = len(order)
    corridor = PASSAGE_DEPTH + 115 if passage else 0.0
    width = rect.w
    okey = ("order", tuple(id(u) for u in order), width)
    if memo is not None and okey in memo:
        options, weights = memo[okey]
    else:
        kinds = [frozenset(u.kind for u in order[i:i + 1]) for i in range(n)]
        options, weights = [], []
        for k in range(1, min(n, 4) + 1):
            for cuts in _partitions(n, k):
                bounds = list(zip([0] + cuts, cuts + [n]))
                groups = [order[i:j] for i, j in bounds]
                pen = 0.0
                for (i, j), g in zip(bounds, groups):
                    key = ("band", tuple(id(u) for u in g), width)
                    if memo is not None and key in memo:
                        pen += memo[key]
                    else:
                        v = _band_penalty(g, width)
                        if memo is not None:
                            memo[key] = v
                        pen += v
                # circulation: a band holding bedrooms must hold a hub or sit right behind a hub band / the corridor
                band_kinds = [frozenset().union(*kinds[i:j]) for i, j in bounds]
                first_bed = next((i for i, bk in enumerate(band_kinds) if "bed" in bk), None)
                for i, bk in enumerate(band_kinds):
                    if "bed" not in bk:
                        continue
                    hub_here = bool(bk & HUB_UNITS)
                    hub_prev = i > 0 and bool(band_kinds[i - 1] & HUB_UNITS)
                    via_corridor = bool(passage) and i == first_bed and i > 0
                    if not (hub_here or hub_prev or via_corridor):
                        pen += 8
                options.append(groups)
                weights.append(math.exp(-pen))
        if memo is not None:
            memo[okey] = (options, weights)
    groups = rng.choices(options, weights=weights, k=1)[0]
    total = sum(u.area for u in order)
    usable = rect.d - corridor
    # corridor goes in front of the first band that contains bedrooms
    corridor_before = next((i for i, g in enumerate(groups) if any(u.kind == "bed" for u in g)), None) if passage else None
    if corridor_before == 0:
        corridor_before = None
    if corridor_before is None:
        usable = rect.d
    band_cols = []
    band_min = []
    for group in groups:
        est_depth = usable * sum(u.area for u in group) / total
        cols = _columns(group, rng, est_depth)
        band_cols.append(cols)
        band_min.append(max(_ceil_to(sum(_need_depth(u) for u in col), module) + module for col in cols))
    depths = _waterfill([usable * sum(u.area for u in g) / total for g in groups], band_min, usable)
    y = rect.y0
    for gi, group in enumerate(groups):
        if corridor_before is not None and gi == corridor_before:
            yc = round_to(y + corridor, module)
            out.append((passage[0], Rect(rect.x0, y, rect.x1, yc)))
            y = yc
        y1 = rect.y1 if gi == len(groups) - 1 else round_to(y + depths[gi], module)
        band = Rect(rect.x0, y, rect.x1, y1)
        cols = band_cols[gi]
        area = sum(u.area for u in group)
        col_min = []
        for col in cols:
            u0 = col[0]
            if u0.primary.locked:
                col_min.append(_ceil_to(max(_need_width(u) for u in col), module))
            elif len(col) == 1 and u0.secondary is not None:
                ns = MIN_CLEAR_GEN.get(u0.secondary.type, 1200) + 115
                both = _need(u0) + ns
                col_min.append(_ceil_to(_need(u0) if band.d >= both + module else both, module) + module)
            else:
                col_min.append(_ceil_to(max(_need(u) for u in col), module) + module)
        widths = _waterfill([band.w * sum(u.area for u in col) / area for col in cols], col_min, band.w)
        xs = _positions(band.x0, widths, module, band.x1)
        for ci, col in enumerate(cols):
            x, x1 = xs[ci], xs[ci + 1]
            if len(col) == 1:
                out.append((col[0], Rect(x, band.y0, x1, band.y1)))
            else:
                a, b = col if rng.random() < 0.5 else col[::-1]
                carea = a.area + b.area
                ym = round_to(band.y0 + band.d * a.area / carea, module)
                ym = max(ym, band.y0 + _ceil_to(_need(a), module))
                ym = min(ym, band.y1 - _ceil_to(_need(b), module))
                ym = min(max(ym, band.y0 + module), band.y1 - module)
                out.append((a, Rect(x, band.y0, x1, ym)))
                out.append((b, Rect(x, ym, x1, band.y1)))
        y = y1


def _split_options(unit: Unit, r: Rect, module: float) -> list[tuple]:
    """Possible (primary, secondary, side) splits of a composite unit."""
    s = unit.secondary
    assert s is not None
    opts = []
    lo = MIN_CLEAR_GEN.get(s.type, 1200) + 115
    keep = MIN_CLEAR_GEN.get(unit.primary.type, 2400) + 115  # primary must stay usable
    for side in ("front", "rear", "left", "right"):
        if side in ("front", "rear"):
            depth = max(_ceil_to(lo, module), round_to(s.area / r.w, module))
            if unit.primary.locked and r.d - (unit.primary.clear_d + 115) >= lo - 1:
                depth = r.d - (unit.primary.clear_d + 115)
            if s.type == RoomType.sitout:
                depth = round_to(min(max(depth, 1800), 2700), module)
            if r.d - depth < keep:
                continue
            if side == "front":
                opts.append((Rect(r.x0, r.y0 + depth, r.x1, r.y1), Rect(r.x0, r.y0, r.x1, r.y0 + depth), side))
            else:
                opts.append((Rect(r.x0, r.y0, r.x1, r.y1 - depth), Rect(r.x0, r.y1 - depth, r.x1, r.y1), side))
        else:
            width = max(_ceil_to(lo, module), round_to(s.area / r.d, module))
            if unit.primary.locked and r.w - (unit.primary.clear_w + 115) >= lo - 1:
                width = r.w - (unit.primary.clear_w + 115)
            if r.w - width < keep:
                continue
            if side == "left":
                opts.append((Rect(r.x0 + width, r.y0, r.x1, r.y1), Rect(r.x0, r.y0, r.x0 + width, r.y1), side))
            else:
                opts.append((Rect(r.x0, r.y0, r.x1 - width, r.y1), Rect(r.x1 - width, r.y0, r.x1, r.y1), side))
    if s.type == RoomType.sitout:
        opts = [o for o in opts if o[2] != "rear"]
    if s.type == RoomType.bath and not unit.primary.locked:
        # a long thin strip makes a poor toilet: keep a corner of it and return the rest to the room
        extra = []
        for pr, sr, side in opts:
            along_x = side in ("front", "rear")
            length, thick = (sr.w, sr.d) if along_x else (sr.d, sr.w)
            if (length - 115) <= 2.0 * (thick - 115):
                continue
            lb = max(_ceil_to(2000 + 115, module), round_to(min(s.area / thick, length - 900), module))
            if length - lb < 900:
                continue
            for end in ("start", "end"):
                if along_x:
                    bx0 = sr.x0 if end == "start" else sr.x1 - lb
                    bath = Rect(bx0, sr.y0, bx0 + lb, sr.y1)
                    rest = Rect(sr.x0 + lb, sr.y0, sr.x1, sr.y1) if end == "start" else Rect(sr.x0, sr.y0, sr.x1 - lb, sr.y1)
                else:
                    by0 = sr.y0 if end == "start" else sr.y1 - lb
                    bath = Rect(sr.x0, by0, sr.x1, by0 + lb)
                    rest = Rect(sr.x0, sr.y0 + lb, sr.x1, sr.y1) if end == "start" else Rect(sr.x0, sr.y0, sr.x1, sr.y1 - lb)
                extra.append((Shape([pr, rest]), bath, side + "-corner"))
        opts = [o for o in opts if not ((o[1].w - 115) > 3.0 * (o[1].d - 115) or (o[1].d - 115) > 3.0 * (o[1].w - 115))] + extra
    return opts


def _evaluate(placed: list[tuple[Unit, Rect]], fp: Rect, module: float, prefs: dict, t_int: float):
    """Resolve composite splits, check hard constraints, compute score."""
    hubs = [r for u, r in placed if u.kind in HUB_UNITS]
    rooms: list[tuple[Member, Rect, Optional[str]]] = []
    for u, r in placed:
        if u.secondary is None:
            rooms.append((u.primary, r, None))
            continue
        best, best_s = None, -1e9
        for pr, sr, side in _split_options(u, r, module):
            sc = 0.0
            if u.kind == "entry":
                sc += (10 if side == "front" else 4) if abs(sr.y0 - fp.y0) < 1 else -100
            else:
                if max((_shared(pr, h) for h in hubs), default=0) < DOOR_CLEAR:
                    sc -= 100
                sc -= 3 * sum(1 for h in hubs if _shared(sr, h) > 0)
                sc += 2 if _exterior_len(sr, fp) > 0 else -4
                if u.primary.type in (RoomType.bedroom, RoomType.kitchen) and _exterior_len(pr, fp) < 1200:
                    sc -= 50  # the room itself needs the outside wall for its window, not only its toilet / work area
            sc -= abs(_area(sr) - u.secondary.area) / max(u.secondary.area, 1)
            sratio = max(sr.w - 115, sr.d - 115) / max(min(sr.w - 115, sr.d - 115), 1)
            sc -= max(0.0, sratio - 1.8) * 3
            if sc > best_s:
                best, best_s = (pr, sr), sc
        if best is None:
            return "composite split impossible"
        attach = u.primary.key if u.kind == "bed" else None
        rooms.append((u.primary, best[0], None))
        rooms.append((u.secondary, best[1], attach))

    by_key = {m.key: (m, r) for m, r, _ in rooms}
    hub_rects = [r for m, r, _ in rooms if m.type in (RoomType.living, RoomType.dining, RoomType.passage)]
    score = 0.0
    for m, r, att in rooms:
        cw, cd = r.w - t_int, r.d - t_int
        if min(cw, cd) < MIN_CLEAR_GEN.get(m.type, 1500):
            return f"{m.name} below minimum clear size"
        ratio = max(cw, cd) / min(cw, cd)
        if m.type != RoomType.passage and ratio > 1.6:
            score += (ratio - 1.6) * 6
        hard_ratio = 3.0 if m.type == RoomType.bath else 2.6
        if ratio > hard_ratio and m.type not in (RoomType.passage, RoomType.car_porch, RoomType.sitout):
            return f"{m.name} proportions too elongated"
        score += abs(_area(r) - m.area) / m.area * 8
        if m.locked:
            score += (min(abs(cw - m.clear_w) + abs(cd - m.clear_d), abs(cw - m.clear_d) + abs(cd - m.clear_w))) / 60
        ext = _exterior_len(r, fp)
        if m.type in (RoomType.bedroom, RoomType.kitchen, RoomType.bath, RoomType.work_area, RoomType.living) and ext < 900:
            score += 8 if m.type == RoomType.kitchen else 4
        if m.type in (RoomType.bedroom, RoomType.kitchen) and ext < 1200 and not _onto_verandah(r, rooms):
            return f"{m.name} has no outside wall for a window"  # KPBR 2019 Rule 41(1), (4)
        if m.type == RoomType.prayer and max((_shared(r, h) for h in hub_rects), default=0) < DOOR_CLEAR:
            return "prayer room not opening onto a common area"
        if m.type == RoomType.bedroom:
            if max((_shared(r, h) for h in hub_rects), default=0) < DOOR_CLEAR:
                return "bedroom not opening onto a common area"
        if m.type == RoomType.bath and att is None:
            nbr = [r2 for m2, r2, _ in rooms if m2.type in (RoomType.living, RoomType.dining, RoomType.passage, RoomType.work_area)]
            if max((_shared(r, h) for h in nbr), default=0) < 1200:  # 750 door + masonry each side
                return "common toilet not opening onto a common area"
        if m.type == RoomType.staircase:
            if max((_shared(r, h) for h in hub_rects), default=0) < 1100:
                return "staircase not adjoining a common area"
            treads = math.ceil(math.ceil(prefs.get("floor_height", 3000.0) / 190.0) / 2) - 1
            short, long_ = min(cw, cd), max(cw, cd)
            flight = min((short - 100) / 2, 1200.0)
            if long_ < treads * 250 + flight or flight < 750:
                return "staircase too small for a dog-legged flight"
        if m.type == RoomType.car_porch and abs(r.y0 - fp.y0) > 1:
            return "car porch not on the road side"
        if m.type == RoomType.car_porch and (cd < 5500 or cw * cd < 15e6):  # KPBR 2019 Rule 29(1): 15 m2, bay 5.5 m long, in the driving direction
            return "car porch smaller than a 15 m2 / 5.5 m parking bay"
        if m.type == RoomType.living and "sitout" not in by_key and not prefs.get("upper") and abs(r.y0 - fp.y0) > 1:  # upstairs family living may be anywhere
            return "living room not on the road side"
        if m.type == RoomType.store:
            nbr = [r2 for m2, r2, _ in rooms if m2.type in (RoomType.kitchen, RoomType.work_area, RoomType.dining)]
            if max((_shared(r, h) for h in nbr), default=0) < 1000:
                return "store not adjoining kitchen/work area/dining"
    if "kitchen" in by_key:
        k = by_key["kitchen"][1]
        suite = [k] + ([by_key["work"][1]] if "work" in by_key else [])
        if max(_exterior_len(x, fp) for x in suite) < 1200:
            return "kitchen and work area have no exterior wall"
        target = by_key.get("dining", by_key.get("living"))
        if target and _shared(k, target[1]) < DOOR_CLEAR:
            return "kitchen not adjoining dining"
    if "dining" in by_key and "living" in by_key and _shared(by_key["dining"][1], by_key["living"][1]) < 1500:
        return "dining not adjoining living"
    if "passage" in by_key:
        pr = by_key["passage"][1]
        if max((_shared(pr, by_key[k][1]) for k in ("living", "dining") if k in by_key), default=0) < 1200:
            return "passage not connected to living/dining"
    if prefs.get("stair_near_entrance") and "stair" in by_key and "living" in by_key:
        sr, lr = by_key["stair"][1], by_key["living"][1]
        dist = math.hypot((sr.x0 + sr.x1 - lr.x0 - lr.x1) / 2, (sr.y0 + sr.y1 - lr.y0 - lr.y1) / 2)
        score += dist / 800 + (0 if _shared(sr, lr) > 0 else 4)
    for a, b in prefs.get("pairs", []):
        ra = [r for m, r, _ in rooms if a in (m.type.value, m.name.lower(), m.key)]
        rb = [r for m, r, _ in rooms if b in (m.type.value, m.name.lower(), m.key)]
        if ra and rb and not any(_shared(x, y) > 900 for x in ra for y in rb):
            score += 6
    sig = frozenset(
        (min(m1.key, m2.key), max(m1.key, m2.key))
        for i, (m1, r1, _) in enumerate(rooms) for (m2, r2, _) in rooms[i + 1:] if _shared(r1, r2) > 600
    )
    return rooms, score, sig


# ----------------------------------------------------------------------------
# frames
# ----------------------------------------------------------------------------
@dataclass
class Frame:
    """Maps local layout coordinates (x across the frontage, y away from the road)
    onto the buildable rectangle in sheet coordinates."""
    side: str
    rect: tuple[float, float, float, float]  # sheet-space buildable rectangle (wall centrelines)
    mirror: bool = False

    @property
    def frontage(self) -> float:
        x0, y0, x1, y1 = self.rect
        return (x1 - x0) if self.side in ("S", "N") else (y1 - y0)

    @property
    def depth(self) -> float:
        x0, y0, x1, y1 = self.rect
        return (y1 - y0) if self.side in ("S", "N") else (x1 - x0)

    def to_sheet(self, x: float, y: float) -> tuple[float, float]:
        x0, y0, x1, y1 = self.rect
        if self.mirror:
            x = self.frontage - x
        if self.side == "S":
            return x0 + x, y0 + y
        if self.side == "N":
            return x1 - x, y1 - y
        if self.side == "W":  # facing east from the road, left is north
            return x0 + y, y1 - x
        return x1 - y, y0 + x  # E: facing west, left is south


def _plot_xy(model: BuildingModel) -> Optional[list[tuple[float, float]]]:
    xy = core.to_xy(model.plot.boundary)
    if len(xy) < 3 or not ShPolygon(xy).is_valid:
        return None
    return core.normalize_ccw(xy)


def generation_questions(model: BuildingModel) -> list[str]:
    q = []
    if _plot_xy(model) is None:
        q.append("Please enter the plot boundary (width and depth, the four measured sides and a diagonal, or corner coordinates).")
    if model.plot.road_side is None:
        q.append("Which side of the plot faces the road (N, S, E or W on the drawing)?")
    return q


def generate_layouts(model: BuildingModel, count: int = 3, seed: int = 1, samples: int = 700) -> GenerationResult:
    run = _generate_two_storey if model.requirements.floors >= 2 else _generate_single
    res = run(model, count, seed, samples)
    if res.models or not model.requirements.work_area or not any(c.startswith("No layout") for c in res.conflicts):
        return res
    # small plots: try again without a separate work area (often part of the kitchen in small Kerala houses)
    lean = model.model_copy(deep=True)
    lean.requirements.work_area = False
    res2 = run(lean, count, seed, samples)
    if not res2.models:
        return res
    for m in res2.models:
        m.requirements.work_area = True
        m.generation.conflicts = ["No separate work area: it did not fit on this plot. Use part of the kitchen, or ask for it to be added back."]             + list(m.generation.conflicts)
    return res2


def _yards(model: BuildingModel, plot_xy, assumptions: Optional[list] = None) -> dict:
    """Setbacks to design with: the recorded ones, else provisional yards from KPBR 2019 Rule 26(4) Table 4 (column (2)
    for Group A1, column (3) for small plots up to 125 m2), noted as assumptions."""
    sb = model.plot.setbacks
    small = len(plot_xy) >= 3 and ShPolygon(plot_xy).area <= 125e6
    defaults = (("front", 2000.0), ("rear", 1000.0), ("left", 600.0), ("right", 600.0)) if small else         (("front", 3000.0), ("rear", 1500.0), ("left", 1000.0), ("right", 1000.0))
    vals = {}
    for k, default in defaults:
        v = getattr(sb, k)
        if v is None:
            v = default
            if assumptions is not None:
                assumptions.append(Assumption(category="setback",
                                              text=f"{k.title()} setback not provided; {default / 1000:.1f} m from KPBR 2019 Table 4 "
                                                   f"({'small plot' if small else 'Group A1'}) was used. Confirm the applicable rules, provisos and site conditions."))
        vals[k] = v
    return vals


def _attach_side_porch(m: BuildingModel) -> bool:
    """Put a car porch beside the house at the road end (on the sit-out side when both sides have room), inside the
    buildable area: how many larger Kerala houses are planned. Returns False when there is no room."""
    from app.geometry.survey import buildable_polygon
    plot_xy = _plot_xy(m)
    side = m.plot.road_side
    f0 = m.building.floors[0]
    if len(plot_xy) < 3 or side not in ("S", "N", "E", "W") or not f0.rooms:
        return False
    region = buildable_polygon(plot_xy, side, _yards(m, plot_xy), extra=m.building.walls.exterior_thickness / 2)
    pts = [(p.x, p.y) for r in f0.rooms for p in r.polygon]
    x0, y0 = min(x for x, _ in pts), min(y for _, y in pts)
    x1, y1 = max(x for x, _ in pts), max(y for _, y in pts)
    W, D = 3000.0 + 230, 5800.0 + 230  # 15 m2 / 5.5 m bay (KPBR 2019 Rule 29(1)) as clear size, on wall centrelines
    cands = {"S": [(x0 - W, y0, x0, y0 + D), (x1, y0, x1 + W, y0 + D)], "N": [(x0 - W, y1 - D, x0, y1), (x1, y1 - D, x1 + W, y1)],
             "W": [(x0, y0 - W, x0 + D, y0), (x0, y1, x0 + D, y1 + W)], "E": [(x1 - D, y0 - W, x1, y0), (x1 - D, y1, x1, y1 + W)]}[side]
    sit = next((r for r in f0.rooms if r.type == RoomType.sitout), None)
    if sit is not None:
        sc = ShPolygon([(p.x, p.y) for p in sit.polygon]).centroid
        cands.sort(key=lambda c: ShPolygon(core.rect_xy(*c)).distance(sc))
    for c in cands:
        if region.buffer(1).contains(ShPolygon(core.rect_xy(*c))):
            f0.rooms.append(Room(name="Car Porch", type=RoomType.car_porch, polygon=core.to_points(core.normalize_ccw(core.rect_xy(*c)))))
            return True
    return False


def _generate_single(model: BuildingModel, count: int = 3, seed: int = 1, samples: int = 700) -> GenerationResult:
    from app.geometry.openings_auto import place_auto_openings
    from app.geometry.operations import apply_operation, SetRoomSize

    conflicts: list[str] = []
    questions = generation_questions(model)
    if questions:
        return GenerationResult([], conflicts, questions)
    from app.geometry.survey import buildable_polygon, largest_axis_rectangle

    plot_xy = _plot_xy(model)
    side = model.plot.road_side
    ws = model.building.walls
    imperial = model.project.display_units == "ft-in"
    module = 3 * MM_PER_INCH if imperial else 50.0

    assumptions: list[Assumption] = []
    vals = _yards(model, plot_xy, assumptions)
    # wall centrelines must stay half a wall inside the setback lines
    region = buildable_polygon(plot_xy, side, vals, extra=ws.exterior_thickness / 2)
    rect = largest_axis_rectangle(region, step=module * 2, prefer_side=side)
    if rect is None:
        conflicts.append("Nothing can be built inside the setbacks on this plot.")
        return GenerationResult([], conflicts, questions)
    if not core.is_axis_rect(plot_xy):
        assumptions.append(Assumption(category="generation",
                                      text="Irregular plot: the layout was generated inside the largest rectangle that fits within the setbacks. Check the building position and setbacks on the site plan."))
    base_frame = Frame(side, rect)
    bw, bd = floor_to(base_frame.frontage, module), floor_to(base_frame.depth, module)
    if bw < 4000 or bd < 4000:
        conflicts.append(f"Buildable area after setbacks is only {max(bw, 0) / 1000:.2f} m x {max(bd, 0) / 1000:.2f} m; no residential layout can be generated.")
        return GenerationResult([], conflicts, questions)

    units, notes = build_programme(model)
    conflicts.extend(notes)
    if not units:
        conflicts.append("No rooms requested.")
        return GenerationResult([], conflicts, questions)
    # a large plot: the house need not stretch across the whole buildable width (a 30 m wide strip house is not a
    # good plan); cap its frontage at a sensible proportion of what the rooms need
    est = sum(u.area for u in units) * 1.12
    wide = floor_to(max(math.sqrt(est) * 1.5, est / bd), module)
    large_plot = bw > wide
    if large_plot:  # each layout is centred on the frontage below, with yard on both sides
        bw = wide
    if model.requirements.bedrooms >= 3:
        units.append(Unit("passage", Member("passage", RoomType.passage, "Passage", (PASSAGE_DEPTH + 115) * bw)))
    need = sum(u.area for u in units)
    target = model.requirements.target_builtup_m2
    if target:
        # convert to centreline area roughly: subtract the half exterior wall band
        tgt_cl = target * 1e6 * 0.93
        factor = tgt_cl / need
        if factor < 0.8:
            conflicts.append(f"Target built-up area {target:.0f} m² is about {(1 - factor) * 100:.0f}% smaller than the requested rooms need at default sizes; rooms were sized to the target where not locked.")
        factor = min(max(factor, 0.75), 1.4)
        for u in units:
            for m in (u.primary, u.secondary):
                if m and not m.locked:
                    m.area *= factor
        need = sum(u.area for u in units)
    capacity = bw * bd
    if capacity * 1.02 < need <= capacity / 0.78:
        # small plot: shrink the unlocked rooms (at most about 20 %) instead of refusing; the minimum-size checks still apply
        factor = capacity * 0.98 / need
        for u in units:
            for m in (u.primary, u.secondary):
                if m and not m.locked:
                    m.area *= factor
        conflicts.append(f"Rooms were made about {(1 - factor) * 100:.0f}% smaller than the drafting defaults to fit the "
                         f"buildable area ({bw / 1000:.2f} m x {bd / 1000:.2f} m). Check the sizes.")
        need = sum(u.area for u in units)
    if need > capacity * 1.02:
        conflicts.append(
            f"The requested rooms need about {need / 1e6:.1f} m² (centreline) but the buildable footprint is {capacity / 1e6:.1f} m² "
            f"({bw / 1000:.2f} m x {bd / 1000:.2f} m). Reduce the room sizes or count, add a floor, or confirm smaller setbacks.")
        return GenerationResult([], conflicts, questions)

    widths = sorted({bw, floor_to(min(bw, max(math.sqrt(need * 0.8), need / bd)), module),
                     floor_to(min(bw, max(math.sqrt(need), need / bd)), module)}, reverse=True)
    prefs = {"stair_near_entrance": model.requirements.staircase_near_entrance,
             "floor_height": model.building.floors[0].floor_height,
             "pairs": [(a.lower(), b.lower()) for a, b in model.requirements.adjacent_pairs]}
    rng = random.Random(seed)
    cands: list[Candidate] = []
    rejections: dict[str, int] = {}
    memo: dict = {}

    def sample(units: list[Unit], need: float) -> None:
        for w in widths:
            if w < 4000:
                continue
            depths = sorted({min(bd, round_to(need / w * f, module)) for f in (1.0, 1.06, 1.12)})
            for d in depths:
                if d * w < need * 0.98:
                    continue
                fp = Rect(0, 0, w, d)
                for _ in range(samples // len(depths) + 1):
                    placed: list[tuple[Unit, Rect]] = []
                    _slice(units, fp, rng, module, placed, memo)
                    res = _evaluate(placed, fp, module, prefs, ws.interior_thickness)
                    if isinstance(res, str):
                        rejections[res] = rejections.get(res, 0) + 1
                        continue
                    rooms, score, sig = res
                    score += (w * d - need) / need * 5
                    cands.append(Candidate(rooms, score, sig, fp))

    sample(units, need)
    if not cands and not any(u.kind == "passage" for u in units) and model.requirements.bedrooms >= 2 \
            and need + (PASSAGE_DEPTH + 115) * bw <= capacity * 1.02:
        # wide, shallow footprints often need a corridor for the bedrooms behind the common rooms
        units = units + [Unit("passage", Member("passage", RoomType.passage, "Passage", (PASSAGE_DEPTH + 115) * bw))]
        need = sum(u.area for u in units)
        sample(units, need)
    if not cands:
        common = ", ".join(f"{k} ({v})" for k, v in sorted(rejections.items(), key=lambda kv: -kv[1])[:3])
        conflicts.append("No layout satisfying the circulation and size constraints was found for this footprint. "
                         f"Most frequent reasons among sampled layouts: {common or 'none sampled'}. "
                         "Try fewer or smaller rooms, a wider buildable area, or a different road side.")
        return GenerationResult([], conflicts, questions)

    cands.sort(key=lambda c: c.score)
    chosen: list[Candidate] = []
    # prefer clearly different layouts; if the plot allows fewer, relax to any different room arrangement
    for limit in (0.7, 0.9, 1.0):
        for c in cands:
            if len(chosen) >= count:
                break
            if c in chosen:
                continue
            if all(len(c.signature & o.signature) / max(len(c.signature | o.signature), 1) < limit and c.signature != o.signature
                   for o in chosen):
                chosen.append(c)
        if len(chosen) >= count:
            break

    models = []
    labels = "ABCDEFGH"
    for idx, cand in enumerate(chosen):
        m = copy.deepcopy(model)
        frame = Frame(side, rect, mirror=bool(idx % 2))
        off = round_to((frame.frontage - cand.footprint.w) / 2, module) if large_plot else 0.0
        floor = m.building.floors[0]
        floor.openings = []
        ids: dict[str, str] = {}
        staged = []
        for mem, r, att in cand.rooms:
            local = unary_union([ShPolygon(core.rect_xy(q.x0, q.y0, q.x1, q.y1)) for q in _rl(r)])
            pts = [frame.to_sheet(x + off, y) for x, y in list(local.exterior.coords)[:-1]]
            room = Room(name=mem.name, type=mem.type, polygon=core.to_points(core.normalize_ccw(pts)))
            ids[mem.key] = room.id
            staged.append((room, att))
        for room, att in staged:
            if att:
                room.attached_to = ids[att]
        floor.rooms = [room for room, _ in staged]
        # satisfy locked dimensions exactly where geometry allows
        lock_conflicts = []
        for mem, _, _ in cand.rooms:
            if not mem.locked:
                continue
            rid = ids[mem.key]
            cx, cy = (mem.clear_w, mem.clear_d) if side in ("S", "N") else (mem.clear_d, mem.clear_w)
            res = apply_operation(m, SetRoomSize(room_id=rid, clear_x=cx, clear_y=cy, floor_id=floor.id), strict=True)
            if res.ok:
                m = res.model
                floor = m.building.floors[0]
            else:
                lock_conflicts.append(f"{mem.name}: requested {mem.clear_w:.0f} x {mem.clear_d:.0f} mm clear could not be met exactly ({res.message})")
            for r in floor.rooms:
                if r.id == rid:
                    r.locked = True
        cand_conflicts = lock_conflicts + place_auto_openings(m, floor)
        m.assumptions = model.assumptions + assumptions + [
            Assumption(category="generation", text="Room sizes not specified by the user use drafting defaults and must be reviewed."),
            Assumption(category="generation", text="Door and window sizes/positions are draft defaults placed automatically."),
        ]
        m.generation = GenerationInfo(generator="slicing-v1", seed=seed, alternative_label=f"Option {labels[idx]}",
                                      score=round(cand.score, 2), conflicts=cand_conflicts)
        models.append(m)
    return GenerationResult(models, conflicts, questions)



# ----------------------------------------------------------------------------
# two storeys: ground floor first, then the first floor on the same footprint
# with the staircase in the same place (walls and stairs stack)
# ----------------------------------------------------------------------------
def _to_local(side: str, bb: tuple, X: float, Y: float) -> tuple[float, float]:
    """Inverse of Frame(side, bb).to_sheet (no mirror)."""
    x0, y0, x1, y1 = bb
    if side == "S":
        return X - x0, Y - y0
    if side == "N":
        return x1 - X, y1 - Y
    if side == "W":
        return y1 - Y, X - x0
    return Y - y0, x1 - X


def _pieces(fp: Rect, st: Rect) -> list[list[Rect]]:
    """Ways to cut the footprint minus the staircase into rectangles."""
    cols = [Rect(fp.x0, fp.y0, st.x0, fp.y1), Rect(st.x1, fp.y0, fp.x1, fp.y1),
            Rect(st.x0, fp.y0, st.x1, st.y0), Rect(st.x0, st.y1, st.x1, fp.y1)]
    rows = [Rect(fp.x0, fp.y0, fp.x1, st.y0), Rect(fp.x0, st.y1, fp.x1, fp.y1),
            Rect(fp.x0, st.y0, st.x0, st.y1), Rect(st.x1, st.y0, fp.x1, st.y1)]
    return [[r for r in opt if r.w > 1 and r.d > 1] for opt in (cols, rows)]


def _upper_units(beds: int, attached: int, common: int, t: float, extra: Optional[list] = None) -> list[Unit]:
    def mem(key, rtype, name):
        w, d = DEFAULT_CLEAR.get(rtype, (3000, 3000))
        return Member(key, rtype, name, (w + t) * (d + t))
    units = [Unit("living", mem("uliving", RoomType.living, "Family Living"))]
    for i in range(beds):
        bath = mem(f"ubath{i}", RoomType.bath, f"Toilet FF{i + 1} (attached)") if i < attached else None
        units.append(Unit("bed", mem(f"ubed{i}", RoomType.bedroom, f"Bedroom FF{i + 1}" if beds > 1 else "Bedroom FF"), bath))
    for i in range(common):
        units.append(Unit("cbath", mem(f"ucbath{i}", RoomType.bath, "Common Toilet FF")))
    for i, q in enumerate(extra or []):  # study, home theatre / gym: family rooms upstairs
        units.append(Unit("study" if q.type == RoomType.study else "other", mem(f"uextra{i}", q.type, q.name or q.type.value.title())))
    return units


def _upper_footprints(fp: Rect, st: Rect, need: float, module: float) -> list[Rect]:
    """First-floor outlines to try: when the upstairs rooms need much less than the ground floor, a smaller first floor
    that keeps the staircase (the rest of the ground floor becomes an open terrace, as in most Kerala houses) before the
    full footprint. Local frame: y = 0 is the road side."""
    out = []
    if need < 0.7 * fp.w * fp.d:
        d = math.ceil(need * 1.2 / fp.w / module) * module
        w = math.ceil(need * 1.2 / fp.d / module) * module
        cands = [Rect(fp.x0, fp.y1 - d, fp.x1, fp.y1),   # terrace at the front, over the road side
                 Rect(fp.x0, fp.y0, fp.x1, fp.y0 + d),   # terrace at the back
                 Rect(fp.x0, fp.y0, fp.x0 + w, fp.y1), Rect(fp.x1 - w, fp.y0, fp.x1, fp.y1)]
        # staircase in the middle: a band across the house around it (terraces on both sides)
        cy = min(max((st.y0 + st.y1) / 2 - d / 2, fp.y0), fp.y1 - d)
        cx = min(max((st.x0 + st.x1) / 2 - w / 2, fp.x0), fp.x1 - w)
        cands += [Rect(fp.x0, round_to(cy, module), fp.x1, round_to(cy, module) + d), Rect(round_to(cx, module), fp.y0, round_to(cx, module) + w, fp.y1)]
        for r in cands:
            if min(r.w, r.d) >= 2700 and r.x0 <= st.x0 + 1 and r.x1 >= st.x1 - 1 and r.y0 <= st.y0 + 1 and r.y1 >= st.y1 - 1:
                out.append(r)
    return out + [fp]


def _upper_layout(units: list[Unit], fp: Rect, st: Rect, module: float, prefs: dict, t_int: float, rng: random.Random,
                  samples: int, keep: int = 6) -> list[list[tuple[Member, Rect, Optional[str]]]]:
    """The best few distinct first-floor arrangements, best first."""
    stair = Unit("stair", Member("ustair", RoomType.staircase, "Staircase", st.w * st.d))
    found: dict[frozenset, tuple[float, list]] = {}
    for pieces in _pieces(fp, st):
        thin = [r for r in pieces if min(r.w, r.d) < 2400]
        big = [r for r in pieces if min(r.w, r.d) >= 2400]
        if not big:
            continue
        fixed = [(stair, st)] + [(Unit("passage", Member(f"ulobby{i}", RoomType.passage, "Lobby", r.w * r.d)), r)
                                 for i, r in enumerate(thin)]
        for _ in range(samples):
            # spread the units over the large pieces roughly by area; every piece gets at least one
            order = units[:]
            rng.shuffle(order)
            groups: list[list[Unit]] = [[] for _ in big]
            for i in range(min(len(big), len(order))):
                groups[i].append(order[i])
            for u in order[len(big):]:
                gi = max(range(len(big)), key=lambda k: big[k].w * big[k].d - sum(x.area for x in groups[k]) + rng.uniform(0, 4e6))
                groups[gi].append(u)
            if any(not g for g in groups):
                continue
            placed = list(fixed)
            for g, r in zip(groups, big):
                _slice(g, r, rng, module, placed, {})
            res = _evaluate(placed, fp, module, prefs, t_int)
            if isinstance(res, str):
                continue
            rooms, score, sig = res
            if sig not in found or score < found[sig][0]:
                found[sig] = (score, rooms)
    return [rooms for _, rooms in sorted(found.values(), key=lambda v: v[0])[:keep]]


def _with_first_floor(gm: BuildingModel, req, rooms, stair: Room, frame: "Frame", place_auto_openings) -> Optional[BuildingModel]:
    """Ground-floor option ``gm`` plus a first floor from ``rooms``; None when a first-floor room cannot be reached from the stair."""
    from app.geometry.derive import derive_model
    from app.geometry.validate import validate_model
    gf = gm.building.floors[0]
    m = gm.model_copy(deep=True)
    m.requirements = req.model_copy(deep=True)
    ff = Floor(name="First Floor", level=1, elevation=gf.elevation + gf.floor_height, floor_height=gf.floor_height)
    ids: dict[str, str] = {}
    staged = []
    for mem, r, att in rooms:
        if mem.type == RoomType.staircase:
            sheet = [(p.x, p.y) for p in stair.polygon]  # exactly the ground-floor staircase
        else:
            local = unary_union([ShPolygon(core.rect_xy(q.x0, q.y0, q.x1, q.y1)) for q in _rl(r)])
            sheet = [frame.to_sheet(x, y) for x, y in list(local.exterior.coords)[:-1]]
        room = Room(name=mem.name, type=mem.type, polygon=core.to_points(core.normalize_ccw(sheet)))
        ids[mem.key] = room.id
        staged.append((room, att))
    for room, att in staged:
        if att:
            room.attached_to = ids[att]
    ff.rooms = [room for room, _ in staged]
    m.building.floors = [m.building.floors[0], ff]
    extra = place_auto_openings(m, ff)
    issues = validate_model(m, derive_model(m))
    if any(i["code"] == "room_unreachable" and i.get("floor_id") == ff.id for i in issues):
        return None
    m.generation.conflicts = list(m.generation.conflicts) + extra
    return m


def _generate_two_storey(model: BuildingModel, count: int, seed: int, samples: int) -> GenerationResult:
    """Try bedroom splits between the floors, the even split first, until one gives layouts."""
    beds = model.requirements.bedrooms
    even = beds - (beds + 1) // 2
    splits = sorted(range(0, beds + 1), key=lambda g: (abs(g - even), -g))
    most_up = 4 if beds >= 5 else 3  # big houses: up to four bedrooms upstairs, so the ground floor is not overcrowded
    splits = [g for g in splits if beds - g <= most_up] or [even]
    first = None
    for g in splits:
        res = _two_storey_split(model, g, count, seed, samples)
        if res.models:
            if g != even:
                res.conflicts.insert(0, f"An even split of the bedrooms did not fit; this layout has {g} bedroom(s) on the ground floor "
                                        f"and {beds - g} on the first floor.")
            return res
        first = first or res
    return first


def _two_storey_split(model: BuildingModel, ground_beds: int, count: int, seed: int, samples: int) -> GenerationResult:
    from app.geometry.openings_auto import place_auto_openings
    req = model.requirements
    upper = req.bedrooms - ground_beds
    upper_att = min(upper, req.attached_baths)  # upstairs bedrooms get their own toilets first (no toilet on the landing otherwise)
    ground_att = min(ground_beds, req.attached_baths - upper_att)
    upper_common = 1 if upper > upper_att else 0
    g = model.model_copy(deep=True)
    # a study and a home theatre / gym go upstairs with the family living; the ground floor keeps the prayer room
    up_extra = [q for q in g.requirements.room_requests if q.type in (RoomType.study, RoomType.other) and not (q.clear_width and q.clear_depth)]
    g.requirements.room_requests = [q for q in g.requirements.room_requests if q not in up_extra]
    g.requirements.floors = 1
    g.requirements.staircase = True
    g.requirements.bedrooms = ground_beds
    g.requirements.attached_baths = ground_att
    if ground_beds == 0 and g.requirements.common_baths == 0:
        g.requirements.common_baths = 1  # keep a toilet on the ground floor
    if req.target_builtup_m2:
        g.requirements.target_builtup_m2 = req.target_builtup_m2 / 2
    # a few more ground-floor options than asked for: some staircase positions leave no workable first floor
    res = _generate_single(g, count=max(count, 4), seed=seed, samples=samples)
    if not res.models:
        return res
    conflicts = list(res.conflicts)
    if req.floors > 2:
        conflicts.append(f"{req.floors} floors requested; the generator lays out two. Add further floors with 'add floor' and revise them.")
    side = model.plot.road_side
    module = 3 * MM_PER_INCH if model.project.display_units == "ft-in" else 50.0
    t_int = model.building.walls.interior_thickness
    rng = random.Random(seed + 7)
    models = []
    for gm in res.models:
        gf = gm.building.floors[0]
        pts = [(p.x, p.y) for r in gf.rooms for p in r.polygon]
        bb = (min(x for x, _ in pts), min(y for _, y in pts), max(x for x, _ in pts), max(y for _, y in pts))
        stair = next((r for r in gf.rooms if r.type == RoomType.staircase), None)
        if stair is None:
            continue
        lx, ly = zip(*(_to_local(side, bb, p.x, p.y) for p in stair.polygon))
        frame = Frame(side, bb)
        fp = Rect(0, 0, frame.frontage, frame.depth)
        st = Rect(min(lx), min(ly), max(lx), max(ly))
        prefs = {"stair_near_entrance": False, "floor_height": gf.floor_height, "pairs": [], "upper": True}
        units = _upper_units(upper, upper_att, upper_common, t_int, up_extra)
        m = None
        for ufp in _upper_footprints(fp, st, sum(u.area for u in units) + st.w * st.d, module):
            for rooms in _upper_layout(units, ufp, st, module, prefs, t_int, rng, max(60, samples // 6) * max(1, len(units) - 4)):  # more rooms upstairs: more tries
                m = _with_first_floor(gm, req, rooms, stair, frame, place_auto_openings)
                if m is not None:
                    break  # otherwise doors could not connect every room; try the next arrangement
            if m is not None:
                break
        if m is not None:
            shared = [f"First floor: {upper - upper_att} bedroom(s) use the first-floor common toilet."] if upper_common else []
            m.generation.conflicts = list(m.generation.conflicts) + shared
            m.assumptions = list(m.assumptions) + [Assumption(
                category="generation",
                text=f"Two storeys: {ground_beds} bedroom(s) on the ground floor and {upper} on the first floor (where it needs less room, part of "
                     "the ground floor roof is left as an open terrace), with "
                     "the staircase in the same place. Structural design (columns, beams, slab) is not done by this tool.")]
            models.append(m)
            if len(models) == count:
                break
    if not models:
        conflicts.append("The ground floor fits, but no first-floor arrangement with the staircase in the same place was found. "
                         "Try fewer bedrooms upstairs or a different layout option.")
    return GenerationResult(models, conflicts, res.questions)


def generate_with_fallback(model: BuildingModel, count: int = 3, seed: int = 1) -> tuple[GenerationResult, str]:
    """``_generate_with_fallback``; when fixed room sizes (for example read from a sketch) make every layout fail, the same
    rooms are tried again at workable sizes, and the note says so."""
    res, note = _generate_with_fallback(model, count, seed)
    if res.models:
        return res, note
    base = model
    if any(q.clear_width and q.clear_depth for q in model.requirements.room_requests):
        free = model.model_copy(deep=True)
        for q in free.requirements.room_requests:
            q.clear_width = q.clear_depth = None
        res2, note2 = _generate_with_fallback(free, count, seed)
        if res2.models:
            why = next((c.split("sampled layouts: ")[-1].split(". Try")[0] for c in res.conflicts), "they do not fit together")
            return res2, f"The room sizes given could not all be kept ({why}); these options have the same rooms at workable sizes. {note2}".strip()
        base = free
    if base.requirements.car_porch and not res.questions:
        # a big programme rarely leaves a 5.5 m deep band for the car at the front: plan the house, then put the
        # porch beside it at the road end
        plain = base.model_copy(deep=True)
        plain.requirements.car_porch = False
        res3, note3 = _generate_with_fallback(plain, count, seed)
        from app.geometry.openings_auto import place_auto_openings
        kept = []
        for gm in res3.models:
            gm.requirements.car_porch = True
            if _attach_side_porch(gm):
                place_auto_openings(gm, gm.building.floors[0])
                kept.append(gm)
        if kept:
            return GenerationResult(kept, res3.conflicts, res3.questions), (
                "The car porch is beside the house at the road end (there was no room for it inside the main block). " + note3).strip()
    return res, note


def _generate_with_fallback(model: BuildingModel, count: int = 3, seed: int = 1) -> tuple[GenerationResult, str]:
    """Generate layouts; when a single-storey brief does not fit the buildable area at the default room sizes, also try
    two storeys (the usual answer on small Kerala plots). If one floor works only with smaller rooms, both kinds of option
    are returned so the owner can choose. Returns (result, note); the note is "" when nothing extra was done."""
    res = generate_layouts(model, count=count, seed=seed)
    req = model.requirements
    squeezed = next((c for c in res.conflicts if "smaller than the drafting defaults" in c), None)
    too_big = not res.models and not res.questions  # nothing fits on one floor (a missing answer is asked, not guessed)
    if req.floors != 1 or not (too_big or squeezed):
        return res, ""
    two = model.model_copy(deep=True)
    two.requirements.floors = 2
    two.requirements.staircase = True
    res2 = generate_layouts(two, count=count, seed=seed)
    if not res2.models:
        return res, ""
    if not res.models:
        why = next((c.split(" Reduce")[0] for c in res.conflicts if "buildable footprint" in c), "the rooms do not fit together on one floor")
        for m in res2.models:
            m.generation.alternative_label += " (2 floors)"
        return res2, f"The rooms do not fit on one floor of this plot ({why}). These options use two floors with a staircase."
    keep = max(1, count // 2)
    models = res2.models[:max(1, count - keep)] + res.models[:keep]
    for i, m in enumerate(models):
        kind = "2 floors" if len(m.building.floors) > 1 else "1 floor, smaller rooms"
        m.generation.alternative_label = f"Option {'ABCDEFGH'[i]} ({kind})"
    pct = squeezed.split("about ")[1].split("%")[0]
    return GenerationResult(models, res2.conflicts + res.conflicts, res.questions), (
        "At the usual room sizes the house does not fit on one floor of this plot. Options marked '2 floors' keep the usual "
        f"sizes with a staircase; options marked '1 floor' keep one floor with rooms about {pct}% smaller.")
