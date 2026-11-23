"""Conceptual exterior/interior image requests built from the actual model.

No image-generation service is configured in this application. The prompt is
built from real geometry (storeys, footprint, roof form, openings per facade)
so it can be used with an external service; results from such services are
conceptual visualisations, never engineering drawings.
"""
from __future__ import annotations

import os

from app.geometry.derive import derive_model
from app.model.schema import BuildingModel

STYLES = {
    "modern_kerala": "modern Kerala house, white and grey walls, wood accents, large windows",
    "traditional_kerala": "traditional Kerala-style house (nalukettu influence), sloping tiled roof, wooden pillars and verandah",
    "contemporary_minimal": "contemporary minimalist house, clean lines, smooth plaster, neutral palette",
    "flat_roof": "flat-roof house with parapet, simple plastered facade",
    "sloped_roof": "sloped-roof house with clay tile roof and deep eaves",
    "budget": "budget-conscious residential design, simple materials, painted plaster",
}


def facade_summary(model: BuildingModel, derived: dict) -> dict:
    fd = derived["floors"][0]
    per_side: dict[str, dict[str, int]] = {}
    for o in fd["openings"]:
        if o.get("other_room") is None and o.get("start") and o.get("inward"):
            nx, ny = o["inward"]
            side = "S" if ny > 0.5 else "N" if ny < -0.5 else "W" if nx > 0.5 else "E"
            per_side.setdefault(side, {}).setdefault(o["kind"], 0)
            per_side[side][o["kind"]] += 1
    outer = fd["_shapes"]["outer"]
    w = h = 0.0
    if outer is not None and not outer.is_empty:
        x0, y0, x1, y1 = outer.bounds
        w, h = x1 - x0, y1 - y0
    return {"storeys": len(model.building.floors), "footprint_m": [round(w / 1000, 1), round(h / 1000, 1)],
            "roof": model.building.roof.kind, "openings_by_side": per_side, "road_side": model.plot.road_side}


def build_prompt(model: BuildingModel, style: str, materials: str = "", view: str = "exterior") -> dict:
    d = derive_model(model)
    f = facade_summary(model, d)
    front = f["road_side"] or "S"
    front_open = f["openings_by_side"].get(front, {})
    style_txt = STYLES.get(style, STYLES["modern_kerala"])
    parts = [
        f"Conceptual {view} visualisation of a {f['storeys']}-storey single-family house, {style_txt}.",
        f"Footprint about {f['footprint_m'][0]} m by {f['footprint_m'][1]} m; {f['roof']} roof.",
        f"Front facade (facing the road) has {front_open.get('door', 0)} door(s) and {front_open.get('window', 0)} window(s).",
    ]
    if any(r.type.value == "sitout" for fl in model.building.floors for r in fl.rooms):
        parts.append("Covered sit-out at the entrance.")
    if materials:
        parts.append(f"Materials and colours: {materials}.")
    parts.append("Eye-level view, daylight. This is an artistic concept, not a construction drawing.")
    provider = os.environ.get("KBP_IMAGE_PROVIDER", "")
    return {"prompt": " ".join(parts), "constraints": f, "style": style,
            "available": False,
            "reason": ("No image-generation service is configured in this application"
                       + (f" (KBP_IMAGE_PROVIDER='{provider}' is not a supported provider)" if provider else "")
                       + ". The interactive 3D model is generated from the actual drawing; this prompt can be used with an "
                         "external image tool. Any such image is a conceptual visualisation only."),
            "label": "CONCEPTUAL VISUALISATION - NOT AN ENGINEERING DRAWING"}
