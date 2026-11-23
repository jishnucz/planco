import math

import pytest

from app.geometry.derive import derive_model
from app.geometry.generator import generate_layouts
from app.geometry.survey import SurveyError, buildable_polygon, largest_axis_rectangle, quadrilateral_from_measurements
from app.geometry.validate import validate_model
from app.model.schema import Point, Requirements
from tests.conftest import plot_model


def test_rectangle_from_sides_and_diagonal():
    r = quadrilateral_from_measurements(12000, 18000, 12000, 18000, math.hypot(12000, 18000), bd=math.hypot(12000, 18000))
    pts = [(p["x"], p["y"]) for p in r["points"]]
    assert pts[1] == pytest.approx((12000, 0))
    assert pts[2] == pytest.approx((12000, 18000), abs=0.5)
    assert pts[3] == pytest.approx((0, 18000), abs=0.5)
    assert r["area_m2"] == pytest.approx(216.0, abs=0.01)
    assert r["corner_angles_deg"] == pytest.approx([90, 90, 90, 90], abs=0.1)
    assert abs(r["check_misclosure_mm"]) < 1 and r["warnings"] == []


def test_misclosure_and_impossible_measurements():
    r = quadrilateral_from_measurements(12000, 18000, 12000, 18000, math.hypot(12000, 18000), bd=21000)
    assert r["warnings"] and "Re-measure" in r["warnings"][0]
    with pytest.raises(SurveyError):
        quadrilateral_from_measurements(10000, 2000, 10000, 2000, 30000)


def test_buildable_region_uses_side_specific_setbacks():
    plot = [(0, 0), (12000, 0), (12000, 18000), (0, 18000)]
    reg = buildable_polygon(plot, "S", {"front": 3000, "rear": 1500, "left": 1200, "right": 1000})
    assert reg.bounds == pytest.approx((1200, 3000, 11000, 16500))
    reg_w = buildable_polygon(plot, "W", {"front": 3000, "rear": 1500, "left": 1200, "right": 1000})
    # road on the west: front is x=0, left (facing east) is north
    assert reg_w.bounds == pytest.approx((3000, 1000, 10500, 16800))


def test_irregular_plot_generation():
    # skewed four-sided plot measured on site (fictitious numbers)
    r = quadrilateral_from_measurements(15000, 21000, 13500, 20000, 26500)
    m = plot_model()
    m.plot.boundary = [Point(**p) for p in r["points"]]
    m.requirements = Requirements(bedrooms=2, attached_baths=1, common_baths=1)
    res = generate_layouts(m, count=2, seed=3)
    assert res.models, res.conflicts
    for alt in res.models:
        d = derive_model(alt)
        errs = [i for i in validate_model(alt, d) if i["severity"] == "error"]
        assert errs == [], errs
        assert any(a.category == "generation" and "Irregular" in a.text for a in alt.assumptions)


def test_largest_rectangle_in_triangle_like_region():
    from shapely.geometry import Polygon
    tri = Polygon([(0, 0), (10000, 0), (0, 10000)])
    x0, y0, x1, y1 = largest_axis_rectangle(tri, step=100)
    assert (x1 - x0) * (y1 - y0) == pytest.approx(25e6, rel=0.05)  # optimum is 5 m x 5 m
