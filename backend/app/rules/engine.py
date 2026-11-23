"""Preliminary rule checks.

Statuses: pass | fail | needs_info | requires_review | not_implemented.
A rule whose configuration is not verified never yields pass/fail: the
computed comparison is reported as ``indicative`` with status
``requires_review``. Nothing here certifies compliance.
"""
from __future__ import annotations

from typing import Optional

from app.jurisdictions import load_ruleset as _load_pack_ruleset, resolve_ruleset
from app.geometry.derive import VERANDAH_MAX
from app.model.schema import BuildingModel, RoomType


def load_ruleset(ruleset_id: str = "kpbr-2019-a1", jurisdiction: str = "IN-KL") -> dict:
    return _load_pack_ruleset(ruleset_id, jurisdiction)


def _result(rule: dict, status: str, message: str, measured=None, required=None) -> dict:
    verified = rule["verification"]["status"] == "verified"
    indicative = None
    if status in ("pass", "fail") and not verified:
        indicative, status = status, "requires_review"
        vs = rule["verification"]["status"]
        clause = rule["source"].get("clause", "")
        message = (f"Value matches the official text ({clause}); amendments after 2019 and site conditions need professional "
                   f"confirmation: {message}") if vs == "source_checked" else (
                   f"Drafting check, not a building-rule value: {message}") if vs == "drafting_default" else f"Draft rule (unverified): {message}"
    return {
        "rule_id": rule["id"], "title": rule["title"], "category": rule["category"], "status": status,
        "indicative": indicative, "message": message, "measured": measured, "required": required,
        "source": rule["source"], "effective_date": rule["effective_date"],
        "verification": rule["verification"], "verified": verified,
    }


def building_height_m(model: BuildingModel) -> float:
    storeys = sum(f.floor_height for f in model.building.floors)
    return (model.building.plinth_height + storeys + 1000.0) / 1000.0


def _applicable(rule: dict, model: BuildingModel) -> Optional[str]:
    app = rule.get("applicability", {})
    if model.building.occupancy_group not in app.get("occupancy", [model.building.occupancy_group]):
        return f"Not applicable to occupancy {model.building.occupancy_group}."
    return None


def evaluate_rules(model: BuildingModel, derived: dict, ruleset: Optional[dict] = None) -> dict:
    """Evaluate the rule set selected by the plot's jurisdiction and local body
    type (or an explicitly supplied rule set)."""
    if not model.project.rule_checks and ruleset is None:
        return {"ruleset_id": None, "version": "-", "notes": "Rule checks are switched off for this project.", "results": [], "counts": {},
                "off": True, "compliance_claim": "None. Rule checks are switched off; the drawings are the same either way."}
    if ruleset is None:
        ruleset, reason = resolve_ruleset(model.plot.jurisdiction, model.plot.local_body_type)
        if ruleset is None:
            res = {"rule_id": None, "title": "Applicable rule set", "category": "jurisdiction", "status": "needs_info",
                   "indicative": None, "message": reason, "source": None, "verified": False}
            return {"ruleset_id": None, "version": "-", "notes": reason, "results": [res], "counts": {"needs_info": 1},
                    "compliance_claim": "None. No rule set could be selected, so no rules were checked."}
    rs = ruleset
    results = []
    measured = derived["plot"].get("setbacks_measured", {}).get("relative", {})
    average = derived["plot"].get("setbacks_measured", {}).get("average", {})
    plot_area = derived["plot"]["area"]
    builtup = derived["totals"].get("builtup", 0.0)

    def category_limit(p: dict, key: str) -> tuple[float, str]:
        """Panchayats: Category I and II have their own limits; until the category is recorded, the stricter one."""
        if "category_ii" not in p:
            return p[key], ""
        cat = model.plot.panchayat_category
        if cat == "I":
            return p[key], " (Category I panchayat)"
        return p["category_ii"], " (Category II panchayat)" if cat == "II" else " (panchayat category not recorded: the stricter Category II value)"

    def yard_values(p: dict) -> tuple[dict, str]:
        """The rule's values, or its small-plot values when the plot and the house are small enough."""
        sp = p.get("small_plot")
        if sp and plot_area and plot_area / 1e6 <= sp["max_plot_m2"] + 1e-6 and builtup / 1e6 <= sp["max_builtup_m2"] + 1e-6:
            return sp, " (small-plot values)"
        return p, ""
    for rule in rs["rules"]:
        reason = _applicable(rule, model)
        if reason:
            continue
        p = rule["params"]
        chk = rule["check"]
        max_h = rule.get("applicability", {}).get("max_height_m")
        if max_h and building_height_m(model) > max_h and chk != "max_height":
            results.append(_result(rule, "requires_review", f"Estimated building height {building_height_m(model):.1f} m exceeds the {max_h} m range this rule configuration covers."))
            continue

        if chk == "min_setback":
            if model.plot.road_side is None:
                results.append(_result(rule, "needs_info", "Road-facing side is not specified, so front/rear yards cannot be identified."))
                continue
            v = measured.get(p["side"])
            if v is None:
                results.append(_result(rule, "needs_info", "Building footprint or plot boundary missing."))
                continue
            q, which = yard_values(p)
            ok = v / 1000 + 1e-6 >= q["min_m"]
            msg = f"{p['side'].title()} yard{which}: nearest {v / 1000:.2f} m (minimum {q['min_m']:.2f} m)"
            a = average.get(p["side"])
            if q.get("avg_m") is not None and a is not None:
                ok = ok and a / 1000 + 1e-6 >= q["avg_m"]
                msg += f", average {a / 1000:.2f} m (average {q['avg_m']:.2f} m)"
            results.append(_result(rule, "pass" if ok else "fail", msg + ".", round(v / 1000, 3), q["min_m"]))
        elif chk == "min_side_pair":
            if model.plot.road_side is None:
                results.append(_result(rule, "needs_info", "Road-facing side is not specified, so side yards cannot be identified."))
                continue
            sides = [measured.get("left"), measured.get("right")]
            if None in sides:
                results.append(_result(rule, "needs_info", "Building footprint or plot boundary missing."))
                continue
            v = max(sides) if p["which"] == "larger" else min(sides)
            q, which = yard_values(p)
            ok = v / 1000 + 1e-6 >= q["min_m"]
            results.append(_result(rule, "pass" if ok else "fail",
                                   f"{p['which'].title()} side yard{which} measured {v / 1000:.2f} m; minimum {q['min_m']:.2f} m.",
                                   round(v / 1000, 3), q["min_m"]))
        elif chk == "service_distance":
            dist = derived["site"].get("services", {})
            if p.get("to") == "boundary":
                v = dist.get("boundary_m", {}).get(p["from"])
                if v is None:
                    continue  # no such item drawn
                results.append(_result(rule, "pass" if v + 1e-6 >= p["min_m"] else "fail",
                                       f"{p['from'].replace('_', ' ').title()} is {v:.2f} m from the plot boundary; draft minimum {p['min_m']:.2f} m.",
                                       v, p["min_m"]))
                continue
            pairs = [d for d in dist.get("distances", []) if d["from"] == p["from"] and d["to"] in p["to"]]
            if not pairs:
                continue  # nothing to check unless both items are drawn
            v = min(d["m"] for d in pairs)
            names = " / ".join(t.replace("_", " ") for t in p["to"])
            results.append(_result(rule, "pass" if v + 1e-6 >= p["min_m"] else "fail",
                                   f"{p['from'].replace('_', ' ').title()} is {v:.2f} m from the nearest {names}; draft minimum {p['min_m']:.2f} m.",
                                   v, p["min_m"]))
        elif chk == "max_coverage":
            ratio = derived["totals"].get("coverage_ratio")
            if not ratio:
                results.append(_result(rule, "needs_info", "Plot area or building footprint missing."))
                continue
            limit, which = category_limit(p, "max_ratio")
            ok = ratio <= limit + 1e-9
            results.append(_result(rule, "pass" if ok else "fail",
                                   f"Ground coverage {ratio * 100:.1f}% ({derived['totals']['ground_coverage'] / 1e6:.1f} m² of {plot_area / 1e6:.1f} m²); maximum {limit * 100:.0f}%{which}.",
                                   round(ratio, 4), limit))
        elif chk == "max_far":
            far = derived["totals"].get("far")
            if p.get("max_far") is None:
                msg = (f"Computed FAR {far:.2f}. " if far else "") + \
                    "Permissible FAR is not configured for this local body; enter it after verifying the applicable table."
                results.append(_result(rule, "needs_info", msg, round(far, 3) if far else None))
                continue
            limit, which = category_limit(p, "max_far")
            ok = far is not None and far <= limit
            results.append(_result(rule, "pass" if ok else "fail", f"FAR {far:.2f}; maximum {limit}{which}.", far, limit))
        elif chk == "max_height":
            h = building_height_m(model)
            ok = h <= p["max_m"]
            results.append(_result(rule, "pass" if ok else "fail",
                                   f"Estimated height {h:.2f} m (plinth + storeys + 1.0 m parapet allowance); draft limit for this configuration {p['max_m']:.1f} m.",
                                   round(h, 2), p["max_m"]))
        elif chk == "habitable_room_size":
            bad, checked = [], 0
            for fd in derived["floors"]:
                for r in fd["rooms"]:
                    if not r.get("valid") or r["type"] not in p["room_types"]:
                        continue
                    checked += 1
                    a, w = r["clear_area"] / 1e6, min(r["clear_width"], r["clear_depth"]) / 1000
                    if a < p["min_area_m2"] or w < p["min_width_m"]:
                        bad.append(f"{r['name']} ({a:.2f} m², {w:.2f} m wide)")
            if not checked:
                results.append(_result(rule, "needs_info", "No habitable rooms drawn."))
                continue
            results.append(_result(rule, "fail" if bad else "pass",
                                   (f"Below draft minimum {p['min_area_m2']} m² / {p['min_width_m']} m: " + "; ".join(bad)) if bad
                                   else f"All {checked} habitable rooms meet the draft {p['min_area_m2']} m² / {p['min_width_m']} m minimum."))
        elif chk == "ventilation_ratio":
            bad, checked = [], 0
            for fd in derived["floors"]:
                ext_open: dict[str, float] = {}
                walls = {w["id"]: w for w in fd["walls"]}
                # KPBR 2019 Rule 41(3): a window onto a verandah up to 3 m wide counts as open to the external air
                verandahs = {r["id"] for r in fd["rooms"] if r["type"] == "sitout" and min(r["clear_width"], r["clear_depth"]) <= VERANDAH_MAX}
                for o in fd["openings"]:
                    if o["kind"] in ("window", "ventilator") and o.get("valid") and (
                            walls.get(o.get("host_wall"), {}).get("kind") == "exterior" or o.get("other_room") in verandahs):
                        ext_open[o["room_id"]] = ext_open.get(o["room_id"], 0) + o["width"] * o["height"]
                for r in fd["rooms"]:
                    if not r.get("valid") or r["type"] not in p["room_types"]:
                        continue
                    checked += 1
                    ratio = ext_open.get(r["id"], 0) / max(r["clear_area"], 1)
                    if ratio < p["min_ratio"]:
                        bad.append(f"{r['name']} ({ratio * 100:.1f}%)")
            if not checked:
                results.append(_result(rule, "needs_info", "No rooms to check."))
                continue
            results.append(_result(rule, "fail" if bad else "pass",
                                   (f"Exterior opening area below draft {p['min_ratio'] * 100:.0f}% of floor area: " + "; ".join(bad)) if bad
                                   else f"All {checked} rooms checked have exterior openings ≥ {p['min_ratio'] * 100:.0f}% of floor area."))
        elif chk == "parking":
            has_porch = any(r.type == RoomType.car_porch for f in model.building.floors for r in f.rooms)
            results.append(_result(rule, "needs_info",
                                   ("A car porch is drawn. " if has_porch else "No parking is drawn. ") +
                                   "The parking requirement for this floor area is not configured; confirm it from the applicable rules."))
        elif chk == "parking_bay":  # size of each parking space that is provided
            bays = [r for fd in derived["floors"][:1] for r in fd["rooms"] if r.get("valid") and r["type"] == "car_porch"]
            if not bays:
                continue
            bad = []
            for r in bays:
                a, L = r["clear_area"] / 1e6, max(r["clear_width"], r["clear_depth"]) / 1000
                if a + 1e-6 < p["min_area_m2"] or L + 1e-6 < p["min_length_m"]:
                    bad.append(f"{r['name']} {a:.1f} m², {L:.2f} m long")
            results.append(_result(rule, "fail" if bad else "pass",
                                   ("Parking space smaller than " if bad else "Parking space at least ") +
                                   f"{p['min_area_m2']:.0f} m² and {p['min_length_m']} m long" + (": " + "; ".join(bad) if bad else ".")))
        elif chk == "access":
            missing = []
            if model.plot.road_side is None:
                missing.append("road-facing side")
            if model.plot.road_width_m is None:
                missing.append("road / access width")
            if missing:
                results.append(_result(rule, "needs_info", "Missing: " + ", ".join(missing) + "."))
            else:
                results.append(_result(rule, "requires_review",
                                       f"Road on {model.plot.road_side} side, width {model.plot.road_width_m} m recorded. Street-category distances are not modelled."))
        else:
            results.append(_result(rule, "not_implemented", f"Check type '{chk}' has no implementation."))

    for text in rs.get("not_implemented", []):
        results.append({"rule_id": None, "title": text, "category": "not_implemented", "status": "not_implemented",
                        "indicative": None, "message": "Not checked by this tool.", "source": None, "verified": False})
    counts: dict[str, int] = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"ruleset_id": rs["ruleset_id"], "title": rs.get("title", rs["ruleset_id"]), "version": rs["version"], "notes": rs["notes"],
            "results": results, "counts": counts,
            "compliance_claim": "None. These are preliminary checks against draft, unverified rule configuration and do not establish compliance."}
