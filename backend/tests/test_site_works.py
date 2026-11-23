import math
"""Car porch level and access, driveway, gate, roof / water-tank access, trees."""
import pytest
from shapely.geometry import LineString, Point as ShPoint, Polygon
from shapely.ops import unary_union

from app.designs import TEMPLATES, _make
from app.geometry import core
from app.geometry.derive import derive_model
from pydantic import TypeAdapter

from app.geometry.operations import Operation, apply_operations as _apply
from app.geometry.site_works import MIN_PORCH, PORCH_RISE, place_trees
from app.geometry.validate import validate_model
from app.model.schema import BuildingModel


@pytest.fixture(scope="module")
def porch_house():
    return BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == "newgen-3bhk-2f-porch"))["model"])


def apply_operations(m, ops, strict=False):
    return _apply(m, TypeAdapter(list[Operation]).validate_python(ops), strict)


def codes(m):
    return {e["code"] for e in validate_model(m, derive_model(m))}


def test_car_rests_on_the_porch_floor_and_drives_in_from_the_road(porch_house):
    d = derive_model(porch_house)
    pk = d["site"]["works"]["parking"]
    porch = next(r for r in d["floors"][0]["rooms"] if r["type"] == "car_porch")
    assert pk["porch_floor_mm"] == PORCH_RISE < porch_house.building.plinth_height  # not up on the house plinth
    assert sorted([porch["clear_width"], porch["clear_depth"]])[1] >= MIN_PORCH[1]  # a car's length
    drive = Polygon(pk["driveway"]["polygon"])
    plot_xy = core.normalize_ccw(core.to_xy(porch_house.plot.boundary))
    road = core.edge(plot_xy, core.find_edge_by_side(plot_xy, porch_house.plot.road_side))
    assert drive.distance(LineString(road)) < 50  # the drive reaches the road boundary
    assert drive.distance(Polygon(porch["polygon"])) < 300  # ... and the porch
    assert pk["gate"] and LineString(pk["gate"]).distance(LineString(road)) < 50  # the gate is on the road boundary
    assert not drive.intersection(d["floors"][0]["_shapes"]["outer"].difference(Polygon(porch["polygon"]).buffer(200))).area
    # the porch is cut out of the house plinth, so the car is not on a raised platform
    plinth = [Polygon(r[0]) for r in d["site"]["works"]["plinth_rings"]]
    assert not any(p.contains(ShPoint(*Polygon(porch["clear_rings"][0][0]).centroid.coords[0])) for p in plinth)
    assert not codes(porch_house) & {"parking_no_access", "parking_blocked", "parking_small", "driveway_too_steep"}


def test_blocked_drive_and_steep_drive_are_reported(porch_house):
    d = derive_model(porch_house)
    c = Polygon(d["site"]["works"]["parking"]["driveway"]["polygon"]).centroid
    m, res = apply_operations(porch_house, [{"op": "add_tree", "kind": "coconut", "x": c.x, "y": c.y}])
    assert res[0].ok and {"parking_blocked", "tree_on_driveway"} <= codes(m)
    steep = porch_house.model_copy(deep=True)
    steep.plot.road_level_mm = -1500.0  # road 1.5 m below the site
    assert "driveway_too_steep" in codes(steep)


def test_roof_access_for_the_water_tank():
    flat_with_stair = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == "2bhk-35x55"))["model"])
    roof = derive_model(flat_with_stair)["site"]["works"]["roof"]
    assert roof["access"] == "stair" and roof["tank"]["reachable"] and roof["tank"]["clearance_mm"] >= 700
    assert roof["stair_cabin"] is not None
    assert roof["tank"]["on_cabin"] and roof["tank"]["base_mm"] > 2400  # the highest point: on the stair cabin roof
    no_stair = flat_with_stair.model_copy(deep=True)
    no_stair.building.floors[0].rooms = [r for r in no_stair.building.floors[0].rooms if r.type.value != "staircase"]
    assert "roof_no_access" in codes(no_stair)
    sloped = flat_with_stair.model_copy(deep=True)
    sloped.building.roof.kind = "hip"
    r2 = derive_model(sloped)["site"]["works"]["roof"]
    assert r2["tank"] is None and "tank_needs_support" in codes(sloped)
    assert len(r2["downpipes"]) == 2


def test_trees_stay_in_the_yard_and_can_be_edited(porch_house):
    m, _ = place_trees(porch_house)
    d = derive_model(m)
    house = d["floors"][0]["_shapes"]["outer"]
    drive = Polygon(d["site"]["works"]["parking"]["driveway"]["polygon"])
    plot = Polygon(core.to_xy(m.plot.boundary))
    assert m.plot.trees
    for t in m.plot.trees:
        p = ShPoint(t.center.x, t.center.y)
        assert plot.contains(p) and house.distance(p) > 900 and drive.distance(p) > 800
    t = m.plot.trees[0]
    m2, res = apply_operations(m, [{"op": "move_tree", "tree_id": t.id, "dx": 300, "dy": 0, "rotate_deg": 45}])
    assert res[0].ok and m2.plot.trees[0].center.x == t.center.x + 300 and m2.plot.trees[0].source == "user"
    c = house.centroid
    _, res = apply_operations(m2, [{"op": "add_tree", "kind": "mango", "x": c.x, "y": c.y}], strict=True)
    assert not res[0].ok  # a tree inside the house is refused
    m3, res = apply_operations(m2, [{"op": "delete_tree"}])
    assert res[0].ok and not m3.plot.trees


@pytest.mark.parametrize("tid", ["2bhk-35x55", "3bhk-66x66", "newgen-2bhk-40x60-porch", "kerala-traditional-3bhk"])
def test_gate_and_way_in_stay_clear(tid):
    """Every house gets a gate; the well, septic tank, pits and trees never stand in front of it or on the way in."""
    from app.geometry.services import shape as service_shape
    m = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == tid))["model"])
    pk = derive_model(m)["site"]["works"]["parking"]
    assert pk["gate"] and (pk["walkway"] or pk["driveway"])
    way = LineString(pk["gate"]).buffer(1500).union(Polygon((pk["walkway"] or pk["driveway"])["polygon"]))
    assert not any(service_shape(s).intersects(way) for s in m.plot.services)
    assert not any(way.contains(ShPoint(t.center.x, t.center.y)) for t in m.plot.trees)
    assert "service_blocks_entrance" not in codes(m)


def test_terrace_door_and_well_moved_into_the_gate_is_reported():
    m = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == "2bhk-35x55"))["model"])
    cab = derive_model(m)["site"]["works"]["roof"]["stair_cabin"]
    assert cab["door"] and abs(LineString(cab["door"]).length - 900) < 1  # a door from the stair cabin onto the terrace
    gate = derive_model(m)["site"]["works"]["parking"]["gate"]
    from app.geometry.services import place_services
    m, _ = place_services(m, ["well", "septic_tank", "soak_pit", "rainwater_pit"])  # the owner ticks them
    well = m.plot.services[0]  # whichever service found a proper place
    moved = m.model_copy(deep=True)
    w2 = next(s for s in moved.plot.services if s.id == well.id)
    w2.center.x, w2.center.y = (gate[0][0] + gate[1][0]) / 2, (gate[0][1] + gate[1][1]) / 2 + 1200
    assert "service_blocks_entrance" in codes(moved)


@pytest.mark.parametrize("tid", [t[0] for t in TEMPLATES])
def test_no_well_tank_or_tree_in_front_of_doors_or_steps(tid):
    """Accessories are left out when there is no proper place; they never block a door, the sit-out steps or the gate."""
    from app.geometry.services import RULE_GAP, shape as service_shape
    from app.geometry.services import place_services
    from app.geometry.site_works import entrance_zones
    m = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == tid))["model"])
    m, _ = place_services(m, ["well", "septic_tank", "soak_pit", "rainwater_pit"])  # as when the owner ticks them all
    m, _ = place_trees(m)
    d = derive_model(m)
    zones = entrance_zones(d["floors"][0])
    plot = Polygon(core.to_xy(m.plot.boundary))
    for s in m.plot.services:
        g = service_shape(s)
        assert not any(g.intersects(z) for z in zones), s.kind
        assert plot.exterior.distance(g) >= RULE_GAP.get(s.kind, 600) - 1  # KPBR Rule 75(2): 1.2 m from the boundary
    for t in m.plot.trees:
        assert not any(z.contains(ShPoint(t.center.x, t.center.y)) for z in zones)


def test_removing_an_upper_room_leaves_a_roofed_terrace_below(tmp_path):
    """Delete a first-floor room: the ground floor under it must not be open to the sky (3D, IFC)."""
    import ifcopenshell
    from app.export.ifc_export import export_ifc, verify_ifc
    m = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == "3bhk-40x55-2f"))["model"])
    first = m.building.floors[1]
    room = next(r for r in first.rooms if r.type.value == "bedroom")
    m2, res = apply_operations(m, [{"op": "delete_room", "room_id": room.id, "floor_id": first.id}])
    assert res[0].ok, res[0].message
    d = derive_model(m2)
    terraces = d["site"]["works"]["roof"]["terraces"]
    assert terraces and all(t["floor"] == 0 for t in terraces)
    gone = Polygon(core.to_xy(room.polygon))
    assert sum(Polygon(t["rings"][0]).intersection(gone).area for t in terraces) > 0.5 * gone.area
    export_ifc(m2, tmp_path / "t.ifc")
    assert any(s.Name == "Terrace roof slab" for s in ifcopenshell.open(str(tmp_path / "t.ifc")).by_type("IfcSlab"))
    assert not verify_ifc(tmp_path / "t.ifc")["geometry_failures"]


def test_top_floor_stairs_only_where_they_lead_somewhere():
    """Sloped roof: the top-floor staircase is a stairwell (no flight going up to nowhere); flat roof: it rises to the terrace."""
    for tid, roof in (("4bhk-50x70-2f", "hip"), ("3bhk-40x55-2f", "flat")):
        m = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == tid))["model"])
        assert m.building.roof.kind == roof
        d = derive_model(m)
        top = next(r for r in d["floors"][-1]["rooms"] if r["type"] == "staircase")
        low = next(r for r in d["floors"][0]["rooms"] if r["type"] == "staircase")
        assert "stair" in low  # the flight from the ground floor is always drawn
        assert ("stair" in top) == (roof == "flat") and top.get("stairwell", False) == (roof != "flat")


def test_down_pipes_are_fixed_to_a_wall_corner_at_the_back():
    from shapely.geometry import Polygon as _P
    from app.geometry.site_works import _outside_corners
    # L-shaped house: its bounding-box corner (10000, 0) is open ground
    house = _P([(0, 0), (6000, 0), (6000, 4000), (10000, 4000), (10000, 9000), (0, 9000)])
    pts = _outside_corners(house)
    assert len(pts) == 5 and all(150 < house.distance(ShPoint(x, y)) < 250 for x, y in pts)
    assert not any(abs(x - 10150) < 1 and abs(y + 150) < 1 for x, y in pts)
    for t in TEMPLATES:
        d = derive_model(BuildingModel.model_validate(_make(t)["model"]))
        outer = d["floors"][-1]["_shapes"]["outer"]
        for p in d["site"]["works"]["roof"]["downpipes"]:
            assert outer.distance(ShPoint(p)) < 300, (t[0], p)


def test_stairs_start_at_the_door_and_the_roof_door_is_where_they_arrive():
    from shapely.geometry import Point as _Pt
    from app.geometry.site_works import DOOR_WALK, TANK_STAND
    for t in TEMPLATES:
        m = BuildingModel.model_validate(_make(t)["model"])
        d = derive_model(m)
        for fd in d["floors"]:
            for r in fd["rooms"]:
                if not r.get("stair") or r["stair"].get("stacked"):  # a stair over another continues its flights instead
                    continue
                way_in = [o for o in fd["openings"] if o.get("valid") and o["kind"] in ("door", "opening") and r["id"] in (o["room_id"], o.get("other_room"))]
                if not way_in:
                    continue
                (sx, sy), (ex, ey) = way_in[0]["start"], way_in[0]["end"]
                door = ((sx + ex) / 2, (sy + ey) / 2)
                first = r["stair"]["tread_lines"][0]
                last = r["stair"]["tread_lines"][-2]  # same flight, far end (under the landing)
                near = min(math.dist(door, q) for q in first)
                far = min(math.dist(door, q) for q in last)
                assert near < far, (t[0], fd["name"], "the first step is at the far end, under the landing")
        roof = d["site"]["works"]["roof"]
        if roof.get("stair_cabin") and roof["stair_cabin"].get("door") and roof.get("tank") and not roof["tank"].get("on_cabin"):
            top = [r for r in d["floors"][-1]["rooms"] if r.get("stair")][0]
            assert math.dist(top["stair"]["arrival"], LineString(roof["stair_cabin"]["door"]).centroid.coords[0]) < 1500, t[0]
            tank = _Pt(roof["tank"]["center"]).buffer(TANK_STAND / 2)
            assert LineString(roof["stair_cabin"]["door"]).distance(tank) >= DOOR_WALK - 10, (t[0], "tank in front of the roof door")  # circles are polygons


def test_a_well_or_tank_can_be_removed_or_moved_from_the_plan():
    from app.geometry.services import place_services
    m = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == "3bhk-66x66"))["model"])
    assert m.plot.services == [] and m.plot.trees == []  # a sample design brings no well, tank or tree of its own
    m, _ = place_services(m, ["well", "septic_tank", "soak_pit"])
    well = next(s for s in m.plot.services if s.kind == "well")
    tank = next(s for s in m.plot.services if s.kind == "septic_tank")
    m2, _ = apply_operations(m, [{"op": "delete_service", "service_id": well.id}, {"op": "move_service", "service_id": tank.id, "dx": 500, "dy": 0}])
    assert not any(s.kind == "well" for s in m2.plot.services)
    moved = next(s for s in m2.plot.services if s.id == tank.id)
    assert moved.center.x == tank.center.x + 500 and moved.source == "user"


def test_a_swimming_pool_goes_in_the_back_yard_when_there_is_room():
    from app.geometry.services import POOL_FROM_SANITATION, place_services, shape
    big = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == "3bhk-66x66"))["model"])
    m, notes = place_services(big, ["septic_tank", "soak_pit", "swimming_pool"])
    pool = next(s for s in m.plot.services if s.kind == "swimming_pool")
    plot = Polygon([(p.x, p.y) for p in m.plot.boundary])
    assert plot.exterior.distance(shape(pool)) >= 1499
    for s in m.plot.services:
        if s.kind in ("septic_tank", "soak_pit"):
            assert shape(s).distance(shape(pool)) >= POOL_FROM_SANITATION - 1
    small = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == "compact-1bhk-30x55"))["model"])
    m2, notes2 = place_services(small, ["swimming_pool"])
    assert not any(s.kind == "swimming_pool" for s in m2.plot.services) and any("swimming pool" in n for n in notes2)


def test_a_car_porch_can_be_attached_beside_the_house_at_the_road_end():
    from app.geometry.generator import _attach_side_porch
    from app.model.schema import Point as _Pt
    m = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == "2bhk-35x55"))["model"])
    xs, ys = [p.x for p in m.plot.boundary], [p.y for p in m.plot.boundary]
    w, d = max(xs) - min(xs), max(ys) - min(ys)  # the same house on a plot twice as wide (road on the same side)
    m.plot.boundary = [_Pt(x=min(xs), y=min(ys)), _Pt(x=min(xs) + 2 * w, y=min(ys)), _Pt(x=min(xs) + 2 * w, y=min(ys) + d), _Pt(x=min(xs), y=min(ys) + d)]
    m.plot.roads = []
    house = unary_union([Polygon([(p.x, p.y) for p in r.polygon]) for r in m.building.floors[0].rooms])
    assert _attach_side_porch(m)
    porch = next(r for r in m.building.floors[0].rooms if r.type.value == "car_porch")
    pp = Polygon([(p.x, p.y) for p in porch.polygon])
    assert pp.intersection(house).area < 1 and pp.distance(house) < 1  # beside the house, touching it
    d = derive_model(m)
    pr = next(r for r in d["floors"][0]["rooms"] if r["type"] == "car_porch")
    assert pr["clear_depth"] >= 5500 or pr["clear_width"] >= 5500
    codes = {i["code"] for i in validate_model(m, d) if i["severity"] == "error"}
    assert not codes & {"beyond_setback_line", "building_outside_plot", "room_overlap"}
