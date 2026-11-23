"""Door swings that get in the way: two doors whose leaves hit each other, a leaf that hits a wall before it is open, and
a door that swings across the doorway into another room (blocking the way through). Each conflict comes with the
smallest change that clears it (the other hinge side, the other opening direction, or both), offered as a suggestion:
nothing is changed by itself."""
from __future__ import annotations

import math
from typing import Optional

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from app.model.schema import BuildingModel

MIN_AREA = 10_000.0  # mm2 (100 cm2): less than this is a touch, not a clash


def swing(o: dict, hinge: str, direction: str) -> Optional[Polygon]:
    """The quarter circle a door leaf sweeps, for a hinge side and opening direction (relative to the door's room)."""
    s, e, n, t = o.get("start"), o.get("end"), o.get("inward"), o.get("thickness") or 115.0
    if not (s and e and n):
        return None
    sign = 1 if direction == "in" else -1
    nx, ny = n[0] * sign, n[1] * sign
    hc, fc = (s, e) if hinge == "start" else (e, s)
    hx, hy = hc[0] + nx * t / 2, hc[1] + ny * t / 2
    ux, uy = fc[0] - hc[0], fc[1] - hc[1]
    w = math.hypot(ux, uy)
    if w < 1:
        return None
    ux, uy = ux / w, uy / w
    pts = [(hx, hy)] + [(hx + w * (math.cos(a) * ux + math.sin(a) * nx), hy + w * (math.cos(a) * uy + math.sin(a) * ny))
                        for a in (math.pi / 2 * k / 16 for k in range(17))]
    return Polygon(pts).buffer(-5)


def _doorway(o: dict) -> Polygon:
    return LineString([o["start"], o["end"]]).buffer((o.get("thickness") or 115.0) / 2 + 20, cap_style=2)


def _hits(i: int, poly: Polygon, ops: list[dict], swings: dict[int, Polygon], walls, host_of: dict[int, Polygon]) -> list[tuple[str, int]]:
    """What a door's swing runs into: ("door", j), ("wall", -1), ("doorway", j)."""
    out = []
    for j, other in swings.items():
        if j != i and other is not None and poly.intersection(other).area > MIN_AREA:
            out.append(("door", j))
    if walls is not None and poly.difference(host_of[i]).intersection(walls).area > MIN_AREA:
        out.append(("wall", -1))
    for j, o in enumerate(ops):
        if j != i and o["kind"] in ("door", "opening") and poly.intersection(_doorway(o)).area > MIN_AREA:
            out.append(("doorway", j))
    return out


def door_conflicts(model: BuildingModel, derived_floors: list[dict]) -> list[dict]:
    out = []
    by_id = {op.id: op for f in model.building.floors for op in f.openings}
    for floor, fd in zip(model.building.floors, derived_floors):
        ops = [o for o in fd.get("openings", []) if o.get("valid") and o.get("start") and o.get("end") and o["kind"] in ("door", "opening", "window", "ventilator")]
        doors = [i for i, o in enumerate(ops) if o["kind"] == "door" and o["id"] in by_id]
        if not doors:
            continue
        wall_polys = {w["id"]: LineString([w["a"], w["b"]]).buffer(w["thickness"] / 2, cap_style=2) for w in fd.get("walls", [])}
        walls = unary_union(list(wall_polys.values())) if wall_polys else None
        host_of = {i: wall_polys.get(ops[i].get("host_wall"), Polygon()).buffer(30) for i in doors}
        state = {i: (by_id[ops[i]["id"]].hinge, by_id[ops[i]["id"]].swing) for i in doors}
        swings = {i: swing(ops[i], *state[i]) for i in doors}
        seen = set()
        for i in doors:
            if swings[i] is None:
                continue
            for what, j in _hits(i, swings[i], ops, swings, walls, host_of):
                key = tuple(sorted((ops[i]["id"], ops[j]["id"]))) if j >= 0 else (ops[i]["id"], "wall")
                if (what, key) in seen or (what == "door" and ("door", key) in seen):
                    continue
                seen.add((what, key))
                a = ops[i]
                b = ops[j] if j >= 0 else None
                ta, tb = a.get("tag") or "door", (b.get("tag") or b["kind"]) if b else ""
                room = next((r["name"] for r in fd["rooms"] if r["id"] in (a["room_id"], a.get("other_room"))), "")
                if what == "door":
                    title, msg = f"Doors {ta} and {tb} hit each other", f"When both are open, the doors {ta} and {tb} ({room}) swing into each other."
                    title_ml, msg_ml = f"{ta}, {tb} വാതിലുകൾ തമ്മിൽ മുട്ടുന്നു", f"രണ്ടും തുറക്കുമ്പോൾ {ta}, {tb} ({room}) വാതിലുകൾ പരസ്പരം തട്ടും."
                elif what == "wall":
                    title, msg = f"Door {ta} hits a wall", f"Door {ta} ({room}) cannot open fully: its leaf hits a wall."
                    title_ml, msg_ml = f"{ta} വാതിൽ ഭിത്തിയിൽ തട്ടുന്നു", f"{ta} ({room}) വാതിൽ മുഴുവനായി തുറക്കാനാവില്ല: പാളി ഭിത്തിയിൽ തട്ടുന്നു."
                else:
                    title, msg = f"Door {ta} blocks the way through {tb}", f"When door {ta} is open, it stands across the doorway {tb}, in the way of anyone walking through."
                    title_ml, msg_ml = f"{ta} വാതിൽ {tb} വഴി അടയ്ക്കുന്നു", f"{ta} തുറന്നിരിക്കുമ്പോൾ {tb} വാതിൽവഴിക്ക് കുറുകെ നിൽക്കും; നടക്കുന്നവർക്ക് തടസ്സം."
                # the smallest change that clears it: try the door that causes it, then (for two doors) the other one
                fix = None
                for k in ([i, j] if what == "door" else [i]):
                    o, (h0, s0) = ops[k], state[k]
                    for h, s in ((("end" if h0 == "start" else "start"), s0), (h0, ("out" if s0 == "in" else "in")),
                                 (("end" if h0 == "start" else "start"), ("out" if s0 == "in" else "in"))):
                        trial = swing(o, h, s)
                        if trial is None:
                            continue
                        others = {m: (sw if m != k else trial) for m, sw in swings.items()}
                        if not _hits(k, trial, ops, others, walls, host_of):
                            tag = o.get("tag") or "the door"
                            label = (f"Hang door {tag} on the other side" if h != h0 and s == s0 else f"Make door {tag} open the other way"
                                     if s != s0 and h == h0 else f"Hang door {tag} on the other side and make it open the other way")
                            label_ml = (f"{tag} വാതിൽ മറുവശത്ത് പിടിപ്പിക്കുക" if h != h0 and s == s0 else f"{tag} വാതിൽ മറുവശത്തേക്ക് തുറക്കുക"
                                        if s != s0 and h == h0 else f"{tag} വാതിൽ മറുവശത്ത് പിടിപ്പിച്ച് മറുവശത്തേക്ക് തുറക്കുക")
                            fix = {"label": label, "label_ml": label_ml,
                                   "ops": [{"op": "update_opening", "floor_id": floor.id, "opening_id": o["id"], "hinge": h, "swing": s}]}
                            break
                    if fix:
                        break
                out.append({"key": f"door:{what}:{':'.join(key)}", "kind": "door", "code": f"door_{what}_clash", "title": f"{title} ({floor.name})",
                            "message": msg, "title_ml": f"{title_ml} ({floor.name})", "message_ml": msg_ml,
                            "no_fix_ml": None if fix else "ഒരു വശവും ദിശയും ഇത് മാറ്റില്ല: ഒരു വാതിൽ ഭിത്തിയിലൂടെ നീക്കുക.", "floor_id": floor.id, "room_ids": [r for r in (a["room_id"], a.get("other_room")) if r],
                            "opening_ids": [x for x in key if x != "wall"], "proposal": fix,
                            "no_fix": None if fix else "No hinge side or direction clears it: move one of the doors along its wall."})
    return out


def settle_auto_doors(model: BuildingModel, floor, rounds: int = 6) -> int:
    """Doors the app placed itself are hung so they do not hit each other, a wall or another doorway (the first change
    that clears it). Doors the user placed or edited are never touched: their clashes are reported as suggestions."""
    from app.geometry.derive import derive_floor
    changed = 0
    one = model.model_copy(update={"building": model.building.model_copy(update={"floors": [floor]})})
    for _ in range(rounds):
        fix = next((c["proposal"]["ops"][0] for c in door_conflicts(one, [derive_floor(model, floor)]) if c["proposal"]
                    and next((o for o in floor.openings if o.id == c["proposal"]["ops"][0]["opening_id"]), None) is not None
                    and next(o for o in floor.openings if o.id == c["proposal"]["ops"][0]["opening_id"]).source == "auto"), None)
        if fix is None:
            break
        door = next(o for o in floor.openings if o.id == fix["opening_id"])
        door.hinge, door.swing = fix["hinge"], fix["swing"]
        changed += 1
    return changed
