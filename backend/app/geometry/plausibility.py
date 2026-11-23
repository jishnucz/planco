"""Architectural common-sense checks on the model geometry: things an owner or architect would notice on the drawing.

These are not building-rule checks and do not replace professional review. Each finding says how serious it is
(critical: physically impossible / unusable; major: blocks normal use; moderate: poor usability; info: worth a look),
which objects are involved, where, why it matters, what to change, and whether the check is fully automatic.
"""
from __future__ import annotations

import math
from collections import deque

from shapely.geometry import Point as ShPoint, Polygon, box

from app.geometry.fixtures import floor_fixtures
from app.geometry.site_works import MIN_DRIVE_WIDTH
from app.model.schema import BuildingModel

PRIVATE = {"bedroom"}
MIN_PASSAGE = 900.0  # clear width of a passage (drafting criterion, not a rule value)


def _finding(code, level, message, ids, why, fix, auto=True, at=None, floor_id=None):
    return {"code": code, "level": level, "message": message, "entity_ids": ids, "why": why, "fix": fix,
            "auto": auto, "at": at, "floor_id": floor_id}


def _door_graph(fd):
    """Rooms joined by doors and openings, plus which rooms open to the outside."""
    adj, outside = {}, set()
    for o in fd["openings"]:
        if o["kind"] not in ("door", "opening") or not o.get("valid"):
            continue
        a, b = o["room_id"], o.get("other_room")
        if b:
            adj.setdefault(a, set()).add(b)
            adj.setdefault(b, set()).add(a)
        else:
            outside.add(a)
    for e in fd["open_edges"]:  # sit-outs and porches are open on their open sides
        outside.update(e["rooms"])
    return adj, outside


def check(model: BuildingModel, derived: dict) -> list[dict]:
    out = []
    floors = derived["floors"]
    for i, fd in enumerate(floors):
        fid = fd["floor_id"]
        rooms = {r["id"]: r for r in fd["rooms"] if r.get("valid")}
        # stairs must arrive somewhere: a staircase in the same place on the floor above
        if i + 1 < len(floors):
            above = [Polygon(r["polygon"]) for r in floors[i + 1]["rooms"] if r.get("valid") and r["type"] == "staircase"]
            for r in rooms.values():
                if r["type"] != "staircase":
                    continue
                p = Polygon(r["polygon"])
                if not any(p.intersection(a).area > 0.5 * p.area for a in above):
                    out.append(_finding("stair_no_upper_connection", "critical", f"{r['name']} on {fd['name']} has no staircase above it on "
                                        f"{floors[i + 1]['name']}.", [r["id"]], "The stair would end at the ceiling.",
                                        "Keep the staircase room in the same place on the floor above.", at=r["label_pos"], floor_id=fid))
        # door leaves must swing clear of WCs, basins and sinks
        fx = floor_fixtures(fd)
        for o in fd["openings"]:
            dr = o.get("door")
            if not dr or not o.get("valid"):
                continue
            hx, hy = dr["hinge"]
            swing = ShPoint(hx, hy).buffer(dr["radius"], 24).intersection(box(*_bbox([dr["hinge"], dr["closed"], dr["leaf_end"]])))
            for f in fx:
                if swing.intersection(box(*f["box"])).area > 0.02e6:
                    out.append(_finding("door_hits_fixture", "major", f"Door {o['tag']} swings into the {f['kind'].upper()} in "
                                        f"{rooms.get(f['room_id'], {}).get('name', 'a room')}.", [o["id"], f["room_id"]],
                                        "The door cannot open fully, or the fixture cannot be used.",
                                        "Move the fixture to another wall, or hinge / swing the door the other way.", at=(hx, hy), floor_id=fid))
        # passages wide enough to walk through
        for r in rooms.values():
            if r["type"] == "passage" and min(r["clear_width"], r["clear_depth"]) < MIN_PASSAGE:
                out.append(_finding("passage_too_narrow", "moderate", f"{r['name']} is only {min(r['clear_width'], r['clear_depth']) / 1000:.2f} m wide.",
                                    [r["id"]], f"Below {MIN_PASSAGE / 1000:.1f} m two people cannot pass and furniture cannot be carried.",
                                    "Widen the passage.", at=r["label_pos"], floor_id=fid))
        # every room reachable without walking through someone's bedroom (its own attached toilet excepted)
        adj, outside = _door_graph(fd)
        starts = [rid for rid in rooms if rid in outside] if i == 0 else [rid for rid, r in rooms.items() if r["type"] == "staircase"]
        free = _reach(starts, adj, rooms, avoid_private=True)
        anyway = _reach(starts, adj, rooms, avoid_private=False)
        for rid, r in rooms.items():
            if r["type"] in PRIVATE or r.get("attached_to") or rid in starts:
                continue
            if rid in anyway and rid not in free:
                out.append(_finding("access_through_bedroom", "moderate", f"{r['name']} can only be reached through a bedroom.", [rid],
                                    "Family members and guests would have to walk through someone's bedroom.",
                                    "Give the room a door from the passage, dining or living room.", auto=False, at=r["label_pos"], floor_id=fid))
    # the gate must let the car through
    pk = derived["site"].get("works", {}).get("parking", {})
    if pk.get("porch_ids") and pk.get("gate"):
        (ax, ay), (bx, by) = pk["gate"]
        if math.dist((ax, ay), (bx, by)) < MIN_DRIVE_WIDTH - 1:
            out.append(_finding("gate_too_narrow", "major", f"The gate is {math.dist((ax, ay), (bx, by)) / 1000:.2f} m wide; a car needs "
                                f"{MIN_DRIVE_WIDTH / 1000:.1f} m.", pk["porch_ids"], "The car cannot enter.", "Widen the gate opening.",
                                at=((ax + bx) / 2, (ay + by) / 2)))
    return out


def _reach(starts, adj, rooms, avoid_private: bool) -> set:
    """Rooms reachable from the entrances; with avoid_private, without passing through a bedroom (one may still be entered)."""
    seen, q = set(starts), deque(starts)
    while q:
        cur = q.popleft()
        if avoid_private and rooms.get(cur, {}).get("type") in PRIVATE and cur not in starts:
            continue  # a bedroom can be entered but not walked through
        for nb in adj.get(cur, ()):
            if nb not in seen:
                seen.add(nb)
                q.append(nb)
    return seen


def _bbox(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)
