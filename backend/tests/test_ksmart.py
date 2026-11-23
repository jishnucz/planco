import datetime as dt

import pytest

from app.geometry.derive import derive_model
from app.ksmart import export_forms_pdf, permit_status, property_tax
from app.model.schema import RoomType
from tests.conftest import plot_model, rect_room


def house():
    m = plot_model(30000, 30000)
    m.building.floors[0].rooms = [rect_room("Living", RoomType.living, 3000, 3000, 13000, 13000)]
    return m


def test_steps_follow_the_dates_entered():
    m = house()
    s = permit_status(m, derive_model(m))
    assert s["next"] == "issued" and s["validity"] is None and s["steps"][0]["next"]
    m.project.permit.issued, m.project.permit.work_started = "2026-01-15", "2026-02-01"
    s = permit_status(m, derive_model(m), today=dt.date(2026, 11, 12))
    assert s["next"] == "plinth_reported" and [x["done"] for x in s["steps"][:3]] == [True, True, False]
    v = s["validity"]
    assert v["expires"] == "2031-01-15" and not v["expired"] and v["days_left"] > 1500
    fee = 107.3 * 25  # a 10.23 m square: about 104.7 sq m at Rs 25
    assert v["extension_fee"] == pytest.approx(v["renewal_fee"] / 5, abs=1) and v["renewal_fee"] == pytest.approx(fee / 2, rel=0.05)


def test_property_tax_by_form_2():
    m = house()
    t = property_tax(m, derive_model(m))
    assert t["annual"] is None and t["deduction_pct"] == 0 and t["addition_pct"] == 0
    m.project.permit.tax_rate_m2 = 8
    m.project.permit.tax_zone = "tertiary"  # 20 % less
    m.plot.road_width_m = 6  # road 5 m or wider: 20 % more
    m.building.roof.kind = "hip"  # low type roof: 10 % less
    t = property_tax(m, derive_model(m))
    assert t["deduction_pct"] == 30 and t["addition_pct"] == 20
    assert t["annual"] == pytest.approx(t["plinth_m2"] * 8 * (1 - 0.30 + 0.20), abs=1)
    m.plot.road_width_m = 1.2  # a narrow pathway: 10 % less, no addition
    t = property_tax(m, derive_model(m))
    assert t["deduction_pct"] == 40 and t["addition_pct"] == 0


def test_forms_pdf(tmp_path):
    m = house()
    m.project.permit.permit_no, m.project.permit.issued = "KP/123/2026", "2026-01-15"
    out = tmp_path / "forms.pdf"
    assert export_forms_pdf(m, derive_model(m), out)["pages"] == 4
    import pypdfium2 as P
    text = " ".join(pg.get_textpage().get_text_range() for pg in P.PdfDocument(str(out)))
    for s in ("APPENDIX D", "APPENDIX E1", "APPENDIX E3", "FORM 2", "KP/123/2026", "15-01-2026"):
        assert s in text
