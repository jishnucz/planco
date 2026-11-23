import zipfile

import pytest

from app.estimate import SQFT_M2, export_estimate_pdf, panchayat_estimate
from app.export.package import build_package
from app.geometry.derive import derive_model
from app.model.schema import RoomType
from tests.conftest import plot_model, rect_room


def house(w_mm, d_mm, rate=None):
    m = plot_model(30000, 30000)
    m.building.floors[0].rooms = [rect_room("Living", RoomType.living, 3000, 3000, 3000 + w_mm, 3000 + d_mm)]
    m.building.estimate.plinth_rate_sqft = rate
    return m


@pytest.mark.parametrize("side,rate", [(8000, 3.5), (11000, 25), (13000, 50), (18000, 100)])
def test_permit_fee_slab_charges_the_whole_area(side, rate):
    m = house(side, side)
    e = panchayat_estimate(m, derive_model(m))
    assert e["permit_fee"]["rate_per_m2"] == rate
    assert abs(e["permit_fee"]["amount"] - e["builtup_m2"] * rate) <= 1


def test_nothing_is_priced_until_a_rate_is_chosen():
    m = house(10000, 10000)
    e = panchayat_estimate(m, derive_model(m))
    assert e["cost"] is None and all(s["amount"] is None for s in e["stages"])
    with pytest.raises(ValueError):
        export_estimate_pdf(m, derive_model(m), None)


def test_cost_stages_and_cess(tmp_path):
    m = house(10000, 10000, rate=2500)
    d = derive_model(m)
    e = panchayat_estimate(m, d)
    assert e["cost"] == round(d["totals"]["builtup"] / 1e6 / SQFT_M2 * 2500)
    assert sum(s["pct"] for s in e["stages"]) == 100
    assert abs(sum(s["amount"] for s in e["stages"]) - e["cost"]) <= len(e["stages"])
    assert e["cess"]["applies"] is False and e["cess"]["amount"] == 0  # about Rs 29 lakh: under Rs 50 lakh
    m.building.estimate.plinth_rate_sqft = 6000  # Rs 70 lakh: cess 1 %
    e = panchayat_estimate(m, d)
    assert e["cess"]["applies"] and e["cess"]["amount"] == round(e["cost"] / 100)
    out = tmp_path / "est.pdf"
    assert export_estimate_pdf(m, d, out)["cost"] == e["cost"]
    assert out.read_bytes()[:4] == b"%PDF"


def test_package_carries_the_estimate(tmp_path):
    m = house(10000, 10000, rate=2500)
    out = tmp_path / "p.zip"
    build_package(m, out, 1)
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert any(n.endswith("estimate_abstract.pdf") for n in names)
        details = z.read(next(n for n in names if n.endswith("application_details.txt"))).decode("utf-8")
    assert "Estimated cost of construction: Rs " in details


def test_indian_digit_grouping():
    from app.estimate import inr
    assert [inr(v) for v in (0, 999, 1000, 99999, 100000, 4955624, 12345678)] == ["0", "999", "1,000", "99,999", "1,00,000", "49,55,624", "1,23,45,678"]


def test_application_fee_and_category_two_exemption():
    m = house(8000, 8000)  # about 68 sq m, one storey
    e = panchayat_estimate(m, derive_model(m))["permit_fee"]
    assert e["application_fee"] == 150 and not e["exempt"] and e["amount"] > 0
    m.plot.panchayat_category = "II"
    e = panchayat_estimate(m, derive_model(m))["permit_fee"]
    assert e["exempt"] and e["amount"] == 0 and e["application_fee"] == 0
    m = house(13000, 13000)  # about 175 sq m
    m.plot.panchayat_category = "II"
    e = panchayat_estimate(m, derive_model(m))["permit_fee"]
    assert not e["exempt"] and e["application_fee"] == 500 and e["rate_per_m2"] == 50
