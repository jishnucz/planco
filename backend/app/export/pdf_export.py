"""Dimensioned PDF drawing set (reportlab)."""
from __future__ import annotations

import datetime as dt
import math
import os
from pathlib import Path

from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from shapely.geometry import LineString
from shapely.ops import nearest_points

from app.geometry.derive import derive_model
from app.geometry.units import format_area, format_length
from app.model.schema import BuildingModel
from app.export.sheet_data import declutter, sheet_content, sheet_layout, wrap
from app.geometry.elevation import WIND_DEG, roof_plan, vertical_drawings
from app.rules.engine import evaluate_rules

SHEETS = [("A3", 420.0, 297.0), ("A2", 594.0, 420.0), ("A1", 841.0, 594.0)]
PAPER = {"A4": (297.0, 210.0), "A3": (420.0, 297.0), "A2": (594.0, 420.0), "A1": (841.0, 594.0)}  # landscape, mm
SCALES = [50, 75, 100, 125, 150, 200, 250, 300, 400, 500]
TB_W = 95.0  # title block column width, mm
MARGIN = 10.0

_FONT = "Helvetica"
_FONT_B = "Helvetica-Bold"


def _register_fonts() -> None:
    global _FONT, _FONT_B
    candidates = [
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf"),
    ]
    for reg, bold in candidates:
        if os.path.exists(reg) and os.path.exists(bold):
            try:
                pdfmetrics.registerFont(TTFont("KBPSans", reg))
                pdfmetrics.registerFont(TTFont("KBPSans-Bold", bold))
                _FONT, _FONT_B = "KBPSans", "KBPSans-Bold"
                return
            except Exception:  # fall back to built-in Helvetica
                pass


_register_fonts()


def _safe(text: str) -> str:
    if _FONT != "Helvetica":
        return text
    return text.replace("≥", ">=").replace("≤", "<=").replace("→", "->").replace("²", "2")


class Sheet:
    """Maps model millimetres to paper; ``origin`` (paper mm) is where ``center`` lands."""

    def __init__(self, c, sheet_w: float, sheet_h: float, scale: float, center: tuple[float, float],
                 origin: tuple[float, float] | None = None):
        self.c, self.w, self.h, self.scale = c, sheet_w, sheet_h, scale
        area_w = sheet_w - 2 * MARGIN - TB_W
        self.ox, self.oy = origin or (MARGIN + area_w / 2, MARGIN + (sheet_h - 2 * MARGIN) / 2)
        self.cx, self.cy = center

    def p(self, x: float, y: float) -> tuple[float, float]:
        return ((self.ox + (x - self.cx) / self.scale) * mm, (self.oy + (y - self.cy) / self.scale) * mm)

    def L(self, model_mm: float) -> float:
        return model_mm / self.scale * mm


def _choose_sheet(ext_w: float, ext_h: float):
    for name, sw, sh in SHEETS:
        aw, ah = sw - 2 * MARGIN - TB_W - 10, sh - 2 * MARGIN - 10
        for sc in SCALES:
            if ext_w / sc <= aw and ext_h / sc <= ah:
                return name, sw, sh, sc
    name, sw, sh = SHEETS[-1]
    return name, sw, sh, SCALES[-1]


def _text(c, x, y, s, size=7, bold=False, anchor="middle", rotate=0.0):
    c.saveState()
    c.setFont(_FONT_B if bold else _FONT, size)
    c.translate(x, y)
    if rotate:
        c.rotate(rotate)
    s = _safe(s)
    if anchor == "middle":
        c.drawCentredString(0, 0, s)
    elif anchor == "end":
        c.drawRightString(0, 0, s)
    else:
        c.drawString(0, 0, s)
    c.restoreState()


def _rings_path(c, sh: Sheet, rings):
    path = c.beginPath()
    for ring in rings:
        pts = [sh.p(*pt) for pt in ring]
        path.moveTo(*pts[0])
        for q in pts[1:]:
            path.lineTo(*q)
        path.close()
    return path


def _dimension(c, sh: Sheet, dm: dict):
    p1, p2 = dm["p1"], dm["p2"]
    dx, dy = dm["dir"]
    off = dm["distance"]
    a = (p1[0] + dx * off, p1[1] + dy * off)
    b = (p2[0] + dx * off, p2[1] + dy * off)
    c.setLineWidth(0.25)
    c.setStrokeColorRGB(0.1, 0.1, 0.1)
    ext = 150
    for base, end in ((p1, a), (p2, b)):
        s = (base[0] + dx * 100, base[1] + dy * 100)
        e = (end[0] + dx * ext, end[1] + dy * ext)
        c.line(*sh.p(*s), *sh.p(*e))
    c.line(*sh.p(*a), *sh.p(*b))
    t = 1.2 * mm
    for q in (a, b):
        x, y = sh.p(*q)
        c.line(x - t, y - t, x + t, y + t)
    mx, my = sh.p((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    if ang > 90 or ang < -90:
        ang += 180
    nx, ny = -math.sin(math.radians(ang)), math.cos(math.radians(ang))
    (ax, ay), (bx, by) = sh.p(*a), sh.p(*b)
    # a much too short dimension (a slab): its value on the other side of the line, clear of its neighbours' values
    k = -3.2 if c.stringWidth(dm["text"], "Helvetica", 6.0) > 1.6 * math.hypot(bx - ax, by - ay) else 1.0
    _text(c, mx + nx * k * mm, my + ny * k * mm, dm["text"], size=6.0, rotate=ang)


def _north(c, x, y, angle, r=8 * mm):
    c.saveState()
    c.translate(x, y)
    c.circle(0, 0, r, stroke=1, fill=0)
    c.rotate(-angle)
    p = c.beginPath()
    p.moveTo(0, r)
    p.lineTo(-r / 3, -r * 0.6)
    p.lineTo(0, -r / 3)
    p.close()
    c.drawPath(p, fill=1, stroke=1)
    p2 = c.beginPath()
    p2.moveTo(0, r)
    p2.lineTo(r / 3, -r * 0.6)
    p2.lineTo(0, -r / 3)
    p2.close()
    c.drawPath(p2, fill=0, stroke=1)
    _text(c, 0, r + 2 * mm, "N", 9, True)
    c.restoreState()


def _arrow(c, a, b, head=1.6 * mm):
    """A thin arrow from a to b (paper points), head at b."""
    c.setLineWidth(0.4)
    c.line(*a, *b)
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    p = c.beginPath()
    p.moveTo(*b)
    p.lineTo(b[0] - head * math.cos(ang - 0.4), b[1] - head * math.sin(ang - 0.4))
    p.lineTo(b[0] - head * math.cos(ang + 0.4), b[1] - head * math.sin(ang + 0.4))
    p.close()
    c.drawPath(p, fill=1, stroke=0)


def _wind(c, x, y, north_deg, wind_from, r=7 * mm):
    """Predominant wind: an arrow blowing across the symbol from the side it comes from, labelled."""
    ang = math.radians(north_deg + WIND_DEG[wind_from] + 180)  # direction it blows towards, clockwise from sheet up
    dx, dy = math.sin(ang) * r, math.cos(ang) * r
    _arrow(c, (x - dx, y - dy), (x + dx, y + dy), 2.2 * mm)
    _text(c, x, y - r - 3 * mm, f"WIND FROM {wind_from}", 6, True)


def _scale_bar(c, x, y, scale):
    seg = 1000.0 / scale * mm  # 1 m
    c.setLineWidth(0.4)
    for i in range(5):
        if i % 2 == 0:
            c.rect(x + i * seg, y, seg, 1.5 * mm, fill=1, stroke=1)
        else:
            c.rect(x + i * seg, y, seg, 1.5 * mm, fill=0, stroke=1)
    _text(c, x, y - 3 * mm, "0", 6)
    _text(c, x + 5 * seg, y - 3 * mm, "5 m", 6)


def _title_block(c, model: BuildingModel, sw, sh, title, scale_txt, sheet_name, no, total, legend=True):
    c.setLineWidth(0.8)
    c.rect(MARGIN * mm, MARGIN * mm, (sw - 2 * MARGIN) * mm, (sh - 2 * MARGIN) * mm)
    x0 = (sw - MARGIN - TB_W) * mm
    c.line(x0, MARGIN * mm, x0, (sh - MARGIN) * mm)
    y = (sh - MARGIN - 9) * mm
    x = x0 + 4 * mm

    def row(s, size=7, bold=False, gap=4.6):
        nonlocal y
        _text(c, x, y, s, size, bold, anchor="start")
        y -= gap * mm

    row(model.project.name, 11, True, 7)
    if model.project.is_sample_data:
        row("SAMPLE DATA - fictitious project for demonstration", 7, True)
    row(f"Client: {model.project.client_name or '-'}")
    row(f"Location: {model.project.location or '-'}")
    row(f"Survey no.: {model.plot.survey_number or '-'}   Village: {model.plot.village or '-'}")
    lb = model.plot.local_body_type
    row(f"Local body: {model.plot.local_body_name or '-'} ({lb})")
    y -= 2 * mm
    row(title, 10, True, 6)
    row(f"Scale: {scale_txt}   Sheet size: {sheet_name}")
    row(f"Dimensions: {'feet-inches' if model.project.display_units == 'ft-in' else 'metres'} (model in mm)")
    row(f"Sheet {no} of {total}    Date: {dt.date.today().isoformat()}")
    row(f"Designer: {model.project.designer_name or '-'}")
    row(f"Registration: {model.project.designer_registration or '-'}")
    if legend:
        y -= 3 * mm
        row("LEGEND", 8, True)
        c.setFillColorRGB(0.35, 0.35, 0.35)
        c.rect(x, y - 0.5 * mm, 8 * mm, 3 * mm, fill=1, stroke=1)
        c.setFillColorRGB(0, 0, 0)
        _text(c, x + 11 * mm, y, "Wall (masonry, cut)", 7, anchor="start")
        y -= 5 * mm
        c.arc(x - 2 * mm, y - 4 * mm, x + 6 * mm, y + 4 * mm, 0, 90)
        c.line(x + 2 * mm, y, x + 2 * mm, y + 4 * mm)
        _text(c, x + 11 * mm, y, "Door with swing (D)", 7, anchor="start")
        y -= 5 * mm
        c.line(x, y + 0.5 * mm, x + 8 * mm, y + 0.5 * mm)
        c.line(x, y + 1.5 * mm, x + 8 * mm, y + 1.5 * mm)
        _text(c, x + 11 * mm, y, "Window (W) / ventilator (V)", 7, anchor="start")
        y -= 5 * mm
        c.setDash(2, 2)
        c.line(x, y + 1 * mm, x + 8 * mm, y + 1 * mm)
        c.setDash()
        _text(c, x + 11 * mm, y, "Building line from entered setbacks", 7, anchor="start")
        y -= 5 * mm
    # disclaimer at the bottom of the column
    yb = (MARGIN + 30) * mm
    c.setLineWidth(0.5)
    c.line(x0, yb + 6 * mm, (sw - MARGIN) * mm, yb + 6 * mm)
    for i, s in enumerate([
        "PRELIMINARY DRAFT - NOT FOR SUBMISSION",
        "Generated by a drafting tool. Not reviewed or",
        "authenticated. Requires checking by a qualified,",
        "registered professional against the applicable",
        "building rules and site survey before any use.",
    ]):
        _text(c, x, yb - i * 4 * mm, s, 7 if i else 8, bold=(i == 0), anchor="start")


def _draw_vertical(c, sh: Sheet, d: dict, units: str):
    """Elevation / section primitives in the (h, z) plane."""
    for r in d["rects"]:
        k = r["kind"]
        x0, y0 = sh.p(r["h0"], r["z0"])
        x1, y1 = sh.p(r["h1"], r["z1"])
        w, h = x1 - x0, y1 - y0
        c.setLineWidth(0.5)
        if k in ("cut-wall", "slab-cut", "parapet-cut"):
            c.setFillColorRGB(0.3, 0.3, 0.3)
            c.rect(x0, y0, w, h, fill=1, stroke=1)
        elif k == "terrace":  # terrace slab and parapet standing in front of the floor above: hides what is behind
            c.setFillColorRGB(1, 1, 1)
            c.rect(x0, y0, w, h, fill=1, stroke=1)
            c.line(x0, y0 + h * 0.13, x1, y0 + h * 0.13)
        elif k == "recess":  # the wall behind an open sit-out / porch, in shade
            c.setFillColorRGB(0.9, 0.9, 0.9)
            c.rect(x0, y0, w, h, fill=1, stroke=0)
        elif k == "plinth-fill" or k == "plinth":
            c.setFillColorRGB(0.85, 0.83, 0.8)
            c.rect(x0, y0, w, h, fill=1, stroke=1)
        elif k == "foundation-zone":
            c.setDash(3, 2)
            c.setLineWidth(0.3)
            c.rect(x0, y0, w, h, fill=0, stroke=1)
            c.setDash()
        elif k in ("window", "ventilator"):
            c.setFillColorRGB(0.85, 0.92, 0.97)
            c.rect(x0, y0, w, h, fill=1, stroke=1)
            c.setLineWidth(0.25)
            c.line(x0 + w / 2, y0, x0 + w / 2, y1)
            if k == "window":
                c.line(x0, y0 + h / 2, x1, y0 + h / 2)
        elif k == "door":
            c.setFillColorRGB(0.92, 0.88, 0.82)
            c.rect(x0, y0, w, h, fill=1, stroke=1)
        else:
            c.rect(x0, y0, w, h, fill=0, stroke=1)
        c.setFillColorRGB(0, 0, 0)
    for pl in d["polys"]:
        pts = [sh.p(*q) for q in pl["pts"]]
        path = c.beginPath()
        path.moveTo(*pts[0])
        for q in pts[1:]:
            path.lineTo(*q)
        if pl.get("closed", True):
            path.close()
            c.setFillColorRGB(0.75, 0.45, 0.35)
            c.setLineWidth(0.6)
            c.drawPath(path, fill=1, stroke=1)
            c.setFillColorRGB(0, 0, 0)
        else:
            c.setLineWidth(0.5 if pl.get("kind") == "stair" else 1.4)
            c.drawPath(path, fill=0, stroke=1)
    for ln in d["lines"]:
        c.setLineWidth(1.2 if ln["kind"] == "ground" else 0.3)
        c.line(*sh.p(*ln["a"]), *sh.p(*ln["b"]))
    for t in declutter(d["texts"]):
        _text(c, *sh.p(*t["at"]), t["text"], max(4.5, t["size"] / sh.scale * 2.6))
    for dm in d["dims"]:
        _dimension(c, sh, {**dm, "text": format_length(dm["value"], units) if units == "ft-in" else f"{dm['value'] / 1000:.2f}"})


def _draw_floor(c, sh: Sheet, model: BuildingModel, derived: dict, fd: dict, show_plot: bool = True, section_cut=None):
    plot = derived["plot"]["boundary"]
    if plot and show_plot:
        c.setLineWidth(0.8)
        c.setStrokeColorRGB(0.6, 0.1, 0.1)
        c.drawPath(_rings_path(c, sh, [plot + [plot[0]]]), fill=0, stroke=1)
        c.setStrokeColorRGB(0, 0, 0)
    c.setLineWidth(0.15)
    c.setStrokeColorRGB(0.75, 0.75, 0.75)
    for r in fd["rooms"]:
        for rings in r.get("clear_rings", []):
            c.drawPath(_rings_path(c, sh, rings), fill=0, stroke=1)
    c.setStrokeColorRGB(0, 0, 0)
    c.setFillColorRGB(0.35, 0.35, 0.35)
    c.setLineWidth(0.6)
    for rings in fd["wall_rings"]:
        c.drawPath(_rings_path(c, sh, rings), fill=1, stroke=1, fillMode=0)
    c.setFillColorRGB(0, 0, 0)
    c.setLineWidth(0.3)
    c.setDash(3, 2)
    for e in fd["open_edges"]:
        c.line(*sh.p(*e["a"]), *sh.p(*e["b"]))
    c.setDash()
    for o in fd["openings"]:
        if "door" in o:
            d = o["door"]
            hx, hy = sh.p(*d["hinge"])
            c.setLineWidth(0.5)
            c.line(hx, hy, *sh.p(*d["leaf_end"]))
            r = sh.L(d["radius"])
            a0, a1 = d["start_angle"], d["end_angle"]
            extent = ((a1 - a0 + 180) % 360) - 180
            c.setLineWidth(0.25)
            c.arc(hx - r, hy - r, hx + r, hy + r, a0, extent)
        for gl in o.get("glass_lines", []):
            c.setLineWidth(0.3)
            c.line(*sh.p(*gl[0]), *sh.p(*gl[1]))
        if o.get("start") and o["kind"] != "opening":
            mx = (o["start"][0] + o["end"][0]) / 2
            my = (o["start"][1] + o["end"][1]) / 2
            nx, ny = o["inward"]
            off = o.get("thickness", 230) / 2 + 250
            _text(c, *sh.p(mx - nx * off, my - ny * off - 60), o["tag"], 5.5)
    # water closets, basins and sinks (KPBR Rule 6(7)(iii): show the location of WC, sink and bath)
    from app.geometry.fixtures import floor_fixtures
    c.setLineWidth(0.25)
    for fx in floor_fixtures(fd):
        x0, y0, x1, y1 = fx["box"]
        (ax, ay), (bx, by) = sh.p(x0, y0), sh.p(x1, y1)
        c.rect(min(ax, bx), min(ay, by), abs(bx - ax), abs(by - ay), stroke=1, fill=0)
        if fx["kind"] in ("wc", "basin"):
            ex, ey = (ax + bx) / 2, (ay + by) / 2
            rx, ry = abs(bx - ax) * 0.32, abs(by - ay) * 0.32
            c.ellipse(ex - rx, ey - ry, ex + rx, ey + ry, stroke=1, fill=0)
    for r in fd["rooms"]:
        if not r.get("valid"):
            continue
        lx, ly = sh.p(*r["label_pos"])
        _text(c, lx, ly + 2.2 * mm, r["name"].upper(), 6.5, True)
        _text(c, lx, ly - 0.2 * mm, r["label"], 5.5)
        _text(c, lx, ly - 2.6 * mm, r["area_label"], 5.5)
        if "stair" in r:
            s = r["stair"]
            c.setLineWidth(0.2)
            for ln in s["tread_lines"] + s["gap_lines"]:
                c.line(*sh.p(*ln[0]), *sh.p(*ln[1]))
            a = s["arrow"][0]
            c.setLineWidth(0.35)
            for p, q in zip(s["arrow"], s["arrow"][1:]):
                c.line(*sh.p(*p), *sh.p(*q))
            _text(c, *sh.p(a[0], a[1] - 250), "UP", 5)
    for col in fd["columns"]:
        x, y = col["position"]
        c.rect(*sh.p(x - col["size_x"] / 2, y - col["size_y"] / 2), sh.L(col["size_x"]), sh.L(col["size_y"]), fill=0)
    for a in fd["annotations"]:
        _text(c, *sh.p(*a["position"]), a["text"], max(5, a["height"] / sh.scale * 2.8), anchor="start")
    for dm in fd["dimensions"]:
        _dimension(c, sh, dm)
    if section_cut:
        (ax, ay), (bx, by) = section_cut
        c.setLineWidth(0.6)
        c.setDash([6, 2, 1, 2], 0)
        c.line(*sh.p(ax, ay), *sh.p(bx, by))
        c.setDash()
        for (px, py) in ((ax, ay), (bx, by)):
            _text(c, *sh.p(px, py), "A", 9, True)


# service plan lines: (colour, width pt, dash) - red drainage and green electric line as on local permit sets
SERVICE_STYLE = {"drain": ((0.75, 0.1, 0.1), 0.9, ()), "rain": ((0.1, 0.35, 0.8), 0.7, (3, 1.5)), "electric": ((0.1, 0.55, 0.2), 0.7, (5, 1.5, 1, 1.5))}


def _service_legend(c, x: float, y: float, lines: list[dict]):
    """Legend of the service lines drawn, upward from (x, y) in points."""
    for ln in {ln["kind"]: ln for ln in lines}.values():
        colour, width, dash = SERVICE_STYLE[ln["kind"]]
        c.setStrokeColorRGB(*colour)
        c.setLineWidth(width)
        c.setDash(list(dash))
        c.line(x, y, x + 9 * mm, y)
        c.setDash()
        c.setStrokeColorRGB(0, 0, 0)
        _text(c, x + 11 * mm, y - 1.6, ln["label"], 5.5, anchor="start")
        y += 3.6 * mm


def _site_plan(c, sh: Sheet, model: BuildingModel, derived: dict):
    plot = derived["plot"]["boundary"]
    c.setLineWidth(1.0)
    c.drawPath(_rings_path(c, sh, [plot + [plot[0]]]), fill=0, stroke=1)
    fd = derived["floors"][0]
    c.setFillColorRGB(0.82, 0.82, 0.82)
    c.setLineWidth(0.6)
    for rings in fd["footprint_rings"]:
        c.drawPath(_rings_path(c, sh, rings), fill=1, stroke=1)
    c.setFillColorRGB(0, 0, 0)
    xs = [p[0] for p in plot]
    ys = [p[1] for p in plot]
    minx, miny, maxx, maxy = min(xs), min(ys), max(xs), max(ys)
    units = model.project.display_units
    for i in range(len(plot)):
        a, b = plot[i], plot[(i + 1) % len(plot)]
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        _dimension(c, sh, {"p1": a, "p2": b, "dir": (uy, -ux), "distance": 900, "text": format_length(L, units)})
    outer = derived["floors"][0]["_shapes"]["outer"]
    if outer is not None and not outer.is_empty:
        # shortest distance from the building to every boundary edge (works for irregular plots)
        for i in range(len(plot)):
            a, b = plot[i], plot[(i + 1) % len(plot)]
            p, q = nearest_points(outer, LineString([a, b]))
            dist = p.distance(q)
            if dist > 1:
                ux, uy = (q.x - p.x) / dist, (q.y - p.y) / dist
                _dimension(c, sh, {"p1": (p.x, p.y), "p2": (q.x, q.y), "dir": (-uy, ux), "distance": 0, "text": format_length(dist, units)})
        cen = outer.centroid
        _text(c, *sh.p(cen.x, cen.y), "PROPOSED BUILDING", 6.5, True)
        roof = roof_plan(model, derived)
        if roof:  # rule 6(7)(vii): the roof with its slope; dashed where it overhangs the walls
            c.setLineWidth(0.4)
            c.setDash(3, 2)
            for ring in roof["outlines"]:
                c.drawPath(_rings_path(c, sh, [list(ring) + [ring[0]]]), fill=0, stroke=1)
            c.setDash()
            for a, b in roof["lines"]:
                c.line(*sh.p(*a), *sh.p(*b))
            for a, b in roof["arrows"]:
                _arrow(c, sh.p(*a), sh.p(*b))
            ax, ay = sh.p(cen.x, cen.y)
            _text(c, ax, ay - 3.2 * mm, roof["note"], 5)
    from app.geometry.site_works import level_marks
    for text, at in level_marks(model.plot):
        _text(c, *sh.p(*at), text, 5.5)
    mid = {"S": ((minx + maxx) / 2, miny - 2200), "N": ((minx + maxx) / 2, maxy + 2200),
           "W": (minx - 2200, (miny + maxy) / 2), "E": (maxx + 2200, (miny + maxy) / 2)}
    road_sides = {rd["side"] for rd in derived["site"]["roads"]}
    for side, label in model.plot.neighbours.items():
        if side in mid and side not in road_sides and label:
            _text(c, *sh.p(*mid[side]), label.upper(), 6, rotate=90 if side in ("W", "E") else 0)
    for rd in derived["site"]["roads"]:
        if not rd.get("polygon"):
            continue
        c.setFillColorRGB(0.93, 0.93, 0.93)
        c.setLineWidth(0.4)
        c.drawPath(_rings_path(c, sh, [rd["polygon"] + [rd["polygon"][0]]]), fill=1, stroke=1)
        c.setFillColorRGB(0, 0, 0)
        _text(c, *sh.p(*rd["label_pos"]), rd["label"], 8, True, rotate=rd["label_angle"])
    for ap in derived["site"]["access_points"]:
        c.setLineWidth(2.2)
        c.setStrokeColorRGB(0.1, 0.5, 0.2)
        c.line(*sh.p(*ap["a"]), *sh.p(*ap["b"]))
        c.setStrokeColorRGB(0, 0, 0)
        mx, my = (ap["a"][0] + ap["b"][0]) / 2, (ap["a"][1] + ap["b"][1]) / 2
        _text(c, *sh.p(mx, my - 500), ap["kind"].upper(), 5.5)
    works = derived["site"].get("works", {}).get("parking", {})
    if works.get("gate") and not derived["site"]["access_points"]:  # the gate the drive needs (proposed)
        (ax, ay), (bx, by) = works["gate"]
        c.setLineWidth(2.2)
        c.setStrokeColorRGB(0.1, 0.5, 0.2)
        c.line(*sh.p(ax, ay), *sh.p(bx, by))
        c.setStrokeColorRGB(0, 0, 0)
        _text(c, *sh.p((ax + bx) / 2, (ay + by) / 2 - 500), "GATE (PROPOSED)", 5.5)
    for key, label in (("driveway", "DRIVE"), ("walkway", "PATH")):
        if not works.get(key):
            continue
        c.setDash(3, 2)
        c.setLineWidth(0.4)
        dw = works[key]["polygon"]
        c.drawPath(_rings_path(c, sh, [dw + [dw[0]]]), fill=0, stroke=1)
        c.setDash()
        mx = sum(p[0] for p in dw) / len(dw)
        my = sum(p[1] for p in dw) / len(dw)
        _text(c, *sh.p(mx, my), label, 5)
    for t in derived["site"].get("trees", []):  # trees, indicative
        (tx, ty) = t["center"]
        r = t["canopy"] * (0.55 if t["kind"] == "coconut" else 0.8)
        px, py = sh.p(tx, ty)
        rp = abs(sh.p(tx + r, ty)[0] - px)
        c.setLineWidth(0.3)
        c.setStrokeColorRGB(0.25, 0.5, 0.25)
        c.circle(px, py, rp, fill=0, stroke=1)
        c.circle(px, py, max(rp * 0.08, 0.6), fill=0, stroke=1)
        c.setStrokeColorRGB(0, 0, 0)
    # well, septic tank, soak pit, rainwater pit (drafting sizes; positions proposed, to be confirmed on site)
    for sv in derived["site"].get("services", {}).get("items", []):
        c.setLineWidth(0.6)
        c.setFillColorRGB(*({"well": (0.80, 0.90, 1.0), "rainwater_pit": (0.85, 0.95, 0.9), "swimming_pool": (0.70, 0.88, 1.0)}.get(sv["kind"], (0.92, 0.88, 0.82))))
        c.drawPath(_rings_path(c, sh, [sv["polygon"] + [sv["polygon"][0]]]), fill=1, stroke=1)
        c.setFillColorRGB(0, 0, 0)
        cx, cy = sv["center"]
        _text(c, *sh.p(cx, cy - max(sv["size_y"], sv["size_x"]) / 2 - 450), sv["label"], 5)
    for ln in derived["site"].get("service_lines", []):  # service plan: drainage, rainwater pipes, electric line
        colour, width, dash = SERVICE_STYLE[ln["kind"]]
        c.setStrokeColorRGB(*colour)
        c.setLineWidth(width)
        c.setDash(list(dash))
        p = c.beginPath()
        p.moveTo(*sh.p(*ln["pts"][0]))
        for q in ln["pts"][1:]:
            p.lineTo(*sh.p(*q))
        c.drawPath(p, fill=0, stroke=1)
    c.setDash()
    c.setStrokeColorRGB(0, 0, 0)
    sb = model.plot.setbacks
    if model.plot.road_side and len(plot) == 4 and all(getattr(sb, k) is not None for k in ("front", "rear", "left", "right")):
        rel = {"S": ("front", "rear", "left", "right"), "N": ("rear", "front", "right", "left"),
               "W": ("right", "left", "front", "rear"), "E": ("left", "right", "rear", "front")}[model.plot.road_side]
        s_, n_, w_, e_ = (getattr(sb, k) for k in rel)
        c.setDash(4, 2)
        c.setLineWidth(0.4)
        c.drawPath(_rings_path(c, sh, [[(minx + w_, miny + s_), (maxx - e_, miny + s_), (maxx - e_, maxy - n_), (minx + w_, maxy - n_), (minx + w_, miny + s_)]]), fill=0, stroke=1)
        c.setDash()


def _schedules_page(c, model: BuildingModel, derived: dict, sw, sh, no, total):
    units = model.project.display_units
    _title_block(c, model, sw, sh, "Review report (not part of the submission drawing)", "N.T.S.", "A3", no, total, legend=False)
    x = (MARGIN + 6) * mm
    y = (sh - MARGIN - 12) * mm

    def line(s, size=7, bold=False, dx=0.0, gap=4.2):
        nonlocal y
        _text(c, x + dx * mm, y, s, size, bold, anchor="start")
        y -= gap * mm

    line("AREA STATEMENT", 10, True, gap=6)
    t = derived["totals"]
    line(f"Plot area (from boundary geometry): {format_area(derived['plot']['area'], 'm')}  ({format_area(derived['plot']['area'], 'ft-in')})")
    if model.plot.stated_area_m2:
        line(f"Plot area as stated by user: {model.plot.stated_area_m2:.2f} m²")
    for fd in derived["floors"]:
        a = fd["areas"]
        line(f"{fd['name']}: enclosed built-up {format_area(a['enclosed_builtup'], 'm')}, covered open (sit-out/porch) {format_area(a['covered_open'], 'm')}, "
             f"total {format_area(a['total_builtup'], 'm')} ({format_area(a['total_builtup'], 'ft-in')}), carpet {format_area(a['carpet'], 'm')}")
    line(f"Total built-up area: {format_area(t['builtup'], 'm')} ({format_area(t['builtup'], 'ft-in')})", 8, True)
    if t.get("coverage_ratio"):
        line(f"Ground coverage: {t['coverage_ratio'] * 100:.1f}%    FAR (total built-up / plot area): {t['far']:.2f}")
    line("Definitions used here: built-up = outer face of walls incl. covered open areas; carpet = clear internal room areas. Confirm against the definitions in the applicable rules.", 6)
    y -= 2 * mm
    line("ROOM AREAS (clear internal)", 9, True, gap=5)
    cols = [0, 55, 100, 135]
    for fd in derived["floors"]:
        line(fd["name"], 7.5, True)
        for r in fd["rooms"]:
            if not r.get("valid"):
                continue
            for dx, s in zip(cols, [r["name"], r["label"], format_area(r["clear_area"], "m"), format_area(r["clear_area"], "ft-in")]):
                _text(c, x + dx * mm, y, s, 6.5, anchor="start")
            y -= 3.6 * mm
        y -= 1.5 * mm
    # schedule in a second column
    x = (MARGIN + 175) * mm
    y = (sh - MARGIN - 12) * mm
    line("DOOR AND WINDOW SCHEDULE", 10, True, gap=6)
    groups: dict[str, dict] = {}
    for fd in derived["floors"]:
        for o in fd["openings"]:
            if o["kind"] == "opening":
                continue
            g = groups.setdefault(o["tag"], {"kind": o["kind"], "w": o["width"], "h": o["height"], "sill": o["sill_height"], "n": 0, "rooms": set()})
            g["n"] += 1
            room = next((r["name"] for r in fd["rooms"] if r["id"] == o["room_id"]), "?")
            g["rooms"].add(room)
    hdr = ["Mark", "Type", "Width x height", "Sill", "Nos", "Location"]
    cx = [0, 12, 30, 62, 78, 88]
    for dx, s in zip(cx, hdr):
        _text(c, x + dx * mm, y, s, 7, True, anchor="start")
    y -= 4.5 * mm
    for tag in sorted(groups):
        g = groups[tag]
        vals = [tag, g["kind"], f"{format_length(g['w'], units)} x {format_length(g['h'], units)}", format_length(g["sill"], units), str(g["n"]),
                ", ".join(sorted(g["rooms"]))[:42]]
        for dx, s in zip(cx, vals):
            _text(c, x + dx * mm, y, s, 6.5, anchor="start")
        y -= 3.8 * mm
    line("Opening sizes are draft defaults; frames, materials and lintels are not specified.", 6)
    y -= 3 * mm
    line("PRELIMINARY RULE CHECKS (draft, unverified configuration)", 9, True, gap=5)
    rules = evaluate_rules(model, derived)
    if rules.get("off"):
        line("Rule checks were switched off for this project.", 6.5)
    label = {"pass": "PASS", "fail": "FAIL", "needs_info": "NEEDS INFO", "requires_review": "REVIEW", "not_implemented": "NOT CHECKED"}
    for r in rules["results"]:
        if r["status"] == "not_implemented":
            continue
        ind = f" (indicative: {r['indicative']})" if r.get("indicative") else ""
        line(f"[{label[r['status']]}{ind}] {r['title']}", 6.5, True, gap=3.4)
        msg = r["message"]
        while msg:
            line(msg[:110], 6, dx=3, gap=3.2)
            msg = msg[110:]
    n_ni = sum(1 for r in rules["results"] if r["status"] == "not_implemented")
    line(f"{n_ni} further provisions are not checked by this tool (see the review dashboard).", 6.5)
    y -= 2 * mm
    line("ASSUMPTIONS", 9, True, gap=5)
    for a in model.assumptions:
        msg = f"- [{a.category}] {a.text}" + (" (resolved)" if a.resolved else "")
        while msg:
            line(msg[:115], 6, gap=3.2)
            msg = msg[115:]


def _permit_column(c, content: dict, sw: float, sh: float, no: int, total: int, sheet_name: str):
    sig_top = MARGIN + 38
    k = 1.0
    for k in (1.0, 0.9, 0.8, 0.72, 0.65):  # shrink the column text until the notes stay above the signature boxes
        if _column_text(c, content, sw, sh, k, draw=False) >= sig_top + 1:
            break
    c.setLineWidth(0.8)
    c.rect(MARGIN * mm, MARGIN * mm, (sw - 2 * MARGIN) * mm, (sh - 2 * MARGIN) * mm)
    x0 = sw - MARGIN - TB_W
    c.line(x0 * mm, MARGIN * mm, x0 * mm, (sh - MARGIN) * mm)
    low = _column_text(c, content, sw, sh, k, draw=True)
    if content.get("keyplan") and low - sig_top > 50:  # room left above the signatures
        _keyplan(c, content["keyplan"], x0, sig_top + 3, TB_W, min(low - sig_top - 6, 62))
    _signatures(c, content, sw, no, total, sheet_name)


def _keyplan(c, kp: dict, x: float, y: float, w: float, h: float):
    """Key plan box (not to scale): the plot, its road, north, the place; a line for landmarks within 30 m."""
    c.setLineWidth(0.5)
    c.line(x * mm, (y + h) * mm, (x + w) * mm, (y + h) * mm)
    _text(c, (x + 3) * mm, (y + h - 5) * mm, "KEY PLAN (NOT TO SCALE)", 7.5, True, anchor="start")
    # the plot, fitted in a square on the left, with its road
    box = min(h - 16, w * 0.42)
    bx, by = x + 6, y + 4
    xs, ys = [q[0] for q in kp["plot"]], [q[1] for q in kp["plot"]]
    span = max(max(xs) - min(xs), max(ys) - min(ys)) or 1
    s = (box - 10) / span
    ox, oy = bx + 5 + (box - 10 - (max(xs) - min(xs)) * s) / 2, by + 5 + (box - 10 - (max(ys) - min(ys)) * s) / 2
    pts = [((qx - min(xs)) * s + ox, (qy - min(ys)) * s + oy) for qx, qy in kp["plot"]]
    path = c.beginPath()
    path.moveTo(pts[0][0] * mm, pts[0][1] * mm)
    for px, py in pts[1:]:
        path.lineTo(px * mm, py * mm)
    path.close()
    c.setFillColorRGB(0.85, 0.85, 0.85)
    c.drawPath(path, fill=1, stroke=1)
    c.setFillColorRGB(0, 0, 0)
    _text(c, ((min(p[0] for p in pts) + max(p[0] for p in pts)) / 2) * mm, ((min(p[1] for p in pts) + max(p[1] for p in pts)) / 2 - 1) * mm, "SITE", 6.5, True)
    x0p, x1p, y0p, y1p = min(p[0] for p in pts), max(p[0] for p in pts), min(p[1] for p in pts), max(p[1] for p in pts)
    band = {"S": (bx, y0p - 5, box, 4), "N": (bx, y1p + 1, box, 4), "W": (x0p - 5, by, 4, box), "E": (x1p + 1, by, 4, box)}[kp["road_side"]]
    c.setFillColorRGB(0.93, 0.93, 0.93)
    c.rect(band[0] * mm, band[1] * mm, band[2] * mm, band[3] * mm, fill=1, stroke=1)
    c.setFillColorRGB(0, 0, 0)
    # north arrow in the top-left corner of the square
    nx, ny = bx + 3, by + box - 6
    c.line(nx * mm, (ny - 4) * mm, nx * mm, (ny + 2) * mm)
    c.line((nx - 1.2) * mm, (ny + 0.5) * mm, nx * mm, (ny + 2) * mm)
    c.line((nx + 1.2) * mm, (ny + 0.5) * mm, nx * mm, (ny + 2) * mm)
    _text(c, nx * mm, (ny + 3) * mm, "N", 6, True)
    # what is known, and a line for what the engineer adds
    tx, ty = bx + box + 4, y + h - 13
    side = {"S": "SOUTH", "N": "NORTH", "E": "EAST", "W": "WEST"}.get(kp["road_side"], kp["road_side"])
    lines = [f"ACCESS: {kp['road']}, {side} SIDE"] + ([kp["place"]] if kp["place"] else []) + \
            ([f"MAP POINT: {kp['coords']}"] if kp["coords"] else []) + ["LANDMARKS WITHIN 30 m (ENGINEER TO ADD):"]
    for ln in lines:
        for part in wrap(ln, 40):
            _text(c, tx * mm, ty * mm, part, 5.6, anchor="start")
            ty -= 3.4
    for _ in range(2):
        ty -= 2.5
        c.setLineWidth(0.3)
        c.line(tx * mm, ty * mm, (x + w - 4) * mm, ty * mm)


def _column_text(c, content: dict, sw: float, sh: float, k: float, draw: bool) -> float:
    """Title, applicant, tables and notes of the title column at text scale ``k``; returns the lowest y used (mm)."""
    x0 = sw - MARGIN - TB_W
    x = x0 + 3
    y = sh - MARGIN - 6

    def line(text, size=6.5, bold=False):
        nonlocal y
        size *= k
        if draw:
            _text(c, x * mm, y * mm, text, size, bold, anchor="start")
        y -= size * 0.55

    def rule():
        nonlocal y
        y -= 1 * k
        if draw:
            c.setLineWidth(0.5)
            c.line(x0 * mm, y * mm, (sw - MARGIN) * mm, y * mm)
        y -= 4 * k

    def table(widths, rows):
        nonlocal y
        h = 4.4 * k
        c.setLineWidth(0.35)
        for i, row in enumerate(rows):
            cx = x
            for w, cell in zip(widths, row):
                if draw:
                    c.rect(cx * mm, (y - h + 1.2 * k) * mm, w * mm, h * mm)
                    _text(c, (cx + 1) * mm, (y - h / 2 + 0.4 * k) * mm, str(cell), 5.6 * k, bold=(i == 0), anchor="start")
                cx += w
            y -= h
        y -= 2.5 * k

    line("TITLE", 6)
    for ln in wrap(content["title"], 50):
        line(ln, 7)
    rule()
    line("APPLICANT", 7.5, True)
    for ln in content["applicant"] or ["(applicant not entered)"]:
        line(ln, 6.5)
    rule()
    line("JOINERY DETAILS", 7.5, True)
    table([11, 37, 25, 12], [("MARK", "TYPE", "SIZE (W x H) m", "NOS")] + [(a, b, cc, str(d)) for a, b, cc, d in content["joinery"]])
    rule()
    line("AREA DETAILS", 7.5, True)
    table([39, 23, 23], [("FLOOR", "BUILT-UP AREA", "FLOOR AREA")] + content["areas"])
    for s_ in content["summary"]:
        line(s_, 6.5)
    rule()
    if content.get("specification"):
        line("SPECIFICATION", 7.5, True)
        for label, v in content["specification"]:
            for j, ln in enumerate(wrap(f"{label} : {v}", int(62 / k))):
                line(ln if j == 0 else "    " + ln, 5.8)
        rule()
    line("NOTES", 7.5, True)
    for i, n in enumerate(content["notes"], 1):
        for j, ln in enumerate(wrap(n, int(62 / k))):
            line((f"{i}. " if j == 0 else "    ") + ln, 5.8)
    return y


def _signatures(c, content: dict, sw: float, no: int, total: int, sheet_name: str):
    x0 = sw - MARGIN - TB_W
    sig_top = MARGIN + 38
    c.setLineWidth(0.5)
    c.line(x0 * mm, sig_top * mm, (sw - MARGIN) * mm, sig_top * mm)
    c.line((x0 + TB_W / 2) * mm, sig_top * mm, (x0 + TB_W / 2) * mm, (MARGIN + 10) * mm)
    c.line(x0 * mm, (MARGIN + 10) * mm, (sw - MARGIN) * mm, (MARGIN + 10) * mm)
    for i, sig in enumerate(content["signatures"][:2]):
        for j, ln in enumerate(wrap(sig, 24)):
            _text(c, (x0 + TB_W / 4 + i * TB_W / 2) * mm, (MARGIN + 15 - j * 3) * mm, ln, 5.8)
        who = (content.get("signature_names") or ["", ""])[i]
        for j, ln in enumerate(wrap(who, 28)[:2]):
            _text(c, (x0 + TB_W / 4 + i * TB_W / 2) * mm, (MARGIN + 22 - j * 2.8) * mm, ln, 5.2)
    _text(c, (x0 + 3) * mm, (MARGIN + 4) * mm, f"SHEET : {no} OF {total}", 6.5, anchor="start")
    _text(c, (sw - MARGIN - 3) * mm, (MARGIN + 4) * mm, f"SHEET SIZE : {sheet_name}", 6.5, anchor="end")


def _fit(ext_w, ext_h, avail_w, avail_h, preferred):
    for sc in [preferred] + [s for s in SCALES if s > preferred]:
        if ext_w / sc <= avail_w and ext_h / sc <= avail_h:
            return sc
    return SCALES[-1]


def _clip(c, x, y, w, h):
    c.saveState()
    p = c.beginPath()
    p.rect(x * mm, y * mm, w * mm, h * mm)
    c.clipPath(p, stroke=0, fill=0)


def scale_note(notes: list[str], scales: dict[str, int]) -> list[str]:
    """Replace the pack's nominal scale note with the scales actually used on this sheet set."""
    text = "SCALES: " + ", ".join(f"{k} 1:{v}" for k, v in scales.items()) + "."
    out = [text if n.upper().startswith(("PLAN: 1:", "SCALES:")) else n for n in notes]
    return out if text in out else out + [text]


MIN_SCALE = 100  # KPBR 2019 Rule 6(7): plans, elevations and sections not smaller than 1:100
BIGGER = {"A3": "A2", "A2": "A1"}


def export_pdf(model: BuildingModel, path: Path, paper: str = "A3", auto_paper: bool = True) -> dict:
    """Permit-style drawing set. A3 and larger: sheet 1 carries the front elevation and Section A-A above the
    ground floor plan and the site plan, with the title column (as in typical Kerala permit drawings).
    A4: the same drawings one per page, so they stay at a readable scale. Then one sheet per upper floor,
    then a review report that is not part of the submission drawing."""
    if paper not in PAPER:
        raise ValueError(f"Unsupported paper size {paper}")
    (sw, sh), name = PAPER[paper], paper
    derived = derive_model(model)
    content = sheet_content(model, derived)
    plot = derived["plot"]["boundary"]
    xs = [q[0] for q in plot] or [0, 10000]
    ys = [q[1] for q in plot] or [0, 10000]
    minx, miny, maxx, maxy = min(xs), min(ys), max(xs), max(ys)
    floors = derived["floors"]
    outer = floors[0]["_shapes"]["outer"]
    bminx, bminy, bmaxx, bmaxy = outer.bounds if outer is not None and not outer.is_empty else (minx, miny, maxx, maxy)
    draw_w = sw - 2 * MARGIN - TB_W
    draw_h = sh - 2 * MARGIN - 6
    ox, oy = MARGIN + 2, MARGIN + 3
    plan_ext = ((bmaxx - bminx) + 3400, (bmaxy - bminy) + 3400)
    site_ext = ((maxx - minx) + 7000, (maxy - miny) + 9000)
    plan_center = ((bminx + bmaxx) / 2 - 600, (bminy + bmaxy) / 2 - 600)
    site_center = ((minx + maxx) / 2, (miny + maxy) / 2 - 1200)
    vert = vertical_drawings(model, derived)
    ext = lambda b: (b[2] - b[0], b[3] - b[1]) if b else None  # noqa: E731
    units = model.project.display_units

    # views: key -> (title, centre, draw function)
    views = {
        "plan": (f"{floors[0]['name'].upper()} PLAN", plan_center,
                 lambda sh_: _draw_floor(c, sh_, model, derived, floors[0], show_plot=False, section_cut=vert["section_cut"])),
    }
    if plot:
        views["site"] = ("SITE PLAN AND ROOF PLAN", site_center, lambda sh_: _site_plan(c, sh_, model, derived))
    for key, title in (("elevation", "FRONT ELEVATION"), ("section", "SECTION A-A")):
        b = vert[key]["bounds"]
        if b:
            views[key] = (title, ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), lambda sh_, d=vert[key]: _draw_vertical(c, sh_, d, units))

    # pages of boxes: [(key, (x0, y0, w, h), scale)]
    pages_views: list[list[tuple]] = []
    if paper == "A4":
        box = (0.0, 0.0, draw_w - 4, draw_h)
        pages_views.append([("plan", box, _fit(plan_ext[0], plan_ext[1], box[2], box[3] - 14, content["plan_scale"]))])
        if "site" in views:
            pages_views.append([("site", box, _fit(site_ext[0], site_ext[1], box[2], box[3] - 14, content["site_scale"]))])
        vs = [k for k in ("elevation", "section") if k in views]
        if vs:
            half = (draw_h - 4) / 2
            exts = [ext(vert[k]["bounds"]) for k in vs]
            vsc = max(_fit(e[0] + 2500, e[1] + 800, box[2], half - 14, content["plan_scale"]) for e in exts)
            pages_views.append([(k, (0.0, (half + 4) * (1 - i), box[2], half), vsc) for i, k in enumerate(vs)])
    else:
        lay = sheet_layout(draw_w - 4, draw_h, plan_ext, site_ext if plot else None, ext(vert["elevation"]["bounds"]),
                           ext(vert["section"]["bounds"]), content["plan_scale"], content["site_scale"])
        pages_views.append([(k, lay[k]["box"], lay[k]["scale"]) for k in ("elevation", "section", "plan", "site") if k in lay and k in views])
    used = {k: sc for page in pages_views for k, _b, sc in page}
    upper_sc = _fit(plan_ext[0], plan_ext[1], draw_w - 10, draw_h - 20, content["plan_scale"])
    scales = {"PLAN": used.get("plan", 100)}
    if len(floors) > 1:
        scales["UPPER FLOOR PLANS"] = upper_sc
    if "site" in used:
        scales["SITE PLAN"] = used["site"]
    if "elevation" in used:
        scales["ELEVATION AND SECTION"] = used["elevation"]
    if auto_paper and paper in BIGGER and max([v for k, v in used.items() if k != "site"] + [upper_sc]) > MIN_SCALE:
        # the house does not fit this sheet at 1:100: use the next sheet size instead of a smaller, non-compliant scale
        info = export_pdf(model, path, BIGGER[paper], auto_paper)
        info["note"] = (f"{paper} would need a scale smaller than 1:100 (KPBR 2019 Rule 6(7)); drawn on {info['sheet']} instead. "
                        + info.get("note", "")).strip()
        return info
    content = {**content, "notes": scale_note(content["notes"], scales) + vert["notes"]}

    path.parent.mkdir(parents=True, exist_ok=True)
    c = rl_canvas.Canvas(str(path), pagesize=(sw * mm, sh * mm))
    c.setTitle(model.project.name)
    c.setAuthor(model.project.designer_name or "PlanCo")
    c.setSubject(content["title"])
    total = len(pages_views) + len(floors) - 1

    def place(key, box, sc):
        title, center, draw_fn = views[key]
        bx, by, bw, bh = box
        _clip(c, ox + bx, oy + by + 12, bw, bh - 12)
        draw_fn(Sheet(c, sw, sh, sc, center, (ox + bx + bw / 2, oy + by + 12 + (bh - 12) / 2)))
        c.restoreState()
        _text(c, (ox + bx + bw / 2) * mm, (oy + by + 6) * mm, title, 9, True)
        _text(c, (ox + bx + bw / 2) * mm, (oy + by + 2) * mm, f"SCALE 1:{sc}", 6.5)
        if key == "site":
            _service_legend(c, (ox + bx + 3) * mm, (oy + by + 16) * mm, derived["site"].get("service_lines", []))
            _north(c, (ox + bx + bw - 10) * mm, (oy + by + bh - 12) * mm, model.plot.north_angle_deg)
            if model.plot.wind_from:
                _wind(c, (ox + bx + bw - 10) * mm, (oy + by + bh - 34) * mm, model.plot.north_angle_deg, model.plot.wind_from)

    no = 0
    for page in pages_views:
        no += 1
        for key, box, sc in page:
            place(key, box, sc)
        _permit_column(c, content, sw, sh, no, total, name)
        c.showPage()
    # upper floors
    cy_paper = MARGIN + 26 + (draw_h - 20) / 2
    for fd in floors[1:]:
        no += 1
        _clip(c, MARGIN + 2, MARGIN + 22, draw_w - 4, draw_h - 12)
        _draw_floor(c, Sheet(c, sw, sh, upper_sc, plan_center, (MARGIN + draw_w / 2, cy_paper)), model, derived, fd, show_plot=False)
        c.restoreState()
        _text(c, (MARGIN + draw_w / 2) * mm, (MARGIN + 16) * mm, f"{fd['name'].upper()} PLAN", 10, True)
        _text(c, (MARGIN + draw_w / 2) * mm, (MARGIN + 11) * mm, f"SCALE 1:{upper_sc}", 7)
        _permit_column(c, content, sw, sh, no, total, name)
        c.showPage()
    c.setPageSize((420 * mm, 297 * mm))  # the review report is always A3 (not part of the submission drawing)
    _schedules_page(c, model, derived, 420, 297, total + 1, total + 1)
    c.showPage()
    c.save()
    return {"path": str(path), "pages": total + 1, "sheet": name, "scale": f"1:{used.get('plan', 100)}",
            "site_scale": f"1:{used.get('site', content['site_scale'])}", "drawing_sheets": total}
