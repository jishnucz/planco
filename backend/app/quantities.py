"""Preliminary quantities derived from the building geometry.

Every line states its unit, calculation method, inclusions, exclusions and
allowances. These are drafting-stage estimates, not a professionally reviewed
bill of quantities. No structural or material specification is assumed: concrete
is estimated only for elements whose thickness the user has entered.
"""
from __future__ import annotations

import csv
import io
import math

from shapely.geometry import Polygon

from app.geometry.derive import derive_model
from app.model.schema import OPEN_ROOM_TYPES, BuildingModel, RoomType

DISCLAIMER = ("Preliminary estimate derived from the drawing geometry and the listed assumptions. "
              "Not a bill of quantities; quantities must be checked by a qualified professional before costing or ordering.")


def _ring_perimeter(ring) -> float:
    return sum(math.hypot(ring[i + 1][0] - ring[i][0], ring[i + 1][1] - ring[i][1]) for i in range(len(ring) - 1))


def compute_quantities(model: BuildingModel, derived: dict | None = None) -> dict:
    d = derived or derive_model(model)
    est = model.building.estimate
    walls_spec = model.building.walls
    ceiling = est.ceiling_height or walls_spec.height
    items: list[dict] = []
    rooms_out: list[dict] = []
    schedule: dict[str, dict] = {}

    def add(item_id, category, description, qty, unit, method, includes="", excludes="", allowance=""):
        items.append({"id": item_id, "category": category, "description": description, "quantity": round(qty, 2), "unit": unit,
                      "method": method, "includes": includes, "excludes": excludes, "allowance": allowance})

    totals = {"floor": 0.0, "bath_floor": 0.0, "skirting": 0.0, "wall_tile": 0.0, "paint_int": 0.0, "ceiling": 0.0,
              "ext_paint": 0.0, "wall_len_ext": 0.0, "wall_len_int": 0.0, "wall_area_net": 0.0, "masonry": 0.0}
    for floor, fd in zip(model.building.floors, d["floors"]):
        rooms = {r["id"]: r for r in fd["rooms"] if r.get("valid")}
        room_type = {r.id: r.type for r in floor.rooms}
        # opening areas and door widths per room face
        open_area = {rid: 0.0 for rid in rooms}
        door_width = {rid: 0.0 for rid in rooms}
        ext_open = 0.0
        wall_open = {}
        for o in fd["openings"]:
            if not o.get("valid"):
                continue
            area = o["width"] * o["height"]
            for rid in (o["room_id"], o.get("other_room")):
                if rid in open_area:
                    open_area[rid] += area
                    if o["kind"] in ("door", "opening"):
                        door_width[rid] += o["width"]
            if not o.get("other_room"):
                ext_open += area
            wall_open[o.get("host_wall")] = wall_open.get(o.get("host_wall"), 0.0) + area
            if o["kind"] != "opening":
                g = schedule.setdefault(o["tag"], {"mark": o["tag"], "type": o["kind"], "width_mm": o["width"], "height_mm": o["height"],
                                                   "sill_mm": o["sill_height"], "count": 0, "rooms": set()})
                g["count"] += 1
                g["rooms"].add(rooms.get(o["room_id"], {}).get("name", "?"))
        # walls: centreline length x height, less openings
        for w in fd["walls"]:
            length = math.hypot(w["b"][0] - w["a"][0], w["b"][1] - w["a"][1])
            gross = length * floor.floor_height
            net = max(gross - wall_open.get(w["id"], 0.0), 0.0)
            totals["wall_len_ext" if w["kind"] == "exterior" else "wall_len_int"] += length
            totals["wall_area_net"] += net
            totals["masonry"] += net * w["thickness"]
        # rooms
        for rid, r in rooms.items():
            rt = RoomType(r["type"])
            perim = sum(_ring_perimeter(rings[0]) for rings in r["clear_rings"]) if r["clear_rings"] else 0.0
            area = r["clear_area"]
            enclosed = rt not in OPEN_ROOM_TYPES
            faces = perim * ceiling if enclosed else 0.0
            dado = est.bath_dado_height if rt == RoomType.bath else est.kitchen_dado_height if rt == RoomType.kitchen else 0.0
            tile_wall = max(perim * dado - (door_width[rid] * min(dado, 2100.0)), 0.0) if dado else 0.0
            paint = max(faces - open_area[rid] - tile_wall, 0.0) if enclosed else 0.0
            skirting = max(perim - door_width[rid], 0.0) if rt != RoomType.bath else 0.0
            rooms_out.append({"floor": floor.name, "room": r["name"], "type": rt.value, "clear_width_mm": round(r["clear_width"]),
                              "clear_depth_mm": round(r["clear_depth"]), "floor_area_m2": round(area / 1e6, 2),
                              "perimeter_m": round(perim / 1000, 2), "wall_tile_m2": round(tile_wall / 1e6, 2),
                              "paint_m2": round(paint / 1e6, 2)})
            if rt == RoomType.bath:
                totals["bath_floor"] += area
            else:
                totals["floor"] += area
            totals["skirting"] += skirting if enclosed else 0.0
            totals["wall_tile"] += tile_wall
            totals["paint_int"] += paint
            if enclosed:
                totals["ceiling"] += area
        outer = fd["_shapes"]["enclosed_union"]
        if not outer.is_empty:
            buf = outer.buffer(walls_spec.exterior_thickness / 2, join_style=2)
            geoms = [buf] if isinstance(buf, Polygon) else list(buf.geoms)
            outer_perim = sum(g.exterior.length for g in geoms)
            h = floor.floor_height + (model.building.plinth_height if floor.level == 0 else 0.0)
            totals["ext_paint"] += max(outer_perim * h - ext_open, 0.0)

    t = d["totals"]
    m2 = 1e6
    add("area-builtup", "Areas", "Total built-up area (all floors)", t["builtup"] / m2, "m²",
        "Outer face of exterior walls, plus covered open areas (sit-out, porch), summed over floors.")
    add("area-footprint", "Areas", "Ground floor footprint", t["ground_coverage"] / m2, "m²", "Ground floor built-up area.")
    add("area-carpet", "Areas", "Carpet area (clear room areas)", t["carpet"] / m2, "m²", "Sum of clear internal areas of enclosed rooms.")
    add("wall-len-ext", "Walls", "Exterior wall length (centreline)", totals["wall_len_ext"] / 1000, "m",
        f"Sum of derived exterior wall centreline lengths ({walls_spec.exterior_thickness:.0f} mm thick).")
    add("wall-len-int", "Walls", "Interior wall length (centreline)", totals["wall_len_int"] / 1000, "m",
        f"Sum of derived interior wall centreline lengths ({walls_spec.interior_thickness:.0f} mm thick).")
    add("wall-area-net", "Walls", "Net wall area (one face)", totals["wall_area_net"] / m2, "m²",
        "Centreline length x storey height, less door/window/opening areas.", "All derived walls on all floors",
        "Parapets, compound walls, plinth walls below floor level")
    add("masonry", "Walls", "Masonry volume", totals["masonry"] / 1e9, "m³",
        "Net wall area x wall thickness (centreline method: small overlaps at wall junctions are not deducted).",
        "Walls above floor level", "Foundations, plinth, lintels, beams, columns (not defined in the model)")
    fw = 1 + est.floor_tile_waste_pct / 100
    add("floor-finish", "Finishes", "Floor finish / tiling (rooms other than toilets)", totals["floor"] * fw / m2, "m²",
        "Clear floor area of rooms (excluding toilets), plus waste allowance.", "Living, bedrooms, kitchen, sit-out, etc.",
        "Toilets (listed separately), stairs treads, outdoor paving", f"{est.floor_tile_waste_pct:g}% waste")
    add("floor-bath", "Finishes", "Toilet floor tiling", totals["bath_floor"] * fw / m2, "m²", "Clear floor area of toilets, plus waste.",
        allowance=f"{est.floor_tile_waste_pct:g}% waste")
    ww = 1 + est.wall_tile_waste_pct / 100
    add("wall-tile", "Finishes", "Wall tiling (toilet dado and kitchen dado)", totals["wall_tile"] * ww / m2, "m²",
        f"Room clear perimeter x dado height (toilets {est.bath_dado_height:.0f} mm, kitchen {est.kitchen_dado_height:.0f} mm), "
        "less door widths x dado height, plus waste. The kitchen dado is taken around the whole kitchen perimeter (an upper bound).",
        excludes="Window reveals, counter tops", allowance=f"{est.wall_tile_waste_pct:g}% waste")
    add("skirting", "Finishes", "Skirting length", totals["skirting"] / 1000, "m",
        f"Clear room perimeters less door widths ({est.skirting_height:.0f} mm skirting), excluding toilets.")
    add("paint-int", "Finishes", "Interior wall painting area", totals["paint_int"] / m2, "m²",
        f"Clear perimeter x ceiling height ({ceiling:.0f} mm) less openings and tiled dado, per enclosed room. "
        f"{est.paint_coats} coats = {totals['paint_int'] * est.paint_coats / m2:.1f} m² of coat area.",
        excludes="Ceilings (below), window/door reveals")
    add("paint-ceiling", "Finishes", "Ceiling painting area", totals["ceiling"] / m2, "m²", "Clear area of enclosed rooms.")
    add("paint-ext", "Finishes", "Exterior wall painting area", totals["ext_paint"] / m2, "m²",
        "Outer perimeter x storey height (+ plinth on the ground floor), less exterior openings.",
        excludes="Parapets, sunshades, roof, compound wall")
    if model.plot.back_level_mm:
        from app.geometry.site_works import ground_level
        pad = d["floors"][0]["_shapes"]["outer"]
        if pad is not None and not pad.is_empty:
            lv = ground_level(model.plot, pad.centroid.coords[0])
            add("earthwork-level", "Site", f"Earthwork to level the house area ({'cutting' if lv > 0 else 'filling'})", pad.area * abs(lv) / 1e9, "m³",
                f"Ground floor footprint x the ground's height above (+) / below (-) the road side at its centre ({lv:+.0f} mm), "
                f"for a plot whose back is {model.plot.back_level_mm:+.0f} mm from the road side (an even slope).",
                excludes="Foundation trenches, the yard, retaining walls, disposal of earth", allowance="none")
    roof = model.building.roof
    if roof.slab_thickness:
        slab_area = sum(f["areas"]["enclosed_builtup"] for f in d["floors"][-1:])
        add("concrete-roof", "Concrete", "Roof slab concrete (explicitly defined)", slab_area * roof.slab_thickness / 1e9, "m³",
            f"Top-floor enclosed built-up area x entered slab thickness {roof.slab_thickness:.0f} mm.",
            excludes="Beams, sunshades, overhangs, reinforcement, any other concrete element")
    concrete_note = ("Concrete is estimated only for elements with a defined thickness. "
                     + ("Roof slab included." if roof.slab_thickness else "No concrete element is defined, so no concrete quantity is given."))
    sched = [{**g, "rooms": ", ".join(sorted(g["rooms"]))} for g in sorted(schedule.values(), key=lambda g: g["mark"])]
    for i in items:  # cost only where the user entered a rate: no assumed prices
        rate = est.rates.get(i["id"])
        i["rate"], i["amount"] = (rate, round(rate * i["quantity"], 2)) if rate is not None else (None, None)
    priced = [i for i in items if i["amount"] is not None]
    cost = {"total": round(sum(i["amount"] for i in priced), 2), "priced_items": len(priced), "items": len(items), "currency": "INR",
            "note": "Rough cost from your own rates, for the listed items only (not labour, structure, plumbing or electrical). "
                    "Not a tender estimate."}
    from app.estimate import panchayat_estimate
    return {"items": items, "rooms": rooms_out, "schedule": sched, "settings": est.model_dump(), "cost": cost,
            "concrete_note": concrete_note, "disclaimer": DISCLAIMER, "panchayat": panchayat_estimate(model, d)}


def quantities_csv(q: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["PRELIMINARY ESTIMATE - " + q["disclaimer"]])
    w.writerow([])
    w.writerow(["Category", "Item", "Quantity", "Unit", "Rate (your own, INR per unit)", "Amount (INR)", "Method", "Includes", "Excludes", "Allowance"])
    for i in q["items"]:
        w.writerow([i["category"], i["description"], i["quantity"], i["unit"], "" if i.get("rate") is None else i["rate"],
                    "" if i.get("amount") is None else i["amount"], i["method"], i["includes"], i["excludes"], i["allowance"]])
    if q.get("cost", {}).get("priced_items"):
        w.writerow(["", f"Total of the {q['cost']['priced_items']} priced items", "", "", "", q["cost"]["total"]])
        w.writerow([q["cost"]["note"]])
    e = q.get("panchayat")
    if e and e["cost"]:
        w.writerow([])
        w.writerow(["Plinth-area estimate", f"{e['builtup_sqft']} sq ft x Rs {e['rate_sqft']} per sq ft", "", "", "", e["cost"]])
        for s in e["stages"]:
            w.writerow(["", s["item"], s["pct"], "%", "", s["amount"]])
        w.writerow([e["note"]])
    w.writerow([])
    w.writerow([q["concrete_note"]])
    w.writerow([])
    w.writerow(["Room schedule"])
    w.writerow(["Floor", "Room", "Type", "Clear width (mm)", "Clear depth (mm)", "Floor area (m²)", "Perimeter (m)", "Wall tiles (m²)", "Paint (m²)"])
    for r in q["rooms"]:
        w.writerow([r["floor"], r["room"], r["type"], r["clear_width_mm"], r["clear_depth_mm"], r["floor_area_m2"], r["perimeter_m"],
                    r["wall_tile_m2"], r["paint_m2"]])
    w.writerow([])
    w.writerow(["Door / window schedule"])
    w.writerow(["Mark", "Type", "Width (mm)", "Height (mm)", "Sill (mm)", "Count", "Rooms"])
    for s in q["schedule"]:
        w.writerow([s["mark"], s["type"], round(s["width_mm"]), round(s["height_mm"]), round(s["sill_mm"]), s["count"], s["rooms"]])
    return buf.getvalue()
