"""Sanitary fixtures on the floor plan: water closet and wash basin in each toilet, sink in each kitchen and work area.

KPBR 2019 Rule 6(7)(iii) asks the building plan to show the exact location of water closets, sinks and baths. Positions
follow the same idea as the furniture in the 3D view: against a wall without a door, keeping the space in front of every
door free. Sizes are drafting symbols, not a plumbing design.
"""
from __future__ import annotations

import math

SIZES = {"wc": (450.0, 700.0), "basin": (500.0, 420.0), "sink": (900.0, 550.0)}  # along the wall x depth, mm
PLAN = {"bath": [("wc", 0.75), ("basin", 0.2)], "kitchen": [("sink", 0.5)], "work_area": [("sink", 0.75)]}


def _bbox(ring):
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _hits(a, b):
    return min(a[2], b[2]) - max(a[0], b[0]) > 30 and min(a[3], b[3]) - max(a[1], b[1]) > 30


def floor_fixtures(fd: dict) -> list[dict]:
    """Fixture rectangles for one derived floor: kind, corners (4 points), centre and the direction it faces."""
    out = []
    for r in fd["rooms"]:
        if not r.get("valid") or r["type"] not in PLAN or not r.get("clear_rings"):
            continue
        x0, y0, x1, y1 = _bbox(r["clear_rings"][0][0])
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        side_len = {"S": x1 - x0, "N": x1 - x0, "W": y1 - y0, "E": y1 - y0}
        score = {"S": 0, "N": 0, "W": 0, "E": 0}
        keep = []
        for o in fd["openings"]:
            if not o.get("start") or not o.get("end") or r["id"] not in (o.get("room_id"), o.get("other_room")):
                continue
            (sx, sy), (ex, ey) = o["start"], o["end"]
            mx, my = (sx + ex) / 2, (sy + ey) / 2
            dist = {"S": abs(my - y0), "N": abs(my - y1), "W": abs(mx - x0), "E": abs(mx - x1)}
            s = min(dist, key=dist.get)
            door = o["kind"] in ("door", "opening")
            if dist[s] < 400:
                score[s] += 10 if door else 1
            if door:
                L = math.hypot(ex - sx, ey - sy) or 1
                dx, dy = (ex - sx) / L, (ey - sy) / L
                nx, ny = -dy, dx
                if (cx - mx) * nx + (cy - my) * ny < 0:
                    nx, ny = -nx, -ny
                depth = max(o["width"], 800) + 150
                pts = [(px + nx * k, py + ny * k) for px, py in ((sx - dx * 100, sy - dy * 100), (ex + dx * 100, ey + dy * 100)) for k in (0, depth)]
                keep.append(_bbox(pts))
        sides = sorted(score, key=lambda s: (score[s], -side_len[s]))
        taken = []
        for kind, at0 in PLAN[r["type"]]:
            w, d = SIZES[kind]
            for s in sides:
                L = side_len[s]
                if L < w + 100:
                    continue
                done = False
                for at in (at0, 1 - at0, 0.5):
                    c = min(max(at * L, w / 2), L - w / 2)
                    if s == "S":
                        box = (x0 + c - w / 2, y0, x0 + c + w / 2, y0 + d)
                    elif s == "N":
                        box = (x0 + c - w / 2, y1 - d, x0 + c + w / 2, y1)
                    elif s == "W":
                        box = (x0, y0 + c - w / 2, x0 + d, y0 + c + w / 2)
                    else:
                        box = (x1 - d, y0 + c - w / 2, x1, y0 + c + w / 2)
                    if box[2] > x1 + 1 or box[3] > y1 + 1 or any(_hits(box, k) for k in keep + taken):
                        continue
                    taken.append(box)
                    face = {"S": (0, 1), "N": (0, -1), "W": (1, 0), "E": (-1, 0)}[s]
                    out.append({"kind": kind, "room_id": r["id"], "box": box, "face": face})
                    done = True
                    break
                if done:
                    break
    return out
