"""Assistant orchestration: plan -> compile -> preview. Never saves anything;
the client applies previewed operations only after the user approves them."""
from __future__ import annotations

import copy

from app.ai.plan import AIPlan, GenerateRequest, compile_plan, model_context, preview_plan
from app.ai.providers import Provider
from app.geometry.generator import generate_with_fallback
from app.geometry.derive import derive_model, strip_private
from app.geometry.validate import validate_model
from app.jurisdictions import get_pack
from app.model.schema import BuildingModel, Point
from app.rules.completeness import check_completeness


def apply_site_updates(model: BuildingModel, upd: dict) -> BuildingModel:
    """Copy of ``model`` with spoken/typed site measurements applied."""
    m = copy.deepcopy(model)
    p = m.plot
    w, d = upd.get("plot_width_mm"), upd.get("plot_depth_mm")
    if w and d:
        # width is the frontage: along X for a road on the south or north, along Y for a road on the east or west
        if (upd.get("road_side") or p.road_side) in ("E", "W"):
            w, d = d, w
        p.boundary = [Point(x=0, y=0), Point(x=w, y=0), Point(x=w, y=d), Point(x=0, y=d)]
    for key, attr in (("road_side", "road_side"), ("road_width_m", "road_width_m"), ("local_body_name", "local_body_name"),
                      ("village", "village"), ("district", "district")):
        if upd.get(key) is not None:
            setattr(p, attr, upd[key])
    if upd.get("local_body_type"):
        pack = get_pack(p.jurisdiction)
        if pack and pack.local_body(upd["local_body_type"]):
            p.local_body_type = upd["local_body_type"]
    for side in ("front", "rear", "left", "right"):
        v = upd.get(f"{side}_setback_mm")
        if v is not None:
            setattr(p.setbacks, side, v)
    return m


EXAMPLE_PLOT = "Plot is 40 by 60 feet, road on the south"


def _earlier_requirements(history: list[dict]):
    """The most recent house description the user gave earlier in this chat (e.g. '2 bedrooms')."""
    from app.ai.offline import parse_instruction
    for h in reversed(history):
        if h.get("role") != "user":
            continue
        p = parse_instruction(h.get("content", ""))
        if p.requirement_updates and p.requirement_updates.bedrooms:
            return p.requirement_updates
    return None


def run_assistant(model: BuildingModel, message: str, history: list[dict], provider: Provider) -> dict:
    context = model_context(model)
    if hasattr(provider, "bind"):  # agent providers dry-run their proposal on the model itself
        provider.bind(model)
    try:
        plan = provider.plan(message, context, history)
    except Exception as exc:  # network / API errors surface to the user, nothing is applied
        return {"provider": provider.name, "reply": f"The AI provider failed: {type(exc).__name__}: {exc}",
                "questions": [], "operations": [], "alternatives": [], "requirement_updates": None, "conflicts": [],
                "site_updates": None, "proposed_plot": None, "history_action": None, "error": True}
    result = {"provider": provider.name, "reply": plan.reply, "questions": list(plan.questions),
              "operations": [], "alternatives": [], "requirement_updates": None, "site_updates": None,
              "proposed_plot": None, "conflicts": [], "history_action": plan.history_action}

    empty = not any(f.rooms for f in model.building.floors)
    # conversation memory: "build a 2 bedroom house" ... "plot is 40 by 60 feet" -> use both
    if plan.site_updates and not plan.requirement_updates and empty:
        earlier = _earlier_requirements(history)
        if earlier is not None:
            plan.requirement_updates = earlier
            plan.generate = plan.generate or GenerateRequest(count=3)
            result["reply"] += f" Using the house you described earlier ({earlier.bedrooms} bedrooms)."
    # a whole-house brief ("3 bedroom house ...") on an empty drawing always gets designs, even when the AI forgot to ask
    if empty and plan.requirement_updates and plan.requirement_updates.bedrooms and not plan.operations:
        plan.generate = plan.generate or GenerateRequest(count=3)
    working = model
    if plan.site_updates:
        site = {k: v for k, v in plan.site_updates.model_dump().items() if v is not None}
        if site:
            working = apply_site_updates(model, site)
            result["site_updates"] = site
            result["proposed_plot"] = working.plot.model_dump(mode="json")
    if plan.requirement_updates:
        upd = {k: v for k, v in plan.requirement_updates.model_dump().items() if v is not None}
        sizes = upd.pop("room_sizes", None)
        extra = upd.pop("extra_rooms", None) or []
        roof_kind = upd.pop("roof_kind", None)
        if roof_kind:
            working = copy.deepcopy(working)
            working.building.roof.kind = roof_kind
            result["roof_kind"] = roof_kind
        if "adjacent_pairs" in upd:
            upd["adjacent_pairs"] = [tuple(p[:2]) for p in upd["adjacent_pairs"] if len(p) >= 2]
        if upd or sizes or extra:
            working = copy.deepcopy(working)
            for k, v in upd.items():
                setattr(working.requirements, k, v)
            if sizes:
                from app.model.schema import RoomRequest, RoomType
                working.requirements.room_requests = [RoomRequest(type=RoomType(s["type"]), name=s["name"], clear_width=s["width_mm"],
                                                                  clear_depth=s["length_mm"]) for s in sizes]
                upd["room_requests"] = [r.model_dump(mode="json") for r in working.requirements.room_requests]
            if extra:  # "with a pooja room": one room of that type unless the brief already has one
                from app.model.schema import RoomRequest, RoomType
                have = {r.type.value for r in working.requirements.room_requests}
                working.requirements.room_requests = list(working.requirements.room_requests) + [
                    RoomRequest(type=RoomType(x)) for x in dict.fromkeys(extra) if x not in have]
                upd["room_requests"] = [r.model_dump(mode="json") for r in working.requirements.room_requests]
            result["requirement_updates"] = {k: (list(map(list, v)) if k == "adjacent_pairs" else v) for k, v in upd.items()}

    if plan.generate:
        comp = check_completeness(working)
        if not comp["ready_to_generate"]:
            fields = {m["field"] for m in comp["blocking"]}
            if "plot.boundary" in fields or "plot.road_side" in fields:
                result["reply"] = ("I can design that. First I need the plot: its size and which side the road is on. "
                                   f"For example: '{EXAMPLE_PLOT}'. You can also scan a paper sketch or enter the measured sides in step 1.")
                result["questions"] = [EXAMPLE_PLOT, "Plot is 12 by 18 metres, road on the east"]
                if plan.requirement_updates:
                    result["reply"] += " I will remember the rooms you asked for."
            else:
                result["questions"] += [m["question"] for m in comp["blocking"]]
        else:
            gen, fallback = generate_with_fallback(working, count=max(1, min(plan.generate.count, 5)))
            if fallback:
                result["reply"] += " " + fallback
            result["conflicts"] = gen.conflicts
            result["questions"] += gen.questions
            sb = working.plot.setbacks
            if not gen.models and any(getattr(sb, k) is None for k in ("front", "rear", "left", "right")):
                result["reply"] += (" The setbacks were assumed from KPBR 2019 Table 4 (front 3 m, rear 1.5 m, sides 1 m). If the rules allow smaller ones for "
                                    "this plot, tell me, for example 'front setback 1.8 m, rear setback 1 m, left setback 1 m, right setback 0.6 m'.")
            for alt in gen.models:
                d = derive_model(alt)
                issues = validate_model(alt, d)
                result["alternatives"].append({
                    "label": alt.generation.alternative_label, "score": alt.generation.score,
                    "conflicts": alt.generation.conflicts, "model": alt.model_dump(mode="json"),
                    "derived": strip_private(d),
                    "errors": sum(1 for i in issues if i["severity"] == "error"),
                    "warnings": sum(1 for i in issues if i["severity"] == "warning"),
                })

    if result["alternatives"]:
        result["reply"] = result["reply"].replace(" Approve to record these site details in the project.", "")
        result["reply"] += " Pick one of the designs below to continue."
    if plan.operations:
        compiled = compile_plan(model, plan)
        result["operations"] = preview_plan(model, compiled)
        if any(not o.get("ok") and "too narrow" in (o.get("message") or "") for o in result["operations"]):
            result["reply"] += (" The neighbouring rooms would become too small. To get exact sizes, design the house with them, for example "
                                "'build a 2 bedroom house with living 16 by 10 feet, kitchen 10 by 16 feet' - the layout is then made around those sizes.")
    return result
