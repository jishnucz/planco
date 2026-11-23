"""KPBR 2019 rule 6 items on the drawings: roof plan with slope, predominant wind, nearest building / electric post, J1 certificate."""
import ezdxf
import pypdfium2 as pdfium

from app.demo import demo_model
from app.export.dxf_export import export_dxf
from app.export.pdf_export import export_pdf
from app.export.sheet_data import sheet_content
from app.geometry.derive import derive_model
from app.geometry.elevation import roof_plan


def test_roof_plan_lines_follow_the_roof_kind():
    m = demo_model()
    for kind, n_lines in (("gable", 1), ("hip", 5), ("flat", 0)):
        m.building.roof.kind = kind
        r = roof_plan(m, derive_model(m))
        assert len(r["lines"]) == n_lines and r["arrows"] and r["outlines"]
        assert kind.upper() in r["note"]


def test_sheet_records_j1_certificate_and_site_numbers(tmp_path):
    m = demo_model()
    m.plot.local_body_type = "panchayat"
    m.plot.electric_post_no = "KSEB 12/45"
    content = sheet_content(m, derive_model(m))
    assert any("APPENDIX J1" in n and "KERALA PANCHAYAT BUILDING RULES, 2019" in n for n in content["notes"])
    assert "NEAREST ELECTRIC POST NO. : KSEB 12/45" in content["summary"]
    assert "PREDOMINANT WIND : TO BE MARKED ON THE SITE PLAN" in content["summary"]

    m.plot.wind_from = "SW"
    m.building.roof.kind = "hip"
    info = export_pdf(m, tmp_path / "s.pdf", "A3")
    pdf = pdfium.PdfDocument(str(tmp_path / "s.pdf"))
    text = "".join(pdf[i].get_textpage().get_text_range() for i in range(info["pages"]))
    assert "WIND FROM SW" in text and "SITE PLAN AND ROOF PLAN" in text and "HIP ROOF" in text
    export_dxf(m, tmp_path / "s.dxf", "m")
    msp = ezdxf.readfile(tmp_path / "s.dxf").modelspace()
    assert len(msp.query('*[layer=="A-ROOF"]')) > 5
    assert any(t.dxf.text == "WIND FROM SW" for t in msp.query("TEXT"))
