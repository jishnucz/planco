import pytest

from app.geometry.derive import derive_model
from app.geometry.validate import validate_model
from app.model.schema import Opening, Point, RoomType
from tests.conftest import rect_room


def codes(model):
    return {i["code"] for i in validate_model(model, derive_model(model))}


def test_walls_derived_without_duplicates(two_rooms):
    f = derive_model(two_rooms)["floors"][0]
    walls = f["walls"]
    interior = [w for w in walls if w["kind"] == "interior"]
    exterior = [w for w in walls if w["kind"] == "exterior"]
    assert len(interior) == 1 and interior[0]["thickness"] == 115
    assert interior[0]["rooms"] == ["R-bed", "R-liv"]
    # bottom and top lines each split at the shared wall: 2 + 2, plus left and right
    assert len(exterior) == 6
    assert all(w["thickness"] == 230 for w in exterior)
    keys = {(round(w["a"][0]), round(w["a"][1]), round(w["b"][0]), round(w["b"][1])) for w in walls}
    assert len(keys) == len(walls)


def test_clear_dimensions_and_areas(two_rooms):
    f = derive_model(two_rooms)["floors"][0]
    liv = next(r for r in f["rooms"] if r["id"] == "R-liv")
    # 4000 centreline minus 115 (half exterior) minus 57.5 (half interior) in X; minus 230 in Y
    assert liv["clear_width"] == pytest.approx(4000 - 115 - 57.5)
    assert liv["clear_depth"] == pytest.approx(4000 - 230)
    assert liv["clear_area"] == pytest.approx((4000 - 172.5) * 3770)
    a = f["areas"]
    # built-up = outer face of walls
    assert a["enclosed_builtup"] == pytest.approx((7500 + 230) * (4000 + 230))
    assert a["carpet"] == pytest.approx(sum(r["clear_area"] for r in f["rooms"]))


def test_valid_layout_has_no_geometry_errors(two_rooms):
    two_rooms.building.floors[0].openings = [
        Opening(kind="door", room_id="R-liv", edge=0, offset=1500, width=1000),  # S wall: exterior door
        Opening(kind="door", room_id="R-bed", edge=3, offset=1000, width=900),   # W edge = shared wall
        Opening(kind="window", room_id="R-liv", edge=2, offset=1200, width=1500),
        Opening(kind="window", room_id="R-bed", edge=1, offset=1200, width=1500),
    ]
    d = derive_model(two_rooms)
    errors = [i for i in validate_model(two_rooms, d) if i["severity"] == "error"]
    assert errors == []
    door = next(o for o in d["floors"][0]["openings"] if o["room_id"] == "R-bed" and o["kind"] == "door")
    assert door["other_room"] == "R-liv"
    assert door["thickness"] == 115


def test_overlap_detected(two_rooms):
    two_rooms.building.floors[0].rooms[1] = rect_room("Bedroom", RoomType.bedroom, 5500, 4000, 9500, 8000, rid="R-bed")
    assert "room_overlap" in codes(two_rooms)


def test_gap_and_disconnection_detected(two_rooms):
    f = two_rooms.building.floors[0]
    f.rooms.append(rect_room("Store", RoomType.store, 2000, 9000, 4000, 10000, rid="R-st"))
    assert "rooms_disconnected" in codes(two_rooms)
    # ring of rooms around a hole -> enclosed gap
    f.rooms = [
        rect_room("A", RoomType.other, 0, 0, 3000, 1000, rid="A"),
        rect_room("B", RoomType.other, 0, 2000, 3000, 3000, rid="B"),
        rect_room("C", RoomType.other, 0, 1000, 1000, 2000, rid="C"),
        rect_room("D", RoomType.other, 2000, 1000, 3000, 2000, rid="D"),
    ]
    assert "room_gap" in codes(two_rooms)


def test_invalid_polygon_detected(two_rooms):
    bow = [Point(x=0, y=0), Point(x=1000, y=1000), Point(x=1000, y=0), Point(x=0, y=1000)]
    two_rooms.building.floors[0].rooms[0].polygon = bow
    assert "room_invalid_polygon" in codes(two_rooms)


def test_opening_must_fit_host_wall(two_rooms):
    f = two_rooms.building.floors[0]
    f.openings = [Opening(kind="window", room_id="R-liv", edge=0, offset=3500, width=1500)]
    assert "opening_outside_edge" in codes(two_rooms)
    f.openings = [Opening(kind="door", room_id="R-liv", edge=1, offset=-10, width=900)]
    assert "opening_outside_edge" in codes(two_rooms)


def test_opening_at_junction_rejected(three_rooms):
    # Living's N edge runs from x=6000 to 2000 (CCW). A window spanning the corner region is too close.
    f = three_rooms.building.floors[0]
    f.openings = [Opening(kind="window", room_id="R-liv", edge=2, offset=0, width=1000)]
    assert "opening_at_junction" in codes(three_rooms)


def test_overlapping_openings(two_rooms):
    f = two_rooms.building.floors[0]
    f.openings = [Opening(kind="window", room_id="R-liv", edge=0, offset=600, width=1500, id="O1"),
                  Opening(kind="window", room_id="R-liv", edge=0, offset=1500, width=1500, id="O2")]
    assert "openings_overlap" in codes(two_rooms)


def test_unreachable_room(two_rooms):
    two_rooms.building.floors[0].openings = [Opening(kind="door", room_id="R-liv", edge=0, offset=1500, width=1000)]
    assert "room_unreachable" in codes(two_rooms)


def test_building_outside_plot(two_rooms):
    two_rooms.building.floors[0].rooms[1] = rect_room("Bedroom", RoomType.bedroom, 6000, 4000, 12500, 8000, rid="R-bed")
    c = codes(two_rooms)
    assert "building_outside_plot" in c


def test_setback_line_violation(two_rooms):
    two_rooms.plot.setbacks.right = 3000  # building outer face at 9615 -> 2385 mm from boundary at 12000
    assert "beyond_setback_line" in codes(two_rooms)


def test_l_shaped_room_area():
    from tests.conftest import plot_model
    from app.geometry import core
    m = plot_model()
    pts = [(2000, 2000), (6000, 2000), (6000, 4000), (4000, 4000), (4000, 6000), (2000, 6000)]
    m.building.floors[0].rooms = [rect_room("x", RoomType.other, 0, 0, 1, 1, rid="L")]
    m.building.floors[0].rooms[0].polygon = core.to_points(pts)
    r = derive_model(m)["floors"][0]["rooms"][0]
    assert r["centerline_area"] == pytest.approx(12_000_000)
    assert r["is_rect"] is False
    assert "overall" in r["label"]


def test_stair_geometry_reports_fit():
    from tests.conftest import plot_model
    m = plot_model()
    m.building.floors[0].rooms = [rect_room("Stair", RoomType.staircase, 2000, 2000, 4600, 6500, rid="S")]
    s = derive_model(m)["floors"][0]["rooms"][0]["stair"]
    assert s["risers"] == 16 and s["riser_height"] == pytest.approx(187.5)
    assert s["fits"] is True
    m.building.floors[0].rooms = [rect_room("Stair", RoomType.staircase, 2000, 2000, 4600, 4000, rid="S")]
    assert derive_model(m)["floors"][0]["rooms"][0]["stair"]["fits"] is False
