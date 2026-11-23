"""A small SVG picture of a project's ground-floor plan (plot outline and walls), for the list of plans."""
from __future__ import annotations

from app.geometry.derive import derive_model
from app.model.schema import BuildingModel


def plan_svg(model: BuildingModel, w: int = 320, h: int = 200) -> str:
    d = derive_model(model)
    plot = d["plot"]["boundary"] or []
    walls = d["floors"][0]["wall_rings"] if d["floors"] else []
    pts = list(plot) + [p for rings in walls for ring in rings for p in ring]
    if not pts:
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><rect width="{w}" height="{h}" fill="#f3f0ea"/>'
                f'<text x="{w / 2}" y="{h / 2}" text-anchor="middle" font-family="sans-serif" font-size="13" fill="#665f58">No plan yet</text></svg>')
    x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
    x1, y1 = max(p[0] for p in pts), max(p[1] for p in pts)
    pad = 10
    s = min((w - 2 * pad) / max(x1 - x0, 1), (h - 2 * pad) / max(y1 - y0, 1))
    ox, oy = (w - (x1 - x0) * s) / 2, (h - (y1 - y0) * s) / 2

    def path(ring):  # SVG y grows downwards
        return "M" + " L".join(f"{ox + (x - x0) * s:.1f},{h - oy - (y - y0) * s:.1f}" for x, y in ring) + " Z"
    body = "".join(f'<path d="{" ".join(path(r) for r in rings)}" fill="#1f1d1b" fill-rule="evenodd"/>' for rings in walls)
    plot_svg = f'<path d="{path(plot)}" fill="none" stroke="#c0392b" stroke-width="1"/>' if len(plot) >= 3 else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<rect width="{w}" height="{h}" fill="#f3f0ea"/>{plot_svg}{body}</svg>')
