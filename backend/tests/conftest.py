import os
import tempfile

# before anything imports app.config: tests never read or write the owner's plans folder (testing/rundata)
os.environ["KBP_DATA_DIR"] = tempfile.mkdtemp(prefix="kbp-tests-")

import pytest

from app.geometry import core
from app.model.schema import BuildingModel, Opening, Plot, Point, Requirements, Room, RoomType, Setbacks


def rect_room(name, rtype, x0, y0, x1, y1, rid=None, **kw):
    pts = core.to_points(core.normalize_ccw(core.rect_xy(x0, y0, x1, y1)))
    return Room(id=rid or f"R-{name.lower().replace(' ', '')}", name=name, type=rtype, polygon=pts, **kw)


def plot_model(w=12000.0, d=18000.0, road="S", setbacks=(3000, 1500, 1200, 1000)) -> BuildingModel:
    m = BuildingModel()
    m.plot = Plot(boundary=[Point(x=0, y=0), Point(x=w, y=0), Point(x=w, y=d), Point(x=0, y=d)], road_side=road,
                  local_body_type="panchayat",
                  setbacks=Setbacks(front=setbacks[0], rear=setbacks[1], left=setbacks[2], right=setbacks[3]))
    m.project.display_units = "m"
    return m


@pytest.fixture
def two_rooms() -> BuildingModel:
    """Living (4 x 4 m) and Bedroom (3.5 x 4 m) side by side, centreline coordinates."""
    m = plot_model()
    f = m.building.floors[0]
    f.rooms = [
        rect_room("Living", RoomType.living, 2000, 4000, 6000, 8000, rid="R-liv"),
        rect_room("Bedroom", RoomType.bedroom, 6000, 4000, 9500, 8000, rid="R-bed"),
    ]
    return m


@pytest.fixture
def three_rooms() -> BuildingModel:
    """Living | Bedroom | Store in a row, all 4 m deep."""
    m = plot_model()
    f = m.building.floors[0]
    f.rooms = [
        rect_room("Living", RoomType.living, 2000, 4000, 6000, 8000, rid="R-liv"),
        rect_room("Bedroom", RoomType.bedroom, 6000, 4000, 9500, 8000, rid="R-bed"),
        rect_room("Store", RoomType.store, 9500, 4000, 10800, 8000, rid="R-kit"),
    ]
    return m


@pytest.fixture
def demo_inputs_model():
    from app.demo import demo_inputs
    return demo_inputs()


AI_KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GEMINI_API_KEY", "GROQ_API_KEY", "NVIDIA_API_KEY", "HF_TOKEN", "KBP_LLM_API_KEY",
           "KBP_LLM_BASE_URL", "KBP_LLM_MODEL", "KBP_VISION_MODEL", "KBP_AI_FALLBACK")


@pytest.fixture(autouse=True)
def _offline_ai(monkeypatch):
    """Tests never call a real AI service, even when backend/.env holds a key; provider tests set their own mock."""
    for k in AI_KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("KBP_AI_PROVIDER", "offline")
