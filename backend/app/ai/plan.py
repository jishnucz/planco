"""The AI's output contract and its translation into engine operations.

The LLM (or the offline parser) produces an ``AIPlan`` of *flat* operations
that refer to rooms by name. ``compile_plan`` resolves names to stable ids and
builds typed ``Operation`` objects; ``preview_plan`` runs them through the
geometry engine in strict mode without saving anything.
"""
from __future__ import annotations

import difflib
import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.geometry import core
from app.geometry.derive import derive_model
from app.geometry.operations import (
    AddOpening, AddRoad, AddRoomAdjacent, DeleteRoad, DeleteRoom, MoveBuilding, MoveEdge, MoveMainEntrance, PlaceAdjacent,
    SetBoundaryDistance, SetPlotSize, SetRoomSize, SwapRooms, UpdateRoad, UpdateRoom, apply_operation,
)
from app.model.schema import BuildingModel, RoomType

FlatOpName = Literal["set_room_size", "set_room_length_width", "move_edge", "place_adjacent", "swap_rooms", "rename_room",
                     "set_room_type", "lock_room", "unlock_room", "add_opening", "delete_room", "move_main_entrance",
                     "add_room_beside", "add_road", "update_road", "delete_road", "set_plot_size", "set_boundary_distance",
                     "move_building"]
FLAT_OPS = list(FlatOpName.__args__)


class FlatOp(BaseModel):
    op: FlatOpName
    room: Optional[str] = None
    target_room: Optional[str] = None
    side: Optional[Literal["N", "S", "E", "W"]] = None
    width_mm: Optional[float] = None  # clear size along sheet X
    depth_mm: Optional[float] = None  # clear size along sheet Y
    delta_mm: Optional[float] = None
    keep_unchanged: list[str] = Field(default_factory=list)
    name: Optional[str] = None
    room_type: Optional[str] = None
    kind: Optional[Literal["door", "window", "ventilator", "opening"]] = None
    offset_mm: Optional[float] = None
    length_mm: Optional[float] = None      # room: clear size along its longer side; plot: depth away from the road
    breadth_mm: Optional[float] = None     # room: clear size along its shorter side; plot: frontage along the road
    distance_mm: Optional[float] = None    # boundary distance (set_boundary_distance) or movement (move_building)
    road_width_mm: Optional[float] = None
    expected_from_mm: Optional[float] = None  # "change X from 50 ft to 60 ft": the value the user believes it is now


class RoomSize(BaseModel):
    """A room size given in a design request; the generator keeps it (clear internal sizes)."""
    name: str
    type: Literal["living", "dining", "kitchen", "work_area", "bedroom", "bath", "staircase", "sitout", "store", "study", "prayer", "other"]
    length_mm: float
    width_mm: float


class RequirementUpdates(BaseModel):
    bedrooms: Optional[int] = None
    attached_baths: Optional[int] = None
    common_baths: Optional[int] = None
    floors: Optional[int] = None
    staircase: Optional[bool] = None
    car_porch: Optional[bool] = None
    sitout: Optional[bool] = None
    work_area: Optional[bool] = None
    store: Optional[bool] = None
    staircase_near_entrance: Optional[bool] = None
    target_builtup_m2: Optional[float] = None
    adjacent_pairs: Optional[list[list[str]]] = None
    room_sizes: Optional[list[RoomSize]] = None
    extra_rooms: Optional[list[Literal["prayer", "study", "store", "other"]]] = None  # asked for without a size, e.g. "a pooja room"
    roof_kind: Optional[Literal["flat", "gable", "hip"]] = None


class SiteUpdates(BaseModel):
    plot_width_mm: Optional[float] = None   # rectangular plot: frontage, measured along the road
    plot_depth_mm: Optional[float] = None   # away from the road
    road_side: Optional[Literal["N", "S", "E", "W"]] = None
    road_width_m: Optional[float] = None
    front_setback_mm: Optional[float] = None
    rear_setback_mm: Optional[float] = None
    left_setback_mm: Optional[float] = None
    right_setback_mm: Optional[float] = None
    local_body_type: Optional[str] = None
    local_body_name: Optional[str] = None
    village: Optional[str] = None
    district: Optional[str] = None


class GenerateRequest(BaseModel):
    count: int = 3


class AIPlan(BaseModel):
    reply: str
    questions: list[str] = Field(default_factory=list)
    requirement_updates: Optional[RequirementUpdates] = None
    site_updates: Optional[SiteUpdates] = None
    generate: Optional[GenerateRequest] = None
    operations: list[FlatOp] = Field(default_factory=list)
    history_action: Optional[Literal["undo", "redo", "restore_previous_version"]] = None


def plan_json_schema() -> dict:
    """JSON schema used for Claude structured outputs (all keys required, nullable values)."""
    def nullable(t):
        return {"type": [t, "null"]}

    def field_schema(name: str) -> dict:
        if name == "op":
            return {"type": "string", "enum": FLAT_OPS}
        if name == "keep_unchanged":
            return {"type": "array", "items": {"type": "string"}}
        if name == "side":
            return {"type": ["string", "null"], "enum": ["N", "S", "E", "W", None]}
        if name == "kind":
            return {"type": ["string", "null"], "enum": ["door", "window", "ventilator", "opening", None]}
        if name.endswith("_mm"):
            return nullable("number")
        return nullable("string")

    op_fields = list(FlatOp.model_fields)
    op_schema = {"type": "object", "properties": {k: field_schema(k) for k in op_fields}, "required": op_fields,
                 "additionalProperties": False}
    req_schema = {
        "type": ["object", "null"],
        "properties": {
            "bedrooms": nullable("integer"), "attached_baths": nullable("integer"), "common_baths": nullable("integer"),
            "floors": nullable("integer"), "staircase": nullable("boolean"), "car_porch": nullable("boolean"),
            "sitout": nullable("boolean"), "work_area": nullable("boolean"), "store": nullable("boolean"),
            "staircase_near_entrance": nullable("boolean"), "target_builtup_m2": nullable("number"),
            "adjacent_pairs": {"type": ["array", "null"], "items": {"type": "array", "items": {"type": "string"}}},
            "extra_rooms": {"type": ["array", "null"], "items": {"type": "string", "enum": ["prayer", "study", "store", "other"]}},
        },
        "required": ["bedrooms", "attached_baths", "common_baths", "floors", "staircase", "car_porch", "sitout",
                     "work_area", "store", "staircase_near_entrance", "target_builtup_m2", "adjacent_pairs", "extra_rooms"],
        "additionalProperties": False,
    }
    site_keys = list(SiteUpdates.model_fields)
    site_schema = {
        "type": ["object", "null"],
        "properties": {k: ({"type": ["string", "null"], "enum": ["N", "S", "E", "W", None]} if k == "road_side"
                           else nullable("string") if k in ("local_body_type", "local_body_name", "village", "district")
                           else nullable("number")) for k in site_keys},
        "required": site_keys,
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "reply": {"type": "string"},
            "questions": {"type": "array", "items": {"type": "string"}},
            "requirement_updates": req_schema,
            "site_updates": site_schema,
            "generate": {"type": ["object", "null"], "properties": {"count": {"type": "integer"}},
                         "required": ["count"], "additionalProperties": False},
            "operations": {"type": "array", "items": op_schema},
            "history_action": {"type": ["string", "null"], "enum": ["undo", "redo", "restore_previous_version", None]},
        },
        "required": ["reply", "questions", "requirement_updates", "site_updates", "generate", "operations", "history_action"],
        "additionalProperties": False,
    }


# ----------------------------------------------------------------------------
NUMBER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "first": "1", "second": "2", "third": "3",
                "fourth": "4", "1st": "1", "2nd": "2", "3rd": "3", "4th": "4"}
ALIASES = {
    "main bedroom": "master bedroom", "master bed": "master bedroom", "mbr": "master bedroom",
    "hall": "living", "living room": "living", "drawing room": "living", "dining room": "dining",
    "stair": "staircase", "stairs": "staircase", "staircase": "staircase", "toilet": "toilet", "bathroom": "toilet",
    "bath": "toilet", "veranda": "sit-out", "verandah": "sit-out", "sitout": "sit-out", "porch": "car porch",
    "utility": "work area", "work area": "work area",
}


def resolve_room(model: BuildingModel, ref: Optional[str], floor_idx: int = 0) -> Optional[str]:
    if not ref:
        return None
    rooms = model.building.floors[floor_idx].rooms
    for r in rooms:
        if r.id == ref:
            return r.id
    q = ref.strip().lower().replace("the ", "")
    for word, digit in NUMBER_WORDS.items():  # "bedroom two" -> "bedroom 2"
        q = re.sub(rf"\b{word}\b", digit, q)
    q = ALIASES.get(q, q)
    exact = [r for r in rooms if r.name.lower() == q]
    if len(exact) == 1:
        return exact[0].id
    contains = [r for r in rooms if q in r.name.lower()]
    if len(contains) == 1:
        return contains[0].id
    if q == "master bedroom":
        beds = [r for r in rooms if r.type == RoomType.bedroom]
        if beds:
            return max(beds, key=lambda r: core.polygon(core.to_xy(r.polygon)).area).id
    by_type = [r for r in rooms if r.type.value == q.replace(" ", "_") or r.type.value.replace("_", " ") == q]
    if len(by_type) == 1:
        return by_type[0].id
    names = {r.name.lower(): r.id for r in rooms}
    close = difflib.get_close_matches(q, list(names), n=1, cutoff=0.75)
    return names[close[0]] if close else None


class CompiledOp(BaseModel):
    flat: FlatOp
    operation: Optional[dict] = None
    error: Optional[str] = None
    note: str = ""


def compile_plan(model: BuildingModel, plan: AIPlan, floor_idx: int = 0) -> list[CompiledOp]:
    out = []
    floor = model.building.floors[floor_idx]
    for f in plan.operations:
        rid = resolve_room(model, f.room, floor_idx)
        tid = resolve_room(model, f.target_room, floor_idx)
        keep = [x for x in (resolve_room(model, k, floor_idx) for k in f.keep_unchanged) if x]
        keep_unresolved = [k for k in f.keep_unchanged if not resolve_room(model, k, floor_idx)]
        # "bedrooms" style group references
        for k in keep_unresolved:
            t = k.lower().rstrip("s").replace(" ", "_")
            keep += [r.id for r in floor.rooms if r.type.value == t]
        if f.room and not rid:
            out.append(CompiledOp(flat=f, error=f"Room '{f.room}' was not found on {floor.name}."))
            continue
        if f.target_room and not tid:
            out.append(CompiledOp(flat=f, error=f"Room '{f.target_room}' was not found on {floor.name}."))
            continue
        op: Any = None
        try:
            if f.op == "set_room_size":
                if f.width_mm is None and f.depth_mm is None:
                    raise ValueError("No size given.")
                op = SetRoomSize(room_id=rid, clear_x=f.width_mm, clear_y=f.depth_mm, preserve=keep, floor_id=floor.id)
            elif f.op == "move_edge":
                if f.delta_mm is None:
                    raise ValueError("move_edge needs a distance.")
                if f.side is not None:
                    op = MoveEdge(room_id=rid, side=f.side, delta=f.delta_mm, preserve=keep, floor_id=floor.id)
                else:
                    # try every wall; keep the first that the engine accepts in strict mode
                    reasons = []
                    for side in ("E", "W", "N", "S"):
                        trial = MoveEdge(room_id=rid, side=side, delta=f.delta_mm, preserve=keep, floor_id=floor.id)
                        res = apply_operation(model, trial, strict=True)
                        if res.ok:
                            op = trial
                            break
                        reasons.append(f"{side}: {res.message}")
                    if op is None:
                        raise ValueError("No wall of the room can move without breaking a constraint - " + " | ".join(reasons))
            elif f.op == "place_adjacent":
                op = PlaceAdjacent(room_id=rid, target_id=tid, floor_id=floor.id)
            elif f.op == "swap_rooms":
                op = SwapRooms(room_a=rid, room_b=tid, floor_id=floor.id)
            elif f.op == "rename_room":
                op = UpdateRoom(room_id=rid, name=f.name, floor_id=floor.id)
            elif f.op == "set_room_type":
                op = UpdateRoom(room_id=rid, type=RoomType(f.room_type), floor_id=floor.id)
            elif f.op in ("lock_room", "unlock_room"):
                op = UpdateRoom(room_id=rid, locked=f.op == "lock_room", floor_id=floor.id)
            elif f.op == "add_opening":
                if f.kind is None:
                    raise ValueError("Opening kind missing.")
                width = f.width_mm or {"door": 900, "window": 1200, "ventilator": 600, "opening": 1000}[f.kind]
                op = AddOpening(room_id=rid, kind=f.kind, width=width, side=f.side or "S", offset=f.offset_mm, floor_id=floor.id)
            elif f.op == "delete_room":
                op = DeleteRoom(room_id=rid, floor_id=floor.id)
            else:
                op, note = _compile_extended(model, floor, f, rid, tid, keep)
                out.append(CompiledOp(flat=f, operation=op.model_dump(), note=note))
                continue
            out.append(CompiledOp(flat=f, operation=op.model_dump()))
        except (ValueError, TypeError) as exc:
            out.append(CompiledOp(flat=f, error=str(exc)))
    return out


def _clear_dims(model: BuildingModel, room_id: str) -> tuple[float, float]:
    d = derive_model(model)
    for fd in d["floors"]:
        for r in fd["rooms"]:
            if r["id"] == room_id:
                return r["clear_width"], r["clear_depth"]
    raise ValueError("Room not found.")


def _compile_extended(model: BuildingModel, floor, f: FlatOp, rid, tid, keep) -> tuple[Any, str]:
    """Operations whose meaning depends on the current geometry (room orientation, plot, roads)."""
    note = ""
    if f.op == "set_room_length_width":
        if f.length_mm is None and f.breadth_mm is None:
            raise ValueError("No length or width given.")
        w, d = _clear_dims(model, rid)
        long_is_x = w > d  # a square room's "length" is taken along Y
        cx = cy = None
        if f.length_mm is not None:
            cx, cy = (f.length_mm, None) if long_is_x else (None, f.length_mm)
        if f.breadth_mm is not None:
            if long_is_x:
                cy = f.breadth_mm
            else:
                cx = f.breadth_mm
        note = (f"Length is the room's longer side ({'X' if long_is_x else 'Y'} on the drawing, currently {max(w, d):.0f} mm); "
                f"width is the shorter side (currently {min(w, d):.0f} mm). Clear internal sizes.")
        return SetRoomSize(room_id=rid, clear_x=cx, clear_y=cy, preserve=keep, floor_id=floor.id), note
    if f.op == "move_main_entrance":
        if f.side is None:
            raise ValueError("Which wall (north, south, east or west) should the main entrance move to?")
        return MoveMainEntrance(side=f.side, floor_id=floor.id), note
    if f.op == "add_room_beside":
        if tid is None and rid is None:
            raise ValueError("Beside which room?")
        rtype = RoomType(f.room_type or "staircase")
        defaults = {RoomType.staircase: (2400.0, 4200.0)}
        breadth, length = f.breadth_mm or defaults.get(rtype, (3000.0, 3000.0))[0], f.length_mm or defaults.get(rtype, (3000.0, 3000.0))[1]
        name = f.name or rtype.value.replace("_", " ").title()
        t = model.building.walls.interior_thickness
        note = f"New {name}: {breadth:.0f} x {length:.0f} mm clear (drafting default unless you gave a size)."
        return AddRoomAdjacent(target_id=tid or rid, type=rtype, name=name, width=breadth + t, depth=length + t, side=f.side,
                               floor_id=floor.id), note
    if f.op == "add_road":
        if f.side is None:
            raise ValueError("Which side of the plot does the road run along?")
        if not f.road_width_mm:
            raise ValueError("What is the width of the road? (e.g. 'a 4 m road along the east side')")
        return AddRoad(side=f.side, width=f.road_width_mm, name=f.name or "Road"), note
    if f.op == "update_road":
        road_id = None
        if f.side:
            road = next((r for r in model.plot.roads if r.side == f.side), None)
            if road is None and not (model.plot.road_side == f.side and not model.plot.roads):
                raise ValueError(f"There is no road on the {f.side} side.")
            road_id = road.id if road else None
        if not f.road_width_mm:
            raise ValueError("What should the road width be?")
        return UpdateRoad(road_id=road_id, width=f.road_width_mm), note
    if f.op == "delete_road":
        road = next((r for r in model.plot.roads if r.side == f.side), None)
        if road is None:
            raise ValueError(f"There is no separately drawn road on the {f.side} side.")
        return DeleteRoad(road_id=road.id), note
    if f.op == "set_plot_size":
        xy = core.to_xy(model.plot.boundary)
        if len(xy) < 3:
            raise ValueError("The plot boundary has not been entered yet.")
        x0, y0, x1, y1 = core.bbox(xy)
        road = model.plot.road_side
        depth_axis = "y" if road in ("S", "N") else "x" if road in ("E", "W") else ("y" if (y1 - y0) >= (x1 - x0) else "x")
        sx = sy = None
        if f.length_mm:
            sx, sy = (None, f.length_mm) if depth_axis == "y" else (f.length_mm, None)
        if f.breadth_mm:
            if depth_axis == "y":
                sx = f.breadth_mm
            else:
                sy = f.breadth_mm
        if sx is None and sy is None:
            raise ValueError("Give the new plot length (away from the road) and/or width (along the road).")
        current = (y1 - y0) if (f.length_mm and depth_axis == "y") or (f.breadth_mm and not f.length_mm and depth_axis == "x") else (x1 - x0)
        if f.expected_from_mm and abs(current - f.expected_from_mm) > max(0.02 * f.expected_from_mm, 50):
            note = (f"Note: you said the current size is {f.expected_from_mm:.0f} mm but the drawing has {current:.0f} mm. "
                    "The new size will be applied anyway.")
        note = (note + " " if note else "") + ("Plot length is measured away from the road; width along the road." if road else
                                               "No road is set, so 'length' is taken as the longer plot side.")
        return SetPlotSize(size_x=sx, size_y=sy), note
    if f.op == "set_boundary_distance":
        if f.side is None or f.distance_mm is None:
            raise ValueError("Which boundary, and what distance?")
        return SetBoundaryDistance(side=f.side, distance=f.distance_mm), "Distance is measured from the building's outer wall face to the boundary."
    if f.op == "move_building":
        if f.side is None or f.distance_mm is None:
            raise ValueError("Which direction and how far should the building move?")
        dx, dy = {"N": (0, f.distance_mm), "S": (0, -f.distance_mm), "E": (f.distance_mm, 0), "W": (-f.distance_mm, 0)}[f.side]
        return MoveBuilding(dx=dx, dy=dy), note
    raise ValueError(f"Unsupported operation {f.op}.")


def preview_plan(model: BuildingModel, compiled: list[CompiledOp]) -> list[dict]:
    """Apply operations sequentially on a copy, strict mode. Nothing is saved."""
    from pydantic import TypeAdapter
    from app.geometry.operations import Operation

    adapter = TypeAdapter(Operation)
    current = model
    results = []
    for c in compiled:
        if c.error or c.operation is None:
            results.append({"ok": False, "message": c.error, "operation": None, "flat": c.flat.model_dump()})
            continue
        op = adapter.validate_python(c.operation)
        res = apply_operation(current, op, strict=True)
        results.append({"ok": res.ok, "message": res.message + (f" {c.note}" if c.note else ""), "operation": c.operation,
                        "flat": c.flat.model_dump(), "changed": res.changed,
                        "conflicts": [e["message"] for e in res.new_errors]})
        if res.ok:
            current = res.model
    return results


def model_context(model: BuildingModel) -> dict:
    """Compact, factual description of the current design for the LLM."""
    derived = derive_model(model)
    floors = []
    for floor, fd in zip(model.building.floors, derived["floors"]):
        walls = fd["walls"]
        names = {r.id: r.name for r in floor.rooms}
        rooms = []
        derived_rooms = {rd["id"]: rd for rd in fd["rooms"]}
        for r in floor.rooms:
            rd = derived_rooms.get(r.id, {})
            xy = core.to_xy(r.polygon)
            if len(xy) < 3:
                continue
            minx, miny, maxx, maxy = core.bbox(xy)
            nbrs: dict[str, list[str]] = {"N": [], "S": [], "E": [], "W": []}
            for w in walls:
                if r.id not in w["rooms"]:
                    continue
                others = [names[x] for x in w["rooms"] if x != r.id]
                (ax, ay), (bx, by) = w["a"], w["b"]
                if abs(ay - by) < 1:
                    side = "S" if abs(ay - miny) < 1 else ("N" if abs(ay - maxy) < 1 else None)
                else:
                    side = "W" if abs(ax - minx) < 1 else ("E" if abs(ax - maxx) < 1 else None)
                if side:
                    nbrs[side] += others or ["EXTERIOR"]
            rooms.append({
                "name": r.name, "type": r.type.value, "locked": r.locked,
                "clear_width_x_mm": round(rd.get("clear_width", 0)), "clear_depth_y_mm": round(rd.get("clear_depth", 0)),
                "clear_area_m2": round(rd.get("clear_area", 0) / 1e6, 2),
                "bbox_centreline_mm": [round(minx), round(miny), round(maxx), round(maxy)],
                "neighbours_by_side": {k: sorted(set(v)) for k, v in nbrs.items() if v},
            })
        floors.append({"name": floor.name, "rooms": rooms})
    return {
        "units_display": model.project.display_units,
        "plot": {"road_side": model.plot.road_side, "boundary_mm": [[round(p.x), round(p.y)] for p in model.plot.boundary],
                 "north_angle_deg": model.plot.north_angle_deg},
        "requirements": model.requirements.model_dump(exclude={"room_requests"}),
        "floors": floors,
        "totals_m2": {"builtup": round(derived["totals"]["builtup"] / 1e6, 1)},
    }
