"""Lessons from running real plans and sketches through the reader (testing/results/round2_run1.json)."""
import io

import pypdfium2 as pdfium
from reportlab.pdfgen import canvas

from app.ai.llm import _plan_pages
from app.ai.vision import DrawingReading, apply_reading, review_reading
from app.geometry.derive import derive_model
from app.geometry.generator import generate_with_fallback
from app.geometry.validate import validate_model
from app.jurisdictions import get_pack
from app.main import new_model_for


def _reading(rooms, **plot):
    return DrawingReading.model_validate({"kind": "floor_plan", "confidence": "high", "plot": plot, "rooms": rooms})


def test_sketch_without_positions_generates_a_plan_at_the_drawn_sizes():
    # T16: a metric sketch; the model read every size but gave no positions
    rooms = [{"name": "SITOUT", "type": "sitout", "width_m": 3.0, "length_m": 2.0}, {"name": "LIVING", "type": "living", "width_m": 4.2, "length_m": 4.5},
             {"name": "BEDROOM 1", "type": "bedroom", "width_m": 3.0, "length_m": 3.6}, {"name": "DINING", "type": "dining", "width_m": 4.2, "length_m": 3.3},
             {"name": "BEDROOM 2", "type": "bedroom", "width_m": 3.0, "length_m": 3.3}, {"name": "KITCHEN", "type": "kitchen", "width_m": 3.0, "length_m": 3.0},
             {"name": "BATH", "type": "bath", "width_m": 1.2, "length_m": 2.1}, {"name": "BEDROOM 3", "type": "bedroom", "width_m": 3.0, "length_m": 3.0}]
    m, notes = apply_reading(new_model_for(get_pack("IN-KL")), _reading(rooms, width_m=12, depth_m=18, road_side="W"), build_rooms=False)
    assert len(m.requirements.room_requests) == 8 and not m.requirements.work_area
    res, _ = generate_with_fallback(m, count=1, seed=11)
    d = derive_model(res.models[0])
    assert not [i for i in validate_model(res.models[0], d) if i["severity"] == "error"]
    got = {r["name"]: sorted((r["clear_width"], r["clear_depth"])) for r in d["floors"][0]["rooms"]}
    assert all(abs(a - b) < 60 for a, b in zip(got["LIVING"], [4200, 4500]))


def test_sizes_that_cannot_be_kept_are_released_with_a_note():
    # T17: the sketch's bedroom is 7 ft wide, below the minimum the generator accepts
    rooms = [{"name": "SITOUT", "type": "sitout", "width_m": 2.13, "length_m": 1.83}, {"name": "HALL", "type": "living", "width_m": 3.66, "length_m": 3.35},
             {"name": "BEDROOM", "type": "bedroom", "width_m": 2.13, "length_m": 3.66}, {"name": "KITCHEN", "type": "kitchen", "width_m": 2.44, "length_m": 2.13},
             {"name": "TOILET", "type": "bath", "width_m": 1.22, "length_m": 2.13}]
    m, _ = apply_reading(new_model_for(get_pack("IN-KL")), _reading(rooms, width_m=7.62, depth_m=12.19, road_side="S"), build_rooms=False)
    res, note = generate_with_fallback(m, count=1, seed=11)
    assert res.models and "could not all be kept" in note


def test_a_plot_that_is_really_the_house_is_not_used():
    # T01: only the building (25' x 27') is dimensioned on the drawing
    rooms = [{"name": "HALL", "type": "living", "width_m": 3.43, "length_m": 3.05, "x_m": 0.23, "y_m": 0.23},
             {"name": "BED", "type": "bedroom", "width_m": 3.5, "length_m": 3.05, "x_m": 3.89, "y_m": 0.23},
             {"name": "KITCHEN", "type": "kitchen", "width_m": 3.43, "length_m": 2.44, "x_m": 0.23, "y_m": 3.5},
             {"name": "BED 2", "type": "bedroom", "width_m": 3.5, "length_m": 2.44, "x_m": 3.89, "y_m": 3.5}]
    m, notes = apply_reading(new_model_for(get_pack("IN-KL")), _reading(rooms, width_m=7.62, depth_m=6.17, road_side="S"), build_rooms=True)
    assert len(m.plot.boundary) < 3 and any("size of the house itself" in n for n in notes)


def test_overlapping_rooms_are_kept_as_read_and_reported():
    rooms = [{"name": "HALL", "type": "living", "width_m": 4, "length_m": 4, "x_m": 0, "y_m": 0},
             {"name": "BED", "type": "bedroom", "width_m": 3.5, "length_m": 4, "x_m": 3.5, "y_m": 0}]  # 0.5 m overlap as read
    m, notes = apply_reading(new_model_for(get_pack("IN-KL")), _reading(rooms), build_rooms=True)
    xs = sorted((min(p.x for p in r.polygon), max(p.x for p in r.polygon)) for r in m.building.floors[0].rooms)
    assert xs[1][0] < xs[0][1]  # still overlapping: the user's drawing is not altered
    assert any("overlap as read" in n and "HALL" in n for n in notes)


def test_doors_and_windows_are_only_placed_when_asked():
    rooms = [{"name": "HALL", "type": "living", "width_m": 4, "length_m": 4, "x_m": 0, "y_m": 0},
             {"name": "BED", "type": "bedroom", "width_m": 3, "length_m": 4, "x_m": 4.115, "y_m": 0}]
    m, notes = apply_reading(new_model_for(get_pack("IN-KL")), _reading(rooms), build_rooms=True, place_openings=False)
    assert m.building.floors[0].openings == [] and any("No doors or windows were added" in n for n in notes)
    m2, _ = apply_reading(new_model_for(get_pack("IN-KL")), _reading(rooms), build_rooms=True)
    assert m2.building.floors[0].openings


def test_the_uploaded_drawing_is_kept_and_the_plan_as_read_can_be_restored(tmp_path, monkeypatch):
    import base64
    from fastapi.testclient import TestClient
    import app.main as main_mod
    from app.main import create_app
    from app.storage.db import Database
    rooms = [{"name": "HALL", "type": "living", "width_m": 4, "length_m": 4, "x_m": 0, "y_m": 0},
             {"name": "BED", "type": "bedroom", "width_m": 3, "length_m": 4, "x_m": 4.115, "y_m": 0}]
    monkeypatch.setattr(main_mod, "read_drawing", lambda data, media: _reading(rooms, width_m=12, depth_m=18, road_side="S"))
    c = TestClient(create_app(Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")))
    h = {"Authorization": "Bearer " + c.post("/api/auth/register", json={"email": "o@example.com", "password": "original-pass-1", "name": "O"}).json()["token"]}
    pid = c.post("/api/projects", json={"name": "Sketch"}, headers=h).json()["id"]
    png = bytes([137, 80, 78, 71, 13, 10, 26, 10]) + b"fake"
    r = c.post(f"/api/projects/{pid}/read-drawing", json={"filename": "my sketch.png", "content_base64": base64.b64encode(png).decode()}, headers=h).json()
    assert r["source_id"]
    assert c.get(f"/api/artifacts/{r['source_id']}/download", headers=h).content == png  # the upload, unchanged
    rev = c.get(f"/api/projects/{pid}", headers=h).json()["revision"]
    out = c.post(f"/api/projects/{pid}/apply-reading", json={"reading": r["reading"], "build_rooms": True, "base_revision": rev, "source_id": r["source_id"]}, headers=h).json()
    original = next(v for v in c.get(f"/api/projects/{pid}/versions", headers=h).json() if v["kind"] == "original")
    assert "my sketch.png" in original["label"]
    hall = next(x for x in out["model"]["building"]["floors"][0]["rooms"] if x["name"] == "HALL")
    c.post(f"/api/projects/{pid}/ops", json={"ops": [{"op": "delete_room", "room_id": hall["id"]}], "base_revision": out["revision"]}, headers=h)
    back = c.post(f"/api/projects/{pid}/versions/{original['id']}/restore", headers=h).json()
    assert any(x["name"] == "HALL" for x in back["model"]["building"]["floors"][0]["rooms"])


def test_only_the_ground_floor_is_drawn_from_a_sheet_of_several_floors():
    rooms = [{"name": "HALL", "type": "living", "width_m": 4, "length_m": 4, "x_m": 0, "y_m": 0, "floor": 0},
             {"name": "KITCHEN", "type": "kitchen", "width_m": 3, "length_m": 4, "x_m": 4, "y_m": 0, "floor": 0},
             {"name": "BED FF", "type": "bedroom", "width_m": 4, "length_m": 4, "x_m": 0, "y_m": 0, "floor": 1}]
    m, notes = apply_reading(new_model_for(get_pack("IN-KL")), _reading(rooms), build_rooms=True)
    assert [r.name for r in m.building.floors[0].rooms] == ["HALL", "KITCHEN"] and m.requirements.floors == 2
    assert any("upper floor" in n for n in notes)


def test_many_identical_sizes_mean_an_unreadable_drawing():
    # T22: a blurred photo of a printed sheet; five rooms came back as 15'-0" x 15'-0"
    rooms = [{"name": n, "type": "other", "width_m": 4.572, "length_m": 4.572, "as_written": "15'-0\" x 15'-0\""} for n in "ABCDE"]
    rooms += [{"name": "BED", "type": "bedroom", "width_m": 3.81, "length_m": 3.81, "as_written": "12'-6\" x 12'-6\""}]
    out = review_reading(DrawingReading.model_validate({"kind": "floor_plan", "confidence": "medium", "rooms": rooms}))
    assert out.confidence == "low"
    m, _ = apply_reading(new_model_for(get_pack("IN-KL")), out, build_rooms=False)
    assert m.requirements.room_requests == []  # invented sizes are not used to design with


def test_pdf_reading_uses_the_plan_pages_not_the_cover():
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(842, 595))
    c.drawString(100, 500, "Historic, archived document")
    c.showPage()
    c.showPage()  # blank
    c.drawString(100, 560, "TWO-BEDROOM HOUSE PLAN")
    for i in range(12):
        c.rect(100 + i * 40, 100, 300, 350)
    c.showPage()
    c.save()
    assert _plan_pages(pdfium.PdfDocument(buf.getvalue()), 1) == [2]
