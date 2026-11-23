import copy

from app.demo import demo_model
from app.geometry.derive import derive_model
from app.rules.completeness import check_completeness
from app.rules.engine import evaluate_rules, load_ruleset


def by_id(res):
    return {r["rule_id"]: r for r in res["results"] if r["rule_id"]}


def test_unverified_rules_never_pass_or_fail():
    m = demo_model()
    res = evaluate_rules(m, derive_model(m))
    statuses = {r["status"] for r in res["results"]}
    assert "pass" not in statuses and "fail" not in statuses
    front = by_id(res)["KBR-YARD-FRONT"]
    assert front["status"] == "requires_review" and front["indicative"] in ("pass", "fail")
    # the value was compared with the official gazette, but that is not a professional verification: still no pass/fail
    assert front["source"]["document"] and front["verification"]["status"] == "source_checked" and "Rule 26(4)" in front["message"]
    assert "compliance" in res["compliance_claim"].lower()


def test_verified_rule_reports_pass_fail():
    m = demo_model()
    rs = load_ruleset()
    rs = copy.deepcopy(rs)
    for r in rs["rules"]:
        r["verification"]["status"] = "verified"
    res = by_id(evaluate_rules(m, derive_model(m), rs))
    assert res["KBR-YARD-FRONT"]["status"] in ("pass", "fail")
    # make the front rule impossible to meet
    for r in rs["rules"]:
        if r["id"] == "KBR-YARD-FRONT":
            r["params"]["min_m"] = 50
    res = by_id(evaluate_rules(m, derive_model(m), rs))
    assert res["KBR-YARD-FRONT"]["status"] == "fail"


def test_unknown_local_body_needs_info():
    m = demo_model()
    m.plot.local_body_type = "unknown"
    res = evaluate_rules(m, derive_model(m))
    assert all(r["status"] in ("needs_info", "not_implemented") for r in res["results"])
    assert "Grama Panchayat" in res["results"][0]["message"]


def test_ruleset_selected_by_local_body():
    m = demo_model()
    assert evaluate_rules(m, derive_model(m))["ruleset_id"] == "kpbr-2019-a1"
    m.plot.local_body_type = "municipality"
    res = evaluate_rules(m, derive_model(m))
    assert res["ruleset_id"] == "kmbr-2019-a1"
    assert "Municipality" in by_id(res)["KBR-YARD-FRONT"]["source"]["document"]


def test_unconfigured_state_needs_info():
    m = demo_model()
    m.plot.jurisdiction = "IN-TN"
    m.plot.local_body_type = "municipality"
    res = evaluate_rules(m, derive_model(m))
    assert res["ruleset_id"] == "tncdbr-2019-a1"
    assert not [r for r in res["results"] if r["status"] in ("pass", "fail", "requires_review")]
    m.plot.jurisdiction = "IN-XX"
    assert evaluate_rules(m, derive_model(m))["results"][0]["status"] == "needs_info"


def test_far_and_side_yards_follow_the_gazette_tables():
    m = demo_model()
    r = by_id(evaluate_rules(m, derive_model(m)))
    assert r["KBR-FAR"]["status"] == "requires_review" and r["KBR-FAR"]["required"] == 2.5  # Table 6, Category II (the lower value)
    from app.rules.engine import load_ruleset
    rules = {x["id"]: x for x in load_ruleset("kpbr-2019-a1")["rules"]}
    assert rules["KBR-YARD-SIDE-1"]["params"]["min_m"] == 1.0 and rules["KBR-YARD-SIDE-2"]["params"]["min_m"] == 1.0  # Table 4 col (2)
    assert rules["KBR-HABITABLE-ROOM-SIZE"]["verification"]["status"] == "drafting_default"
    assert "Drafting check" in r["KBR-HABITABLE-ROOM-SIZE"]["message"]


def test_parking_bay_size_rule_29():
    from app.designs import TEMPLATES, _make
    from app.model.schema import BuildingModel
    m = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == "newgen-3bhk-2f-porch"))["model"])
    m.plot.local_body_type = "panchayat"
    bay = by_id(evaluate_rules(m, derive_model(m)))["KBR-PARKING-BAY"]
    assert bay["status"] == "requires_review" and bay["indicative"] == "pass"  # the generated porch is at least 15 m2 and 5.5 m long
    assert "Rule 29(1)" in bay["source"]["clause"]


def test_missing_road_side_needs_info():
    m = demo_model()
    m.plot.road_side = None
    r = by_id(evaluate_rules(m, derive_model(m)))
    assert r["KBR-YARD-FRONT"]["status"] == "needs_info"


def test_completeness_and_conflicts():
    m = demo_model()
    m.plot.stated_area_m2 = 300  # geometry says ~223
    m.plot.road_side = None
    c = check_completeness(m)
    assert any(x["field"] == "plot.stated_area_m2" for x in c["conflicts"])
    assert not c["ready_to_generate"]
    assert any(x["field"] == "plot.road_side" for x in c["blocking"])


def test_rule_checks_can_be_switched_off_without_changing_the_drawings(tmp_path):
    import ezdxf
    from app.export.dxf_export import export_dxf
    m = demo_model()
    on = evaluate_rules(m, derive_model(m))
    assert on["results"]
    off_model = m.model_copy(deep=True)
    off_model.project.rule_checks = False
    off = evaluate_rules(off_model, derive_model(off_model))
    assert off.get("off") and off["results"] == []
    export_dxf(m, tmp_path / "on.dxf")
    export_dxf(off_model, tmp_path / "off.dxf")
    sig = lambda p: sorted((e.dxftype(), e.dxf.layer) for e in ezdxf.readfile(p).modelspace())  # noqa: E731
    assert sig(tmp_path / "on.dxf") == sig(tmp_path / "off.dxf")  # same drawing either way


def test_average_yard_is_the_yard_area_over_its_width():
    """Kerala rules (amended 29.10.2025) set a minimum and an average for each yard; the average is the yard's area over its width."""
    import pytest
    from shapely.geometry import Polygon
    from app.geometry.derive import average_setbacks
    plot = [(0, 0), (10000, 0), (10000, 20000), (0, 20000)]
    # the front face is 3 m from the road for half the house's width and 5 m for the other half
    house = Polygon([(2000, 3000), (5000, 3000), (5000, 5000), (8000, 5000), (8000, 15000), (2000, 15000)])
    a = average_setbacks(plot, house)
    assert a["S"] == pytest.approx(4000, abs=1) and a["N"] == pytest.approx(5000, abs=1) and a["W"] == pytest.approx(2000, abs=1)
    assert 2000 < a["E"] < 5000


def test_a_small_plot_uses_the_small_plot_yards_and_the_average_counts():
    from app.model.schema import RoomType
    from tests.conftest import plot_model, rect_room
    m = plot_model(w=10000, d=12000)  # 120 m2 plot, a 68 m2 house: TABLE 4 row 2 (small plots)
    m.building.floors[0].rooms = [rect_room("Living", RoomType.living, 1000, 1500, 9000, 10000)]
    front = by_id(evaluate_rules(m, derive_model(m)))["KBR-YARD-FRONT"]
    assert "(small-plot values)" in front["message"] and "minimum 1.20 m" in front["message"]
    assert front["indicative"] == "fail"  # nearest 1.5 m meets the 1.2 m minimum, but the 1.5 m average misses 1.8 m
    big = plot_model(w=12000, d=18000)  # 216 m2: the ordinary A1 row, minimum 1.8 m and average 3 m
    big.building.floors[0].rooms = [rect_room("Living", RoomType.living, 1500, 3500, 10000, 12000)]
    f2 = by_id(evaluate_rules(big, derive_model(big)))["KBR-YARD-FRONT"]
    assert "(small-plot values)" not in f2["message"] and "minimum 1.80 m" in f2["message"] and f2["indicative"] == "pass"

