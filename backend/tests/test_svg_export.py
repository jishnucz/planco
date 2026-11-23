from app.export.dxf_export import export_svg
from app.model.schema import RoomType
from tests.conftest import plot_model, rect_room


def test_sheet_as_svg(tmp_path):
    m = plot_model()
    m.building.floors[0].rooms = [rect_room("Living", RoomType.living, 3000, 3000, 7000, 7000), rect_room("Bed", RoomType.bedroom, 7000, 3000, 10000, 7000)]
    out = tmp_path / "plan.svg"
    assert export_svg(m, out)["media"] == "image/svg+xml"
    s = out.read_text(encoding="utf-8")
    assert s.lstrip().startswith("<svg") or s.lstrip().startswith("<?xml")
    assert 'width="420mm" height="297mm"' in s  # fitted to an A3 sheet, not drawn 1:1 metres wide
    assert s.count("<path") > 50  # walls, dimensions, text outlines: a real drawing, not an empty page
