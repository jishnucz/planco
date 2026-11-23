"""Suggested fixes and the room-by-room ventilation table.

Nothing here changes the model. A suggestion carries the edit operations that would fix a problem; the user previews
and applies it (an ordinary, undoable edit) or dismisses it. Dismissed suggestions stay listed as dismissed.
"""
from __future__ import annotations

from typing import Optional

from shapely.geometry import Point as ShPoint, Polygon

from app.geometry.derive import derive_walls
from app.geometry.openings_auto import WINDOW, _add, _walls_between
from app.model.schema import HUB_ROOM_TYPES, BuildingModel, RoomType

VENTILATION_TYPES = {"bedroom", "living", "dining", "study", "kitchen", "bath", "prayer", "store"}
VERANDAH_MAX = 3000.0


def _floor_of(model: BuildingModel, room_id: str):
    return next(((f, r) for f in model.building.floors for r in f.rooms if r.id == room_id), (None, None))


def _opening_op(model: BuildingModel, floor, room, kind: str, width: float, height: float, sill: float,
                walls_filter) -> Optional[dict]:
    """The add_opening operation for one opening on the first suitable wall, found on a scratch copy of the floor."""
    scratch = floor.model_copy(deep=True)
    ws = model.building.walls
    walls, _, _ = derive_walls(scratch, ws.exterior_thickness, ws.interior_thickness)
    room_s = next(r for r in scratch.rooms if r.id == room.id)
    for w in walls_filter(walls):
        op = _add(scratch, room_s, w, kind, width, height, sill, prefer="center", swing="out" if kind == "door" else "in")
        if op is not None:
            return {"op": "add_opening", "room_id": room.id, "kind": kind, "width": op.width, "edge": op.edge, "offset": op.offset,
                    "height": op.height, "sill_height": op.sill_height, "swing": op.swing, "floor_id": floor.id}
    return None


def _window_for(model: BuildingModel, room_id: str) -> Optional[tuple[str, dict]]:
    floor, room = _floor_of(model, room_id)
    if room is None or room.type not in WINDOW:
        return None
    width, height, sill, kind = WINDOW[room.type]
    rooms = {r.id: r for r in floor.rooms}

    def outside(walls):  # exterior walls first, then a wall onto a sit-out (a verandah, KPBR 2019 Rule 41(3))
        ext = [w for w in _walls_between(walls, room.id, None) if w.kind == "exterior"]
        ver = [w for w in walls if room.id in (w.pos_room, w.neg_room)
               and rooms.get(w.neg_room if w.pos_room == room.id else w.pos_room) is not None
               and rooms[w.neg_room if w.pos_room == room.id else w.pos_room].type == RoomType.sitout]
        return ext + ver
    op = _opening_op(model, floor, room, kind, width, height, sill, outside)
    if op is None:
        return None
    return f"Add a {op['width'] / 1000:.1f} m {kind} on an outside wall of {room.name}", op


def _terrace_door(model: BuildingModel, derived: dict, ring: list, upper: int) -> Optional[tuple[str, dict]]:
    """A door from the floor above onto a terrace: from a common room or the stair landing, else a bedroom."""
    if upper >= len(model.building.floors):
        return None
    floor = model.building.floors[upper]
    terrace = Polygon(ring)
    order = sorted(floor.rooms, key=lambda r: (0 if r.type in HUB_ROOM_TYPES or r.type == RoomType.staircase else 1, r.name))

    def onto_terrace(room):
        def pick(walls):
            out = []
            for w in _walls_between(walls, room.id, None):
                mx, my = (w.a[0] + w.b[0]) / 2, (w.a[1] + w.b[1]) / 2
                dx, dy = w.b[0] - w.a[0], w.b[1] - w.a[1]
                L = (dx * dx + dy * dy) ** 0.5 or 1
                for s in (1, -1):  # whichever side of the wall is the terrace
                    if terrace.contains(ShPoint(mx - dy / L * 600 * s, my + dx / L * 600 * s)):
                        out.append(w)
                        break
            return out
        return pick
    for room in order:
        if room.type in (RoomType.bath, RoomType.store):
            continue
        op = _opening_op(model, floor, room, "door", 900.0, 2100.0, 0.0, onto_terrace(room))
        if op:
            return f"Add a door from {room.name} onto the terrace", op
    return None


def terrace_access(model: BuildingModel, derived: dict) -> list[dict]:
    """Terraces (roof over part of a lower floor) and whether a door from the floor above opens onto each."""
    out = []
    floors = derived["floors"]
    for t in derived["site"].get("works", {}).get("roof", {}).get("terraces", []):
        up = t["floor"] + 1
        if up >= len(floors):
            continue
        poly = Polygon(t["rings"][0])
        if poly.area < 4e6:
            continue
        has = False
        for o in floors[up]["openings"]:
            if o["kind"] not in ("door", "opening") or o.get("other_room") or not o.get("valid") or not o.get("inward"):
                continue
            (sx, sy), (ex, ey) = o["start"], o["end"]
            p = ((sx + ex) / 2 - o["inward"][0] * 600, (sy + ey) / 2 - o["inward"][1] * 600)
            has = has or poly.contains(ShPoint(p))
        out.append({"floor": t["floor"], "upper_floor_id": floors[up]["floor_id"], "ring": t["rings"][0], "area_m2": round(poly.area / 1e6, 1), "has_door": has})
    return out


def ventilation_table(model: BuildingModel, derived: dict, rule_ratio: Optional[float]) -> list[dict]:
    """Room by room: windows and ventilators, whether they open to the outside air (or a verandah up to 3 m wide),
    their area against the floor area, and what can and cannot be said."""
    rows = []
    for fd in derived["floors"]:
        walls = {w["id"]: w for w in fd["walls"]}
        rooms = {r["id"]: r for r in fd["rooms"]}
        for r in fd["rooms"]:
            if not r.get("valid") or r["type"] not in VENTILATION_TYPES:
                continue
            ops = [o for o in fd["openings"] if o["room_id"] == r["id"] and o["kind"] in ("window", "ventilator") and o.get("valid")]
            outside, inside = [], []
            for o in ops:
                other = rooms.get(o.get("other_room") or "")
                verandah = other is not None and other["type"] == "sitout" and min(other["clear_width"], other["clear_depth"]) <= VERANDAH_MAX
                (outside if walls.get(o.get("host_wall"), {}).get("kind") == "exterior" or verandah else inside).append(o)
            area = sum(o["width"] * o["height"] for o in outside) / 1e6
            floor_area = r["clear_area"] / 1e6
            ratio = area / floor_area if floor_area > 0 else 0.0
            if not ops:
                status, note = "issue", "No window or ventilator in this room."
            elif not outside:
                status, note = "issue", "Its openings face other rooms, not the outside air or a verandah."
            elif r["type"] == "bath":
                status, note = "ok", "Has an opening to the outside air (Rule 41(6) asks for one)."
            elif rule_ratio and ratio < rule_ratio:
                status, note = "check", (f"Openings are {ratio * 100:.0f}% of the floor area, below the {rule_ratio * 100:.0f}% drafting guide "
                                         "(Rule 41 itself says 'sufficient'; the engineer decides).")
            else:
                status, note = "ok", f"Openings to the outside are {ratio * 100:.0f}% of the floor area."
            rows.append({"room_id": r["id"], "room": r["name"], "type": r["type"], "floor": fd["name"], "floor_id": fd["floor_id"],
                         "windows": sum(o["kind"] == "window" for o in ops), "ventilators": sum(o["kind"] == "ventilator" for o in ops),
                         "outside_openings": len(outside), "opening_area_m2": round(area, 2), "floor_area_m2": round(floor_area, 1),
                         "ratio": round(ratio, 3), "status": status, "note": note})
    return rows


def suggestions(model: BuildingModel, derived: dict, ventilation: list[dict], terraces: list[dict]) -> list[dict]:
    dismissed = set(model.project.dismissed_findings)
    out = []
    for row in ventilation:
        if row["status"] != "issue":
            continue
        fix = _window_for(model, row["room_id"])
        out.append({"key": f"ventilation:{row['room_id']}", "kind": "ventilation", "title": f"{row['room']} ({row['floor']}): no window to the outside",
                    "message": row["note"] + " A room needs daylight and fresh air (Kerala building rules, Rule 41).",
                    "title_ml": f"{row['room']} ({row['floor']}): പുറത്തേക്ക് ജനലില്ല",
                    "message_ml": "ഈ മുറിയിൽ ജനലോ വെന്റിലേറ്ററോ ഇല്ല. മുറിക്ക് പകൽവെളിച്ചവും ശുദ്ധവായുവും വേണം (കേരള കെട്ടിട നിയമം, റൂൾ 41).",
                    "floor_id": row["floor_id"], "room_ids": [row["room_id"]],
                    "proposal": {"label": fix[0], "label_ml": f"{row['room']}-ന്റെ പുറംഭിത്തിയിൽ ഒരു {'വെന്റിലേറ്റർ' if fix[1].get('kind') == 'ventilator' else 'ജനൽ'} ചേർക്കുക", "ops": [fix[1]]} if fix else None,
                    "no_fix": None if fix else "No free outside wall: move the room to an outside wall, or ask the engineer about a ventilation shaft.",
                    "no_fix_ml": None if fix else "ഒഴിഞ്ഞ പുറംഭിത്തിയില്ല: മുറി പുറംഭിത്തിയിലേക്ക് മാറ്റുക, അല്ലെങ്കിൽ വെന്റിലേഷൻ ഷാഫ്റ്റിനെക്കുറിച്ച് എഞ്ചിനീയറോട് ചോദിക്കുക."})
    for t in terraces:
        if t["has_door"]:
            continue
        fix = _terrace_door(model, derived, t["ring"], t["floor"] + 1)
        out.append({"key": f"terrace:{round(t['ring'][0][0])},{round(t['ring'][0][1])}", "kind": "terrace",
                    "title": f"Open terrace ({t['area_m2']} m²) has no door", "message": "Part of the roof over the floor below is an open "
                    "terrace with a parapet, but no door leads onto it, so it cannot be used or cleaned.",
                    "title_ml": f"തുറന്ന ടെറസിന് ({t['area_m2']} m²) വാതിലില്ല",
                    "message_ml": "താഴത്തെ നിലയുടെ മേൽക്കൂരയുടെ ഒരു ഭാഗം പാരപ്പെറ്റുള്ള തുറന്ന ടെറസാണ്, പക്ഷേ അതിലേക്ക് വാതിലില്ല; ഉപയോഗിക്കാനോ വൃത്തിയാക്കാനോ കഴിയില്ല.",
                    "floor_id": t["upper_floor_id"], "room_ids": [],
                    "proposal": {"label": fix[0], "label_ml": "ടെറസിലേക്ക് ഒരു വാതിൽ ചേർക്കുക", "ops": [fix[1]]} if fix else None,
                    "no_fix": None if fix else "No room on the floor above has a wall onto the terrace for a door.",
                    "no_fix_ml": None if fix else "മുകളിലെ നിലയിലെ ഒരു മുറിക്കും ടെറസിലേക്ക് വാതിൽ വെക്കാൻ ഭിത്തിയില്ല."})
    from app.geometry.doors import door_conflicts
    for c in door_conflicts(model, derived["floors"]):
        out.append({k: c[k] for k in ("key", "kind", "title", "message", "title_ml", "message_ml", "floor_id", "room_ids", "proposal", "no_fix", "no_fix_ml")})
    for s in out:
        s["dismissed"] = s["key"] in dismissed
    return out
