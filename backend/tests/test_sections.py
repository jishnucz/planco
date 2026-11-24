"""Section A-A as the AE reads it: sloped roofs follow the real roof along the cut, an open sit-out keeps its floor and
slab, names fit their rooms; the key plan states only what is known."""
import pytest

from app.designs import design
from app.export.sheet_data import keyplan
from app.geometry.derive import derive_model
from app.geometry.elevation import section_aa
from app.model.schema import BuildingModel


def _section(did: str):
    m = BuildingModel.model_validate(design(did)["model"])
    return m, section_aa(m, derive_model(m))


@pytest.mark.parametrize("did", ["kerala-traditional-3bhk", "2bhk-40x60-porch", "4bhk-50x70-2f"])
def test_a_hip_roof_rises_from_the_eaves_on_both_sides(did):
    _, sec = _section(did)
    roof = next(p for p in sec["polys"] if p["kind"] == "roof-cut")["pts"]
    zs = [z for _, z in roof]
    assert zs[0] == pytest.approx(zs[-1]) and max(zs) > zs[0] + 500  # eave, up to the ridge, back down to the eave


def test_a_cut_along_a_gable_meets_the_gable_walls():
    _, sec = _section("3bhk-35x60-2f")
    roof = next(p for p in sec["polys"] if p["kind"] == "roof-cut")["pts"]
    walls = [r for r in sec["rects"] if r["kind"] == "cut-wall" and r["z1"] > roof[0][1] - 1]
    assert len(walls) == 2  # the two gable end walls reach the roof line, on the outer walls (not the eave tips)
    assert all(roof[0][0] < (w["h0"] + w["h1"]) / 2 < roof[-1][0] for w in walls)


def test_an_open_sitout_at_the_front_keeps_its_floor_and_slab():
    _, sec = _section("newgen-2bhk-40x60-porch")
    sit = next(t for t in sec["texts"] if t["text"] == "SIT-OUT")["at"][0]
    plinth = next(r for r in sec["rects"] if r["kind"] == "plinth-fill")
    assert plinth["h0"] < sit < plinth["h1"]


def test_a_long_name_in_a_narrow_room_is_split_to_fit():
    from app.designs import TEMPLATES, _brief
    from app.geometry.generator import generate_layouts
    m = generate_layouts(_brief(next(t for t in TEMPLATES if t[0] == "3bhk-35x60-2f")), count=1, seed=11).models[0]
    sec = section_aa(m, derive_model(m))
    texts = [t["text"] for t in sec["texts"]]
    assert "TOILET FF2 (ATTACHED)" not in texts and "(ATTACHED)" in texts


def test_key_plan_states_only_what_is_known():
    m = BuildingModel.model_validate(design("2bhk-35x55")["model"])
    kp = keyplan(m)
    assert kp["road_side"] == "S" and "4.00 M WIDE" in kp["road"] and kp["coords"] == "" and kp["place"] == ""
    m.plot.village, m.plot.local_body_name = "Mala", "Mala Grama Panchayath"
    m.plot.location.lat, m.plot.location.lng = 10.24, 76.27
    kp = keyplan(m)
    assert kp["place"] == "MALA VILLAGE, MALA GRAMA PANCHAYATH" and kp["coords"] == "10.240000, 76.270000"
