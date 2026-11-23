"""Heights the user sets (plinth, ceiling, slab, parapet) stack the storeys and show in the section as on permit sheets."""
import pytest
from pydantic import TypeAdapter, ValidationError

from app.geometry.derive import derive_model
from app.geometry.elevation import section_aa
from app.geometry.operations import Operation, apply_operations


def _ops(*ops):
    return TypeAdapter(list[Operation]).validate_python(list(ops))


def test_heights_stack_the_storeys_and_show_in_the_section(two_rooms):
    m, res = apply_operations(two_rooms, _ops({"op": "add_floor", "name": "First Floor"},
                                              {"op": "set_heights", "plinth": 600, "ceiling": 3050, "slab": 100, "parapet": 1050}))
    assert all(r.ok for r in res), [r.message for r in res]
    b = m.building
    assert (b.plinth_height, b.walls.height, b.roof.slab_thickness, b.roof.parapet) == (600, 3050, 100, 1050)
    assert [(f.elevation, f.floor_height) for f in b.floors] == [(0, 3150), (3150, 3150)]
    sec = section_aa(m, derive_model(m))
    values = [round(d["value"]) for d in sec["dims"]]
    assert values[:4] == [600, 3050, 100, 3050]  # plinth, ground-floor ceiling, its slab, first-floor ceiling
    marks = [t["text"] for t in sec["texts"] if t["text"].endswith(("GL", "FFL", "ROOF"))]
    assert marks == ["±0.00 GL", "+0.60 FFL", "+3.75 FFL", "+6.90 ROOF"]


@pytest.mark.parametrize("bad", [{"ceiling": 1500}, {"slab": 20}, {"plinth": -1}])
def test_impossible_heights_are_refused(bad):
    with pytest.raises(ValidationError):
        _ops({"op": "set_heights", **bad})


def test_the_section_shows_the_staircase_flights():
    """A two-storey design whose section passes through the stair: the flights are drawn, rising one storey."""
    from app.designs import design
    from app.model.schema import BuildingModel
    m = BuildingModel.model_validate(design("modern-3bhk-30x50-2f")["model"])
    sec = section_aa(m, derive_model(m))
    stairs = [p for p in sec["polys"] if p["kind"] == "stair"]
    assert stairs, "no staircase in the section"
    zs = [q[1] for p in stairs for q in p["pts"]]
    plinth, storey = m.building.plinth_height, m.building.floors[0].floor_height
    assert min(zs) >= plinth - 200 and max(zs) <= plinth + storey + 1


def test_the_drawing_notes_give_the_stair_details():
    from app.designs import design
    from app.geometry.elevation import vertical_drawings
    from app.model.schema import BuildingModel
    m = BuildingModel.model_validate(design("modern-3bhk-30x50-2f")["model"])
    d = derive_model(m)
    note = next(n for n in vertical_drawings(m, d)["notes"] if n.startswith("Stair:"))
    st = next(r["stair"] for f in d["floors"] for r in f["rooms"] if r.get("stair"))
    assert f"{st['risers']} risers" in note and f"width {st['flight_width']:.0f} mm" in note
    assert abs(st["risers"] * st["riser_height"] - m.building.floors[0].floor_height) < 1  # the risers make up the storey
