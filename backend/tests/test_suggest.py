"""Suggested fixes: found by the checks, never applied by them; applying one is an ordinary edit."""
from pydantic import TypeAdapter

from app.designs import TEMPLATES, _brief, _make
from app.geometry.generator import generate_layouts
from app.geometry.derive import derive_model
from app.geometry.operations import Operation, apply_operations
from app.geometry.suggest import suggestions, terrace_access, ventilation_table
from app.model.schema import BuildingModel


def _ops(m, ops):
    return apply_operations(m, TypeAdapter(list[Operation]).validate_python(ops))[0]


def _raw(tid: str) -> BuildingModel:
    """The layout as generated, before the gallery applies the app's own fixes (this one has a terrace without a door)."""
    return generate_layouts(_brief(next(t for t in TEMPLATES if t[0] == tid)), count=1, seed=11).models[0]


def _analyse(m):
    d = derive_model(m)
    v = ventilation_table(m, d, 0.1)
    return d, v, terrace_access(m, d), suggestions(m, d, v, terrace_access(m, d))


def test_terrace_without_a_door_gets_a_suggested_door_that_works_when_applied():
    m = _raw("newgen-3bhk-2f-porch")
    before = m.model_dump()
    _, _, terraces, sugg = _analyse(m)
    assert m.model_dump() == before  # checking changes nothing
    s = next(x for x in sugg if x["kind"] == "terrace")
    assert terraces and not terraces[0]["has_door"] and s["proposal"]
    m2 = _ops(m, s["proposal"]["ops"])
    _, _, terraces2, sugg2 = _analyse(m2)
    assert terraces2[0]["has_door"] and not any(x["kind"] == "terrace" for x in sugg2)


def test_room_without_window_gets_a_suggestion_not_an_automatic_window():
    m = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == "3bhk-66x66"))["model"])
    f = m.building.floors[0]
    bed = next(r for r in f.rooms if r.type.value == "bedroom")
    f.openings = [o for o in f.openings if not (o.room_id == bed.id and o.kind in ("window", "ventilator"))]
    _, vent, _, sugg = _analyse(m)
    row = next(r for r in vent if r["room_id"] == bed.id)
    assert row["status"] == "issue" and row["windows"] == 0
    s = next(x for x in sugg if x["key"] == f"ventilation:{bed.id}")
    assert s["proposal"]["ops"][0]["kind"] == "window"
    assert not any(o.room_id == bed.id and o.kind == "window" for o in m.building.floors[0].openings)  # not inserted
    m2 = _ops(m, s["proposal"]["ops"])
    assert next(r for r in _analyse(m2)[1] if r["room_id"] == bed.id)["status"] != "issue"


def test_dismissing_a_suggestion_changes_nothing_but_the_list_and_can_be_undone():
    m = _raw("newgen-3bhk-2f-porch")
    key = next(x for x in _analyse(m)[3] if x["kind"] == "terrace")["key"]
    m2 = _ops(m, [{"op": "dismiss_finding", "key": key}])
    assert m2.building.model_dump() == m.building.model_dump()
    assert next(x for x in _analyse(m2)[3] if x["key"] == key)["dismissed"]
    m3 = _ops(m2, [{"op": "dismiss_finding", "key": key, "restore": True}])
    assert not next(x for x in _analyse(m3)[3] if x["key"] == key)["dismissed"]
