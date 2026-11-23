"""Low-level polygon helpers shared by the engine."""
from __future__ import annotations

import math
from typing import Iterable, Optional

from shapely.geometry import Polygon

from app.model.schema import Point

EPS = 0.5  # mm tolerance for coincidence tests


def to_xy(points: Iterable[Point]) -> list[tuple[float, float]]:
    return [(p.x, p.y) for p in points]


def to_points(xy: Iterable[tuple[float, float]]) -> list[Point]:
    return [Point(x=float(x), y=float(y)) for x, y in xy]


def signed_area(xy: list[tuple[float, float]]) -> float:
    a = 0.0
    n = len(xy)
    for i in range(n):
        x1, y1 = xy[i]
        x2, y2 = xy[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return a / 2.0


def normalize_ccw(xy: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """CCW orientation, duplicate/collinear vertices removed, starting at the
    lowest-then-leftmost vertex (so rectangle edges are S, E, N, W)."""
    pts: list[tuple[float, float]] = []
    for p in xy:
        if not pts or abs(p[0] - pts[-1][0]) > 1e-6 or abs(p[1] - pts[-1][1]) > 1e-6:
            pts.append((float(p[0]), float(p[1])))
    if len(pts) > 1 and abs(pts[0][0] - pts[-1][0]) < 1e-6 and abs(pts[0][1] - pts[-1][1]) < 1e-6:
        pts.pop()
    if len(pts) >= 3 and signed_area(pts) < 0:
        pts.reverse()
    # drop collinear vertices
    changed = True
    while changed and len(pts) > 3:
        changed = False
        for i in range(len(pts)):
            a, b, c = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            if abs(cross) < 1e-3:
                pts.pop(i)
                changed = True
                break
    if not pts:
        return pts
    start = min(range(len(pts)), key=lambda i: (round(pts[i][1], 3), round(pts[i][0], 3)))
    return pts[start:] + pts[:start]


def rect_xy(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    lx, hx = min(x0, x1), max(x0, x1)
    ly, hy = min(y0, y1), max(y0, y1)
    return [(lx, ly), (hx, ly), (hx, hy), (lx, hy)]


def is_axis_rect(xy: list[tuple[float, float]]) -> bool:
    if len(xy) != 4:
        return False
    for i in range(4):
        (x1, y1), (x2, y2) = xy[i], xy[(i + 1) % 4]
        if abs(x1 - x2) > 1e-6 and abs(y1 - y2) > 1e-6:
            return False
    return True


def bbox(xy: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in xy]
    ys = [p[1] for p in xy]
    return min(xs), min(ys), max(xs), max(ys)


def polygon(xy: list[tuple[float, float]]) -> Polygon:
    return Polygon(xy)


def edge(xy: list[tuple[float, float]], i: int) -> tuple[tuple[float, float], tuple[float, float]]:
    return xy[i % len(xy)], xy[(i + 1) % len(xy)]


def edge_length(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def unit(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    length = edge_length(a, b)
    if length == 0:
        return (0.0, 0.0)
    return ((b[0] - a[0]) / length, (b[1] - a[1]) / length)


def edge_side_name(a: tuple[float, float], b: tuple[float, float]) -> Optional[str]:
    """For a CCW polygon edge, the compass-free sheet side it faces."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if abs(dy) < 1e-6 and dx > 0:
        return "S"  # bottom edge, outward normal points -Y
    if abs(dx) < 1e-6 and dy > 0:
        return "E"
    if abs(dy) < 1e-6 and dx < 0:
        return "N"
    if abs(dx) < 1e-6 and dy < 0:
        return "W"
    return None


def find_edge_by_side(xy: list[tuple[float, float]], side: str) -> Optional[int]:
    """Longest edge facing the given sheet side (S/E/N/W)."""
    best, best_len = None, -1.0
    for i in range(len(xy)):
        a, b = edge(xy, i)
        if edge_side_name(a, b) == side and edge_length(a, b) > best_len:
            best, best_len = i, edge_length(a, b)
    return best
