"""Structured design operations.

Both the visual editor and the AI assistant express changes as these
operations. ``apply_operation`` executes one on a copy of the model, derives
and validates the result, and (in strict mode) rejects it if it introduces new
geometry errors or would alter a locked room. Nothing is silently adjusted.
"""
from __future__ import annotations

import copy
import math
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, Field

from shapely.geometry import LineString, Polygon, Point as ShapelyPoint

from app.geometry import core
from app.geometry.derive import assign_tags, derive_floor, derive_model, derive_walls, resolve_opening
from app.geometry.validate import MIN_CLEAR, validate_model
from app.model.schema import (
    Annotation, BuildingModel, Dimension, Floor, FurnitureItem, FurnitureKind, Opening, Point, Room, RoomType, new_id,
)

SideT = Literal["N", "S", "E", "W"]
OUTWARD = {"E": 1, "N": 1, "W": -1, "S": -1}
AXIS = {"E": "x", "W": "x", "N": "y", "S": "y"}
OPPOSITE = {"E": "W", "W": "E", "N": "S", "S": "N"}


class _Op(BaseModel):
    floor_id: Optional[str] = None


class MoveEdge(_Op):
    op: Literal["move_edge"] = "move_edge"
    room_id: str
    side: SideT
    delta: float  # positive moves the edge outward (room grows)
    preserve: list[str] = Field(default_factory=list)


class SetRoomSize(_Op):
    op: Literal["set_room_size"] = "set_room_size"
    room_id: str
    clear_x: Optional[float] = None  # clear internal size along sheet X
    clear_y: Optional[float] = None
    anchor_x: Optional[Literal["W", "E"]] = None  # side kept fixed
    anchor_y: Optional[Literal["S", "N"]] = None
    preserve: list[str] = Field(default_factory=list)


class MoveRoom(_Op):
    op: Literal["move_room"] = "move_room"
    room_id: str
    dx: float = 0.0
    dy: float = 0.0


class SwapRooms(_Op):
    op: Literal["swap_rooms"] = "swap_rooms"
    room_a: str
    room_b: str


class PlaceAdjacent(_Op):
    op: Literal["place_adjacent"] = "place_adjacent"
    room_id: str
    target_id: str


class AddRoom(_Op):
    op: Literal["add_room"] = "add_room"
    name: str
    type: RoomType
    x: float
    y: float
    width: float
    depth: float
    id: Optional[str] = None


class DeleteRoom(_Op):
    op: Literal["delete_room"] = "delete_room"
    room_id: str


class UpdateRoom(_Op):
    op: Literal["update_room"] = "update_room"
    room_id: str
    name: Optional[str] = None
    type: Optional[RoomType] = None
    locked: Optional[bool] = None
    attached_to: Optional[str] = None
    stair_kind: Optional[Literal["u", "l", "straight"]] = None
    furniture_turn: Optional[int] = None
    floor_finish: Optional[Literal["tile", "wet-tile", "wood", "red-oxide", "granite", "concrete", "auto"]] = None  # "auto": back to the finish for the room's use
    wall_colour: Optional[str] = Field(default=None, pattern=r"^(#[0-9a-fA-F]{6}|auto)$")  # "auto": the house's wall colour


class AddOpening(_Op):
    op: Literal["add_opening"] = "add_opening"
    room_id: str
    kind: Literal["door", "window", "ventilator", "opening"]
    width: float
    edge: Optional[int] = None
    side: Optional[SideT] = None
    offset: Optional[float] = None  # None = centre on the edge
    height: Optional[float] = None
    sill_height: Optional[float] = None
    swing: Literal["in", "out"] = "in"
    hinge: Literal["start", "end"] = "start"
    id: Optional[str] = None


class UpdateOpening(_Op):
    op: Literal["update_opening"] = "update_opening"
    opening_id: str
    kind: Optional[Literal["door", "window", "ventilator", "opening"]] = None
    offset: Optional[float] = None
    width: Optional[float] = None
    height: Optional[float] = None
    sill_height: Optional[float] = None
    swing: Optional[Literal["in", "out"]] = None
    hinge: Optional[Literal["start", "end"]] = None
    tag: Optional[str] = None


class DeleteOpening(_Op):
    op: Literal["delete_opening"] = "delete_opening"
    opening_id: str


class SetWalls(_Op):
    op: Literal["set_walls"] = "set_walls"
    exterior_thickness: Optional[float] = None
    interior_thickness: Optional[float] = None
    height: Optional[float] = None


class AddDimension(_Op):
    op: Literal["add_dimension"] = "add_dimension"
    p1: Point
    p2: Point
    offset: float = 600.0


class AddAnnotation(_Op):
    op: Literal["add_annotation"] = "add_annotation"
    position: Point
    text: str
    height: float = 200.0


class UpdateAnnotation(_Op):
    op: Literal["update_annotation"] = "update_annotation"
    annotation_id: str
    position: Optional[Point] = None
    text: Optional[str] = None


class DeleteEntity(_Op):
    op: Literal["delete_entity"] = "delete_entity"
    entity_id: str


class RegenerateOpenings(_Op):
    op: Literal["regenerate_openings"] = "regenerate_openings"


class AddFloor(_Op):
    op: Literal["add_floor"] = "add_floor"
    name: str = "First Floor"
    copy_rooms: bool = True


class DeleteFloor(_Op):
    op: Literal["delete_floor"] = "delete_floor"


# ---- site operations: they record site facts, so strict mode reports (not rejects) resulting conflicts
class SetPlotSize(_Op):
    op: Literal["set_plot_size"] = "set_plot_size"
    size_x: Optional[float] = None  # rectangular plot, sheet X
    size_y: Optional[float] = None


class AddRoad(_Op):
    op: Literal["add_road"] = "add_road"
    side: SideT
    width: float
    name: str = "Road"
    primary: Optional[bool] = None  # default: primary if the plot has no road yet
    id: Optional[str] = None


class UpdateRoad(_Op):
    op: Literal["update_road"] = "update_road"
    road_id: Optional[str] = None  # default: the primary road
    width: Optional[float] = None
    side: Optional[SideT] = None
    name: Optional[str] = None
    primary: Optional[bool] = None


class DeleteRoad(_Op):
    op: Literal["delete_road"] = "delete_road"
    road_id: str


class AddAccessPoint(_Op):
    op: Literal["add_access_point"] = "add_access_point"
    side: SideT
    width: float = 3000.0
    offset: Optional[float] = None  # None: centred on that side
    kind: Literal["gate", "driveway"] = "gate"


class AddTree(_Op):
    op: Literal["add_tree"] = "add_tree"
    kind: Literal["coconut", "mango", "frangipani"] = "coconut"
    x: float
    y: float


class MoveTree(_Op):
    op: Literal["move_tree"] = "move_tree"
    tree_id: str
    dx: float = 0.0
    dy: float = 0.0
    rotate_deg: float = 0.0


class DeleteTree(_Op):
    op: Literal["delete_tree"] = "delete_tree"
    tree_id: Optional[str] = None  # None: every tree


class SetHeights(_Op):
    """Plinth, ceiling (floor to the underside of the slab), slab and parapet heights in mm; storeys = ceiling + slab."""
    op: Literal["set_heights"] = "set_heights"
    plinth: Optional[float] = Field(None, ge=0, le=1500)
    ceiling: Optional[float] = Field(None, ge=2100, le=6000)
    slab: Optional[float] = Field(None, ge=75, le=300)
    parapet: Optional[float] = Field(None, ge=0, le=1500)


class AddFurniture(_Op):
    op: Literal["add_furniture"] = "add_furniture"
    kind: FurnitureKind
    x: float
    y: float
    rotation_deg: float = 0.0


class MoveFurniture(_Op):
    op: Literal["move_furniture"] = "move_furniture"
    furniture_id: str
    dx: float = 0.0
    dy: float = 0.0
    rotate_deg: float = 0.0


class MoveService(_Op):
    op: Literal["move_service"] = "move_service"
    service_id: str
    dx: float = 0.0
    dy: float = 0.0


class DeleteService(_Op):
    op: Literal["delete_service"] = "delete_service"
    service_id: str


class DismissFinding(_Op):
    op: Literal["dismiss_finding"] = "dismiss_finding"
    key: str
    restore: bool = False  # True: show the suggestion again


class PlaceTrees(_Op):
    op: Literal["place_trees"] = "place_trees"


class MoveBuilding(_Op):
    op: Literal["move_building"] = "move_building"
    dx: float = 0.0
    dy: float = 0.0


class SetBoundaryDistance(_Op):
    op: Literal["set_boundary_distance"] = "set_boundary_distance"
    side: SideT  # sheet side of the plot
    distance: float  # mm from the building's outer face to that boundary


class MoveMainEntrance(_Op):
    op: Literal["move_main_entrance"] = "move_main_entrance"
    side: SideT
    width: float = 1050.0


class CurveWall(_Op):
    """Round one outside wall of a room into a circular arc bulging out of the house (drawn as short straight pieces)."""
    op: Literal["curve_wall"] = "curve_wall"
    room_id: str
    side: SideT
    bulge: Optional[float] = Field(default=None, gt=0, le=3000)  # mm out at the middle; None = a sixth of the wall length


class AddRoomAdjacent(_Op):
    op: Literal["add_room_adjacent"] = "add_room_adjacent"
    target_id: str
    type: RoomType
    name: str
    width: float  # centreline size along the shared wall
    depth: float  # centreline size away from the target room
    side: Optional[SideT] = None
    id: Optional[str] = None


SITE_OPS = ("set_plot_size", "add_road", "update_road", "delete_road", "add_access_point")


Operation = Annotated[Union[
    MoveEdge, SetRoomSize, MoveRoom, SwapRooms, PlaceAdjacent, AddRoom, DeleteRoom, UpdateRoom,
    AddOpening, UpdateOpening, DeleteOpening, SetWalls, AddDimension, AddAnnotation, UpdateAnnotation,
    DeleteEntity, RegenerateOpenings, AddFloor, DeleteFloor,
    SetPlotSize, AddRoad, UpdateRoad, DeleteRoad, AddAccessPoint, MoveBuilding, SetBoundaryDistance,
    MoveMainEntrance, AddRoomAdjacent, CurveWall, AddTree, MoveTree, DeleteTree, PlaceTrees, MoveService, DeleteService, DismissFinding,
    AddFurniture, MoveFurniture, SetHeights,
], Field(discriminator="op")]


class OpResult(BaseModel):
    ok: bool
    message: str
    model: BuildingModel
    changed: list[str] = Field(default_factory=list)
    new_errors: list[dict] = Field(default_factory=list)
    resolved_errors: int = 0
    created_id: Optional[str] = None


class OpError(Exception):
    pass


# ----------------------------------------------------------------------------
def _room(floor: Floor, room_id: str) -> Room:
    for r in floor.rooms:
        if r.id == room_id:
            return r
    raise OpError(f"Room {room_id} not found on {floor.name}.")


def _room_at(floor: Floor, x: float, y: float) -> Optional[Room]:
    pt = ShapelyPoint(x, y)
    return next((r for r in floor.rooms if Polygon(core.to_xy(r.polygon)).covers(pt)), None)


def _furniture_in(floor: Floor, room: Room) -> list[FurnitureItem]:
    poly = Polygon(core.to_xy(room.polygon))
    return [f for f in floor.furniture if poly.covers(ShapelyPoint(f.position.x, f.position.y))]


def _edge_chain(floor: Floor, room: Room, side: str) -> tuple[list[tuple[Room, int]], float]:
    """All room edges that must move together with ``room``'s ``side`` edge so
    that no overlap or gap is created: edges on the same line, linked through
    overlapping opposite-facing neighbours."""
    xy = core.to_xy(room.polygon)
    idx = core.find_edge_by_side(xy, side)
    if idx is None:
        raise OpError(f"{room.name} has no edge facing {side}.")
    axis = AXIS[side]
    a, _ = core.edge(xy, idx)
    c = a[0] if axis == "x" else a[1]
    perp = 1 if axis == "x" else 0

    entries = []  # (room, edge_idx, lo, hi, facing)
    for r in floor.rooms:
        rxy = core.to_xy(r.polygon)
        for i in range(len(rxy)):
            p, q = core.edge(rxy, i)
            face = core.edge_side_name(p, q)
            if face is None or AXIS[face] != axis:
                continue
            pc = p[0] if axis == "x" else p[1]
            if abs(pc - c) > core.EPS:
                continue
            lo, hi = sorted((p[perp], q[perp]))
            entries.append((r, i, lo, hi, face))

    chain = {(room.id, idx)}
    lookup = {(e[0].id, e[1]): e for e in entries}
    frontier = [lookup[(room.id, idx)]]
    while frontier:
        cur = frontier.pop()
        for e in entries:
            key = (e[0].id, e[1])
            if key in chain or e[4] == cur[4]:
                continue
            if min(cur[3], e[3]) - max(cur[2], e[2]) > core.EPS:
                chain.add(key)
                frontier.append(e)
    rooms = {r.id: r for r in floor.rooms}
    return [(rooms[rid], i) for rid, i in chain], c


def _move_edge(floor: Floor, room: Room, side: str, delta: float, locked: set[str]) -> list[str]:
    chain, c = _edge_chain(floor, room, side)
    axis = AXIS[side]
    new_c = c + OUTWARD[side] * delta
    blocked = sorted({r.name for r, _ in chain if r.id in locked and r.id != room.id})
    if blocked:
        raise OpError(f"moving the {side} wall of {room.name} would change locked room(s): {', '.join(blocked)}")
    changed = []
    for r, i in chain:
        n = len(r.polygon)
        for vi in (i, (i + 1) % n):
            p = r.polygon[vi]
            r.polygon[vi] = Point(x=new_c, y=p.y) if axis == "x" else Point(x=p.x, y=new_c)
        xy = core.to_xy(r.polygon)
        if core.signed_area(xy) <= 1e-6 or not core.polygon(xy).is_valid:
            raise OpError(f"moving the {side} wall by {delta:.0f} mm collapses {r.name}")
        changed.append(r.id)
    return sorted(set(changed))


def _touching_openings(floor: Floor, model: BuildingModel, room_ids: set[str]) -> set[str]:
    ws = model.building.walls
    walls, _, lines = derive_walls(floor, ws.exterior_thickness, ws.interior_thickness)
    rooms = {r.id: r for r in floor.rooms}
    touched = set()
    for o in floor.openings:
        if o.room_id in room_ids:
            touched.add(o.id)
            continue
        res = resolve_opening(o, rooms, walls, lines)
        if res.get("other_room") in room_ids:
            touched.add(o.id)
    return touched


def _refill(model: BuildingModel, floor: Floor, drop: frozenset | set = frozenset()) -> None:
    """Keep valid auto openings (stable ids), drop invalid or listed ones, fill gaps."""
    from app.geometry.openings_auto import place_auto_openings

    d = derive_floor(model, floor)
    valid = {o["id"] for o in d["openings"] if o.get("valid")}
    keep = {o.id for o in floor.openings if o.source == "auto" and o.id in valid and o.id not in drop}
    place_auto_openings(model, floor, keep=keep)


def _clear_size(model: BuildingModel, floor: Floor, room_id: str) -> tuple[float, float]:
    d = derive_floor(model, floor)
    for r in d["rooms"]:
        if r["id"] == room_id:
            return r["clear_width"], r["clear_depth"]
    raise OpError("room not found")


def _error_keys(model: BuildingModel) -> dict[tuple, dict]:
    derived = derive_model(model)
    out = {}
    for e in validate_model(model, derived):
        if e["severity"] == "error":
            out[(e["code"], e.get("floor_id"), tuple(sorted(e["entity_ids"])))] = e
    return out


def _resize_axis(model: BuildingModel, floor: Floor, room: Room, axis: str, current: float, target: float,
                 anchor: Optional[str], locked: set[str], strict: bool) -> tuple[str, list[str]]:
    """Move one wall of ``room`` so its clear size along ``axis`` becomes ``target``.
    Every candidate wall is tried; the one leaving neighbours most usable wins."""
    delta = target - current
    sides = [OPPOSITE[anchor]] if anchor else (["E", "W"] if axis == "x" else ["N", "S"])
    base_errors = set(_error_keys(model)) if strict else set()
    failures, viable = [], []
    for side in sides:
        trial = copy.deepcopy(model)
        tfloor = trial.floor(floor.id)
        try:
            ch = _move_edge(tfloor, _room(tfloor, room.id), side, delta, locked)
        except OpError as exc:
            failures.append(str(exc))
            continue
        _refill(trial, tfloor)  # auto doors/windows follow the new walls before the result is judged
        if strict:
            errs = _error_keys(trial)
            new = set(errs) - base_errors
            if new:
                failures.append(f"moving the {side} wall: " + "; ".join(errs[k]["message"] for k in new))
                continue
        # neighbours must stay usable: never squeeze a room below its minimum clear width
        td = derive_floor(trial, tfloor)
        margin, squeezed = 1e9, []
        for rd in td["rooms"]:
            if rd["id"] not in ch or rd["id"] == room.id or not rd.get("valid"):
                continue
            m = min(rd["clear_width"], rd["clear_depth"]) - MIN_CLEAR.get(RoomType(rd["type"]), 900)
            margin = min(margin, m)
            if m < 0:
                squeezed.append(f"{rd['name']} ({min(rd['clear_width'], rd['clear_depth']):.0f} mm)")
        if squeezed:
            failures.append(f"moving the {side} wall would make {', '.join(squeezed)} too narrow")
            continue
        viable.append((margin, side, trial, ch))
    if not viable:
        raise OpError(f"Cannot set {room.name} {'X' if axis == 'x' else 'Y'} clear size to {target:.0f} mm: " + " | ".join(failures))
    _, side, trial, ch = max(viable, key=lambda v: v[0])
    model.building.floors = trial.building.floors
    label = "width (X)" if axis == "x" else "depth (Y)"
    return f"{label} {current:.0f} → {target:.0f} mm by moving the {side} wall", ch


# ----------------------------------------------------------------------------
def _execute(model: BuildingModel, op, strict: bool) -> tuple[str, list[str], Optional[str]]:
    floor = model.floor(op.floor_id) if op.floor_id else model.building.floors[0]
    locked = {r.id for r in floor.rooms if r.locked}

    if isinstance(op, MoveEdge):
        room = _room(floor, op.room_id)
        changed = _move_edge(floor, room, op.side, op.delta, locked | set(op.preserve))
        _refill(model, floor)
        return f"Moved the {op.side} wall of {room.name} by {op.delta:+.0f} mm.", changed, None

    if isinstance(op, SetRoomSize):
        room = _room(floor, op.room_id)
        cw, cd = _clear_size(model, floor, room.id)
        changed: list[str] = []
        msgs = []
        for axis, target, anchor in (("x", op.clear_x, op.anchor_x), ("y", op.clear_y, op.anchor_y)):
            if target is None or abs(target - (cw if axis == "x" else cd)) < 0.5:
                continue
            msg, ch = _resize_axis(model, floor, room, axis, cw if axis == "x" else cd, target, anchor,
                                   locked | set(op.preserve), strict)
            floor = model.floor(floor.id)
            room = _room(floor, room.id)
            msgs.append(msg)
            changed += ch
        _refill(model, floor)
        affected = sorted(set(changed) - {room.id})
        names = [r.name for r in floor.rooms if r.id in affected]
        tail = f" Also changed: {', '.join(names)}." if names else ""
        return f"Resized {room.name}: {'; '.join(msgs) or 'no change'}.{tail}", sorted(set(changed)), None

    if isinstance(op, MoveRoom):
        room = _room(floor, op.room_id)  # moving keeps dimensions, so locked rooms may move
        for f in _furniture_in(floor, room):
            f.position = Point(x=f.position.x + op.dx, y=f.position.y + op.dy)
        room.polygon = [Point(x=p.x + op.dx, y=p.y + op.dy) for p in room.polygon]
        _refill(model, floor, _touching_openings(floor, model, {room.id}) - {o.id for o in floor.openings if o.room_id == room.id})
        return f"Moved {room.name} by ({op.dx:.0f}, {op.dy:.0f}) mm.", [room.id], None

    if isinstance(op, SwapRooms):
        a, b = _room(floor, op.room_a), _room(floor, op.room_b)
        drop = _touching_openings(floor, model, {a.id, b.id})
        a.polygon, b.polygon = b.polygon, a.polygon
        _refill(model, floor, drop)
        note = " Locked dimensions may differ in the new position; check the room sizes." if (a.locked or b.locked) else ""
        return f"Swapped positions of {a.name} and {b.name}.{note}", [a.id, b.id], None

    if isinstance(op, PlaceAdjacent):
        room, target = _room(floor, op.room_id), _room(floor, op.target_id)
        ws = model.building.walls
        walls, _, _ = derive_walls(floor, ws.exterior_thickness, ws.interior_thickness)
        shared: dict[str, float] = {}
        for w in walls:
            if target.id in (w.pos_room, w.neg_room):
                other = w.neg_room if w.pos_room == target.id else w.pos_room
                if other:
                    shared[other] = shared.get(other, 0) + core.edge_length(w.a, w.b)
        if shared.get(room.id, 0) >= 900:
            return f"{room.name} already adjoins {target.name}.", [], None
        area = core.polygon(core.to_xy(room.polygon)).area
        options = []
        for rid, length in shared.items():
            other = _room(floor, rid)
            if rid == room.id or length < 900 or other.locked or other.type in (RoomType.sitout, RoomType.car_porch):
                continue
            oa = core.polygon(core.to_xy(other.polygon)).area
            options.append((abs(oa - area) / area, other))
        if not options:
            raise OpError(f"No room adjoining {target.name} can exchange places with {room.name}.")
        errs_before = set(_error_keys(model))
        failures = []
        for _, other in sorted(options, key=lambda t: t[0]):
            trial = copy.deepcopy(model)
            _execute(trial, SwapRooms(room_a=room.id, room_b=other.id, floor_id=floor.id), strict)
            if strict and set(_error_keys(trial)) - errs_before:
                failures.append(f"swapping with {other.name} introduces errors")
                continue
            model.building.floors = trial.building.floors
            return f"Moved {room.name} next to {target.name} by exchanging places with {other.name}.", [room.id, other.id], None
        raise OpError("; ".join(failures))

    if isinstance(op, AddRoom):
        if op.width <= 0 or op.depth <= 0:
            raise OpError("Room width and depth must be positive.")
        rid = op.id or new_id("R")
        poly = core.normalize_ccw(core.rect_xy(op.x, op.y, op.x + op.width, op.y + op.depth))
        floor.rooms.append(Room(id=rid, name=op.name, type=op.type, polygon=core.to_points(poly)))
        return f"Added {op.name}.", [rid], rid

    if isinstance(op, DeleteRoom):
        room = _room(floor, op.room_id)
        drop = _touching_openings(floor, model, {room.id})
        gone = {f.id for f in _furniture_in(floor, room)}
        floor.furniture = [f for f in floor.furniture if f.id not in gone]
        floor.rooms = [r for r in floor.rooms if r.id != room.id]
        floor.openings = [o for o in floor.openings if o.room_id != room.id and (o.id not in drop or o.source == "user")]
        for r in floor.rooms:
            if r.attached_to == room.id:
                r.attached_to = None
        return f"Deleted {room.name}.", [room.id], None

    if isinstance(op, UpdateRoom):
        room = _room(floor, op.room_id)
        if op.name is not None:
            room.name = op.name
        if op.type is not None:
            room.type = op.type
        if op.locked is not None:
            room.locked = op.locked
        if op.attached_to is not None:
            room.attached_to = op.attached_to or None
        if op.stair_kind is not None:
            room.stair_kind = op.stair_kind
        if op.furniture_turn is not None:
            room.furniture_turn = op.furniture_turn % 4
        if op.floor_finish is not None:
            room.floor_finish = None if op.floor_finish == "auto" else op.floor_finish
        if op.wall_colour is not None:
            room.wall_colour = None if op.wall_colour == "auto" else op.wall_colour.lower()
        return f"Updated {room.name}.", [room.id], None

    if isinstance(op, CurveWall):
        room = _room(floor, op.room_id)
        if room.locked:
            raise OpError(f"{room.name} has a locked size: unlock it first.")
        xy = core.to_xy(room.polygon)
        e = core.find_edge_by_side(xy, op.side)
        if e is None:
            raise OpError(f"{room.name} has no straight {op.side} wall.")
        a, b = core.edge(xy, e)
        chord = LineString([a, b])
        for other in floor.rooms:
            if other.id != room.id and Polygon(core.to_xy(other.polygon)).boundary.intersection(chord).length > 10:
                raise OpError(f"{other.name} is on the other side of that wall: only an outside wall can be rounded.")
        if any(o.room_id == room.id and o.edge == e for o in floor.openings):
            raise OpError(f"There is a door or window on that wall of {room.name}: move or remove it first, then round the wall.")
        L = core.edge_length(a, b)
        s = min(op.bulge or L / 6, L / 2)
        ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        cx, cy = Polygon(xy).centroid.coords[0]
        nx, ny = -uy, ux
        if (a[0] + b[0]) / 2 * nx + (a[1] + b[1]) / 2 * ny < cx * nx + cy * ny:  # point the bulge away from the room
            nx, ny = -nx, -ny
        R = (L * L / 4 + s * s) / (2 * s)
        mx, my = (a[0] + b[0]) / 2 - nx * (R - s), (a[1] + b[1]) / 2 - ny * (R - s)  # the arc's centre
        half = math.asin(min(1.0, L / 2 / R))
        n = max(4, min(16, round(L * 2 * half / 600)))  # pieces about 0.6 m long
        base = math.atan2(ny, nx)
        arc = [(round(mx + R * math.cos(base + half - 2 * half * k / n), 1), round(my + R * math.sin(base + half - 2 * half * k / n), 1)) for k in range(1, n)]
        # the arc must run from a to b: flip it if it starts at the b end
        if math.dist(arc[0], a) > math.dist(arc[0], b):
            arc.reverse()
        room.polygon = core.to_points(xy[:e + 1] + arc + xy[e + 1:])
        for o in floor.openings:
            if o.room_id == room.id and o.edge > e:
                o.edge += len(arc)
        return f"Rounded the {op.side} wall of {room.name} ({s:.0f} mm out at the middle).", [room.id], None

    if isinstance(op, AddOpening):
        room = _room(floor, op.room_id)
        xy = core.to_xy(room.polygon)
        edge = op.edge
        if edge is None:
            if op.side is None:
                raise OpError("Specify an edge index or side for the opening.")
            edge = core.find_edge_by_side(xy, op.side)
            if edge is None:
                raise OpError(f"{room.name} has no {op.side} edge.")
        if not 0 <= edge < len(xy):
            raise OpError(f"{room.name} has no edge {edge}.")
        a, b = core.edge(xy, edge)
        length = core.edge_length(a, b)
        offset = op.offset if op.offset is not None else (length - op.width) / 2
        defaults = {"door": (2100.0, 0.0), "opening": (2100.0, 0.0), "window": (1200.0, 900.0), "ventilator": (600.0, 1500.0)}
        h, s = defaults[op.kind]
        oid = op.id or new_id("O")
        floor.openings.append(Opening(id=oid, kind=op.kind, room_id=room.id, edge=edge, offset=round(offset, 1), width=op.width,
                                      height=op.height or h, sill_height=op.sill_height if op.sill_height is not None else s,
                                      swing=op.swing, hinge=op.hinge, source="user"))
        assign_tags(floor)
        return f"Added a {op.width:.0f} mm {op.kind} to {room.name}.", [oid], oid

    if isinstance(op, UpdateOpening):
        o = next((o for o in floor.openings if o.id == op.opening_id), None)
        if o is None:
            raise OpError(f"Opening {op.opening_id} not found.")
        for f in ("kind", "offset", "width", "height", "sill_height", "swing", "hinge", "tag"):
            v = getattr(op, f)
            if v is not None:
                setattr(o, f, v)
        o.source = "user"
        if op.tag is None and (op.width is not None or op.height is not None or op.kind is not None):
            o.tag = ""  # size/kind changed: re-mark in the schedule
            assign_tags(floor)
        return f"Updated opening {o.tag or o.id}.", [o.id], None

    if isinstance(op, DeleteOpening):
        before = len(floor.openings)
        floor.openings = [o for o in floor.openings if o.id != op.opening_id]
        if len(floor.openings) == before:
            raise OpError(f"Opening {op.opening_id} not found.")
        return "Deleted opening.", [op.opening_id], None

    if isinstance(op, SetWalls):
        w = model.building.walls
        for f in ("exterior_thickness", "interior_thickness", "height"):
            v = getattr(op, f)
            if v is not None:
                if v <= 0:
                    raise OpError(f"{f} must be positive.")
                setattr(w, f, v)
        return "Updated wall specification.", [], None

    if isinstance(op, AddDimension):
        if core.edge_length((op.p1.x, op.p1.y), (op.p2.x, op.p2.y)) < 1:
            raise OpError("Dimension points coincide.")
        dm = Dimension(p1=op.p1, p2=op.p2, offset=op.offset)
        floor.dimensions.append(dm)
        return "Added dimension.", [dm.id], dm.id

    if isinstance(op, AddAnnotation):
        an = Annotation(position=op.position, text=op.text, height=op.height)
        floor.annotations.append(an)
        return "Added annotation.", [an.id], an.id

    if isinstance(op, UpdateAnnotation):
        an = next((a for a in floor.annotations if a.id == op.annotation_id), None)
        if an is None:
            raise OpError("Annotation not found.")
        if op.position is not None:
            an.position = op.position
        if op.text is not None:
            an.text = op.text
        return "Updated annotation.", [an.id], None

    if isinstance(op, SetHeights):
        b = model.building
        if op.plinth is not None:
            b.plinth_height = op.plinth
        if op.parapet is not None:
            b.roof.parapet = op.parapet
        if op.slab is not None:
            b.roof.slab_thickness = op.slab
        if op.ceiling is not None:
            b.walls.height = op.ceiling
        if op.ceiling is not None or op.slab is not None:
            from app.geometry.elevation import slab_of
            elev = 0.0
            for f in sorted(b.floors, key=lambda f: f.level):  # every storey: ceiling height + slab, stacked
                f.floor_height = b.walls.height + slab_of(model)
                f.elevation = elev
                elev += f.floor_height
        return (f"Heights: plinth {b.plinth_height:.0f} mm, ceiling {b.walls.height:.0f} mm, "
                f"slab {b.roof.slab_thickness or 150:.0f} mm, parapet {b.roof.parapet:.0f} mm."), [], None

    if isinstance(op, AddFurniture):
        room = _room_at(floor, op.x, op.y)
        if room is None:
            raise OpError("Furniture goes inside a room: that point is outside every room on this floor.")
        item = FurnitureItem(kind=op.kind, position=Point(x=op.x, y=op.y), rotation_deg=op.rotation_deg % 360)
        floor.furniture.append(item)
        return f"Added a {op.kind.replace('_', ' ')} in {room.name}.", [item.id], item.id

    if isinstance(op, MoveFurniture):
        item = next((f for f in floor.furniture if f.id == op.furniture_id), None)
        if item is None:
            raise OpError(f"No furniture item {op.furniture_id} on {floor.name}.")
        x, y = item.position.x + op.dx, item.position.y + op.dy
        room = _room_at(floor, x, y)
        if room is None:
            raise OpError("Furniture stays inside a room: that move would take it outside the house.")
        item.position = Point(x=x, y=y)
        item.rotation_deg = (item.rotation_deg + op.rotate_deg) % 360
        return f"Moved the {item.kind.replace('_', ' ')} ({room.name}).", [item.id], None

    if isinstance(op, DeleteEntity):
        plot = model.plot
        for attr in ("roads", "access_points"):
            items = getattr(plot, attr)
            kept = [i for i in items if i.id != op.entity_id]
            if len(kept) != len(items):
                setattr(plot, attr, kept)
                _sync_primary_road(model)
                return f"Deleted {attr[:-1].replace('_', ' ')}.", [op.entity_id], None
        for attr in ("dimensions", "annotations", "columns", "openings", "furniture"):
            items = getattr(floor, attr)
            kept = [i for i in items if i.id != op.entity_id]
            if len(kept) != len(items):
                setattr(floor, attr, kept)
                return f"Deleted {attr.rstrip('s') if attr != 'furniture' else 'the furniture item'}.", [op.entity_id], None
        if any(r.id == op.entity_id for r in floor.rooms):
            return _execute(model, DeleteRoom(room_id=op.entity_id, floor_id=floor.id), strict)
        raise OpError(f"Entity {op.entity_id} not found.")

    if isinstance(op, RegenerateOpenings):
        from app.geometry.openings_auto import place_auto_openings
        notes = place_auto_openings(model, floor)
        return "Regenerated automatic doors and windows." + (" " + " ".join(notes) if notes else ""), [], None

    if isinstance(op, AddFloor):
        src = model.building.floors[-1]
        nf = Floor(name=op.name, level=src.level + 1, elevation=src.elevation + src.floor_height, floor_height=src.floor_height)
        if op.copy_rooms:
            idmap = {}
            for r in src.rooms:
                if r.type == RoomType.car_porch:
                    continue
                nr = r.model_copy(deep=True)
                nr.id = new_id("R")
                idmap[r.id] = nr.id
                if r.type == RoomType.sitout:
                    nr.type, nr.name = RoomType.other, "Balcony"
                nf.rooms.append(nr)
            for r in nf.rooms:
                if r.attached_to:
                    r.attached_to = idmap.get(r.attached_to)
            from app.geometry.openings_auto import place_auto_openings
            place_auto_openings(model, nf)
        model.building.floors.append(nf)
        model.requirements.floors = max(model.requirements.floors, len(model.building.floors))
        suffix = " (copied from the floor below; revise the layout)." if op.copy_rooms else "."
        return f"Added {nf.name}{suffix}", [nf.id], nf.id

    if isinstance(op, DeleteFloor):
        if len(model.building.floors) <= 1:
            raise OpError("A building needs at least one floor.")
        model.building.floors = [f for f in model.building.floors if f.id != floor.id]
        return f"Deleted {floor.name}.", [floor.id], None

    site = _execute_site(model, floor, op, strict)
    if site is not None:
        return site
    raise OpError(f"Unsupported operation {getattr(op, 'op', op)}")


# ----------------------------------------------------------------------------
# site operations
# ----------------------------------------------------------------------------
def implicit_roads(model: BuildingModel) -> list:
    """Roads to draw: explicit roads, or the legacy road_side/road_width as one primary road."""
    from app.model.schema import Road
    if model.plot.roads:
        return list(model.plot.roads)
    if model.plot.road_side:
        return [Road(id="RD-primary", name="Road", side=model.plot.road_side,
                     width=(model.plot.road_width_m or 0) * 1000, primary=True)]
    return []


def _sync_primary_road(model: BuildingModel) -> None:
    roads = model.plot.roads
    if roads and not any(r.primary for r in roads):
        roads[0].primary = True
    prim = next((r for r in roads if r.primary), None)
    if prim:
        model.plot.road_side = prim.side
        model.plot.road_width_m = round(prim.width / 1000, 3) if prim.width else None


def _all_floors_translate(model: BuildingModel, dx: float, dy: float) -> None:
    for f in model.building.floors:
        for r in f.rooms:
            r.polygon = [Point(x=p.x + dx, y=p.y + dy) for p in r.polygon]
        for d in f.dimensions:
            d.p1 = Point(x=d.p1.x + dx, y=d.p1.y + dy)
            d.p2 = Point(x=d.p2.x + dx, y=d.p2.y + dy)
        for a in f.annotations:
            a.position = Point(x=a.position.x + dx, y=a.position.y + dy)
        for c in f.columns:
            c.position = Point(x=c.position.x + dx, y=c.position.y + dy)
        for u in f.furniture:
            u.position = Point(x=u.position.x + dx, y=u.position.y + dy)


def _execute_site(model: BuildingModel, floor: Floor, op, strict: bool):
    from app.geometry.derive import measured_setbacks
    from app.model.schema import AccessPoint, Opening, Road

    plot = model.plot
    if isinstance(op, SetPlotSize):
        xy = core.to_xy(plot.boundary)
        if len(xy) >= 3 and not core.is_axis_rect(core.normalize_ccw(xy)):
            raise OpError("Plot resizing by width/depth needs a rectangular plot; edit the boundary corners in project setup instead.")
        x0, y0, x1, y1 = core.bbox(xy) if len(xy) >= 3 else (0.0, 0.0, 0.0, 0.0)
        sx = op.size_x or (x1 - x0)
        sy = op.size_y or (y1 - y0)
        if sx <= 0 or sy <= 0:
            raise OpError("Plot dimensions must be positive.")
        plot.boundary = core.to_points(core.rect_xy(x0, y0, x0 + sx, y0 + sy))
        plot.boundary_source = "user_entered"
        return (f"Plot is now {sx / 1000:.2f} m x {sy / 1000:.2f} m (as entered; not a verified survey).", [], None)

    if isinstance(op, AddRoad):
        if not plot.roads and plot.road_side:
            plot.roads.append(Road(name="Road", side=plot.road_side, width=(plot.road_width_m or 0) * 1000, primary=True))
        if any(r.side == op.side for r in plot.roads):
            raise OpError(f"There is already a road on the {op.side} side; change its width instead.")
        primary = op.primary if op.primary is not None else not plot.roads
        if primary:
            for r in plot.roads:
                r.primary = False
        road = Road(id=op.id or new_id("RD"), name=op.name, side=op.side, width=op.width, primary=primary)
        plot.roads.append(road)
        _sync_primary_road(model)
        extra = " It is the primary road, so front / rear / side setbacks are now measured from it." if primary else ""
        return (f"Added a {op.width / 1000:.2f} m road along the {op.side} boundary (as entered by the user).{extra}", [road.id], road.id)

    if isinstance(op, UpdateRoad):
        if not plot.roads and plot.road_side:
            plot.roads.append(Road(name="Road", side=plot.road_side, width=(plot.road_width_m or 0) * 1000, primary=True))
        road = next((r for r in plot.roads if r.id == op.road_id), None) if op.road_id else next((r for r in plot.roads if r.primary), None)
        if road is None:
            raise OpError("No road to change. Add a road first (e.g. 'add a 4 m road along the south boundary').")
        if op.side and op.side != road.side and any(r.side == op.side for r in plot.roads if r is not road):
            raise OpError(f"There is already a road on the {op.side} side.")
        if op.width is not None:
            if op.width <= 0:
                raise OpError("Road width must be positive.")
            road.width = op.width
        if op.side:
            road.side = op.side
        if op.name:
            road.name = op.name
        if op.primary:
            for r in plot.roads:
                r.primary = r is road
        _sync_primary_road(model)
        return (f"Road on the {road.side} side is now {road.width / 1000:.2f} m wide.", [road.id], None)

    if isinstance(op, DeleteRoad):
        before = len(plot.roads)
        plot.roads = [r for r in plot.roads if r.id != op.road_id]
        if len(plot.roads) == before:
            raise OpError("Road not found.")
        _sync_primary_road(model)
        if not plot.roads:
            plot.road_side, plot.road_width_m = None, None
        return ("Deleted the road.", [op.road_id], None)

    if isinstance(op, AddTree):
        from app.model.schema import SiteTree
        t = SiteTree(kind=op.kind, center=Point(x=op.x, y=op.y), source="user")
        plot.trees.append(t)
        return f"Added a {op.kind} tree.", [t.id], t.id
    if isinstance(op, MoveTree):
        t = next((t for t in plot.trees if t.id == op.tree_id), None)
        if t is None:
            raise OpError(f"No tree {op.tree_id}.")
        t.center = Point(x=t.center.x + op.dx, y=t.center.y + op.dy)
        t.rotation_deg = (t.rotation_deg + op.rotate_deg) % 360
        t.source = "user"
        return f"Moved the {t.kind} tree.", [t.id], None
    if isinstance(op, DeleteTree):
        n = len(plot.trees)
        plot.trees = [t for t in plot.trees if op.tree_id is not None and t.id != op.tree_id]
        if len(plot.trees) == n:
            raise OpError(f"No tree {op.tree_id}.")
        return f"Removed {n - len(plot.trees)} tree(s).", [], None
    if isinstance(op, (MoveService, DeleteService)):
        sv = next((x for x in plot.services if x.id == op.service_id), None)
        if sv is None:
            raise OpError(f"No well, tank or pit {op.service_id}.")
        name = sv.kind.replace("_", " ")
        if isinstance(op, DeleteService):  # kept out: a later 'place services' only adds the kinds still ticked
            plot.services = [x for x in plot.services if x.id != op.service_id]
            return f"Removed the {name}.", [], None
        sv.center = Point(x=sv.center.x + op.dx, y=sv.center.y + op.dy)
        sv.source = "user"
        return f"Moved the {name}.", [sv.id], None
    if isinstance(op, DismissFinding):  # only the list of dismissed suggestions changes, never the drawing
        keys = model.project.dismissed_findings
        if op.restore:
            model.project.dismissed_findings = [k for k in keys if k != op.key]
            return "The suggestion is shown again.", [], None
        if op.key not in keys:
            keys.append(op.key)
        return "Suggestion dismissed; the design is unchanged.", [], None
    if isinstance(op, PlaceTrees):
        from app.geometry.site_works import place_trees
        placed, notes = place_trees(model)
        plot.trees = placed.plot.trees
        return (f"Placed {sum(t.source == 'auto' for t in plot.trees)} tree(s) in the yard." + (" " + " ".join(notes) if notes else "")), [], None
    if isinstance(op, AddAccessPoint):
        xy = core.normalize_ccw(core.to_xy(plot.boundary))
        idx = core.find_edge_by_side(xy, op.side) if len(xy) >= 3 else None
        if idx is None:
            raise OpError(f"The plot has no boundary facing {op.side}.")
        a, b = core.edge(xy, idx)
        length = core.edge_length(a, b)
        offset = op.offset if op.offset is not None else (length - op.width) / 2
        if offset < 0 or offset + op.width > length:
            raise OpError(f"A {op.width / 1000:.2f} m opening does not fit the {length / 1000:.2f} m {op.side} boundary at that position.")
        ap = AccessPoint(kind=op.kind, side=op.side, offset=offset, width=op.width)
        plot.access_points.append(ap)
        return (f"Added a {op.width / 1000:.2f} m {op.kind} on the {op.side} boundary.", [ap.id], ap.id)

    if isinstance(op, MoveBuilding):
        _all_floors_translate(model, op.dx, op.dy)
        return (f"Moved the building by ({op.dx / 1000:+.2f} m, {op.dy / 1000:+.2f} m) on every floor.", [], None)

    if isinstance(op, SetBoundaryDistance):
        d = derive_model(model)
        outer = d["floors"][0]["_shapes"]["outer"]
        meas = measured_setbacks(core.to_xy(plot.boundary), outer, None).get("sheet", {})
        if op.side not in meas:
            raise OpError(f"No boundary facing {op.side} to measure from.")
        delta = op.distance - meas[op.side]
        dx, dy = {"S": (0, delta), "N": (0, -delta), "W": (delta, 0), "E": (-delta, 0)}[op.side]
        _all_floors_translate(model, dx, dy)
        return (f"Building moved {abs(delta) / 1000:.2f} m so its outer face is {op.distance / 1000:.2f} m from the {op.side} boundary "
                f"(was {meas[op.side] / 1000:.2f} m).", [], None)

    if isinstance(op, MoveMainEntrance):
        from app.geometry.openings_auto import _walls_between
        rooms = {r.id: r for r in floor.rooms}
        ws = model.building.walls
        walls, _, lines = derive_walls(floor, ws.exterior_thickness, ws.interior_thickness)
        living = next((r for r in floor.rooms if r.type == RoomType.living), None)
        if living is None:
            raise OpError("No living room to hold the main entrance.")
        # current main door: a living-room door to the exterior or the sit-out
        old = None
        for o in floor.openings:
            if o.kind != "door" or o.room_id != living.id:
                continue
            res = resolve_opening(o, rooms, walls, lines)
            other = res.get("other_room")
            if other is None or rooms[other].type in (RoomType.sitout, RoomType.car_porch):
                old = o
        xy = core.to_xy(living.polygon)
        targets = []
        for w in _walls_between(walls, living.id, None) + [w for r in floor.rooms if r.type == RoomType.sitout for w in _walls_between(walls, living.id, r.id)]:
            hosted = None
            for i in range(len(xy)):
                a, b = core.edge(xy, i)
                if core.edge_side_name(a, b) == op.side:
                    d_ = core.unit(a, b)
                    def along(p):
                        return (p[0] - a[0]) * d_[0] + (p[1] - a[1]) * d_[1]
                    lo, hi = sorted((along(w.a), along(w.b)))
                    if LineString([a, b]).distance(LineString([w.a, w.b])) < core.EPS and hi - lo > 1:
                        hosted = (i, lo, hi)
            if hosted:
                targets.append(hosted)
        if not targets:
            raise OpError(f"The living room has no exterior or sit-out wall facing {op.side}; the main entrance cannot go there "
                          "without changing the layout (e.g. moving the living room to that side first).")
        from app.geometry.openings_auto import _free_slot
        clear = 230.0
        remaining = [o for o in floor.openings if old is None or o.id != old.id]
        slot = None
        for edge, lo, hi in sorted(targets, key=lambda t: t[1] - t[2]):
            taken = [(o.offset, o.offset + o.width) for o in remaining if o.room_id == living.id and o.edge == edge]
            off = _free_slot(lo, hi, op.width, clear, taken, prefer="center")
            if off is not None:
                slot = (edge, off)
                break
        if slot is None:
            longest = max(t[2] - t[1] for t in targets)
            raise OpError(f"No free {op.width / 1000:.2f} m position on the living-room wall facing {op.side} "
                          f"(wall {longest / 1000:.2f} m long, existing windows/doors in the way). Remove or move a window there first.")
        floor.openings = remaining
        door = Opening(kind="door", room_id=living.id, edge=slot[0], offset=round(slot[1]), width=op.width,
                       height=2100.0, source="user", tag=old.tag if old else "")
        floor.openings.append(door)
        assign_tags(floor)
        return (f"Main entrance moved to the {op.side} wall of {living.name}.", [door.id], door.id)

    if isinstance(op, AddRoomAdjacent):
        target = _room(floor, op.target_id)
        xy = core.to_xy(target.polygon)
        sides = [op.side] if op.side else ["E", "W", "N", "S"]
        tried = []
        base_errors = set(_error_keys(model))
        for side in sides:
            idx = core.find_edge_by_side(xy, side)
            if idx is None:
                tried.append(f"{side}: {target.name} has no edge facing {side}")
                continue
            a, b = core.edge(xy, idx)
            out = {"E": (1, 0), "W": (-1, 0), "N": (0, 1), "S": (0, -1)}[side]
            d_ = core.unit(a, b)
            length = min(op.width, core.edge_length(a, b))
            p0 = a
            p1 = (a[0] + d_[0] * length, a[1] + d_[1] * length)
            q1 = (p1[0] + out[0] * op.depth, p1[1] + out[1] * op.depth)
            q0 = (p0[0] + out[0] * op.depth, p0[1] + out[1] * op.depth)
            poly = core.normalize_ccw([p0, p1, q1, q0])
            trial = copy.deepcopy(model)
            tf = trial.floor(floor.id)
            rid = op.id or new_id("R")
            tf.rooms.append(Room(id=rid, name=op.name, type=op.type, polygon=core.to_points(poly)))
            from app.geometry.openings_auto import place_auto_openings
            place_auto_openings(trial, tf, keep={o.id for o in tf.openings})
            errs = _error_keys(trial)
            new = set(errs) - base_errors
            if new:
                tried.append(f"{side}: " + "; ".join(errs[k]["message"] for k in new))
                continue
            model.building.floors = trial.building.floors
            return (f"Added {op.name} ({op.width / 1000:.2f} x {op.depth / 1000:.2f} m centreline) on the {side} side of {target.name}.", [rid], rid)
        raise OpError(f"{op.name} cannot be placed beside {target.name}: " + " | ".join(tried))
    return None


def apply_operation(model: BuildingModel, op, strict: bool = False) -> OpResult:
    work = copy.deepcopy(model)
    try:
        before = _error_keys(model)
        message, changed, created = _execute(work, op, strict)
    except (OpError, KeyError) as exc:
        return OpResult(ok=False, message=str(exc).strip("'"), model=model)
    after = _error_keys(work)
    new = [after[k] for k in after if k not in before]
    resolved = len([k for k in before if k not in after])
    if getattr(op, "op", "") in SITE_OPS and new:
        # site facts are recorded even when they create conflicts; the conflicts are reported, never hidden
        message += " Resulting conflicts: " + "; ".join(e["message"] for e in new)
        return OpResult(ok=True, message=message, model=work, changed=changed, new_errors=new, resolved_errors=resolved, created_id=created)
    if strict and new:
        return OpResult(ok=False, message="Not applied, because it would cause these problems: " + "; ".join(e["message"] for e in new),
                        model=model, new_errors=new)
    return OpResult(ok=True, message=message, model=work, changed=changed, new_errors=new, resolved_errors=resolved, created_id=created)


def apply_operations(model: BuildingModel, ops: list, strict: bool = False) -> tuple[BuildingModel, list[OpResult]]:
    results = []
    current = model
    for op in ops:
        res = apply_operation(current, op, strict)
        results.append(res)
        if res.ok:
            current = res.model
        elif strict:
            break
    return current, results
