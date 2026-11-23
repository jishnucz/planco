import re

import ezdxf
import pytest

from app.demo import demo_model
from app.export.dxf_export import export_dxf, verify_dxf
from app.export.pdf_export import export_pdf
from app.geometry.derive import derive_model


@pytest.fixture(scope="module")
def model():
    return demo_model()


@pytest.mark.parametrize("units,insunits,k", [("m", 6, 0.001), ("mm", 4, 1.0)])
def test_dxf_reopens_with_units_layers_and_geometry(model, tmp_path, units, insunits, k):
    path = tmp_path / "plan.dxf"
    export_dxf(model, path, units)
    check = verify_dxf(path)
    assert check["errors"] == 0
    assert check["insunits"] == insunits
    for layer in ("A-WALL", "A-DOOR", "A-GLAZ", "A-DIMS", "A-AREA-IDEN", "L-PLOT"):
        assert check["entities_by_layer"].get(layer, 0) > 0, layer
    assert check["entities_by_type"]["DIMENSION"] > 0
    assert "A3 PERMIT SHEET" in check["layouts"] and any(name.startswith("02") for name in check["layouts"])
    assert check["entities_by_layer"].get("L-SITE", 0) > 0

    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    derived = derive_model(model)
    # wall outline polylines reproduce the derived wall rings
    rings = [r for poly in derived["floors"][0]["wall_rings"] for r in poly]
    wall_polys = msp.query('LWPOLYLINE[layer=="A-WALL"]')
    assert len(wall_polys) == len(rings)
    # room clear-area polylines match computed clear areas
    from shapely.geometry import Polygon
    areas = sorted(Polygon([(p[0], p[1]) for p in e.get_points("xy")]).area for e in msp.query('LWPOLYLINE[layer=="A-AREA"]'))
    expected = sorted(Polygon(r["clear_rings"][0][0]).area * k * k for r in derived["floors"][0]["rooms"] if r["clear_rings"])
    assert areas == pytest.approx(expected, rel=1e-6)
    # plot boundary sits at true coordinates
    plot = msp.query('LWPOLYLINE[layer=="L-PLOT"]').first
    xs = [p[0] for p in plot.get_points("xy")]
    assert min(xs) == pytest.approx(0) and max(xs) == pytest.approx(12192 * k, abs=0.1 * k)
    # dimensions measure real drawing units: the overall width of the plan in this unit
    meas = [d.get_measurement() for d in msp.query("DIMENSION")]
    assert all(v > 0 for v in meas)
    outer_w = derived["floors"][0]["_shapes"]["outer"].bounds
    assert any(v == pytest.approx((outer_w[2] - outer_w[0]) * k, rel=1e-6) for v in meas)


def test_no_duplicate_wall_linework(model, tmp_path):
    path = tmp_path / "plan.dxf"
    export_dxf(model, path, "mm")
    msp = ezdxf.readfile(path).modelspace()
    lines = [(tuple(round(v) for v in e.dxf.start)[:2], tuple(round(v) for v in e.dxf.end)[:2]) for e in msp.query('LINE[layer=="A-WALL-CNTR"]')]
    normalised = {tuple(sorted(pair)) for pair in lines}
    assert len(normalised) == len(lines)


def test_pdf_generated(model, tmp_path):
    path = tmp_path / "plan.pdf"
    info = export_pdf(model, path)
    data = path.read_bytes()
    assert data.startswith(b"%PDF")
    assert len(re.findall(rb"/Type /Page\b", data)) == info["pages"] == 2  # permit sheet + review report for a single-floor house
    assert info["scale"] == "1:100" and info["site_scale"] == "1:200"


def test_elevation_and_section_follow_the_model(model):
    from app.geometry.elevation import vertical_drawings
    derived = derive_model(model)
    v = vertical_drawings(model, derived)
    walls = [r for r in v["elevation"]["rects"] if r["kind"] == "wall"]
    outer = derived["floors"][0]["_shapes"]["outer"].bounds
    # the front elevation spans the building width seen from the road
    assert min(r["h0"] for r in walls) == pytest.approx(outer[0], abs=1) and max(r["h1"] for r in walls) == pytest.approx(outer[2], abs=1)
    assert any(r["kind"] in ("window", "door") for r in v["elevation"]["rects"])
    sec = v["section"]
    assert any(r["kind"] == "cut-wall" for r in sec["rects"]) and any(r["kind"] == "slab-cut" for r in sec["rects"])
    assert any("NOT DESIGNED BY THIS TOOL" in t["text"] for t in sec["texts"])
    assert v["section_cut"] and any("Heights assumed" in n for n in v["notes"])


def test_permit_sheet_has_four_views(model, tmp_path):
    info = export_dxf(model, tmp_path / "s.dxf")
    assert info["permit_sheet"]["views"] == ["plan", "site", "elevation", "section"]
    doc = ezdxf.readfile(tmp_path / "s.dxf")
    assert len(doc.modelspace().query('*[layer=="A-SECT"]')) > 0 and len(doc.modelspace().query('*[layer=="A-ELEV"]')) > 0
    vps = [e for e in doc.layouts.get("A3 PERMIT SHEET") if e.dxftype() == "VIEWPORT" and e.dxf.id > 1]
    assert len(vps) >= 4
    assert export_pdf(model, tmp_path / "s.pdf")["pages"] == 2


def test_ifc_export_is_valid_and_complete(model, tmp_path):
    import ifcopenshell
    import ifcopenshell.validate
    from app.export.ifc_export import export_ifc, verify_ifc
    info = export_ifc(model, tmp_path / "m.ifc")
    c = info["counts"]
    rooms = sum(1 for r in derive_model(model)["floors"][0]["rooms"] if r["valid"])
    assert c["IfcSpace"] == rooms and c["IfcDoor"] > 0 and c["IfcWindow"] > 0 and c["IfcWall"] > 0
    v = verify_ifc(tmp_path / "m.ifc")
    assert v["schema"] == "IFC4" and not v["geometry_failures"]
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(ifcopenshell.open(str(tmp_path / "m.ifc")), logger)
    assert logger.statements == []  # no schema errors


@pytest.mark.parametrize("tid,roof,stairs,tank", [("newgen-3bhk-2f-porch", "FLAT_ROOF", 2, 1), ("kerala-traditional-3bhk", "HIP_ROOF", 0, 0)])
def test_ifc_has_roof_stairs_and_tank(tid, roof, stairs, tank, tmp_path):
    import ifcopenshell
    import ifcopenshell.validate
    from app.designs import TEMPLATES, _make
    from app.export.ifc_export import export_ifc, verify_ifc
    from app.model.schema import BuildingModel
    m = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == tid))["model"])
    export_ifc(m, tmp_path / "m.ifc")
    f = ifcopenshell.open(str(tmp_path / "m.ifc"))
    assert [r.PredefinedType for r in f.by_type("IfcRoof")] == [roof]
    assert any(s.PredefinedType == "ROOF" for s in f.by_type("IfcSlab"))
    assert len(f.by_type("IfcStair")) == stairs and len(f.by_type("IfcStairFlight")) == 2 * stairs
    assert len(f.by_type("IfcTank")) == tank
    assert not verify_ifc(tmp_path / "m.ifc")["geometry_failures"]
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, logger)
    assert logger.statements == []


def test_sanitary_fixtures_on_the_plan(model, tmp_path):
    """KPBR Rule 6(7)(iii): the building plan shows where the WCs, basins and sinks are; never in front of a door."""
    import ezdxf
    from app.export.dxf_export import export_dxf
    from app.geometry.fixtures import floor_fixtures
    d = derive_model(model)
    fx = floor_fixtures(d["floors"][0])
    baths = [r for r in d["floors"][0]["rooms"] if r["valid"] and r["type"] == "bath"]
    assert sum(f["kind"] == "wc" for f in fx) == len(baths) and any(f["kind"] == "sink" for f in fx)
    export_dxf(model, tmp_path / "p.dxf")
    doc = ezdxf.readfile(tmp_path / "p.dxf")
    assert len(doc.modelspace().query('*[layer=="A-SANR"]')) >= 2 * len(baths)


def test_pdf_never_draws_plans_smaller_than_1_to_100(tmp_path):
    """KPBR 2019 Rule 6(7): when A3 is too small the export moves to A2 / A1 instead of shrinking the drawings."""
    import re
    import pypdfium2 as pdfium
    from app.designs import TEMPLATES, _make
    from app.export.pdf_export import export_pdf
    from app.model.schema import BuildingModel
    m = BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == "3bhk-40x55-2f"))["model"])
    info = export_pdf(m, tmp_path / "s.pdf", "A3")
    text = "".join(pdfium.PdfDocument(str(tmp_path / "s.pdf"))[i].get_textpage().get_text_range() for i in range(info["pages"] - 1))
    scales = [int(x) for x in re.findall(r"SCALE 1:(\d+)", text) if True]
    site = re.findall(r"SITE PLAN(?: AND ROOF PLAN)?\s*SCALE 1:(\d+)", text)
    assert scales and max(sc for sc in scales if str(sc) not in site) <= 100, (info, scales)


def test_sheet_layout_widens_plan_instead_of_bigger_sheet():
    from app.export.sheet_data import sheet_layout
    # A2 drawing area; a 20.3 m wide house (plus dimension chains) is a little wider than half the sheet at 1:100
    plan = (23700, 17800)
    alone = sheet_layout(470, 400, plan, None, None, None)
    assert alone["plan"]["scale"] == 100 and "site" not in alone
    both = sheet_layout(470, 400, plan, (25000, 30000), None, None)
    assert both["plan"]["scale"] == 100 and both["site"]["scale"] == 200
    px, _, pw, _ = both["plan"]["box"]
    sx, _, swid, _ = both["site"]["box"]
    assert pw >= 237 and sx >= px + pw and sx + swid <= 470 + 1e-6
