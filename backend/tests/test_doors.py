"""Door leaves that get in the way: found, explained, and cleared by the suggested change (never changed by itself)."""
import pytest
from pydantic import TypeAdapter
from shapely.geometry import Polygon

from app.designs import TEMPLATES, design
from app.geometry.derive import derive_model
from app.geometry.doors import door_conflicts, swing
from app.geometry.operations import Operation, apply_operations
from app.geometry.validate import validate_model
from app.model.schema import BuildingModel


def test_the_swing_is_a_quarter_circle_on_the_side_it_opens_to():
    o = {"start": (0.0, 0.0), "end": (900.0, 0.0), "inward": (0.0, 1.0), "thickness": 230.0}
    a = swing(o, "start", "in")
    assert a.area == pytest.approx(3.1416 * 900 ** 2 / 4, rel=0.03)
    assert a.bounds[1] >= 100 and a.bounds[0] >= -10  # into the room (y > 0), hinged at the start
    b = swing(o, "end", "out")
    assert b.bounds[3] <= -100 and b.bounds[2] <= 910  # the other way, hinged at the end
    assert isinstance(a, Polygon)


def _user_clash():
    """A sample house where the user has hung one door so that it hits something (the app never does this itself)."""
    m = BuildingModel.model_validate(design("2bhk-35x55")["model"])
    assert not door_conflicts(m, derive_model(m)["floors"])  # the app hangs its own doors clear of everything
    for door in [o for o in m.building.floors[0].openings if o.kind == "door"]:
        for hinge, way in (("start", "in"), ("end", "in"), ("start", "out"), ("end", "out")):
            trial = m.model_copy(deep=True)
            o = next(x for x in trial.building.floors[0].openings if x.id == door.id)
            o.hinge, o.swing, o.source = hinge, way, "user"
            if door_conflicts(trial, derive_model(trial)["floors"]):
                return trial
    raise AssertionError("no hinge / direction of any door makes a clash")


def test_a_clash_the_user_made_is_reported_with_a_fix_that_clears_it():
    m = _user_clash()
    d = derive_model(m)
    clash = door_conflicts(m, d["floors"])[0]
    assert clash["proposal"]
    assert any(i["code"] == clash["code"] and i["severity"] == "warning" for i in validate_model(m, d))
    fixed, _ = apply_operations(m, TypeAdapter(list[Operation]).validate_python(clash["proposal"]["ops"]))
    assert not [c for c in door_conflicts(fixed, derive_model(fixed)["floors"]) if c["key"] == clash["key"]]


def test_the_app_does_not_rehang_a_door_the_user_set():
    from app.geometry.doors import settle_auto_doors
    m = _user_clash()
    before = [(o.id, o.hinge, o.swing) for o in m.building.floors[0].openings]
    settle_auto_doors(m, m.building.floors[0])
    after = [(o.id, o.hinge, o.swing) for o in m.building.floors[0].openings]
    user = {o.id for o in m.building.floors[0].openings if o.source == "user"}
    assert [x for x in before if x[0] in user] == [x for x in after if x[0] in user]


def test_two_doors_that_swing_into_each_other():
    m = BuildingModel.model_validate(design("2bhk-35x55")["model"])
    f = m.building.floors[0]
    d = derive_model(m)
    doors = [o for o in d["floors"][0]["openings"] if o["kind"] == "door" and o.get("valid")]
    # every pair of doors in the plan, both ways round: a clash is reported exactly when the two swings overlap
    for a in doors:
        for b in doors:
            if a["id"] >= b["id"]:
                continue
            ma = next(o for o in f.openings if o.id == a["id"])
            mb = next(o for o in f.openings if o.id == b["id"])
            overlap = swing(a, ma.hinge, ma.swing).intersection(swing(b, mb.hinge, mb.swing)).area > 10_000
            found = any(c["code"] == "door_door_clash" and set(c["opening_ids"]) == {a["id"], b["id"]} for c in door_conflicts(m, d["floors"]))
            assert found == overlap


@pytest.mark.parametrize("did", [t[0] for t in TEMPLATES])
def test_every_sample_house_has_a_fix_for_each_door_clash(did):
    m = BuildingModel.model_validate(design(did)["model"])
    for c in door_conflicts(m, derive_model(m)["floors"]):
        assert c["proposal"] or c["no_fix"]
