"""Editable rooms from an imported DXF line drawing (no AI).

Method: wall linework is drawn onto a 50 mm grid; gaps narrower than about 1 m (doorways) are closed by a
morphological closing; every enclosed free region that does not touch the drawing border becomes a candidate
room (its boundary is the clear internal outline). Room-name and "A x B" size texts inside a region name it and
give a size to check against. Regions are then grown by half a wall so neighbours meet on the wall centreline.

A permit sheet holds the floor plan(s) beside the site plan, elevation, section, title block and tables: touching spaces
are grouped into views, and only views holding room names (a floor plan) give rooms; with several floor plans on the
sheet the ground floor is used and the others are reported.

Limits (reported, not hidden): closets and spaces narrower than the closing width are lost; rooms joined by
openings wider than ~1 m (archways, open plans) merge; curved walls are approximated on the grid; doors and
windows are not read from the file.
"""
from __future__ import annotations

import math
import re
from collections import deque
from pathlib import Path
from typing import Optional

import numpy as np
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from app.cad_import import UNIT_TO_MM, _open

RES = 50.0  # mm per grid cell
CLOSE_MM = 1000.0  # doorway gaps up to this width are closed
MAX_CELLS = 6_000_000
WALL_HINT = re.compile(r"wall", re.I)
OPENING_HINT = re.compile(r"open|window|door|glaz|wind", re.I)  # window / door linework closes the wall line across openings
SKIP_LAYER = re.compile(r"(^|[$\-_ ])(s-|dim|text|note|anno|hatch|patt|fixt|furn|footer|stem|beam|header|temp|grid)", re.I)
SIZE_TEXT = re.compile(r"""(\d+)\s*(?:'|ft)?\s*-?\s*(\d+(?:\.\d+)?)?\s*(?:"|in)?\s*[xX×]\s*(\d+)\s*(?:'|ft)?\s*-?\s*(\d+(?:\.\d+)?)?""")
NOT_LABEL = re.compile(r"^\s*[\d\s/.\-xX'\"]+\s*$|\b(min|provide|per|code|typ|note|sheet|scale|plan|o\.c\.|osb|gyp|panel)\b", re.I)


def clean_text(t: str) -> str:
    """Drop DXF control codes (%%u underline, %%o overline, %%d degree, %%c diameter, %%p plus-minus), any case."""
    t = re.sub(r"%%[uUoO]", "", t)
    return t.replace("%%d", "°").replace("%%D", "°").replace("%%c", "Ø").replace("%%C", "Ø").replace("%%p", "±").replace("%%P", "±").strip()


def _ft_in(feet: str, inch: Optional[str]) -> float:
    return float(feet) * 304.8 + (float(inch) * 25.4 if inch else 0.0)


def infer_units(doc, extent_units: float) -> tuple[float, str]:
    """Return (mm per drawing unit, explanation). Trust the header unless it gives an impossible building size."""
    ins = doc.header.get("$INSUNITS", 0)
    declared = UNIT_TO_MM.get(ins, 1.0)
    names = {1.0: "millimetres", 10.0: "centimetres", 25.4: "inches", 304.8: "feet", 1000.0: "metres"}
    plausible = lambda k: 4000 <= extent_units * k <= 200_000  # noqa: E731 - a house drawing spans 4 to 200 m
    if plausible(declared):
        return declared, f"Units from the file header: {names.get(declared, declared)}."
    imperial = any(SIZE_TEXT.search(clean_text(e.dxf.text if e.dxftype() == "TEXT" else e.plain_text())) and "'" in
                   (e.dxf.text if e.dxftype() == "TEXT" else e.plain_text())
                   for e in doc.modelspace().query("TEXT MTEXT"))
    order = [25.4, 304.8, 10.0, 1000.0, 1.0] if imperial else [1000.0, 10.0, 1.0, 25.4, 304.8]
    for k in order:
        if plausible(k):
            return k, (f"The file says {names.get(declared, declared)}, which would make the drawing {extent_units * declared / 1000:.2f} m wide; "
                       f"read as {names[k]} instead ({extent_units * k / 1000:.1f} m){' because the text uses feet and inches' if imperial else ''}. "
                       "Check one known dimension before relying on it.")
    return declared, "Units could not be confirmed from the drawing size."


def _model_entities(doc, depth: int = 3):
    """Model-space entities with block references opened up (a plan pasted as a block, door and window blocks), each with
    the layer it shows on: an entity on layer 0 inside a block shows on the block reference's layer."""
    def walk(entities, outer: Optional[str], d: int):
        for e in entities:
            lay = outer if outer is not None and e.dxf.get("layer", "0") == "0" else e.dxf.get("layer", "0")
            if e.dxftype() == "INSERT":
                for a in getattr(e, "attribs", []):
                    yield a, lay
                if d > 0:
                    try:
                        inner = list(e.virtual_entities())
                    except Exception:  # noqa: BLE001 - a broken block is skipped, the rest of the drawing still reads
                        continue
                    yield from walk(inner, lay, d - 1)
                continue
            yield e, lay
    yield from walk(doc.modelspace(), None, depth)


def _room_word(t: str) -> bool:
    """A short label that names a room ("BED", "W/C"); long notes that happen to contain "work" or "master" are not."""
    return len(t) <= 20 and room_type(t) != "other"


def _segments(doc, layers: Optional[set[str]], arcs: bool = True):
    segs = []
    for e, lay in _model_entities(doc):
        if layers is not None and lay not in layers:
            continue
        t = e.dxftype()
        if t == "ARC" and not arcs:
            continue
        try:
            if t == "LINE":
                segs.append(((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)))
            elif t == "LWPOLYLINE":
                pts = [(p[0], p[1]) for p in e.get_points("xy")]
                if e.closed:
                    pts.append(pts[0])
                segs += list(zip(pts, pts[1:]))
            elif t == "ARC":
                c, r = e.dxf.center, e.dxf.radius
                a0, a1 = math.radians(e.dxf.start_angle), math.radians(e.dxf.end_angle)
                a1 += 2 * math.pi if a1 <= a0 else 0
                n = max(4, int((a1 - a0) / (math.pi / 12)))
                pts = [(c.x + r * math.cos(a0 + (a1 - a0) * i / n), c.y + r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]
                segs += list(zip(pts, pts[1:]))
        except (AttributeError, ValueError):
            continue
    return segs


def _dilate(m: np.ndarray, k: int) -> np.ndarray:
    out = m.copy()
    for axis in (0, 1):
        acc = out.copy()
        for s in range(1, k + 1):
            acc |= np.roll(out, s, axis) | np.roll(out, -s, axis)
        out = acc
    return out


def _erode(m: np.ndarray, k: int) -> np.ndarray:
    return ~_dilate(~m, k)


def _components(free: np.ndarray):
    h, w = free.shape
    lab = np.zeros(free.shape, dtype=np.int32)
    n = 0
    for y0 in range(h):
        row = free[y0]
        for x0 in np.flatnonzero(row & (lab[y0] == 0)):
            if lab[y0, x0]:
                continue
            n += 1
            q = deque([(y0, x0)])
            lab[y0, x0] = n
            while q:
                y, x = q.popleft()
                for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                    if 0 <= yy < h and 0 <= xx < w and free[yy, xx] and not lab[yy, xx]:
                        lab[yy, xx] = n
                        q.append((yy, xx))
    return lab, n


def _polygon(mask: np.ndarray, x0: float, y0: float) -> Polygon:
    rects = []
    for r in range(mask.shape[0]):
        cols = np.flatnonzero(mask[r])
        if not len(cols):
            continue
        breaks = np.flatnonzero(np.diff(cols) > 1)
        starts = np.r_[cols[0], cols[breaks + 1]]
        ends = np.r_[cols[breaks], cols[-1]]
        for a, b in zip(starts, ends):
            rects.append(box(x0 + a * RES, y0 + r * RES, x0 + (b + 1) * RES, y0 + (r + 1) * RES))
    poly = unary_union(rects)
    if poly.geom_type == "MultiPolygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    return Polygon(poly.exterior).buffer(RES / 2, join_style="mitre").simplify(RES * 1.5, preserve_topology=True)


def reconstruct_rooms(path: Path, units_to_mm: Optional[float] = None) -> dict:
    doc, _aud = _open(path)
    msp = doc.modelspace()
    from ezdxf import bbox
    ext = bbox.extents(msp, fast=True)
    if not ext.has_data:
        return {"rooms": [], "notes": ["The drawing is empty."], "units_to_mm": 1.0}
    if units_to_mm:
        k, unit_note = units_to_mm, "Units as chosen on import."
    else:
        k, unit_note = infer_units(doc, max(ext.size.x, ext.size.y))
    wall_layers = {lay.dxf.name for lay in doc.layers if WALL_HINT.search(lay.dxf.name) and not SKIP_LAYER.search(lay.dxf.name)}
    segs = _segments(doc, wall_layers or None)
    opening_layers = {lay.dxf.name for lay in doc.layers if OPENING_HINT.search(lay.dxf.name) and not SKIP_LAYER.search(lay.dxf.name)}
    if wall_layers and opening_layers:
        segs += _segments(doc, opening_layers, arcs=False)  # door swings (arcs) would cut rooms into wedges
    if not wall_layers:  # no wall layer: use all linework except dimension / text / hatch layers
        keep = {lay.dxf.name for lay in doc.layers if not SKIP_LAYER.search(lay.dxf.name)}
        segs = _segments(doc, keep)
    if not segs:
        return {"rooms": [], "notes": [unit_note, "No wall linework found."], "units_to_mm": k}
    xs = [p[0] for s in segs for p in s]
    ys = [p[1] for s in segs for p in s]
    minx, miny = min(xs) * k - 1000, min(ys) * k - 1000
    maxx, maxy = max(xs) * k + 1000, max(ys) * k + 1000
    W, H = int((maxx - minx) / RES) + 1, int((maxy - miny) / RES) + 1
    if W * H > MAX_CELLS:
        return {"rooms": [], "notes": [unit_note, f"The wall drawing is too large to analyse ({(maxx - minx) / 1000:.0f} x {(maxy - miny) / 1000:.0f} m)."],
                "units_to_mm": k}
    walls = np.zeros((H, W), dtype=bool)
    for (ax, ay), (bx, by) in segs:
        ax, ay, bx, by = ax * k, ay * k, bx * k, by * k
        n = int(math.hypot(bx - ax, by - ay) / (RES / 2)) + 1
        for i in range(n + 1):
            x = ax + (bx - ax) * i / n
            y = ay + (by - ay) * i / n
            walls[int((y - miny) / RES), int((x - minx) / RES)] = True
    r = int(CLOSE_MM / 2 / RES)
    closed = _erode(_dilate(walls, r), r)
    free = ~closed
    lab, n = _components(free)
    border = set(np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]]).tolist())

    texts = []
    for e, _lay in _model_entities(doc):
        if e.dxftype() not in ("TEXT", "MTEXT", "ATTRIB"):
            continue
        raw = e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text
        t = clean_text(raw)
        if t:
            texts.append((t, e.dxf.insert.x * k, e.dxf.insert.y * k, "%%u" in raw.lower()))
    # drawings that underline room names: only underlined texts are names (notes and door codes are not), unless a text
    # is a room word itself (sheets that underline only their view titles, "ELEVATION", still name rooms plainly)
    underlined = any(u for *_, u in texts)

    rooms, notes = [], [unit_note]
    for c in range(1, n + 1):
        if c in border:
            continue
        mask = lab == c
        area = mask.sum() * RES * RES
        if area < 1.5e6:  # under 1.5 m2: wall cavities, shafts, hatch gaps
            continue
        ys_, xs_ = np.nonzero(mask)
        sub = mask[ys_.min():ys_.max() + 1, xs_.min():xs_.max() + 1]
        poly = _polygon(sub, minx + xs_.min() * RES, miny + ys_.min() * RES)
        inside = [(t, x, y, u) for t, x, y, u in texts if poly.buffer(RES).contains(_pt(x, y))]
        names = [t for t, _, _, u in inside if (u or not underlined or _room_word(t)) and not NOT_LABEL.search(t)
                 and not SIZE_TEXT.search(t) and len(t) <= 30]
        sizes = [t for t, _, _, _ in inside if SIZE_TEXT.search(t)]
        given = None
        if sizes:
            mm = SIZE_TEXT.search(sizes[0])
            given = sorted([_ft_in(mm.group(1), mm.group(2)), _ft_in(mm.group(3), mm.group(4))]) if "'" in sizes[0] else None
        bx0, by0, bx1, by1 = poly.bounds
        rooms.append({"name": " ".join(names[:2]) if names else "", "names": names, "size_text": sizes[0] if sizes else None,
                      "size_text_mm": [round(v) for v in given] if given else None,
                      "clear_mm": sorted([round(bx1 - bx0), round(by1 - by0)]), "area_m2": round(poly.area / 1e6, 2),
                      "polygon": [(round(x, 1), round(y, 1)) for x, y in list(poly.exterior.coords)[:-1]]})
    rooms = _floor_plan(rooms, texts, notes)
    unnamed = sum(1 for r_ in rooms if not r_["name"])
    if rooms and unnamed == len(rooms) and len(rooms) < 2:
        # one closed outline without any room name is not evidence of a floor plan (title blocks, frames, details)
        notes.append("Only one enclosed outline without a room name was found; this does not look like a floor plan, so no rooms were created.")
        return {"rooms": [], "notes": notes, "units_to_mm": k, "wall_layers": sorted(wall_layers)}
    notes.append(f"{len(rooms)} enclosed spaces found ({len(rooms) - unnamed} with a room name inside). Doorway gaps up to "
                 f"{CLOSE_MM / 1000:.1f} m were closed; spaces narrower than that (closets) and rooms joined by wider openings are not separated. "
                 "Doors and windows are not read from the file.")
    return {"rooms": rooms, "notes": notes, "units_to_mm": k, "wall_layers": sorted(wall_layers)}


VIEW_GAP = 600.0  # mm: spaces of one drawing are a wall apart; separate views on a sheet are further apart
FLOOR_TITLE = re.compile(r"\b(ground|g\s*\.?\s*f|first|f\s*\.?\s*f|second|s\s*\.?\s*f)\b", re.I)


def _floor_plan(rooms: list[dict], texts: list, notes: list[str]) -> list[dict]:
    """Keep the spaces of one floor plan. Spaces are grouped into views (touching within VIEW_GAP); views with at least
    two room words are floor plans. With several, the one titled ground floor (or else the one with the most named
    rooms) is kept and the others are named in the notes. Without any, everything is kept as before."""
    polys = [Polygon(r["polygon"]) for r in rooms]
    # the sheet's frame, a plot or a building outline drawn around other spaces encloses room-sized spaces (5 m2 and
    # more; a bed outline is smaller): it is not a room, and its outline would join every view on the sheet into one
    outer = {i for i, p_ in enumerate(polys) if any(j != i and polys[j].area >= 5e6 and p_.contains(polys[j]) for j in range(len(polys)))}
    if outer:
        rooms = [r for i, r in enumerate(rooms) if i not in outer]
        polys = [p_ for i, p_ in enumerate(polys) if i not in outer]
    parent = list(range(len(rooms)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(polys)):
        for j in range(i + 1, len(polys)):
            if polys[i].distance(polys[j]) < VIEW_GAP:
                parent[find(i)] = find(j)
    views: dict[int, list[int]] = {}
    for i in range(len(rooms)):
        views.setdefault(find(i), []).append(i)
    plans = [v for v in views.values() if sum(1 for i in v for n in rooms[i]["names"] if _room_word(n)) >= 2]
    if not plans:
        if len(views) > 2:  # a sheet of several drawings, none with room names: the plan cannot be told from the rest
            notes.append(f"This sheet holds {len(views)} separate drawings and none of them has room names, so the floor plan cannot be "
                         "told apart from the elevation, section and tables. Trace the plan over the drawing, or add room names in CAD.")
            return []
        return rooms

    def title(v):  # the nearest floor title ("GROUND FLOOR PLAN", "G.F PLAN", "FIRST FLOOR") to the view
        u = unary_union([polys[i] for i in v])
        near = [(u.distance(_pt(x, y)), t) for t, x, y, _ in texts if FLOOR_TITLE.search(t)]
        near = [d_t for d_t in near if d_t[0] < 4000]
        return min(near)[1] if near else ""

    def named(v):
        return sum(1 for i in v if rooms[i]["name"])
    ground = [v for v in plans if re.search(r"ground|g\s*\.?\s*f", title(v), re.I)]
    keep = ground[0] if ground else max(plans, key=named)
    others = [v for v in plans if v is not keep]
    dropped = len(rooms) - len(keep)
    if others:
        notes.append(f"{len(plans)} floor plans are on this sheet; the {'ground floor' if ground else 'one with the most named rooms'} "
                     f"was used. The other{'s' if len(others) > 1 else ''} ({', '.join(title(v) or f'{named(v)} named rooms' for v in others)}) "
                     "can be added as an upper floor by hand.")
    if dropped:
        notes.append(f"{dropped} other enclosed shapes on the sheet (site plan, elevation, section, title block, tables) were left out.")
    # a closed outline inside a room (a bed, a table) is furniture, not a room
    kept = [i for i in keep if not any(j != i and polys[j].buffer(RES).contains(polys[i]) for j in keep)]
    return [rooms[i] for i in sorted(kept)]


def _pt(x, y):
    from shapely.geometry import Point
    return Point(x, y)


# English words of US / UK and Indian drawings, with the spellings seen on Kerala permit sheets (W/C, W/A, VERANDHA,
# SITOUT, FAMILY LVING, DINIING). In Indian plans a HALL is the living hall; a HALLWAY is a corridor.
ROOM_WORDS = [("bed", "bedroom"), ("master", "bedroom"), ("kitchen", "kitchen"), ("dining", "dining"), ("dini", "dining"), ("living", "living"),
              ("lving", "living"), ("family", "living"), ("great", "living"), ("hallway", "passage"), ("hall", "living"),
              ("w/c", "bath"), ("w/a", "work_area"), ("verand", "sitout"), ("balcon", "sitout"), ("bath", "bath"), ("toil", "bath"), ("w.c", "bath"), ("wc", "bath"), ("util", "work_area"), ("work", "work_area"),
              ("garage", "car_porch"), ("porch", "car_porch"), ("sit", "sitout"), ("store", "store"), ("pantry", "store"), ("w.i.c", "store"),
              ("closet", "store"), ("entry", "passage"), ("foyer", "passage"), ("lobby", "passage"), ("stair", "staircase"), ("puja", "prayer"),
              ("pooja", "prayer"), ("study", "study"), ("deck", "sitout")]


def room_type(name: str) -> str:
    n = name.lower()
    return next((t for w, t in ROOM_WORDS if w in n), "other")


def to_model(rec: dict, wall_mm: float = 115.0):
    """A building model whose ground floor holds the reconstructed rooms (grown by half a wall onto the centreline)."""
    from app.geometry import core
    from app.geometry.openings_auto import place_auto_openings
    from app.model.schema import Assumption, BuildingModel, Room, RoomType
    m = BuildingModel()
    fl = m.building.floors[0]
    # grow by a little more than half the wall thickness measured between neighbouring spaces in this drawing;
    # the overlap this leaves is trimmed below, so neighbours end up sharing one edge
    polys = [Polygon(r["polygon"]) for r in rec["rooms"]]
    gaps = sorted(d for i, a_ in enumerate(polys) for b_ in polys[i + 1:] if 1 < (d := a_.distance(b_)) < 400)
    grow = max(wall_mm / 2, 0.6 * gaps[int(len(gaps) * 0.75)]) if gaps else wall_mm / 2
    for i, r in enumerate(rec["rooms"], 1):
        poly = Polygon(r["polygon"]).buffer(grow, join_style="mitre").simplify(10)
        if poly.geom_type != "Polygon" or poly.area <= 0:
            continue
        name = (r["name"] or f"Room {i}").title()
        pts = core.normalize_ccw([(x, y) for x, y in list(poly.exterior.coords)[:-1]])
        # a space holding several labels (open plan) is a common area if any label is one
        types = [room_type(n) for n in r.get("names") or [name]]
        kind = next((t for t in ("living", "dining", "passage") if t in types), types[0] if types else "other")
        fl.rooms.append(Room(name=name, type=RoomType(kind), polygon=core.to_points(pts)))
    # rooms grown from neighbouring spaces can overlap slightly where walls are thinner than assumed: trim later rooms
    taken = None
    for room in fl.rooms:
        p = Polygon([(q.x, q.y) for q in room.polygon])
        if taken is not None and p.intersects(taken):
            p2 = p.difference(taken)
            if p2.geom_type == "MultiPolygon":
                p2 = max(p2.geoms, key=lambda g: g.area)
            p2 = p2.simplify(5)
            if p2.geom_type == "Polygon" and p2.area > 0.8 * p.area:
                room.polygon = core.to_points(core.normalize_ccw(list(p2.exterior.coords)[:-1]))
                p = p2
        taken = p if taken is None else taken.union(p)
    place_auto_openings(m, fl)
    m.assumptions.append(Assumption(category="import", text="Rooms were reconstructed from DXF linework; doors and windows are draft "
                                    "positions placed by the app, not read from the file. Check every room against the original drawing."))
    return m
