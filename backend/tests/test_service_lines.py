"""Service plan lines (as on local permit sets): toilets to the septic tank, kitchen to the soak pit, downpipes to the
rainwater pit, the electric line from the road; round the house, never through it; on the PDF site plan and the DXF."""
import ezdxf
import pypdfium2 as pdfium
from shapely.geometry import LineString, Point

from app.designs import design
from app.export.dxf_export import export_dxf
from app.export.pdf_export import export_pdf
from app.geometry.derive import derive_model
from app.geometry.services import place_services, shape
from app.model.schema import BuildingModel


def _house():
    m = BuildingModel.model_validate(design("3bhk-40x55-2f")["model"])
    m, _ = place_services(m, ["septic_tank", "well", "soak_pit", "rainwater_pit"], derive_model(m))
    return m


def test_lines_join_the_house_to_its_tanks_without_crossing_it():
    m = _house()
    d = derive_model(m)
    house = d["floors"][0]["_shapes"]["outer"]
    tanks = {s.kind: shape(s) for s in m.plot.services}
    lines = d["site"]["service_lines"]
    assert {ln["kind"] for ln in lines} == {"drain", "rain", "electric"}
    for ln in lines:
        assert LineString(ln["pts"]).intersection(house.buffer(-60)).length < 1, ln
    for ln in (ln for ln in lines if ln["kind"] == "drain"):
        end = Point(ln["pts"][-1])
        assert min(end.distance(tanks[k]) for k in ("septic_tank", "soak_pit")) < 1
    rain = [ln for ln in lines if ln["kind"] == "rain"]
    assert len(rain) == 2 and all(Point(ln["pts"][-1]).distance(tanks["rainwater_pit"]) < 1 for ln in rain)
    # every toilet is served (the ones upstairs stand over one below or get their own line)
    assert sum(ln["kind"] == "drain" for ln in lines) >= 1 + 1  # at least one wet room and septic tank to soak pit


def test_no_tanks_no_drains_and_lines_reach_the_drawings(tmp_path):
    bare = BuildingModel.model_validate(design("3bhk-40x55-2f")["model"])
    assert [ln["kind"] for ln in derive_model(bare)["site"]["service_lines"]] == ["electric"]
    m = _house()
    info = export_pdf(m, tmp_path / "s.pdf")
    pdf = pdfium.PdfDocument(str(tmp_path / "s.pdf"))
    text = "".join(pdf[i].get_textpage().get_text_range() for i in range(info["drawing_sheets"]))
    assert "DRAINAGE / SEWERAGE LINE" in text and "RAINWATER PIPE" in text and "ELECTRIC LINE" in text
    export_dxf(m, tmp_path / "s.dxf")
    msp = ezdxf.readfile(tmp_path / "s.dxf").modelspace()
    assert all(len(msp.query(f'LWPOLYLINE[layer=="{layer}"]')) for layer in ("P-DRAN", "P-STRM", "E-POWR"))


def test_a_waste_pit_takes_the_kitchen_water_and_keeps_away_from_the_well():
    from app.rules.engine import evaluate_rules
    m = BuildingModel.model_validate(design("3bhk-40x55-2f")["model"])
    m, notes = place_services(m, ["septic_tank", "well", "soak_pit", "waste_pit", "rainwater_pit"], derive_model(m))
    assert "waste_pit" in {s.kind for s in m.plot.services}, notes
    d = derive_model(m)
    pit = shape(next(s for s in m.plot.services if s.kind == "waste_pit"))
    ends = [Point(ln["pts"][-1]) for ln in d["site"]["service_lines"] if ln["kind"] == "drain"]
    assert any(e.distance(pit) < 1 for e in ends)  # kitchen / work area water goes to the waste pit, not the soak pit
    assert any(x["to"] == "waste_pit" for x in d["site"]["services"]["distances"])
    # moved next to the well, the 7.5 m rule (Rule 75(2)(iv)) fails on it
    well = next(s for s in m.plot.services if s.kind == "well")
    wp = next(s for s in m.plot.services if s.kind == "waste_pit")
    wp.center = well.center.model_copy(update={"x": well.center.x + 2000})
    m.plot.local_body_type = "panchayat"  # so the KPBR rules are selected
    rule = next(r for r in evaluate_rules(m, derive_model(m))["results"] if r["title"].startswith("Distance between well"))
    assert rule["status"] != "pass" and rule["measured"] < rule["required"] == 7.5 and "waste pit" in rule["message"], rule


def test_the_dxf_names_each_service_line():
    import tempfile, pathlib
    with tempfile.TemporaryDirectory() as d:
        export_dxf(_house(), pathlib.Path(d) / "s.dxf")
        msp = ezdxf.readfile(pathlib.Path(d) / "s.dxf").modelspace()
        names = {t.dxf.text for t in msp.query("TEXT") if t.dxf.layer in ("P-DRAN", "P-STRM", "E-POWR")}
    assert names == {"DRAINAGE / SEWERAGE LINE", "RAINWATER PIPE", "ELECTRIC LINE"}
