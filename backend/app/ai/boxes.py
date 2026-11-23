"""Room positions from where the rooms are drawn, not from the AI's guess in metres.

Vision models point to things on an image well (room outlines as boxes in image coordinates) but are poor at metric
spatial reasoning. Hand sketches are rarely to scale either. So: the room edges seen on the image are lined up into
grid lines along each axis (a Kerala plan is a grid of walls); the real length of each gap between grid lines is
solved from the sizes written in the rooms (least squares), and only gaps no written size covers fall back to the
drawing's own scale. The same split as raster-to-vector floor-plan tools: detect on the image, solve the geometry.
"""
from __future__ import annotations

import re
from typing import Optional

import numpy as np

SNAP = 25.0  # image units (0-1000): edges closer than this are the same wall line
WALL = 0.115  # m: interior wall between two clear room sizes


def _lines(values: list[float]) -> list[float]:
    """Cluster edge coordinates into wall lines (mean of each cluster), sorted."""
    out: list[list[float]] = []
    for v in sorted(values):
        if out and v - out[-1][-1] <= SNAP:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(c) / len(c) for c in out]


def _nearest(lines: list[float], v: float) -> int:
    return min(range(len(lines)), key=lambda i: abs(lines[i] - v))


def _solve_axis(spans: list[tuple[float, float, Optional[float]]], overall: Optional[float]) -> Optional[tuple[list[float], list[tuple[int, int]]]]:
    """``spans``: (image start, image end, written clear size in m or None) per room. Returns the metric position of each
    wall line (from the first line) and each room's (start line, end line), or None when nothing can be solved."""
    lines = _lines([v for a, b, _ in spans for v in (a, b)])
    if len(lines) < 2:
        return None
    idx = [(_nearest(lines, a), _nearest(lines, b)) for a, b, _ in spans]
    n = len(lines) - 1
    px = np.diff(lines)
    known = [(i, j, s + WALL) for (i, j), (_, _, s) in zip(idx, spans) if s and j > i]
    if not known:
        return None
    scale = float(np.median([m / (lines[j] - lines[i]) for i, j, m in known]))  # metres per image unit
    rows, rhs = [], []
    for i, j, m in known:  # each written size: the gaps it spans add up to it
        r = np.zeros(n)
        r[i:j] = 1.0
        rows.append(r)
        rhs.append(m)
    if overall:
        rows.append(np.ones(n))
        rhs.append(overall)
    for k in range(n):  # weak pull towards the drawing's own proportions, so every gap is defined
        r = np.zeros(n)
        r[k] = 0.05
        rows.append(r)
        rhs.append(0.05 * px[k] * scale)
    g, *_ = np.linalg.lstsq(np.array(rows), np.array(rhs), rcond=None)
    g = np.maximum(g, 0.3)
    pos = [0.0] + list(np.cumsum(g))
    return [float(p) for p in pos], idx


def _solve_relations(lo: list[float], hi: list[float], olo: list[float], ohi: list[float], size: list[Optional[float]],
                     overall: Optional[float], outdoor: Optional[list[bool]] = None) -> Optional[tuple[list[float], list[float]]]:
    """One axis. Each room spans [lo, hi] on the image (and [olo, ohi] on the other axis). Rooms that touch on the image
    (one ends where the other starts, and they overlap on the other axis) share a wall; rooms whose edges line up keep
    them lined up. Solved for each room's start (wall centreline, metres) with the written clear sizes, least squares.
    Returns (start, size incl. wall) per room."""
    n = len(lo)
    pw = [h - l for l, h in zip(lo, hi)]
    known = [(i, size[i] + WALL) for i in range(n) if size[i]]
    if known:
        scale = float(np.median([m / pw[i] for i, m in known if pw[i] > 0]))
    elif overall:  # only the overall size is written (sketch 11: "15 m x 7 m"): the rooms are scaled by it
        core = [i for i in range(n) if not (outdoor and outdoor[i])] or list(range(n))  # a balcony or porch sticks out of it
        scale = overall / max(max(hi[i] for i in core) - min(lo[i] for i in core), 1.0)
        overall = None  # the scale already makes the indoor rooms span it
    else:
        return None
    S = [(size[i] + WALL) if size[i] else pw[i] * scale for i in range(n)]
    rows, rhs = [], []

    def eq(coef: dict, value: float, w: float):
        r = np.zeros(n)
        for k, c in coef.items():
            r[k] += c * w
        rows.append(r)
        rhs.append(value * w)
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            tol = max(30.0, 0.35 * min(pw[i], pw[j]))
            ov = min(ohi[i], ohi[j]) - max(olo[i], olo[j])
            if ov > 0.25 * min(ohi[i] - olo[i], ohi[j] - olo[j]) and abs(hi[i] - lo[j]) < tol and lo[i] < lo[j]:
                eq({j: 1, i: -1}, S[i], 1.0)  # j starts where i ends
            if j > i and abs(lo[i] - lo[j]) < tol:
                eq({i: 1, j: -1}, 0.0, 0.5)  # start edges line up
            if j > i and abs(hi[i] - hi[j]) < tol:
                eq({i: 1, j: -1}, S[j] - S[i], 0.5)  # end edges line up
    first = min(range(n), key=lambda k: lo[k])
    eq({first: 1}, 0.0, 1.0)
    if overall:  # the written overall size spans from the first start to the furthest end
        last = max(range(n), key=lambda k: hi[k])
        eq({last: 1, first: -1}, overall - S[last], 0.5)
    for i in range(n):  # weak pull towards the drawing's own proportions
        eq({i: 1}, (lo[i] - lo[first]) * scale, 0.01)
    x, *_ = np.linalg.lstsq(np.array(rows), np.array(rhs), rcond=None)
    x = x - x.min()
    return [float(v) for v in x], S


def positions_from_boxes(rooms: list, overall_w: Optional[float] = None, overall_d: Optional[float] = None) -> int:
    """Set x_m / y_m (and missing sizes) of ground-floor rooms that have a ``box`` [ymin, xmin, ymax, xmax] (0-1000,
    image y down). Returns how many rooms were placed this way; 0 leaves the reading as it was."""
    rs = [r for r in rooms if getattr(r, "box", None) and len(r.box) == 4 and r.floor == 0 and r.box[2] > r.box[0] and r.box[3] > r.box[1]]
    if len(rs) < 2:
        return 0
    sizes = [(r.width_m, r.length_m) for r in rs]
    if not _place(rs, sizes, overall_w, overall_d):
        return 0
    # "10' x 12'" does not say which side runs left-right, and models guess it wrong (sketch 12: the 12'9" x 6' sit out and
    # the toilet came back turned). Turn a room when the plan then tiles clearly better with its neighbours.
    best = layout_defects(rs)
    for k, (w, l_) in enumerate(sizes):
        if not (w and l_) or abs(w - l_) < 0.15:
            continue
        trial = sizes[:k] + [(l_, w)] + sizes[k + 1:]
        _place(rs, trial, overall_w, overall_d)
        d = layout_defects(rs)
        if d < best - 0.3:
            best, sizes = d, trial
    _place(rs, sizes, overall_w, overall_d)
    return len(rs)


def _place(rs: list, sizes: list, overall_w: Optional[float], overall_d: Optional[float]) -> bool:
    """Set x_m / y_m / width_m / length_m of ``rs`` from their boxes and the written ``sizes`` (None = not written)."""
    x0 = [r.box[1] for r in rs]
    x1 = [r.box[3] for r in rs]
    y0 = [1000 - r.box[2] for r in rs]  # image y grows downwards; the plan's y grows upwards
    y1 = [1000 - r.box[0] for r in rs]
    out = [r.type in ("sitout", "car_porch") or bool(re.search(r"balc|belc|porch|verand|sit ?out|terrace", r.name, re.I)) for r in rs]
    sx = _solve_relations(x0, x1, y0, y1, [s[0] for s in sizes], overall_w, out)
    sy = _solve_relations(y0, y1, x0, x1, [s[1] for s in sizes], overall_d, out)
    if sx is None or sy is None:
        return False
    (X, SX), (Y, SY) = sx, sy
    X, Y = list(X), list(Y)
    for _ in range(30):  # rough outlines can still leave rooms overlapping: push them apart, keeping every size
        moved = False
        for i in range(len(rs)):
            for j in range(len(rs)):
                if i == j:
                    continue
                ox = min(X[i] + SX[i], X[j] + SX[j]) - max(X[i], X[j])
                oy = min(Y[i] + SY[i], Y[j] + SY[j]) - max(Y[i], Y[j])
                if ox > 0.05 and oy > 0.05 and (X[j], Y[j]) >= (X[i], Y[i]):
                    if ox <= oy:
                        X[j] += ox if X[j] >= X[i] else -ox
                    else:
                        Y[j] += oy if Y[j] >= Y[i] else -oy
                    moved = True
        if not moved:
            break
    mx, my = min(X), min(Y)
    X = [v - mx for v in X]
    Y = [v - my for v in Y]
    for k, r in enumerate(rs):
        r.x_m = round(X[k] + WALL / 2, 4)
        r.y_m = round(Y[k] + WALL / 2, 4)
        r.width_m = sizes[k][0] or round(max(SX[k] - WALL, 0.3), 4)
        r.length_m = sizes[k][1] or round(max(SY[k] - WALL, 0.3), 4)
    return True


def layout_defects(rooms: list) -> float:
    """Overlapping area plus holes inside the outline (m2) of the ground-floor rooms as placed: a lower score is a
    layout that tiles like a real plan. Rooms without a position are ignored."""
    from shapely.geometry import box as _box
    from shapely.ops import unary_union
    rects = [_box(r.x_m, r.y_m, r.x_m + r.width_m, r.y_m + r.length_m) for r in rooms
             if r.floor == 0 and None not in (r.x_m, r.y_m, r.width_m, r.length_m)]
    if len(rects) < 2:
        return float("inf")
    over = sum(rects[i].intersection(rects[j]).area for i in range(len(rects)) for j in range(i))
    u = unary_union([q.buffer(WALL / 2 + 0.01, join_style=2) for q in rects])
    holes = u.envelope.area - u.area
    return over + 0.5 * holes
