"""Content of the permit-style sheet (title, applicant, schedules, area table),
shared by the PDF and DXF exporters. Conventions come from the jurisdiction pack."""
from __future__ import annotations

import textwrap

from app.jurisdictions import drawing_title, get_pack
from app.model.schema import BuildingModel


def wrap(text: str, width: int) -> list[str]:
    out = []
    for para in text.split("\n"):
        out += textwrap.wrap(para, width) or [""]
    return out


def joinery_rows(derived: dict) -> list[tuple[str, str, str, int]]:
    """(mark, type, 'W x H' in metres, count) across all floors."""
    names = {"door": "DOOR", "window": "GLAZED WINDOW", "ventilator": "VENTILATOR"}
    groups: dict[str, list] = {}
    for fd in derived["floors"]:
        for o in fd["openings"]:
            if o["kind"] == "opening":
                continue
            g = groups.setdefault(o["tag"], [names[o["kind"]], f"{o['width'] / 1000:.2f} x {o['height'] / 1000:.2f}", 0])
            g[2] += 1
    order = {"D": 0, "W": 1, "V": 2}
    return [(k, v[0], v[1], v[2]) for k, v in sorted(groups.items(), key=lambda kv: (order.get(kv[0][0], 9), len(kv[0]), kv[0]))]


def area_rows(model: BuildingModel, derived: dict) -> list[tuple[str, str, str]]:
    roof = f" ({model.building.roof_type.upper()})" if model.building.roof_type else ""
    rows = []
    for f, fd in zip(model.building.floors, derived["floors"]):
        a = fd["areas"]
        rows.append((f"{f.name.upper()}{roof if f.level == len(model.building.floors) - 1 else ''}",
                     f"{a['total_builtup'] / 1e6:.2f} Sqm", f"{a['total_builtup'] / 1e6:.2f} Sqm"))
    return rows


def declutter(texts: list[dict]) -> list[dict]:
    """Room names on an elevation / section (centred, model units) placed so none is printed over another: a name that
    would overlap moves down a line, and is left out if it still overlaps (the plan names every room anyway)."""
    placed: list[tuple[float, float, float, float]] = []
    out = []
    for t in texts:
        w, h = len(t["text"]) * t["size"] * 0.62, t["size"] * 1.5
        for dz in (0.0, -h, h):
            x, z = t["at"][0], t["at"][1] + dz
            box = (x - w / 2, z - h / 2, x + w / 2, z + h / 2)
            if not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in placed):
                placed.append(box)
                out.append({**t, "at": (x, z)})
                break
    return out


SPEC_ITEMS = [("foundation", "FOUNDATION"), ("plinth", "PLINTH / BASEMENT"), ("walls", "WALLS"), ("roof", "ROOF"),
              ("flooring", "FLOORING"), ("joinery", "DOORS AND WINDOWS")]


def specification_rows(model: BuildingModel) -> list[tuple[str, str]]:
    """The construction specification as entered; anything not entered is left for the engineer, never assumed."""
    spec = model.project.specification or {}
    return [(label, (spec.get(k) or "").strip().upper() or "TO BE FILLED IN BY THE ENGINEER") for k, label in SPEC_ITEMS]


def keyplan(model: BuildingModel) -> dict | None:
    """What the app knows for the key plan: the plot, its road, north, the place and the map point if entered. Landmarks
    within 30 m are not known to the app: the sheet leaves a line for the engineer to write them."""
    p = model.plot
    if len(p.boundary) < 3:
        return None
    road = next((r for r in p.roads if r.primary), p.roads[0] if p.roads else None)
    width = (road.width / 1000 if road and road.width else None) or p.road_width_m
    place = ", ".join(x for x in (p.village and f"{p.village} VILLAGE", p.local_body_name, p.district) if x).upper()
    loc = p.location
    return {"plot": [(q.x, q.y) for q in p.boundary], "road_side": (road.side if road else p.road_side) or "S",
            "road": f"{(road.name if road and road.name and road.name.lower() != 'road' else 'ROAD').upper()}"
                    + (f" {width:.2f} M WIDE" if width else ""),
            "place": place, "coords": f"{loc.lat:.6f}, {loc.lng:.6f}" if loc and loc.lat is not None and loc.lng is not None else ""}


def sheet_content(model: BuildingModel, derived: dict) -> dict:
    pack = get_pack(model.plot.jurisdiction) or get_pack("IN-KL")
    t = derived["totals"]
    plot_area = derived["plot"]["area"]
    summary = [f"PLOT EXTENT : {plot_area / 1e6:.2f} Sqm"]
    if t.get("far") is not None:
        summary.append(f"F.A.R. / F.S.I. : {t['far']:.2f}")
    if t.get("coverage_ratio") is not None:
        summary.append(f"COVERAGE : {t['coverage_ratio'] * 100:.2f} %")
    from app.rules.engine import building_height_m
    summary.append(f"NO. OF FLOORS : {len(model.building.floors)}")
    summary.append(f"HEIGHT OF BUILDING : {building_height_m(model):.2f} m (APPROX., FROM GROUND, INCL. PARAPET)")
    kinds = {s.kind for s in model.plot.services}
    # KPBR 2019 rule 76 as amended by G.O.(P) No.54/2025/LSGD: groundwater recharge for every new building; a storage tank of
    # at least 25 litres per sq m of covered area (group A1) only above 300 sq m built-up
    summary.append("RAINWATER RECHARGE PIT : " + ("SHOWN ON SITE PLAN" if "rainwater_pit" in kinds else "TO BE PROVIDED (KPBR RULE 76)"))
    if t["builtup"] / 1e6 > 300:
        covered = t["ground_coverage"] / 1e6
        summary.append(f"RAINWATER STORAGE TANK : MIN. {covered * 25:,.0f} LITRES (25 L/SQ.M x {covered:.2f} SQ.M COVERED AREA)")
    p = model.plot
    summary.append(f"NEAREST BUILDING NO. : {p.nearest_building_no.upper() or '(FILL IN)'}")
    summary.append(f"NEAREST ELECTRIC POST NO. : {p.electric_post_no.upper() or '(FILL IN)'}")
    if not p.wind_from:
        summary.append("PREDOMINANT WIND : TO BE MARKED ON THE SITE PLAN")
    applicant = [model.project.applicant_name.upper()] + [ln.upper() for ln in model.project.applicant_address.split("\n") if ln.strip()]
    reviewed = model.review.get("professional")
    final = bool(reviewed and reviewed.status == "resolved")
    notes = list(pack.drawing.get("notes", []))
    if model.project.display_units == "ft-in":
        notes = [n.replace("ALL DIMENSIONS ARE IN METRES", "ALL DIMENSIONS ARE IN FEET AND INCHES") for n in notes]
    if not final:
        notes.append("DRAFT: TO BE CHECKED AND SIGNED BY THE ENGINEER / LICENSEE BEFORE SUBMISSION.")
    if model.project.is_sample_data:
        notes.append("SAMPLE DATA - FICTITIOUS PROJECT.")
    cert = pack.drawing.get("certificate")
    if cert:  # recorded on the drawings, signed by the engineer (KPBR / KMBR 2019 rule 6(3), Appendix J1)
        lb = next((x for x in pack.local_bodies if x.id == model.plot.local_body_type), None)
        rules = {"kpbr-2019-a1": "KERALA PANCHAYAT BUILDING RULES, 2019", "kmbr-2019-a1": "KERALA MUNICIPALITY BUILDING RULES, 2019"}
        notes.append(cert.replace("{rules}", rules.get(lb.ruleset if lb else "", "KERALA PANCHAYAT / MUNICIPALITY BUILDING RULES, 2019")))
    return {
        "title": drawing_title(model),
        "applicant": [x for x in applicant if x],
        "joinery": joinery_rows(derived),
        "areas": area_rows(model, derived),
        "summary": summary,
        "notes": notes,
        "specification": specification_rows(model),
        "keyplan": keyplan(model),
        "signatures": pack.drawing.get("signatures", ["SIGNATURE OF APPLICANT", "SIGNATURE OF ENGINEER"]),
        "signature_names": [model.project.applicant_name.upper(),
                            " ".join(x for x in (model.project.designer_name.upper(),
                                                 f"REG. / LIC. NO. {model.project.designer_registration.upper()}"
                                                 if model.project.designer_registration else "") if x)],
        "plan_scale": pack.drawing.get("plan_scale", 100),
        "site_scale": pack.drawing.get("site_scale", 200),
        "final": final,
    }


STD_SCALES = [50, 75, 100, 125, 150, 200, 250, 300, 400, 500]


def _fit(w: float, h: float, box_w: float, box_h: float, preferred: int) -> int:
    for sc in [preferred] + [x for x in STD_SCALES if x > preferred]:
        if w / sc <= box_w and h / sc <= box_h:
            return sc
    return STD_SCALES[-1]


def sheet_layout(draw_w: float, draw_h: float, plan_ext, site_ext, elev_ext, sect_ext, plan_scale=100, site_scale=200) -> dict:
    """Arrange elevation + section (top row) and plan + site plan (bottom row) on the drawing area of a sheet.
    Extents are model mm (w, h); boxes are paper mm (x0, y0, w, h) from the drawing area's bottom-left. Labels
    need 14 mm under each drawing."""
    label = 14.0
    half = draw_w / 2 - 4
    top = None
    if elev_ext and sect_ext:
        # elevation and section share the top row in proportion to their widths (a long front elevation gets more)
        ew = (draw_w - 8) * max(elev_ext[0], 1) / (max(elev_ext[0], 1) + max(sect_ext[0], 1))
        v_sc = _fit(max(elev_ext[0], 1), max(elev_ext[1], sect_ext[1]), ew, draw_h * 0.36 - label, plan_scale)
        v_sc = max(v_sc, _fit(sect_ext[0], sect_ext[1], draw_w - 8 - ew, draw_h * 0.36 - label, plan_scale))
        top_h = max(elev_ext[1], sect_ext[1]) / v_sc + label
        top = (v_sc, top_h)
    top_h = top[1] if top else 0.0
    bottom_h = draw_h - top_h - 4
    # the plan gets half the width, or more when it needs it and the site plan (if any) still fits beside it at its scale
    plan_w = half
    if plan_ext[0] / plan_scale > half:
        site_w = site_ext[0] / site_scale if site_ext else -8.0
        plan_w = max(half, min(plan_ext[0] / plan_scale + 1, draw_w - 8 - site_w))
    site_w = draw_w - plan_w - 8
    p_sc = _fit(plan_ext[0], plan_ext[1], plan_w, bottom_h - label, plan_scale)
    out = {"plan": {"scale": p_sc, "box": (0.0, 0.0, plan_w, bottom_h)}}
    if site_ext:
        out["site"] = {"scale": _fit(site_ext[0], site_ext[1], site_w, bottom_h - label, site_scale), "box": (plan_w + 8, 0.0, site_w, bottom_h)}
    if top:
        out["elevation"] = {"scale": top[0], "box": (0.0, bottom_h + 4, ew, top_h)}
        out["section"] = {"scale": top[0], "box": (ew + 8, bottom_h + 4, draw_w - 8 - ew, top_h)}
    return out
