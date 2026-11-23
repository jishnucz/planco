"""Deterministic detection of missing and conflicting project information.

The AI assistant may rephrase these, but this list is the authority on what is
missing; the LLM never decides it alone.
"""
from __future__ import annotations

from shapely.geometry import Polygon

from app.geometry import core
from app.jurisdictions import get_pack
from app.model.schema import BuildingModel


def check_completeness(model: BuildingModel) -> dict:
    missing: list[dict] = []
    conflicts: list[dict] = []
    p, rq = model.plot, model.requirements

    def ask(field: str, question: str, blocking: bool = False):
        missing.append({"field": field, "question": question, "blocking": blocking})

    xy = core.to_xy(p.boundary)
    plot_area = 0.0
    if len(xy) < 3:
        ask("plot.boundary", "What are the plot dimensions (or boundary coordinates)?", True)
    else:
        poly = Polygon(xy)
        if not poly.is_valid:
            conflicts.append({"field": "plot.boundary", "message": "The plot boundary polygon is self-intersecting."})
        plot_area = poly.area
        if not core.is_axis_rect(core.normalize_ccw(xy)):
            ask("plot.boundary", "The plot is not an axis-aligned rectangle; automatic layout generation needs a rectangular plot (you can still draw rooms manually). Is a survey sketch with all boundary measurements available?")
        if p.stated_area_m2:
            diff = abs(plot_area / 1e6 - p.stated_area_m2) / p.stated_area_m2
            if diff > 0.02:
                conflicts.append({"field": "plot.stated_area_m2",
                                  "message": f"Stated plot area {p.stated_area_m2:.1f} m² differs from the boundary geometry ({plot_area / 1e6:.1f} m²) by {diff * 100:.1f}%. Confirm the measurements; a stated area does not establish the plot shape."})
    if p.road_side is None:
        ask("plot.road_side", "Which side of the plot faces the road (N / S / E / W on the drawing)?", True)
    if p.road_width_m is None:
        ask("plot.road_width_m", "What is the width of the access road, and is it a public road, private road or highway?")
    pack = get_pack(p.jurisdiction)
    if pack is None:
        conflicts.append({"field": "plot.jurisdiction", "message": f"Jurisdiction '{p.jurisdiction}' is not supported."})
    elif pack.local_body(p.local_body_type) is None:
        ask("plot.local_body_type", f"Which type of local body is the plot under ({', '.join(lb.label for lb in pack.local_bodies)})? This selects the applicable building rules.")
    if not p.local_body_name:
        ask("plot.local_body_name", "What is the name of the local body (e.g. the Grama Panchayat)?")
    if not (p.village and p.district):
        ask("plot.village", "Which village, taluk and district is the plot in (needed for the drawing title)?")
    if not model.project.applicant_name:
        ask("project.applicant_name", "Who is the applicant (name and address for the title block)?")
    sb = p.setbacks
    unknown = [k for k in ("front", "rear", "left", "right") if getattr(sb, k) is None]
    if unknown:
        ask("plot.setbacks", f"Setbacks not provided for: {', '.join(unknown)}. Provide verified values, or the generator will use provisional values marked as assumptions.")
    elif not sb.verified:
        ask("plot.setbacks.verified", "Have the entered setbacks been verified against the applicable rules and any road-widening line?")
    if not p.survey_number:
        ask("plot.survey_number", "What is the survey / re-survey number and village (needed on permit drawings)?")

    if rq.attached_baths > rq.bedrooms:
        conflicts.append({"field": "requirements.attached_baths", "message": f"{rq.attached_baths} attached baths for {rq.bedrooms} bedrooms."})
    if rq.floors > 1 and not rq.staircase:
        conflicts.append({"field": "requirements.staircase", "message": "More than one floor requested but no staircase; a staircase will be included."})
    if rq.floors > 1:
        ask("requirements.floors", "Multi-storey generation drafts the ground floor; upper floors start as a copy to revise. Which rooms go on the upper floor?")
    if rq.target_builtup_m2 and plot_area:
        if rq.target_builtup_m2 * 1e6 / max(rq.floors, 1) > plot_area:
            conflicts.append({"field": "requirements.target_builtup_m2",
                              "message": f"Target built-up area {rq.target_builtup_m2:.0f} m² over {rq.floors} floor(s) exceeds the plot area per floor."})
    if rq.target_builtup_m2 is None:
        ask("requirements.target_builtup_m2", "Is there a target built-up area? Without one, rooms use drafting-default sizes.")
    if rq.budget_inr is not None:
        missing.append({"field": "requirements.budget_inr", "question": "Budget is recorded for reference only; the tool does not estimate cost.", "blocking": False})
    width = None
    if len(xy) >= 3:
        minx, miny, maxx, maxy = core.bbox(xy)
        width = (maxx - minx) if p.road_side in ("S", "N") else (maxy - miny)
    for r in rq.room_requests:
        if r.clear_width and width and r.clear_width > width:
            conflicts.append({"field": "requirements.room_requests", "message": f"{r.name or r.type.value} width {r.clear_width:.0f} mm exceeds the plot frontage."})
    return {"missing": missing, "conflicts": conflicts,
            "blocking": [m for m in missing if m["blocking"]],
            "ready_to_generate": not any(m["blocking"] for m in missing) and not any(
                c["field"] == "plot.boundary" for c in conflicts)}
