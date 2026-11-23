import math

import pytest
from shapely.geometry import Polygon

from app.geometry.derive import TREAD_DESIGN, stair_geometry


@pytest.mark.parametrize("kind,size,fits", [
    ("u", (2400, 5500), True), ("l", (2600, 4000), True), ("straight", (1100, 4400), True),
    ("l", (1800, 3000), False), ("straight", (1100, 3500), False),
])
@pytest.mark.parametrize("entry", [None, (0, 300), (2400, 5000)])
def test_every_kind_climbs_one_storey_inside_the_room(kind, size, fits, entry):
    w, h = size
    clear = Polygon([(0, 0), (w, 0), (w, h), (0, h)])
    s = stair_geometry(clear, 3000, entry, kind=kind)
    assert s["kind"] == kind and s["fits"] is fits
    flights = s["flights"]
    if kind == "straight":
        assert len(flights) == 1 and not s["landings"]
    else:
        assert len(flights) == 2 and len(s["landings"]) == 1
    assert len(s["rails"]) == len(flights)
    if fits:  # one tread line per riser: the last riser of each flight steps onto a landing or the floor above
        assert sum(len(f) for f in flights) == s["risers"]
    for f in flights:
        for l0, l1 in zip(f, f[1:]):  # treads 250 mm apart, in walking order
            m0 = ((l0[0][0] + l0[1][0]) / 2, (l0[0][1] + l0[1][1]) / 2)
            m1 = ((l1[0][0] + l1[1][0]) / 2, (l1[0][1] + l1[1][1]) / 2)
            assert math.dist(m0, m1) == pytest.approx(TREAD_DESIGN)
    pts = [p for f in flights for ln in f for p in ln] + list(s["well"]) + [p for r in s["landings"] for p in r]
    assert all(-1 <= x <= w + 1 and -1 <= y <= h + 1 for x, y in pts)
    assert math.hypot(*s["exit_dir"]) == pytest.approx(1)
    if entry is not None and fits:  # the first step is at the door end
        first = flights[0][0]
        mid = ((first[0][0] + first[1][0]) / 2, (first[0][1] + first[1][1]) / 2)
        assert math.dist(mid, entry) < max(w, h) / 2 + 600


def test_room_keeps_its_stair_kind():
    from app.geometry.derive import derive_model
    from app.geometry.operations import UpdateRoom, apply_operation
    from app.model.schema import RoomType
    from tests.conftest import plot_model, rect_room
    m = plot_model()
    m.building.floors[0].rooms = [rect_room("Stair", RoomType.staircase, 2000, 2000, 4800, 6500, rid="S")]
    res = apply_operation(m, UpdateRoom(room_id="S", stair_kind="l"))
    assert res.ok
    assert derive_model(res.model)["floors"][0]["rooms"][0]["stair"]["kind"] == "l"
