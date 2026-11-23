"""Plot geometry from site measurements, and buildable areas for irregular plots.

Field practice for a four-sided plot is to tape the four sides and one diagonal
(optionally the second diagonal as a check). The shape follows by triangulation.
"""
from __future__ import annotations

import math
from typing import Optional

from shapely.geometry import Polygon, box

from app.geometry import core


class SurveyError(ValueError):
    pass


def _third_point(a: tuple[float, float], b: tuple[float, float], ra: float, rb: float, left: bool) -> tuple[float, float]:
    """Point at distance ra from a and rb from b, on the left (or right) of a->b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy)
    if d == 0 or ra + rb < d - 1e-6 or abs(ra - rb) > d + 1e-6:
        raise SurveyError(f"Measurements do not close: sides {ra:.0f} mm and {rb:.0f} mm cannot meet across {d:.0f} mm.")
    x = (ra * ra - rb * rb + d * d) / (2 * d)
    h = math.sqrt(max(ra * ra - x * x, 0.0))
    ux, uy = dx / d, dy / d
    nx, ny = (-uy, ux) if left else (uy, -ux)
    return (a[0] + ux * x + nx * h, a[1] + uy * x + ny * h)


def quadrilateral_from_measurements(ab: float, bc: float, cd: float, da: float, ac: float,
                                    bd: Optional[float] = None) -> dict:
    """Corners A-B-C-D (counter-clockwise). AB is the road-side boundary, placed on
    the sheet's bottom edge from left to right. All values in millimetres."""
    for name, v in (("AB", ab), ("BC", bc), ("CD", cd), ("DA", da), ("AC", ac)):
        if v is None or v <= 0:
            raise SurveyError(f"{name} must be a positive length.")
    a = (0.0, 0.0)
    b = (ab, 0.0)
    c = _third_point(a, b, ac, bc, left=True)
    d = _third_point(a, c, da, cd, left=True)
    pts = [a, b, c, d]
    poly = Polygon(pts)
    if not poly.is_valid or poly.area <= 0:
        raise SurveyError("The measurements produce a self-intersecting shape; check the side order and the diagonal.")
    warnings = []
    misclosure = None
    if bd:
        computed = math.hypot(d[0] - b[0], d[1] - b[1])
        misclosure = computed - bd
        if abs(misclosure) > max(50.0, 0.005 * bd):
            warnings.append(f"Check diagonal BD measured {bd / 1000:.2f} m but the other measurements give {computed / 1000:.2f} m "
                            f"({misclosure:+.0f} mm). Re-measure before relying on this shape.")
    angles = []
    for i in range(4):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % 4]
        v1 = (p0[0] - p1[0], p0[1] - p1[1])
        v2 = (p2[0] - p1[0], p2[1] - p1[1])
        ang = math.degrees(math.atan2(v1[0] * v2[1] - v1[1] * v2[0], v1[0] * v2[0] + v1[1] * v2[1]))
        angles.append(abs(ang))
    if any(a_ > 180 for a_ in angles):
        warnings.append("The plot is concave; confirm the shape on site.")
    return {"points": [{"x": round(x, 1), "y": round(y, 1)} for x, y in pts], "area_m2": round(poly.area / 1e6, 3),
            "corner_angles_deg": [round(x, 1) for x in angles], "check_misclosure_mm": None if misclosure is None else round(misclosure, 1),
            "warnings": warnings}


def polygon_from_measurements(sides: list[float], diagonals: list[float], inward: Optional[list[int]] = None,
                              checks: Optional[dict[str, float]] = None) -> dict:
    """Plot with n corners A, B, C, ... (counter-clockwise) from its n taped sides AB, BC, ..., and the n-3 diagonals
    from corner A (AC, AD, ...), which split the plot into triangles and fix its shape. AB is the road-side boundary,
    drawn on the sheet's bottom edge from left to right. ``inward`` lists corners (2 = C, 3 = D, ...) that lie on the
    other side of their diagonal, for plots with a corner pointing inwards. ``checks`` holds extra measured
    diagonals such as {"BD": 15000} to compare against. All lengths in millimetres."""
    n = len(sides)
    if not 3 <= n <= 10:
        raise SurveyError("A plot needs 3 to 10 corners.")
    if len(diagonals) != max(n - 3, 0):
        raise SurveyError(f"A {n}-sided plot needs {n - 3} diagonal(s) from corner A.")
    letters = "ABCDEFGHIJ"
    for i, v in enumerate(sides):
        if not v or v <= 0:
            raise SurveyError(f"Side {letters[i]}{letters[(i + 1) % n]} must be a positive length.")
    for i, v in enumerate(diagonals):
        if not v or v <= 0:
            raise SurveyError(f"Diagonal A{letters[i + 2]} must be a positive length.")
    inward = set(inward or [])
    pts = [(0.0, 0.0), (sides[0], 0.0)]
    for i in range(2, n):
        ra = diagonals[i - 2] if i < n - 1 else sides[n - 1]  # distance from A: diagonal, or the closing side for the last corner
        pts.append(_third_point(pts[0], pts[i - 1], ra, sides[i - 1], left=i not in inward))
    if n == 3:
        pts = [pts[0], pts[1], _third_point(pts[0], pts[1], sides[2], sides[1], left=True)]
    poly = Polygon(pts)
    if not poly.is_valid or poly.area <= 0:
        raise SurveyError("These measurements give a shape that crosses itself; check the order of the sides, the diagonals "
                          "and which corners point inwards.")
    warnings = []
    misclosures = {}
    for name, measured in (checks or {}).items():
        i, j = letters.index(name[0]), letters.index(name[1])
        computed = math.hypot(pts[j][0] - pts[i][0], pts[j][1] - pts[i][1])
        misclosures[name] = round(computed - measured, 1)
        if abs(computed - measured) > max(50.0, 0.005 * measured):
            warnings.append(f"Check diagonal {name}: measured {measured / 1000:.2f} m, the other measurements give {computed / 1000:.2f} m "
                            f"({computed - measured:+.0f} mm). Re-measure before relying on this shape.")
    angles = []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        v1 = (p0[0] - p1[0], p0[1] - p1[1])
        v2 = (p2[0] - p1[0], p2[1] - p1[1])
        cross = v2[0] * v1[1] - v2[1] * v1[0]
        ang = math.degrees(math.atan2(abs(cross), v1[0] * v2[0] + v1[1] * v2[1]))
        angles.append(round(ang if cross >= 0 else 360 - ang, 1))
    if any(a_ > 180 for a_ in angles):
        warnings.append("The plot has a corner pointing inwards; confirm the shape on site or against the survey sketch.")
    rect = n == 4 and all(abs(a_ - 90) < 1.0 for a_ in angles)
    return {"points": [{"x": round(x, 1), "y": round(y, 1)} for x, y in pts], "area_m2": round(poly.area / 1e6, 3),
            "area_cents": round(poly.area / 1e6 / 40.4686, 2), "corner_angles_deg": angles, "is_rectangle": rect,
            "check_misclosure_mm": misclosures, "warnings": warnings}


def rectangle_check(width: float, length: float, diagonal: float) -> Optional[str]:
    """Both diagonals of a rectangle equal sqrt(w^2 + l^2); a different measured diagonal means the corners are not square."""
    expected = math.hypot(width, length)
    if abs(diagonal - expected) <= max(75.0, 0.005 * expected):
        return None
    return (f"The diagonal you measured ({diagonal / 1000:.2f} m) differs from a rectangle's ({expected / 1000:.2f} m) by "
            f"{(diagonal - expected) / 1000:+.2f} m, so the corners are not square. Enter the plot as measured sides instead.")


ROAD_NORMAL = {"S": (0.0, -1.0), "N": (0.0, 1.0), "W": (-1.0, 0.0), "E": (1.0, 0.0)}
RELATIVE = {  # road side -> {sheet side: relative side}
    "S": {"S": "front", "N": "rear", "W": "left", "E": "right"},
    "N": {"N": "front", "S": "rear", "E": "left", "W": "right"},
    "W": {"W": "front", "E": "rear", "N": "left", "S": "right"},
    "E": {"E": "front", "W": "rear", "S": "left", "N": "right"},
}


def edge_relative_side(a, b, road_side: str) -> str:
    d = core.unit(a, b)
    nx, ny = d[1], -d[0]  # outward normal of a CCW edge
    sheet = max((("E", nx), ("W", -nx), ("N", ny), ("S", -ny)), key=lambda t: t[1])[0]
    return RELATIVE[road_side][sheet]


def buildable_polygon(plot_xy: list[tuple[float, float]], road_side: str, setbacks: dict[str, float], extra: float = 0.0) -> Polygon:
    """Region where the building's outer face may lie: each plot edge is pushed
    inward by the setback for its side (front / rear / left / right), plus ``extra``."""
    xy = core.normalize_ccw(plot_xy)
    region = Polygon(xy)
    big = 1e7
    for i in range(len(xy)):
        a, b = core.edge(xy, i)
        s = setbacks.get(edge_relative_side(a, b, road_side), 0.0) + extra
        d = core.unit(a, b)
        inx, iny = -d[1], d[0]  # inward normal
        p = (a[0] + inx * s, a[1] + iny * s)
        q = (b[0] + inx * s, b[1] + iny * s)
        half = Polygon([(p[0] - d[0] * big, p[1] - d[1] * big), (q[0] + d[0] * big, q[1] + d[1] * big),
                        (q[0] + d[0] * big + inx * big, q[1] + d[1] * big + iny * big),
                        (p[0] - d[0] * big + inx * big, p[1] - d[1] * big + iny * big)])
        region = region.intersection(half)
        if region.is_empty:
            break
    return region if isinstance(region, Polygon) else Polygon()


def largest_axis_rectangle(poly: Polygon, step: float = 100.0, prefer_side: Optional[str] = None) -> Optional[tuple[float, float, float, float]]:
    """Largest axis-aligned rectangle inside ``poly`` (sampled on a ``step`` grid).
    Ties are broken towards ``prefer_side`` (the road side), so the building sits at the front."""
    if poly.is_empty or poly.area <= 0:
        return None
    ext = core.normalize_ccw(list(poly.exterior.coords))
    if core.is_axis_rect(ext):
        return poly.bounds
    minx, miny, maxx, maxy = poly.bounds
    vertex_ys = sorted({y for _, y in ext})
    ys = [miny + i * step for i in range(int((maxy - miny) / step) + 1)] + [maxy]

    def span_x(y0, y1):
        band = poly.intersection(box(minx - 1, y0, maxx + 1, y1))
        if band.is_empty:
            return None
        # x-range valid for the whole band: the narrowest horizontal section in [y0, y1]
        lo, hi = -math.inf, math.inf
        # for a convex region the narrowest section is at the band ends or at a vertex
        for y in (y0 + 0.02, y1 - 0.02) + tuple(yv for yv in vertex_ys if y0 < yv < y1):
            line = poly.intersection(box(minx - 1, y - 0.01, maxx + 1, y + 0.01))
            if line.is_empty:
                return None
            bx0, _, bx1, _ = line.bounds
            lo, hi = max(lo, bx0), min(hi, bx1)
        return (lo, hi) if hi > lo else None

    best, best_key = None, None
    coarse = ys[:: max(1, len(ys) // 40)] + [maxy]
    for i, y0 in enumerate(coarse):
        for y1 in coarse[i + 1:]:
            sx = span_x(y0, y1)
            if not sx:
                continue
            area = (sx[1] - sx[0]) * (y1 - y0)
            bias = {"S": -y0, "N": y1, "W": -sx[0], "E": sx[1]}.get(prefer_side or "", 0.0)
            key = (round(area / 1e5), bias)
            if best_key is None or key > best_key:
                best, best_key = (sx[0], y0, sx[1], y1), key
    return best
