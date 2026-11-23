import pytest

from app.geometry.derive import derive_model
from app.geometry.generator import generate_layouts
from app.geometry.validate import validate_model
from app.model.schema import Requirements
from tests.conftest import plot_model


def errors(m):
    return [i for i in validate_model(m, derive_model(m)) if i["severity"] == "error"]


def test_demo_generation_is_valid(demo_inputs_model):
    res = generate_layouts(demo_inputs_model, count=3, seed=1)
    assert res.models, res.conflicts
    for m in res.models:
        assert errors(m) == [], errors(m)
        meas = derive_model(m)["plot"]["setbacks_measured"]["relative"]
        sb = m.plot.setbacks
        for side in ("front", "rear", "left", "right"):
            assert meas[side] + 1 >= getattr(sb, side), side


def test_locked_dimensions_met_or_reported(demo_inputs_model):
    res = generate_layouts(demo_inputs_model, count=2, seed=1)
    for m in res.models:
        master = next(r for r in derive_model(m)["floors"][0]["rooms"] if r["name"] == "Master Bedroom")
        met = master["clear_width"] == pytest.approx(3657.6, abs=1) and master["clear_depth"] == pytest.approx(3657.6, abs=1)
        assert met or any("Master Bedroom" in c for c in m.generation.conflicts)
        assert master["locked"]


def test_generation_is_deterministic(demo_inputs_model):
    a = generate_layouts(demo_inputs_model, count=1, seed=5).models[0]
    b = generate_layouts(demo_inputs_model, count=1, seed=5).models[0]
    pa = [[(p.x, p.y) for p in r.polygon] for r in a.building.floors[0].rooms]
    pb = [[(p.x, p.y) for p in r.polygon] for r in b.building.floors[0].rooms]
    assert pa == pb


@pytest.mark.parametrize("road", ["N", "E", "W"])
def test_other_road_sides(road):
    m = plot_model(14000, 14000, road=road)
    m.requirements = Requirements(bedrooms=2, attached_baths=1, common_baths=1)
    res = generate_layouts(m, count=1, seed=2)
    assert res.models, res.conflicts
    assert errors(res.models[0]) == []


def test_infeasible_program_is_reported_not_faked():
    m = plot_model(9000, 12000)
    m.requirements = Requirements(bedrooms=5, attached_baths=5, common_baths=2, staircase=True)
    res = generate_layouts(m, count=2)
    assert res.models == []
    assert any("buildable footprint" in c or "No layout" in c for c in res.conflicts)


def test_missing_road_side_asks_question():
    m = plot_model()
    m.plot.road_side = None
    res = generate_layouts(m)
    assert res.models == [] and any("road" in q for q in res.questions)


def test_assumptions_recorded_for_missing_setbacks():
    m = plot_model()
    m.plot.setbacks.front = None
    m.requirements = Requirements(bedrooms=2, attached_baths=1, common_baths=1)
    res = generate_layouts(m, count=1)
    assert res.models
    assert any(a.category == "setback" for a in res.models[0].assumptions)


def _brief(text):
    from app.ai.assistant import apply_site_updates
    from app.ai.offline import parse_instruction
    from app.model.schema import BuildingModel
    p = parse_instruction(text)
    m = apply_site_updates(BuildingModel(), p.site_updates.model_dump(exclude_none=True))
    for k, v in p.requirement_updates.model_dump(exclude_none=True).items():
        setattr(m.requirements, k, v)
    return m


@pytest.mark.parametrize("text", [
    "3 bedroom two storey house with 3 toilets, plot 35 by 60 feet, road on the north 4 m",
    "4 bedroom two storey house with 4 toilets, plot 50 by 70 feet, road on the east 6 m",
])
def test_two_storey_layouts_stack_the_staircase_and_reach_every_room(text):
    from app.geometry.derive import derive_model
    from app.geometry.generator import generate_layouts
    from app.geometry.validate import validate_model
    from app.model.schema import RoomType
    m = _brief(text)
    res = generate_layouts(m, 2)
    assert res.models, res.conflicts
    for mm in res.models:
        gf, ff = mm.building.floors
        assert ff.level == 1 and ff.elevation == gf.floor_height
        stairs = [[(p.x, p.y) for p in r.polygon] for f in (gf, ff) for r in f.rooms if r.type == RoomType.staircase]
        assert len(stairs) == 2 and stairs[0] == stairs[1]
        beds = sum(1 for f in (gf, ff) for r in f.rooms if r.type == RoomType.bedroom)
        assert beds == m.requirements.bedrooms
        errors = [i for i in validate_model(mm, derive_model(mm)) if i["severity"] == "error"]
        assert not errors, errors


def test_toilet_count_is_kept_across_floors():
    from app.geometry.generator import generate_layouts
    from app.model.schema import RoomType
    m = _brief("4 bedroom two storey house with 4 toilets, plot 50 by 70 feet, road on the east 6 m")
    mm = generate_layouts(m, 1).models[0]
    assert sum(1 for f in mm.building.floors for r in f.rooms if r.type == RoomType.bath) == 4
