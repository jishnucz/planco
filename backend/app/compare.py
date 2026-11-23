"""Revision comparison computed from model differences (never from images or chat)."""
from __future__ import annotations

from app.geometry.derive import derive_model, strip_private
from app.model.schema import BuildingModel
from app.quantities import compute_quantities


def _rooms(derived: dict) -> dict:
    out = {}
    for fd in derived["floors"]:
        for r in fd["rooms"]:
            if r.get("valid"):
                out[r["id"]] = {**r, "floor": fd["name"]}
    return out


def compare_models(a: BuildingModel, b: BuildingModel) -> dict:
    da, db = derive_model(a), derive_model(b)
    changes: list[dict] = []
    ra, rb = _rooms(da), _rooms(db)
    for rid in sorted(set(ra) | set(rb), key=lambda k: (rb.get(k) or ra.get(k))["name"]):
        x, y = ra.get(rid), rb.get(rid)
        if x and not y:
            changes.append({"kind": "room", "change": "removed", "name": x["name"], "before": x["label"], "floor": x["floor"]})
        elif y and not x:
            changes.append({"kind": "room", "change": "added", "name": y["name"], "after": y["label"], "floor": y["floor"]})
        else:
            resized = abs(x["clear_width"] - y["clear_width"]) > 1 or abs(x["clear_depth"] - y["clear_depth"]) > 1
            moved = x["polygon"] != y["polygon"] and not resized
            renamed = x["name"] != y["name"] or x["type"] != y["type"]
            if resized or moved or renamed:
                changes.append({"kind": "room", "change": "modified", "name": y["name"], "floor": y["floor"],
                                "before": x["label"], "after": y["label"],
                                "area_delta_m2": round((y["clear_area"] - x["clear_area"]) / 1e6, 2),
                                "detail": ", ".join(t for t, f in (("resized", resized), ("moved", moved),
                                                                   (f"renamed from {x['name']}", renamed and x["name"] != y["name"]),
                                                                   (f"type {x['type']} → {y['type']}", x["type"] != y["type"])) if f)})
    oa = {o["id"]: o for fd in da["floors"] for o in fd["openings"]}
    ob = {o["id"]: o for fd in db["floors"] for o in fd["openings"]}
    for oid in sorted(set(oa) | set(ob)):
        x, y = oa.get(oid), ob.get(oid)
        if x and not y:
            changes.append({"kind": "opening", "change": "removed", "name": f"{x['tag']} {x['kind']}"})
        elif y and not x:
            changes.append({"kind": "opening", "change": "added", "name": f"{y['tag']} {y['kind']}"})
        elif (x["width"], x["height"], x.get("start")) != (y["width"], y["height"], y.get("start")):
            changes.append({"kind": "opening", "change": "modified", "name": f"{y['tag']} {y['kind']}",
                            "before": f"{x['width']:.0f} x {x['height']:.0f}", "after": f"{y['width']:.0f} x {y['height']:.0f}"})
    if da["plot"]["boundary"] != db["plot"]["boundary"]:
        changes.append({"kind": "plot", "change": "modified", "name": "Plot boundary",
                        "before": f"{da['plot']['area'] / 1e6:.2f} m²", "after": f"{db['plot']['area'] / 1e6:.2f} m²"})
    sa = {r["side"]: r for r in da["site"]["roads"]}
    sb = {r["side"]: r for r in db["site"]["roads"]}
    for side in sorted(set(sa) | set(sb)):
        x, y = sa.get(side), sb.get(side)
        if x and not y:
            changes.append({"kind": "road", "change": "removed", "name": f"Road on {side} side"})
        elif y and not x:
            changes.append({"kind": "road", "change": "added", "name": f"Road on {side} side", "after": f"{y['width'] / 1000:.2f} m wide"})
        elif abs(x["width"] - y["width"]) > 1 or x["primary"] != y["primary"]:
            changes.append({"kind": "road", "change": "modified", "name": f"Road on {side} side",
                            "before": f"{x['width'] / 1000:.2f} m" + (" (primary)" if x["primary"] else ""),
                            "after": f"{y['width'] / 1000:.2f} m" + (" (primary)" if y["primary"] else "")})
    if len(a.building.floors) != len(b.building.floors):
        changes.append({"kind": "floor", "change": "modified", "name": "Number of floors",
                        "before": str(len(a.building.floors)), "after": str(len(b.building.floors))})
    qa = {i["id"]: i for i in compute_quantities(a, da)["items"]}
    qb = {i["id"]: i for i in compute_quantities(b, db)["items"]}
    qty = [{"item": qb[k]["description"], "unit": qb[k]["unit"], "before": qa[k]["quantity"], "after": qb[k]["quantity"],
            "delta": round(qb[k]["quantity"] - qa[k]["quantity"], 2)}
           for k in qb if k in qa and abs(qb[k]["quantity"] - qa[k]["quantity"]) >= 0.01]
    ta, tb = da["totals"], db["totals"]
    counts: dict[str, int] = {}
    for c in changes:
        counts[c["change"]] = counts.get(c["change"], 0) + 1
    summary = (f"{len(changes)} change(s): " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items())) if changes else "No differences in the model.")
    summary += f" Built-up area {ta['builtup'] / 1e6:.2f} → {tb['builtup'] / 1e6:.2f} m²; footprint {ta['ground_coverage'] / 1e6:.2f} → {tb['ground_coverage'] / 1e6:.2f} m²."
    return {"summary": summary, "changes": changes, "quantities": qty,
            "totals": {"builtup_before_m2": round(ta["builtup"] / 1e6, 2), "builtup_after_m2": round(tb["builtup"] / 1e6, 2),
                       "footprint_before_m2": round(ta["ground_coverage"] / 1e6, 2), "footprint_after_m2": round(tb["ground_coverage"] / 1e6, 2)},
            "before": strip_private(da), "after": strip_private(db),
            # legacy keys used by earlier clients
            "rooms": [{"room": c["name"], "change": c["change"], "before": c.get("before"), "after": c.get("after"),
                       "area_delta_m2": c.get("area_delta_m2"), "moved": "moved" in c.get("detail", "")} for c in changes if c["kind"] == "room"],
            "builtup_before_m2": round(ta["builtup"] / 1e6, 2), "builtup_after_m2": round(tb["builtup"] / 1e6, 2)}
