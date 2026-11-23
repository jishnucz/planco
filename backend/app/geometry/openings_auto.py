"""Rule-based placement of doors and windows on derived walls.

Sizes below are design defaults for a first draft (editable afterwards), not
regulatory values.
"""
from __future__ import annotations

from typing import Optional

from app.geometry import core
from app.geometry.derive import Wall, assign_tags, derive_walls, is_verandah, resolve_opening, room_xy
from app.model.schema import HUB_ROOM_TYPES, BuildingModel, Floor, Opening, Room, RoomType

JAMB = 100.0  # clear masonry beside an opening, beyond the half wall thickness

DOOR_WIDTH = {
    "main": 1050.0, RoomType.bedroom: 900.0, RoomType.kitchen: 900.0, RoomType.work_area: 900.0,
    RoomType.bath: 750.0, RoomType.store: 750.0, RoomType.study: 900.0, RoomType.prayer: 750.0,
    RoomType.other: 900.0,
}
WINDOW = {  # (width, height, sill, kind)
    RoomType.bedroom: (1500.0, 1200.0, 900.0, "window"),
    RoomType.living: (1800.0, 1200.0, 900.0, "window"),
    RoomType.dining: (1500.0, 1200.0, 900.0, "window"),
    RoomType.kitchen: (1200.0, 1200.0, 1050.0, "window"),
    RoomType.work_area: (1200.0, 1200.0, 1050.0, "window"),
    RoomType.study: (1200.0, 1200.0, 900.0, "window"),
    RoomType.staircase: (1200.0, 1200.0, 900.0, "window"),
    RoomType.bath: (600.0, 600.0, 1500.0, "ventilator"),
    RoomType.store: (600.0, 450.0, 1650.0, "ventilator"),
    RoomType.prayer: (900.0, 1200.0, 900.0, "window"),
}
# which neighbour types a room's entry door should connect to, in priority order
ENTRY_FROM = {
    RoomType.bedroom: [RoomType.passage, RoomType.dining, RoomType.living],
    RoomType.kitchen: [RoomType.dining, RoomType.living, RoomType.passage],
    RoomType.work_area: [RoomType.kitchen],
    RoomType.store: [RoomType.kitchen, RoomType.work_area, RoomType.dining],
    # the sit-out comes last: better a door from the sit-out than a room nobody can enter
    RoomType.study: [RoomType.passage, RoomType.living, RoomType.dining, RoomType.sitout],
    RoomType.prayer: [RoomType.living, RoomType.dining, RoomType.passage, RoomType.sitout],
    RoomType.other: [RoomType.passage, RoomType.dining, RoomType.living, RoomType.sitout],
}


def _edge_hosting(room: Room, wall: Wall) -> Optional[tuple[int, float, float]]:
    """Edge index of ``room`` that contains ``wall`` and the wall's [lo, hi] offsets along it."""
    xy = room_xy(room)
    for i in range(len(xy)):
        a, b = core.edge(xy, i)
        d = core.unit(a, b)
        length = core.edge_length(a, b)
        n = (-d[1], d[0])
        def along(p):
            return (p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1]
        def across(p):
            return (p[0] - a[0]) * n[0] + (p[1] - a[1]) * n[1]
        if abs(across(wall.a)) > core.EPS or abs(across(wall.b)) > core.EPS:
            continue
        lo, hi = sorted((along(wall.a), along(wall.b)))
        if lo >= -core.EPS and hi <= length + core.EPS:
            return i, lo, hi
    return None


def _walls_between(walls: list[Wall], a: str, b: Optional[str]) -> list[Wall]:
    out = []
    for w in walls:
        rs = {w.pos_room, w.neg_room}
        if a in rs and (b in rs if b else (None in rs)):
            out.append(w)
    return sorted(out, key=lambda w: -core.edge_length(w.a, w.b))


def _occupied(floor: Floor, room_id: str, edge: int) -> list[tuple[float, float]]:
    return [(o.offset, o.offset + o.width) for o in floor.openings if o.room_id == room_id and o.edge == edge]


def _free_slot(lo: float, hi: float, width: float, clearance: float, taken: list[tuple[float, float]],
               prefer: str = "start") -> Optional[float]:
    start, end = lo + clearance, hi - clearance
    if end - start < width:
        return None
    candidates = [start, end - width, (start + end - width) / 2]
    if prefer == "center":
        candidates = [candidates[2], candidates[0], candidates[1]]
    elif prefer == "end":
        candidates = [candidates[1], candidates[2], candidates[0]]
    for c in candidates:
        if all(c + width + JAMB <= t0 or c >= t1 + JAMB for t0, t1 in taken):
            return c
    return None


def _add(floor: Floor, room: Room, wall: Wall, kind: str, width: float, height: float, sill: float,
         prefer: str = "start", swing: str = "in") -> Optional[Opening]:
    hosted = _edge_hosting(room, wall)
    if hosted is None:
        return None
    edge, lo, hi = hosted
    clearance = max(wall.ext_a, wall.ext_b, 115.0) + JAMB
    w = width
    while w >= min(width, 600.0):
        slot = _free_slot(lo, hi, w, clearance, _occupied(floor, room.id, edge), prefer)
        if slot is not None:
            op = Opening(kind=kind, room_id=room.id, edge=edge, offset=round(slot), width=w, height=height,
                         sill_height=sill, swing=swing, source="auto")
            floor.openings.append(op)
            return op
        w -= 150.0 if kind != "door" else 75.0
        if kind == "door" and w < 700:
            break
    return None


def place_auto_openings(model: BuildingModel, floor: Floor, keep: Optional[set[str]] = None) -> list[str]:
    """Place auto openings on ``floor``. User-placed openings are always kept.

    ``keep=None`` replaces every auto opening. Otherwise auto openings whose id is
    in ``keep`` are retained (stable ids) and only rooms lacking an entry or a
    window get new ones. Returns notes for rooms that could not be served.
    """
    ws = model.building.walls
    floor.openings = [o for o in floor.openings if o.source == "user" or (keep is not None and o.id in keep)]
    walls, _, lines = derive_walls(floor, ws.exterior_thickness, ws.interior_thickness)
    rooms = {r.id: r for r in floor.rooms}
    notes: list[str] = []
    entered: set[str] = set()
    windowed: set[str] = set()
    main_door = False
    if keep is not None:
        for o in floor.openings:
            res = resolve_opening(o, rooms, walls, lines)
            if not res.get("valid"):
                continue
            if o.kind in ("door", "opening"):
                entered.add(o.room_id)
                other = res.get("other_room")
                if other:
                    entered.add(other)
                if o.kind == "door" and rooms[o.room_id].type == RoomType.living and (
                        other is None or rooms[other].type == RoomType.sitout):
                    main_door = True
            else:
                windowed.add(o.room_id)

    def neighbours(rid: str) -> dict[str, float]:
        out: dict[str, float] = {}
        for w in walls:
            if rid in (w.pos_room, w.neg_room):
                other = w.neg_room if w.pos_room == rid else w.pos_room
                if other:
                    out[other] = out.get(other, 0) + core.edge_length(w.a, w.b)
        return out

    linked: set[frozenset] = set()  # room pairs already joined by a door or opening

    def connect(room: Room, other: Optional[Room], kind: str, width: float, swing="in", prefer="start") -> bool:
        pair = frozenset((room.id, other.id)) if other else None
        if pair and pair in linked:
            return True
        cands = _walls_between(walls, room.id, other.id if other else None)
        for w in cands:
            if _add(floor, room, w, kind, width, 2100.0, 0.0, prefer=prefer, swing=swing):
                if pair:
                    linked.add(pair)
                return True
        return False

    by_type = lambda t: [r for r in floor.rooms if r.type == t]
    sitouts = by_type(RoomType.sitout)

    for room in floor.rooms:
        nb = neighbours(room.id)
        t = room.type
        if room.id in entered and not (t == RoomType.living and not main_door):
            pass
        elif t == RoomType.living:
            done = False
            for s in sitouts:
                if s.id in nb:
                    done = connect(room, s, "door", DOOR_WIDTH["main"], prefer="center")
                    if done:
                        break
            if not done and floor.level == 0:
                done = connect(room, None, "door", DOOR_WIDTH["main"], prefer="center")
            if not done and floor.level == 0:
                notes.append(f"No position found for the main door of {room.name}.")
        elif t == RoomType.dining:
            # the living room first: the dining is the way in to the rest of the house
            hub = next((rooms[r] for t_ in (RoomType.living, RoomType.passage) for r in nb if rooms[r].type == t_), None)
            if hub and not connect(room, hub, "opening", 1200.0, prefer="center"):
                notes.append(f"No opening placed between {room.name} and {hub.name}.")
        elif t == RoomType.passage:
            hub = next((rooms[r] for r in nb if rooms[r].type in (RoomType.living, RoomType.dining)), None)
            if hub:
                connect(room, hub, "opening", 1000.0, prefer="center")
        elif t == RoomType.staircase:
            hub = next((rooms[r] for r in sorted(nb, key=lambda k: -nb[k]) if rooms[r].type in HUB_ROOM_TYPES), None)
            if hub and not connect(room, hub, "opening", 1000.0):
                notes.append(f"No access opening placed for {room.name}.")
            elif not hub and floor.level == 0:
                notes.append(f"{room.name} does not adjoin a common area.")
            if floor.level > 0:  # the landing is the entrance of an upper floor: open it onto every adjoining common area
                for r in nb:
                    if rooms[r].type in HUB_ROOM_TYPES and (hub is None or r != hub.id):
                        connect(room, rooms[r], "opening", 1000.0)
        elif t == RoomType.bath:
            if room.attached_to:
                targets = [rooms[room.attached_to]] if room.attached_to in nb and room.attached_to in rooms else []
            else:  # a common toilet: from the common room it shares most wall with, else the next one
                targets = [rooms[r] for r in sorted(nb, key=lambda k: -nb[k]) if rooms[r].type in HUB_ROOM_TYPES | {RoomType.work_area}]
            if not any(connect(room, tg, "door", DOOR_WIDTH[RoomType.bath]) for tg in targets):
                notes.append(f"No door placed for {room.name}.")
        elif t in ENTRY_FROM:
            placed = False
            for ht in ENTRY_FROM[t]:
                for r in sorted(nb, key=lambda k: -nb[k]):
                    if rooms[r].type == ht and connect(room, rooms[r], "door", DOOR_WIDTH.get(t, 900.0)):
                        placed = True
                        break
                if placed:
                    break
            if not placed:
                notes.append(f"No door placed for {room.name}.")
            if t == RoomType.work_area and floor.level == 0:
                connect(room, None, "door", 900.0, swing="out", prefer="end")
            # no work area beside the kitchen: the kitchen itself gets the back door to the yard (waste, gas cylinder, outside sink)
            if t == RoomType.kitchen and floor.level == 0 and not any(rooms[r].type == RoomType.work_area for r in nb if r in rooms):
                connect(room, None, "door", 900.0, swing="out", prefer="end")

        # windows on exterior walls
        if t in WINDOW and room.id not in windowed:
            width, height, sill, kind = WINDOW[t]
            ext = _walls_between(walls, room.id, None)
            ext = [w for w in ext if w.kind == "exterior"]
            count = 2 if t in (RoomType.bedroom, RoomType.living) else 1
            placed = 0
            for w in ext:
                if placed >= count:
                    break
                if _add(floor, room, w, kind, width, height, sill, prefer="center"):
                    placed += 1
            for s in sitouts:  # no outside wall free: a window onto the sit-out (verandah, KPBR 2019 Rule 41(3))
                if placed == 0 and s.id in nb and is_verandah(s, ws.interior_thickness):
                    placed += any(_add(floor, room, w, kind, width, height, sill, prefer="center") for w in _walls_between(walls, room.id, s.id))
            if placed == 0 and ext:
                notes.append(f"Exterior wall of {room.name} too short for a {width:.0f} mm {kind}.")
    assign_tags(floor)
    from app.geometry.doors import settle_auto_doors
    settle_auto_doors(model, floor)  # hang the app's own doors so they do not hit each other or a wall
    return notes
