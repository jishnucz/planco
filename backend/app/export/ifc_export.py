"""IFC4 export (open BIM format) with IfcOpenShell, from the same derived geometry as the PDF, DXF and 3D view.

Contains: project > site > building > one storey per floor; walls (real thickness and height), doors and windows as
openings cut into their host walls, a floor slab per storey, every room as a named IfcSpace with its area, stairs
(IfcStair with one IfcStairFlight per flight, one solid per tread), the roof (IfcRoof with a ROOF slab: the flat slab
with its 450 mm projection, or the hip / gable form shown in 3D), the stair cabin over a flat-roof staircase and the
overhead water tank (IfcTank) from the site works. Not included: furniture, structure, service runs.
Opens in Bonsai (BlenderBIM), That Open, Revit (Link IFC / Open IFC), Pascal (IFC converter). Coordinates are metres.
"""
from __future__ import annotations

import math
from pathlib import Path

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.feature
import ifcopenshell.api.geometry
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.unit
import numpy as np
from ifcopenshell.util.shape_builder import ShapeBuilder

from app.geometry.derive import derive_model
from app.model.schema import BuildingModel

M = 0.001  # model mm -> IFC metres
SLAB = 0.15


def _slab(model: BuildingModel) -> float:
    return (model.building.roof.slab_thickness or SLAB * 1000) / 1000


def _placement(x: float, y: float, z: float, angle: float = 0.0) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[c, -s, 0, x], [s, c, 0, y], [0, 0, 1, z], [0, 0, 0, 1]], dtype=float)


def _box(f, body, length: float, depth: float, height: float):
    """Local box from (0, -depth/2, 0) to (length, depth/2, height)."""
    b = ShapeBuilder(f)
    rect = b.rectangle(size=np.array([length, depth]), position=np.array([0.0, -depth / 2]))
    return b.get_representation(body, [b.extrude(rect, height)])


def _prism(f, body, ring_m: list[tuple[float, float]], height: float):
    b = ShapeBuilder(f)
    # outlines from shapely can carry near-duplicate points that IFC viewers cannot sweep: clean and orient them
    from shapely.geometry import Polygon as _Poly
    from shapely.geometry.polygon import orient
    g = _Poly(ring_m).buffer(0).simplify(0.001)
    if g.geom_type == "Polygon" and not g.is_empty:
        ring_m = list(orient(g).exterior.coords)[:-1]
    pts = [np.array([x, y]) for x, y in ring_m]
    return b.get_representation(body, [b.extrude(b.polyline(pts, closed=True), height)])


def export_ifc(model: BuildingModel, path: Path) -> dict:
    derived = derive_model(model)
    f = ifcopenshell.api.project.create_file(version="IFC4")
    project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name=model.project.name)
    length = ifcopenshell.api.unit.add_si_unit(f, unit_type="LENGTHUNIT")
    area = ifcopenshell.api.unit.add_si_unit(f, unit_type="AREAUNIT")
    ifcopenshell.api.unit.assign_unit(f, units=[length, area])
    ctx = ifcopenshell.api.context.add_context(f, context_type="Model")
    body = ifcopenshell.api.context.add_context(f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx)
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name=model.plot.village or "Site")
    building = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuilding", name=model.project.proposal.title())
    ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=project)
    ifcopenshell.api.aggregate.assign_object(f, products=[building], relating_object=site)
    project.Description = ("Preliminary draft from PlanCo: walls, doors, windows, slabs, rooms, stairs, roof, stair cabin and "
                           "water tank. Roof form and stairs are concept geometry; to be checked by the engineer.")
    wall_h = model.building.walls.height * M
    plinth = model.building.plinth_height * M
    counts = {"IfcBuildingStorey": 0, "IfcWall": 0, "IfcDoor": 0, "IfcWindow": 0, "IfcOpeningElement": 0, "IfcSlab": 0, "IfcSpace": 0,
              "IfcStair": 0, "IfcStairFlight": 0, "IfcRoof": 0, "IfcTank": 0}
    storey = None
    z = h = 0.0
    storeys = []  # (storey, floor level z, wall height) per floor, for the terraces
    for fl, fd in zip(model.building.floors, derived["floors"]):
        z = plinth + fl.elevation * M
        storey = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name=fl.name)
        storey.Elevation = z
        ifcopenshell.api.aggregate.assign_object(f, products=[storey], relating_object=building)
        ifcopenshell.api.geometry.edit_object_placement(f, product=storey, matrix=_placement(0, 0, z))
        counts["IfcBuildingStorey"] += 1
        h = min(wall_h, fl.floor_height * M)
        storeys.append((storey, z, h))
        walls = {}
        for w in fd["walls"]:
            (ax, ay), (bx, by) = w["a"], w["b"]
            L = math.hypot(bx - ax, by - ay) * M
            if L <= 0:
                continue
            wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name=f"{w['kind']} wall")
            rep = _box(f, body, L, w["thickness"] * M, h)
            ifcopenshell.api.geometry.assign_representation(f, product=wall, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=wall, matrix=_placement(ax * M, ay * M, z, math.atan2(by - ay, bx - ax)))
            ifcopenshell.api.spatial.assign_container(f, products=[wall], relating_structure=storey)
            walls[w["id"]] = (wall, w["thickness"] * M)
            counts["IfcWall"] += 1
        for o in fd["openings"]:
            if not (o.get("valid") and o.get("start") and o.get("end")) or o["kind"] not in ("door", "window", "ventilator", "opening"):
                continue
            host = walls.get(o.get("host_wall"))
            (sx, sy), (ex, ey) = o["start"], o["end"]
            ang = math.atan2(ey - sy, ex - sx)
            width = math.hypot(ex - sx, ey - sy) * M
            sill = (o.get("sill_height") or 0) * M if o["kind"] != "door" else 0.0
            oh = min(o["height"] * M, h - sill)
            t = host[1] if host else (o.get("thickness") or 230) * M
            hole = ifcopenshell.api.root.create_entity(f, ifc_class="IfcOpeningElement")
            ifcopenshell.api.geometry.assign_representation(f, product=hole, representation=_box(f, body, width, t + 0.1, oh))
            ifcopenshell.api.geometry.edit_object_placement(f, product=hole, matrix=_placement(sx * M, sy * M, z + sill, ang))
            counts["IfcOpeningElement"] += 1
            if host:
                ifcopenshell.api.feature.add_feature(f, feature=hole, element=host[0])
            if o["kind"] == "opening":
                continue
            cls = "IfcDoor" if o["kind"] == "door" else "IfcWindow"
            el = ifcopenshell.api.root.create_entity(f, ifc_class=cls, name=o.get("tag") or o["kind"])
            el.OverallWidth, el.OverallHeight = width, oh
            ifcopenshell.api.geometry.assign_representation(f, product=el, representation=_box(f, body, width, 0.05, oh))
            ifcopenshell.api.geometry.edit_object_placement(f, product=el, matrix=_placement(sx * M, sy * M, z + sill, ang))
            ifcopenshell.api.spatial.assign_container(f, products=[el], relating_structure=storey)
            ifcopenshell.api.feature.add_filling(f, opening=hole, element=el)
            counts[cls] += 1
        for rings in fd["footprint_rings"]:
            slab = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSlab", name=f"{fl.name} slab")
            ring = [(x * M, y * M) for x, y in rings[0][:-1]]
            ifcopenshell.api.geometry.assign_representation(f, product=slab, representation=_prism(f, body, ring, _slab(model)))
            ifcopenshell.api.geometry.edit_object_placement(f, product=slab, matrix=_placement(0, 0, z - _slab(model)))
            ifcopenshell.api.spatial.assign_container(f, products=[slab], relating_structure=storey)
            counts["IfcSlab"] += 1
        for r in fd["rooms"]:
            if not r.get("valid"):
                continue
            sp = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSpace", name=r["name"])
            sp.LongName = r["type"].replace("_", " ").title()
            ring = [(x * M, y * M) for x, y in r["polygon"]]
            ifcopenshell.api.geometry.assign_representation(f, product=sp, representation=_prism(f, body, ring, h))
            ifcopenshell.api.geometry.edit_object_placement(f, product=sp, matrix=_placement(0, 0, z))
            ifcopenshell.api.aggregate.assign_object(f, products=[sp], relating_object=storey)
            q = ifcopenshell.api.pset.add_qto(f, product=sp, name="Qto_SpaceBaseQuantities")
            ifcopenshell.api.pset.edit_qto(f, qto=q, properties={"NetFloorArea": round(r["clear_area"] / 1e6, 3)})
            counts["IfcSpace"] += 1
        for r in fd["rooms"]:
            _stair(f, body, r, fl, storey, z, counts)
    if storey is not None:
        _roof_and_tank(f, body, model, derived, storey, z + h, counts)
    for tr in derived["site"].get("works", {}).get("roof", {}).get("terraces", []):  # lower-floor areas with no floor above
        st, zf, hf = storeys[tr["floor"]]
        slab = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSlab", name="Terrace roof slab")
        slab.PredefinedType = "ROOF"
        ring = [(x * M, y * M) for x, y in tr["rings"][0][:-1]]
        ifcopenshell.api.geometry.assign_representation(f, product=slab, representation=_prism(f, body, ring, _slab(model)))
        ifcopenshell.api.geometry.edit_object_placement(f, product=slab, matrix=_placement(0, 0, zf + hf))
        ifcopenshell.api.spatial.assign_container(f, products=[slab], relating_structure=st)
        counts["IfcSlab"] += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    f.write(str(path))
    return {"path": str(path), "schema": "IFC4", "counts": counts}


def _stair(f, body, r: dict, fl, storey, z: float, counts: dict) -> None:
    """IfcStair for a staircase room, one IfcStairFlight per flight (tread lines in walking order)."""
    st = r.get("stair")
    if not r.get("valid") or not st or len(st["tread_lines"]) < 2:
        return
    flights = st["flights"]
    rise = fl.floor_height * M / max(sum(len(x) for x in flights), 2)
    stair = ifcopenshell.api.root.create_entity(f, ifc_class="IfcStair", name=f"{r['name']} stair")
    stair.PredefinedType = {"straight": "STRAIGHT_RUN_STAIR", "l": "QUARTER_TURN_STAIR"}.get(st.get("kind"), "HALF_TURN_STAIR")
    ifcopenshell.api.geometry.edit_object_placement(f, product=stair, matrix=_placement(0, 0, z))
    ifcopenshell.api.spatial.assign_container(f, products=[stair], relating_structure=storey)
    counts["IfcStair"] += 1
    start = 0
    for lines in flights:
        if len(lines) < 2:
            start += len(lines)
            continue
        b = ShapeBuilder(f)
        items = []
        for k in range(len(lines) - 1):
            l0, l1 = lines[k], lines[k + 1]
            n = start + k + 1
            quad = [np.array([p[0] * M, p[1] * M]) for p in (l0[0], l0[1], l1[1], l1[0])]
            items.append(b.extrude(b.polyline(quad, closed=True), n * rise))
        flight = ifcopenshell.api.root.create_entity(f, ifc_class="IfcStairFlight", name=f"{r['name']} flight")
        ifcopenshell.api.geometry.assign_representation(f, product=flight, representation=b.get_representation(body, items))
        ifcopenshell.api.geometry.edit_object_placement(f, product=flight, matrix=_placement(0, 0, z))
        ifcopenshell.api.aggregate.assign_object(f, products=[flight], relating_object=stair)
        counts["IfcStairFlight"] += 1
        start += len(lines)


def _roof_and_tank(f, body, model: BuildingModel, derived: dict, storey, zt: float, counts: dict) -> None:
    """Roof over the top floor (same form as the 3D view), the stair cabin on a flat roof, and the water tank."""
    top = derived["floors"][-1]
    rf = model.building.roof
    roof = ifcopenshell.api.root.create_entity(f, ifc_class="IfcRoof", name="Roof")
    roof.PredefinedType = "FLAT_ROOF" if rf.kind == "flat" else ("HIP_ROOF" if rf.kind == "hip" else "GABLE_ROOF")
    ifcopenshell.api.spatial.assign_container(f, products=[roof], relating_structure=storey)
    counts["IfcRoof"] += 1
    outer = top["_shapes"]["outer"]
    if rf.kind == "flat":
        grown = outer.buffer(450, join_style=2)  # the slab projects 450 mm past the walls, as drawn in 3D
        for g in getattr(grown, "geoms", [grown]):
            slab = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSlab", name="Roof slab")
            slab.PredefinedType = "ROOF"
            ring = [(x * M, y * M) for x, y in list(g.exterior.coords)[:-1]]
            ifcopenshell.api.geometry.assign_representation(f, product=slab, representation=_prism(f, body, ring, _slab(model)))
            ifcopenshell.api.geometry.edit_object_placement(f, product=slab, matrix=_placement(0, 0, zt))
            ifcopenshell.api.aggregate.assign_object(f, products=[slab], relating_object=roof)
            counts["IfcSlab"] += 1
    else:  # hip / gable over the footprint's bounding rectangle, as in the 3D preview (concept only)
        x0, y0, x1, y1 = outer.bounds
        o = rf.overhang
        x0, y0, x1, y1 = (x0 - o) * M, (y0 - o) * M, (x1 + o) * M, (y1 + o) * M
        along_x = x1 - x0 >= y1 - y0
        half = (y1 - y0) / 2 if along_x else (x1 - x0) / 2
        zr = math.tan(math.radians(rf.pitch_deg)) * half
        inset = half if rf.kind == "hip" else 0.0
        if along_x:
            ym = (y0 + y1) / 2
            v = [(x0, y0, 0.0), (x1, y0, 0.0), (x1, y1, 0.0), (x0, y1, 0.0), (x0 + inset, ym, zr), (x1 - inset, ym, zr)]
            faces = [[0, 1, 5, 4], [2, 3, 4, 5], [3, 0, 4], [1, 2, 5]]
        else:
            xm = (x0 + x1) / 2
            v = [(x0, y0, 0.0), (x1, y0, 0.0), (x1, y1, 0.0), (x0, y1, 0.0), (xm, y0 + inset, zr), (xm, y1 - inset, zr)]
            faces = [[1, 2, 5, 4], [3, 0, 4, 5], [0, 1, 4], [2, 3, 5]]
        faces.append([3, 2, 1, 0])  # underside
        slab = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSlab", name="Roof (concept form)")
        slab.PredefinedType = "ROOF"
        rep = ifcopenshell.api.geometry.add_mesh_representation(f, context=body, vertices=[v], faces=[faces], force_faceted_brep=True)
        ifcopenshell.api.geometry.assign_representation(f, product=slab, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=slab, matrix=_placement(0, 0, zt))
        ifcopenshell.api.aggregate.assign_object(f, products=[slab], relating_object=roof)
        counts["IfcSlab"] += 1
    works = derived["site"].get("works", {}).get("roof", {})
    cab = works.get("stair_cabin")
    if cab and rf.kind == "flat":
        ring = [(x * M, y * M) for x, y in cab["polygon"]]
        cabin = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingElementProxy", name="Stair cabin (roof access)")
        ifcopenshell.api.geometry.assign_representation(f, product=cabin, representation=_prism(f, body, ring, cab["height"] * M))
        ifcopenshell.api.geometry.edit_object_placement(f, product=cabin, matrix=_placement(0, 0, zt + _slab(model)))
        ifcopenshell.api.spatial.assign_container(f, products=[cabin], relating_structure=storey)
    tank = works.get("tank")
    if tank and rf.kind == "flat":
        b = ShapeBuilder(f)
        el = ifcopenshell.api.root.create_entity(f, ifc_class="IfcTank", name="Overhead water tank 1000 L")
        el.PredefinedType = "STORAGE"
        body_rep = b.get_representation(body, [b.extrude(b.circle(radius=tank["diameter"] / 2 * M), tank["height"] * M)])
        ifcopenshell.api.geometry.assign_representation(f, product=el, representation=body_rep)
        cx, cy = tank["center"]
        base = tank.get("base_mm", 0.0) * M  # on the stair cabin roof when it stands there
        ifcopenshell.api.geometry.edit_object_placement(f, product=el, matrix=_placement(cx * M, cy * M, zt + _slab(model) + base + tank["stand_height"] * M))
        ifcopenshell.api.spatial.assign_container(f, products=[el], relating_structure=storey)
        ps = ifcopenshell.api.pset.add_pset(f, product=el, name="Pset_PlanCo_Access")
        ifcopenshell.api.pset.edit_pset(f, pset=ps, properties={"ReachableByStair": bool(tank["reachable"]), "WorkingClearance_mm": float(tank["clearance_mm"])})
        counts["IfcTank"] += 1


def verify_ifc(path: Path) -> dict:
    """Re-open the file and build every product's geometry, as a viewer would."""
    import ifcopenshell.geom
    f = ifcopenshell.open(str(path))
    settings = ifcopenshell.geom.settings()
    built, failed = 0, []
    for p in f.by_type("IfcProduct"):
        if not p.Representation:
            continue
        try:
            ifcopenshell.geom.create_shape(settings, p)
            built += 1
        except Exception as exc:  # noqa: BLE001 - report which products a viewer could not show
            failed.append(f"{p.is_a()} {p.Name}: {exc}")
    return {"schema": f.schema, "products_with_geometry": built, "geometry_failures": failed[:10],
            "spaces": [(s.Name, s.LongName) for s in f.by_type("IfcSpace")]}
