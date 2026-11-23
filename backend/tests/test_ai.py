import json
from types import SimpleNamespace

import pytest

from app.ai.assistant import run_assistant
from app.ai.offline import parse_instruction
from app.ai.plan import AIPlan, compile_plan, plan_json_schema, preview_plan, resolve_room
from app.ai.providers import AnthropicProvider, OfflineProvider
from app.demo import demo_model
from app.geometry.units import MM_PER_FOOT


@pytest.fixture(scope="module")
def model():
    return demo_model()


def test_parse_examples():
    p = parse_instruction("Create a two-bedroom house within these plot boundaries.")
    assert p.requirement_updates.bedrooms == 2 and p.generate.count == 3
    p = parse_instruction("Make the main bedroom 12 by 12 feet")
    op = p.operations[0]
    assert op.op == "set_room_length_width" and op.length_mm == pytest.approx(12 * MM_PER_FOOT, abs=0.1)
    p = parse_instruction("Move the kitchen next to the dining room.")
    assert p.operations[0].op == "place_adjacent" and p.operations[0].target_room == "dining room"
    p = parse_instruction("Keep the staircase near the entrance.")
    assert p.requirement_updates.staircase_near_entrance is True and p.generate
    p = parse_instruction("Give me three alternative layouts.")
    assert p.generate.count == 3 and not p.operations
    p = parse_instruction("Increase the living room without changing the bedroom dimensions.")
    op = p.operations[0]
    assert op.op == "move_edge" and op.delta_mm == 600 and op.keep_unchanged == ["bedroom"]
    p = parse_instruction("paint it blue")
    assert not p.operations and "could not map" in p.reply


def test_room_resolution(model):
    assert resolve_room(model, "main bedroom") == resolve_room(model, "Master Bedroom")
    assert resolve_room(model, "kitchen") is not None
    assert resolve_room(model, "ballroom") is None


def test_compile_and_preview_strict(model):
    snapshot = model.model_dump()
    plan = AIPlan(reply="", operations=parse_instruction("make the kitchen 3 by 3 m").operations)
    results = preview_plan(model, compile_plan(model, plan))
    assert len(results) == 1 and "message" in results[0]
    # preview never mutates the input model
    assert model.model_dump() == snapshot
    bad = AIPlan(reply="", operations=parse_instruction("make the ballroom 3 by 3 m").operations)
    res = preview_plan(model, compile_plan(model, bad))
    assert res[0]["ok"] is False and "not found" in res[0]["message"]


def test_increase_without_changing_bedrooms(model):
    plan = parse_instruction("Increase the living room by 1 ft without changing the bedrooms")
    results = preview_plan(model, compile_plan(model, plan))
    r = results[0]
    if r["ok"]:
        beds = {x.id for x in model.building.floors[0].rooms if x.type.value == "bedroom"}
        assert not (set(r["changed"]) & beds)
    else:
        assert r["message"]


def test_assistant_offline_generation(model):
    out = run_assistant(model, "Give me 2 alternative layouts", [], OfflineProvider())
    assert out["provider"] == "offline"
    assert 1 <= len(out["alternatives"]) <= 2
    assert all(a["errors"] == 0 for a in out["alternatives"])


def test_plan_schema_is_strict_json_schema():
    s = plan_json_schema()
    json.dumps(s)
    assert s["additionalProperties"] is False
    assert set(s["required"]) == set(s["properties"])
    op = s["properties"]["operations"]["items"]
    assert set(op["required"]) == set(op["properties"])


def test_anthropic_provider_parses_and_retries(model, monkeypatch):
    provider = AnthropicProvider.__new__(AnthropicProvider)
    good = {"reply": "ok", "questions": [], "requirement_updates": None, "generate": None,
            "operations": [{"op": "lock_room", "room": "Kitchen", "target_room": None, "side": None, "width_mm": None,
                            "depth_mm": None, "delta_mm": None, "keep_unchanged": [], "name": None, "room_type": None,
                            "kind": None, "offset_mm": None}]}
    responses = [
        SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="not json")]),
        SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(good))]),
    ]
    calls = []
    provider._call = lambda messages: (calls.append(messages), responses.pop(0))[1]
    plan = provider.plan("lock the kitchen", {}, [])
    assert plan.operations[0].op == "lock_room"
    assert len(calls) == 2 and "did not match" in calls[1][-1]["content"]


def test_anthropic_refusal_is_reported(monkeypatch):
    provider = AnthropicProvider.__new__(AnthropicProvider)
    provider._call = lambda messages: SimpleNamespace(stop_reason="refusal", content=[])
    plan = provider.plan("x", {}, [])
    assert "declined" in plan.reply and not plan.operations


def test_site_measurements_from_speech_to_layout():
    """An empty project described in one sentence, as a contractor would after measuring the site."""
    from app.main import new_model_for
    from app.jurisdictions import get_pack
    blank = new_model_for(get_pack("IN-KL"))
    msg = "Plot is 40 by 60 feet, road on the south, 6 m road, front setback 3 m, rear setback 1.5 m, " \
          "left setback 1.2 m, right setback 1 m, panchayat in Palakkad. Create a 2 bedroom house"
    out = run_assistant(blank, msg, [], OfflineProvider())
    assert out["site_updates"]["plot_width_mm"] == pytest.approx(12192) and out["site_updates"]["road_side"] == "S"
    assert out["proposed_plot"]["local_body_type"] == "panchayat" and out["proposed_plot"]["district"] == "Palakkad"
    assert out["alternatives"] and all(a["errors"] == 0 for a in out["alternatives"])
    assert blank.plot.boundary == []  # nothing is applied without approval
