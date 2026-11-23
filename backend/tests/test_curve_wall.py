import math

import pytest

from app.geometry.derive import derive_model
from app.geometry.operations import CurveWall, apply_operation
from app.geometry.validate import validate_model
from app.model.schema import Opening, RoomType
from tests.conftest import plot_model, rect_room


def model():
    m = plot_model(20000, 20000)
    m.building.floors[0].rooms = [rect_room("Living", RoomType.living, 3000, 3000, 7000, 7000, rid="L"),
                                  rect_room("Bed", RoomType.bedroom, 7000, 3000, 10000, 7000, rid="B")]
    return m


def test_outside_wall_becomes_an_arc_bulging_out():
    m = model()
    r = apply_operation(m, CurveWall(room_id="L", side="S"))
    assert r.ok, r.message
    pts = [(p.x, p.y) for p in next(x for x in r.model.building.floors[0].rooms if x.id == "L").polygon]
    low = [p for p in pts if p[1] < 3000 - 1]
    assert len(low) >= 3 and min(y for _, y in low) == pytest.approx(3000 - 4000 / 6, abs=60)  # a sixth of the 4 m wall, out of the room
    centre = (5000, 3000 - 4000 / 6 + ((2000 ** 2 + (4000 / 6) ** 2) / (2 * 4000 / 6)))
    radii = [math.dist(p, centre) for p in low]
    assert max(radii) - min(radii) < 2  # on one circle
    d = derive_model(r.model)
    straight = derive_model(m)["floors"][0]["rooms"][0]["clear_area"]
    assert d["floors"][0]["rooms"][0]["clear_area"] > straight + 0.6 * 4000 * 4000 / 6 * 2 / 3  # the bulge adds floor area
    codes = lambda mm: sorted({i["code"] for i in validate_model(mm, derive_model(mm)) if i["severity"] == "error"})  # noqa: E731
    assert codes(r.model) == codes(m)  # rounding the wall adds no drawing errors


def test_a_shared_wall_or_a_wall_with_a_window_is_not_rounded():
    m = model()
    assert not apply_operation(m, CurveWall(room_id="L", side="E")).ok  # the bedroom is there
    m.building.floors[0].openings.append(Opening(kind="window", room_id="L", edge=0, offset=1000, width=1200, sill_height=900, height=1200))
    from app.geometry import core
    side = core.edge_side_name(*core.edge(core.to_xy(m.building.floors[0].rooms[0].polygon), 0))
    assert not apply_operation(m, CurveWall(room_id="L", side=side)).ok


def test_openings_on_later_walls_stay_on_their_wall():
    m = model()
    from app.geometry import core
    xy = core.to_xy(m.building.floors[0].rooms[0].polygon)
    s = core.find_edge_by_side(xy, "S")
    later = (s + 2) % len(xy)
    m.building.floors[0].openings.append(Opening(kind="window", room_id="L", edge=later, offset=1000, width=1200, sill_height=900, height=1200))
    before = core.edge(xy, later)
    r = apply_operation(m, CurveWall(room_id="L", side="S"))
    f = r.model.building.floors[0]
    o = f.openings[-1]
    assert core.edge(core.to_xy(f.rooms[0].polygon), o.edge) == before
