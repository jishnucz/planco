"""The well, septic tank and pits never stand on the approach from the road to the front door (sit-out steps or main door)."""
import pytest

from app.designs import TEMPLATES, _make
from app.geometry.derive import derive_model
from app.geometry.services import place_services, shape
from app.geometry.site_works import entrance_zones
from app.model.schema import BuildingModel

KINDS = ["septic_tank", "well", "soak_pit", "rainwater_pit"]


@pytest.mark.parametrize("tid", [t[0] for t in TEMPLATES])
def test_services_keep_off_the_way_in(tid):
    m = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == tid))["model"])
    placed, notes = place_services(m, KINDS)
    d = derive_model(placed)
    approach = entrance_zones(d["floors"][0], placed.plot.road_side)
    for sv in placed.plot.services:
        assert not any(shape(sv).intersects(z) for z in approach), (tid, sv.kind)
    if d["plot"]["area"] > 230e6:  # the three smallest templates (up to 40 x 60 ft) had no room for a well before this rule either
        assert any(s.kind == "well" for s in placed.plot.services), (tid, notes)  # still room for the well somewhere else
