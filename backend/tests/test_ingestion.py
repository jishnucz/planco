"""DXF room reconstruction, unit inference, text clean-up, plot shapes from measurements, Kerala local bodies."""
import math

import ezdxf
import pytest

from app.cad_rooms import clean_text, infer_units, reconstruct_rooms, to_model
from app.geometry.derive import derive_model
from app.geometry.survey import SurveyError, polygon_from_measurements, rectangle_check


def _house_dxf(path, insunits=4, scale=1.0):
    """Two rooms (4 x 3 m and 3 x 3 m clear) with 230 mm walls, a 900 mm doorway between them and a window gap,
    drawn in a unit given by ``scale`` mm per drawing unit; labels and size texts like a real drawing."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = insunits
    doc.layers.add("A-WALL")
    doc.layers.add("A-GLAZ")
    msp = doc.modelspace()
    s = 1 / scale
    def rect(x0, y0, x1, y1, layer="A-WALL"):
        msp.add_lwpolyline([(x0 * s, y0 * s), (x1 * s, y0 * s), (x1 * s, y1 * s), (x0 * s, y1 * s)], close=True, dxfattribs={"layer": layer})
    def line(a, b, layer="A-WALL"):
        msp.add_line((a[0] * s, a[1] * s), (b[0] * s, b[1] * s), dxfattribs={"layer": layer})
    # outer face and inner faces of the walls
    rect(0, 0, 7690, 3460)
    line((230, 230), (4230, 230)); line((4230, 230), (4230, 1200)); line((4230, 2100), (4230, 3230)); line((4230, 3230), (230, 3230)); line((230, 3230), (230, 230))
    line((4460, 230), (7460, 230)); line((7460, 230), (7460, 3230)); line((7460, 3230), (4460, 3230)); line((4460, 3230), (4460, 2100)); line((4460, 1200), (4460, 230))
    line((4230, 1200), (4460, 1200)); line((4230, 2100), (4460, 2100))  # doorway jambs
    line((1000, 0), (1000, 230), "A-GLAZ")
    msp.add_text("%%uLIVING", dxfattribs={"insert": (2000 * s, 1700 * s), "height": 200 * s})
    msp.add_text("13'1 x 9'10", dxfattribs={"insert": (2000 * s, 1400 * s), "height": 150 * s})
    msp.add_text("%%uBEDROOM", dxfattribs={"insert": (5800 * s, 1700 * s), "height": 200 * s})
    doc.saveas(path)
    return path


def test_clean_text_handles_lowercase_codes():
    assert clean_text("%%uKITCHEN") == "KITCHEN" and clean_text("%%UHALL%%u") == "HALL" and clean_text("90%%d") == "90°"


@pytest.mark.parametrize("insunits,scale,declared_ok", [(4, 1.0, True), (4, 25.4, False), (6, 1000.0, True)])
def test_rooms_and_units_from_dxf(tmp_path, insunits, scale, declared_ok):
    p = _house_dxf(tmp_path / "h.dxf", insunits, scale)
    rec = reconstruct_rooms(p)
    assert rec["units_to_mm"] == pytest.approx(scale)  # mislabelled inch drawings are detected from their size and feet-inch text
    assert ("header" in rec["notes"][0]) == declared_ok
    rooms = {r["name"]: r for r in rec["rooms"]}
    assert set(rooms) == {"LIVING", "BEDROOM"}  # the 900 mm doorway does not merge them
    assert rooms["LIVING"]["clear_mm"] == pytest.approx([3000, 4000], abs=60)
    assert rooms["BEDROOM"]["clear_mm"] == pytest.approx([3000, 3000], abs=60)
    m = to_model(rec)
    d = derive_model(m)
    assert {r["name"] for r in d["floors"][0]["rooms"]} == {"Living", "Bedroom"}
    assert any(o["kind"] == "door" and o.get("other_room") for o in d["floors"][0]["openings"])  # shared wall found


def test_infer_units_keeps_a_plausible_header(tmp_path):
    doc = ezdxf.readfile(_house_dxf(tmp_path / "h.dxf"))
    k, note = infer_units(doc, 7690)
    assert k == 1.0 and "header" in note


def test_polygon_plot_from_sides_and_diagonals():
    P = [(0, 0), (10, 0), (10, 6), (6, 6), (6, 10), (0, 10)]
    d = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]) * 1000  # noqa: E731
    r = polygon_from_measurements([d(P[i], P[(i + 1) % 6]) for i in range(6)], [d(P[0], P[i]) for i in (2, 3, 4)])
    assert [(round(q["x"]), round(q["y"])) for q in r["points"]] == [(x * 1000, y * 1000) for x, y in P]
    assert r["area_m2"] == pytest.approx(84.0) and r["warnings"]
    sq = polygon_from_measurements([10000] * 4, [math.hypot(1e4, 1e4)], checks={"BD": math.hypot(1e4, 1e4) + 500})
    assert sq["is_rectangle"] and "Check diagonal BD" in sq["warnings"][0]
    with pytest.raises(SurveyError):
        polygon_from_measurements([1000, 1000, 5000], [])
    assert rectangle_check(12192, 18288, 21980) is None and "not square" in rectangle_check(12192, 18288, 23000)


def test_kerala_local_bodies_match_official_counts():
    from app.jurisdictions import local_bodies
    lb = local_bodies("IN-KL")
    totals = {k: sum(len(v[k]) for v in lb["districts"].values()) for k in ("grama_panchayat", "municipality", "corporation")}
    assert totals == {"grama_panchayat": 941, "municipality": 87, "corporation": 6}
    assert len(lb["districts"]) == 14 and "Kochi" in lb["districts"]["Ernakulam"]["corporation"]


def test_a_single_unnamed_outline_is_not_a_floor_plan(tmp_path):
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (8000, 0), (8000, 5000), (0, 5000)], close=True)
    doc.saveas(tmp_path / "frame.dxf")
    rec = reconstruct_rooms(tmp_path / "frame.dxf")
    assert rec["rooms"] == [] and "does not look like a floor plan" in rec["notes"][-1]


def test_a_permit_sheet_gives_the_ground_floor_plan_only(tmp_path):
    """A Kerala-style permit sheet: ground and first floor plans with plain room names, an underlined view title, an
    elevation and a title-block table beside them. Only the ground floor's rooms come back, the rest is reported."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()

    def rect(x0, y0, x1, y1):
        msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True)

    def plan(ox, title):  # two rooms, 230 mm walls, a 900 mm doorway
        rect(ox, 0, ox + 7690, 3460)
        for a, b in [((230, 230), (4230, 230)), ((4230, 230), (4230, 1200)), ((4230, 2100), (4230, 3230)), ((4230, 3230), (230, 3230)),
                     ((230, 3230), (230, 230)), ((4460, 230), (7460, 230)), ((7460, 230), (7460, 3230)), ((7460, 3230), (4460, 3230)),
                     ((4460, 3230), (4460, 2100)), ((4460, 1200), (4460, 230)), ((4230, 1200), (4460, 1200)), ((4230, 2100), (4460, 2100))]:
            msp.add_line((a[0] + ox, a[1]), (b[0] + ox, b[1]))
        msp.add_text(title, dxfattribs={"insert": (ox + 2000, -1200), "height": 250})
    plan(0, "%%uGROUND FLOOR PLAN")
    plan(12000, "%%uFIRST FLOOR PLAN")
    msp.add_text("HALL", dxfattribs={"insert": (2000, 1700), "height": 200})
    msp.add_text("BED", dxfattribs={"insert": (5800, 1700), "height": 200})
    msp.add_text("BED", dxfattribs={"insert": (14000, 1700), "height": 200})
    msp.add_text("W/C", dxfattribs={"insert": (17800, 1700), "height": 200})
    rect(0, 6000, 7690, 9500)  # elevation: the wall outline and a window
    rect(2000, 7000, 3500, 8400)
    msp.add_text("%%uELEVATION", dxfattribs={"insert": (2000, 10000), "height": 250})
    for k in range(3):  # title block: three cells with words in them
        rect(24000, k * 1600, 30000, k * 1600 + 1500)
        msp.add_text(["APPLICANT", "SPECIFICATION", "JOINERY DETAILS"][k], dxfattribs={"insert": (24500, k * 1600 + 600), "height": 200})
    rect(-2000, -3000, 32000, 12000)  # the sheet's frame around everything
    doc.saveas(tmp_path / "sheet.dxf")
    rec = reconstruct_rooms(tmp_path / "sheet.dxf")
    assert sorted(r["name"] for r in rec["rooms"]) == ["BED", "HALL"]
    assert any("2 floor plans" in n and "ground floor" in n for n in rec["notes"])
    assert any("were left out" in n for n in rec["notes"])
    m = to_model(rec)
    assert {r.type.value for r in m.building.floors[0].rooms} == {"living", "bedroom"}


def test_a_plan_pasted_as_a_block_is_read(tmp_path):
    """CAD users often paste a plan as a block: its walls and room names are inside the block reference."""
    src = ezdxf.readfile(_house_dxf(tmp_path / "h.dxf"))
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    for name in ("A-WALL", "A-GLAZ"):
        doc.layers.add(name)
    blk = doc.blocks.new("PASTED_PLAN")
    for e in src.modelspace():
        blk.add_entity(e.copy())
    doc.modelspace().add_blockref("PASTED_PLAN", (50000, 20000))
    doc.saveas(tmp_path / "pasted.dxf")
    rec = reconstruct_rooms(tmp_path / "pasted.dxf")
    assert sorted(r["name"] for r in rec["rooms"]) == ["BEDROOM", "LIVING"]


def test_a_sheet_of_unnamed_drawings_gives_no_rooms(tmp_path):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    for k in range(4):  # four separate unnamed drawings side by side
        msp.add_lwpolyline([(k * 10000, 0), (k * 10000 + 4000, 0), (k * 10000 + 4000, 3000), (k * 10000, 3000)], close=True)
        msp.add_lwpolyline([(k * 10000 + 4200, 0), (k * 10000 + 7000, 0), (k * 10000 + 7000, 3000), (k * 10000 + 4200, 3000)], close=True)
    doc.saveas(tmp_path / "unnamed.dxf")
    rec = reconstruct_rooms(tmp_path / "unnamed.dxf")
    assert rec["rooms"] == [] and any("none of them has room names" in n for n in rec["notes"])

