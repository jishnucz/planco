"""What a Panchayat AE reads on the sheet: specification, floors, height, rainwater line; no room name printed over another."""
from pathlib import Path

import pypdfium2

from app.demo import demo_model
from app.export.pdf_export import export_pdf
from app.export.sheet_data import declutter, sheet_content
from app.geometry.derive import derive_model


def test_specification_is_as_entered_and_never_assumed():
    m = demo_model()
    m.project.specification = {"walls": "Laterite masonry in CM 1:6"}
    spec = dict(sheet_content(m, derive_model(m))["specification"])
    assert spec["WALLS"] == "LATERITE MASONRY IN CM 1:6"
    assert spec["FOUNDATION"] == spec["ROOF"] == "TO BE FILLED IN BY THE ENGINEER"


def test_area_box_states_floors_height_and_rainwater():
    m = demo_model()
    summary = sheet_content(m, derive_model(m))["summary"]
    assert f"NO. OF FLOORS : {len(m.building.floors)}" in summary
    assert any(s.startswith("HEIGHT OF BUILDING : ") for s in summary)
    assert "RAINWATER RECHARGE PIT : TO BE PROVIDED (KPBR RULE 76)" in summary  # no pit placed: not claimed
    assert not any(s.startswith("RAINWATER STORAGE TANK") for s in summary)  # a tank only above 300 sq m


def test_room_names_on_a_section_do_not_overlap():
    texts = [{"text": "BEDROOM 1", "at": (5000, 1500), "size": 150}, {"text": "TOILET 1 (ATTACHED)", "at": (5100, 1500), "size": 150},
             {"text": "LIVING", "at": (1000, 1500), "size": 150}]
    out = declutter(texts)
    assert [t["text"] for t in out] == ["BEDROOM 1", "TOILET 1 (ATTACHED)", "LIVING"]
    assert out[0]["at"][1] != out[1]["at"][1]  # moved to the next line
    assert out[2]["at"] == (1000, 1500)  # nothing near it: unchanged


def test_the_sheet_prints_the_specification(tmp_path: Path):
    m = demo_model()
    export_pdf(m, tmp_path / "s.pdf", paper="A3")
    text = pypdfium2.PdfDocument(str(tmp_path / "s.pdf"))[0].get_textpage().get_text_range()
    assert "SPECIFICATION" in text and "HEIGHT OF BUILDING" in text
