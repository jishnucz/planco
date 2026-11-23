"""Architectural common-sense checks: each defect is built on purpose and must be reported (and clean designs must not be)."""
import copy

import pytest

from app.designs import TEMPLATES, _make
from app.geometry.derive import derive_model
from app.geometry.plausibility import check
from app.geometry.validate import validate_model
from app.model.schema import BuildingModel


def load(tid):
    return BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == tid))["model"])


def codes(m, d=None):
    return {f["code"]: f for f in check(m, d or derive_model(m))}


@pytest.mark.parametrize("tid", [t[0] for t in TEMPLATES])
def test_gallery_designs_have_no_common_sense_defects(tid):
    m = load(tid)
    assert not [f for f in check(m, derive_model(m)) if f["level"] in ("critical", "major")]


def test_stair_ending_at_the_ceiling_is_critical_and_blocks_strict_edits():
    m = load("3bhk-40x55-2f")
    up = m.building.floors[1]
    up.rooms = [r for r in up.rooms if r.type.value != "staircase"]
    f = codes(m)["stair_no_upper_connection"]
    assert f["level"] == "critical" and f["fix"] and f["why"] and f["at"]
    assert any(i["code"] == "stair_no_upper_connection" and i["severity"] == "error" for i in validate_model(m, derive_model(m)))


def test_door_swinging_into_a_wc_and_narrow_passage_and_gate():
    m = load("newgen-3bhk-2f-porch")
    d = derive_model(m)
    f0 = d["floors"][0]
    # a WC placed right in a door's swing
    from app.geometry import fixtures
    door = next(o for o in f0["openings"] if o.get("door") and o.get("other_room"))
    hx, hy = door["door"]["hinge"]
    orig = fixtures.floor_fixtures
    fixtures_hit = [{"kind": "wc", "room_id": door["room_id"], "box": (hx - 300, hy - 300, hx + 300, hy + 300), "face": (0, 1)}]
    import app.geometry.plausibility as pl
    pl.floor_fixtures = lambda fd: fixtures_hit if fd is f0 else orig(fd)
    try:
        assert codes(m, d)["door_hits_fixture"]["level"] == "major"
    finally:
        pl.floor_fixtures = orig
    # a 0.75 m passage
    d2 = copy.deepcopy(d)
    passage = next((r for fd in d2["floors"] for r in fd["rooms"] if r["type"] == "passage"), None) or d2["floors"][0]["rooms"][0]
    passage["type"], passage["clear_width"] = "passage", 750.0
    assert codes(m, d2)["passage_too_narrow"]["level"] == "moderate"
    # a 2 m gate for a car
    d3 = copy.deepcopy(d)
    (ax, ay), (bx, by) = d3["site"]["works"]["parking"]["gate"]
    d3["site"]["works"]["parking"]["gate"] = [(ax, ay), (ax + (bx - ax) * 2000 / max(abs(bx - ax) + abs(by - ay), 1), ay + (by - ay) * 2000 / max(abs(bx - ax) + abs(by - ay), 1))]
    assert codes(m, d3)["gate_too_narrow"]["level"] == "major"


def test_room_reachable_only_through_a_bedroom():
    m = load("2bhk-35x55")
    d = derive_model(m)
    f0 = d["floors"][0]
    rooms = {r["id"]: r for r in f0["rooms"]}
    bed = next(r for r in f0["rooms"] if r["type"] == "bedroom")
    victim = next(r for r in f0["rooms"] if r["type"] == "kitchen")
    # rewire: the kitchen's doors now only lead into the bedroom
    for o in f0["openings"]:
        if victim["id"] in (o["room_id"], o.get("other_room")) and o["kind"] in ("door", "opening"):
            o["valid"] = False
    f0["openings"].append({"id": "X", "kind": "door", "room_id": victim["id"], "other_room": bed["id"], "valid": True, "tag": "DX", "width": 900})
    assert rooms[victim["id"]]
    assert "access_through_bedroom" in codes(m, d)
