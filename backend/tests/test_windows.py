from app.designs import TEMPLATES, _make
from app.geometry.derive import derive_model
from app.geometry.validate import validate_model
from app.model.schema import BuildingModel


def test_every_template_kitchen_bedroom_living_has_a_window():
    # KPBR 2019 Rule 41(1), (3), (4): outside air directly or through a verandah (sit-out) up to 3 m wide
    for t in TEMPLATES:
        d = _make(t)
        assert d, f"{t[0]} did not generate"
        m = BuildingModel.model_validate(d["model"])
        derived = derive_model(m)
        names = {r["id"]: (r["name"], r["type"]) for fd in derived["floors"] for r in fd["rooms"]}
        bad = [names[i["entity_ids"][0]] for i in validate_model(m, derived) if i["code"] == "no_window"
               and names[i["entity_ids"][0]][1] in ("kitchen", "bedroom", "living")]
        assert not bad, f"{t[0]}: {bad}"


def test_kitchen_without_work_area_gets_a_back_door():
    from app.geometry.openings_auto import place_auto_openings
    t = next(x for x in TEMPLATES if x[0] == "3bhk-66x66")
    m = BuildingModel.model_validate(_make(t)["model"])
    f = m.building.floors[0]
    work = [r.id for r in f.rooms if r.type.value == "work_area"]
    f.rooms = [r for r in f.rooms if r.id not in work]
    place_auto_openings(m, f)
    d = derive_model(m)
    kitchen = next(r["id"] for r in d["floors"][0]["rooms"] if r["type"] == "kitchen")
    assert any(o["kind"] == "door" and o["room_id"] == kitchen and not o.get("other_room") and o["valid"] for o in d["floors"][0]["openings"])
