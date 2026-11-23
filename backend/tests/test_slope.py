import pytest

from app.geometry.derive import derive_model
from app.geometry.site_works import ground_level, level_marks
from app.model.schema import Point, RoomType
from app.quantities import compute_quantities
from tests.conftest import plot_model, rect_room


@pytest.mark.parametrize("road,p,expect", [("S", (6000, 0), 0), ("S", (6000, 18000), 900), ("S", (6000, 9000), 450),
                                            ("N", (6000, 18000), 0), ("W", (12000, 5000), 900), ("E", (3000, 5000), 675)])
def test_ground_rises_evenly_from_the_road_side(road, p, expect):
    m = plot_model(12000, 18000, road=road)
    m.plot.back_level_mm = 900
    assert ground_level(m.plot, p) == pytest.approx(expect)


def test_level_plot_has_no_marks_or_earthwork():
    m = plot_model()
    m.building.floors[0].rooms = [rect_room("Living", RoomType.living, 3000, 4000, 8000, 9000)]
    assert level_marks(m.plot) == [] and ground_level(m.plot, (5000, 5000)) == 0
    assert not any(i["id"] == "earthwork-level" for i in compute_quantities(m)["items"])


def test_sloping_plot_earthwork_is_cutting_uphill():
    m = plot_model(12000, 18000)
    m.building.floors[0].rooms = [rect_room("Living", RoomType.living, 3000, 4000, 8000, 9000)]
    m.plot.back_level_mm = 1800  # 0.1 m per metre of depth
    q = compute_quantities(m, derive_model(m))
    item = next(i for i in q["items"] if i["id"] == "earthwork-level")
    assert "cutting" in item["description"]
    pad = derive_model(m)["floors"][0]["_shapes"]["outer"]
    assert item["quantity"] == pytest.approx(pad.area / 1e6 * 0.1 * pad.centroid.y / 1000, rel=0.02)
    assert [t for t, _ in level_marks(m.plot)] == ["GL +0.00 (road side)", "GL +1.80"]
