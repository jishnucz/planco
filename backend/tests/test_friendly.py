"""Ease-of-use features: plain and Malayalam phrases, conversation memory, reading sketches/plans, permit package."""
import base64
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.ai.assistant import run_assistant
from app.ai.offline import parse_instruction
from app.ai.providers import OfflineProvider
from app.ai.vision import DrawingReading, apply_reading
from app.geometry.derive import derive_model
from app.geometry.generator import generate_layouts
from app.geometry.validate import validate_model
from app.jurisdictions import get_pack
from app.main import create_app, new_model_for
from app.storage.db import Database


@pytest.mark.parametrize("text,beds,attached,common", [
    ("build a house with 2 bedrooms", 2, None, None),
    ("create house with two bedrooms and one bathroom", 2, 0, 1),
    ("I need a 3 bedroom home with 3 toilets", 3, 2, 1),
    ("രണ്ട് കിടപ്പുമുറിയുള്ള വീട് ഉണ്ടാക്കുക", 2, None, None),
])
def test_house_phrases(text, beds, attached, common):
    p = parse_instruction(text)
    assert p.generate is not None
    r = p.requirement_updates
    assert (r.bedrooms, r.attached_baths, r.common_baths) == (beds, attached, common)


def test_malayalam_plot_phrase():
    p = parse_instruction("പ്ലോട്ട് 40 അടി ബൈ 60 അടി, റോഡ് തെക്ക്")
    assert p.site_updates.plot_width_mm == pytest.approx(12192) and p.site_updates.road_side == "S"


def test_conversation_memory_builds_house_after_plot_is_given():
    blank = new_model_for(get_pack("IN-KL"))
    first = run_assistant(blank, "build a house with 2 bedrooms", [], OfflineProvider())
    assert "plot" in first["reply"].lower() and first["questions"] and not first["alternatives"]
    hist = [{"role": "user", "content": "build a house with 2 bedrooms"}, {"role": "assistant", "content": first["reply"]}]
    second = run_assistant(blank, "Plot is 40 by 60 feet, road on the south", hist, OfflineProvider())
    assert second["requirement_updates"]["bedrooms"] == 2
    assert len(second["alternatives"]) >= 1 and all(a["errors"] == 0 for a in second["alternatives"])
    assert "Pick one of the designs" in second["reply"]


def test_apply_site_sketch_reading_then_generate():
    reading = DrawingReading.model_validate({
        "kind": "site_sketch", "units_seen": "feet", "confidence": "medium",
        "plot": {"side_ab_m": 15.0, "side_bc_m": 21.0, "side_cd_m": 13.5, "side_da_m": 20.0, "diagonal_ac_m": 26.5, "road_width_m": 4.0},
        "setbacks": {"front_m": 3.0, "rear_m": 1.5, "left_m": 1.2, "right_m": 1.0},
        "house": {"bedrooms": 2, "toilets": 2, "floors": 1},
    })
    m, notes = apply_reading(new_model_for(get_pack("IN-KL")), reading, build_rooms=False)
    assert len(m.plot.boundary) == 4 and m.plot.road_side == "S" and m.plot.boundary_source == "site_measured"
    assert (m.requirements.bedrooms, m.requirements.attached_baths, m.requirements.common_baths) == (2, 1, 1)
    res = generate_layouts(m, count=1)
    assert res.models and not [i for i in validate_model(res.models[0], derive_model(res.models[0])) if i["severity"] == "error"]


def test_apply_floor_plan_reading_builds_rooms():
    reading = DrawingReading.model_validate({
        "kind": "floor_plan", "units_seen": "metres", "plot": {"width_m": 12, "depth_m": 18, "road_side": "S"},
        "setbacks": {"front_m": 3, "rear_m": 1.5, "left_m": 1.2, "right_m": 1},
        "rooms": [
            {"name": "Hall", "type": "living", "width_m": 3.5, "length_m": 4.0, "x_m": 0.23, "y_m": 0.23},
            {"name": "Kitchen", "type": "kitchen", "width_m": 2.5, "length_m": 4.0, "x_m": 3.85, "y_m": 0.23},
            {"name": "Bed", "type": "bedroom", "width_m": 6.12, "length_m": 3.2, "x_m": 0.23, "y_m": 4.35},
        ],
    })
    m, notes = apply_reading(new_model_for(get_pack("IN-KL")), reading, build_rooms=True)
    rooms = m.building.floors[0].rooms
    assert [r.name for r in rooms] == ["Hall", "Kitchen", "Bed"]
    d = derive_model(m)
    issues = [i for i in validate_model(m, d) if i["code"] in ("room_overlap", "room_gap")]
    assert issues == []
    hall = next(r for r in d["floors"][0]["rooms"] if r["name"] == "Hall")
    assert hall["clear_width"] == pytest.approx(3500, abs=120)  # wall thickness differences at exterior walls


def test_rooms_read_from_a_plan_sit_inside_the_plot_on_the_road_side():
    from shapely.geometry import Polygon as _P
    rooms = [{"name": "Hall", "type": "living", "width_m": 3.5, "length_m": 4.0, "x_m": 0.23, "y_m": 0.23},
             {"name": "Bed", "type": "bedroom", "width_m": 3.5, "length_m": 3.2, "x_m": 0.23, "y_m": 4.35}]
    reading = DrawingReading.model_validate({"kind": "floor_plan", "plot": {"width_m": 12, "depth_m": 20, "road_side": "W"}, "rooms": rooms})
    m, _ = apply_reading(new_model_for(get_pack("IN-KL")), reading, build_rooms=True)
    plot = _P([(q.x, q.y) for q in m.plot.boundary])
    house = _P([(q.x, q.y) for r in m.building.floors[0].rooms for q in r.polygon]).convex_hull
    assert plot.contains(house)
    assert house.bounds[0] - plot.bounds[0] == pytest.approx(3000 + 115, abs=200)  # front setback from the west road


@pytest.fixture()
def client(tmp_path):
    return TestClient(create_app(Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")))


def _auth(c):
    t = c.post("/api/auth/register", json={"email": "f@example.com", "password": "friendly-pass-1", "name": "F"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


def test_read_drawing_without_ai_service_is_explained(client, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GEMINI_API_KEY", "GROQ_API_KEY", "NVIDIA_API_KEY", "KBP_LLM_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    h = _auth(client)
    p = client.post("/api/projects", json={"name": "x"}, headers=h).json()
    png = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()
    r = client.post(f"/api/projects/{p['id']}/read-drawing", json={"filename": "sketch.jpg", "content_base64": png}, headers=h)
    assert r.status_code == 503 and "Your AI key" in r.json()["detail"]
    r = client.post(f"/api/projects/{p['id']}/read-drawing", json={"filename": "plan.dwg", "content_base64": png}, headers=h)
    assert r.status_code == 422 and "Export > PDF" in r.json()["detail"]
    assert client.get("/api/health").json()["vision"] is False


def test_apply_reading_endpoint_and_permit_package(client):
    h = _auth(client)
    p = client.post("/api/projects", json={"demo": True}, headers=h).json()
    pkg = client.post(f"/api/projects/{p['id']}/exports", json={"kind": "package"}, headers=h).json()
    assert pkg["filename"].endswith(".zip")
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/artifacts/{pkg['id']}/download", headers=h).content))
    names = z.namelist()
    assert "CHECKLIST.txt" in names and "application_details.txt" in names
    assert any(n.endswith(".pdf") for n in names) and any(n.endswith(".dxf") for n in names)
    checklist = z.read("CHECKLIST.txt").decode()
    assert "not a submission" in checklist and "elevation" in checklist.lower()
    details = z.read("application_details.txt").decode()
    assert "GRAMA PANCHAYATH" in details and "cents" in details
    reading = {"kind": "site_sketch", "plot": {"width_m": 12, "depth_m": 20, "road_side": "S"}, "house": {"bedrooms": 3}}
    r = client.post(f"/api/projects/{p['id']}/apply-reading", json={"reading": reading, "base_revision": p["revision"]}, headers=h).json()
    assert r["model"]["requirements"]["bedrooms"] == 3 and r["history"]["can_undo"]


def test_every_ui_suggestion_is_understood():
    import re
    from pathlib import Path
    src = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "i18n.ts").read_text(encoding="utf-8")
    block = src[src.index("export const SUGGESTIONS"):]
    phrases = re.findall(r'"([^"]+)"', block)
    assert len(phrases) >= 8
    for ph in phrases:
        p = parse_instruction(ph)
        assert p.operations or p.history_action or p.generate, ph


@pytest.mark.parametrize("text,plot,road,beds,floors", [
    ("build a 2 bedroom house with 2 toilets on a 30 by 50 feet plot, road on the south 5 m wide", (9144, 15240), ("S", 5.0), 2, None),
    ("4 bedroom two storey house with 4 toilets, plot 50 by 70 feet, road on the east 6 m", (15240, 21336), ("E", 6.0), 4, 2),
    ("plot 40 by 55 feet, 20 ft road on the west, 3 bhk", (12192, 16764), ("W", 6.1), 3, None),
])
def test_typical_kerala_briefs_are_understood(text, plot, road, beds, floors):
    from app.ai.offline import parse_instruction
    p = parse_instruction(text)
    assert (p.site_updates.plot_width_mm, p.site_updates.plot_depth_mm) == plot
    assert (p.site_updates.road_side, p.site_updates.road_width_m) == road
    assert p.requirement_updates.bedrooms == beds and p.requirement_updates.floors == floors


def test_brief_too_big_for_one_floor_gets_two_storey_options():
    from app.ai.assistant import run_assistant
    from app.ai.providers import OfflineProvider
    from app.model.schema import BuildingModel
    out = run_assistant(BuildingModel(), "3 bedroom house with 3 attached toilets, plot 30 by 55 feet, road on the west 6 m wide", [], OfflineProvider())  # too big for one floor with KPBR yards
    assert out["alternatives"] and ("two floors" in out["reply"] or "2 floors" in out["reply"])
    assert any(len(a["model"]["building"]["floors"]) == 2 for a in out["alternatives"])
    assert all(("2 floors" in a["label"]) == (len(a["model"]["building"]["floors"]) == 2) for a in out["alternatives"])


@pytest.mark.parametrize("text,roof,unsupported", [
    ("build a 3 bedroom house with a central open courtyard", None, "courtyard"),
    ("2 bedroom house with sloping tiled roof", "hip", None),
    ("3 bhk house with hybrid flat and sloping roof", None, "mixed flat + sloping roof"),
    ("build 2 bedroom house with gable roof", "gable", None),
])
def test_roof_wording_and_unsupported_features_are_reported(text, roof, unsupported):
    from app.ai.offline import parse_instruction
    p = parse_instruction(text)
    assert (p.requirement_updates.roof_kind if p.requirement_updates else None) == roof
    assert (unsupported in p.reply) if unsupported else ("Not supported yet" not in p.reply)


def test_east_road_plot_keeps_frontage_on_the_road_and_pooja_room_is_kept():
    """A real chat: '3 bedroom house with a pooja room ... 40 feet wide, 60 feet long, road on the east'."""
    from app.ai.assistant import run_assistant
    from app.ai.offline import parse_instruction
    from app.ai.providers import OfflineProvider
    from app.model.schema import BuildingModel
    text = "I want a 3 bedroom house with a pooja room and car porch. Plot is 40 by 60 feet, road on the east 5 m wide"
    assert parse_instruction(text).requirement_updates.extra_rooms == ["prayer"]
    out = run_assistant(BuildingModel(), text, [], OfflineProvider())
    xs = [p["x"] for p in out["proposed_plot"]["boundary"]]
    ys = [p["y"] for p in out["proposed_plot"]["boundary"]]
    assert round(max(ys) - min(ys)) == 12192 and round(max(xs) - min(xs)) == 18288  # 40 ft along the east road
    assert out["alternatives"]
    assert all(any(r["type"] == "prayer" for f in a["model"]["building"]["floors"] for r in f["rooms"]) for a in out["alternatives"])


def test_house_brief_gets_designs_even_if_the_ai_forgets_to_ask():
    """Gemini once answered a full brief with requirement + site updates but generate=null: the user saw no design."""
    from app.ai.assistant import run_assistant
    from app.ai.plan import AIPlan
    from app.model.schema import BuildingModel

    class Forgetful:
        name = "forgetful"

        def plan(self, message, context, history):
            return AIPlan.model_validate({"reply": "ok", "questions": [], "operations": [], "history_action": None, "generate": None,
                                          "requirement_updates": {"bedrooms": 2, "car_porch": True, "extra_rooms": ["prayer"]},
                                          "site_updates": {"plot_width_mm": 12192, "plot_depth_mm": 18288, "road_side": "S", "road_width_m": 5}})
    out = run_assistant(BuildingModel(), "2 bedroom house with a pooja room, 40 by 60 feet, road south", [], Forgetful())
    assert out["alternatives"]
