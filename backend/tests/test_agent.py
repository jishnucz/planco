"""The Claude agent loop, with a scripted client (no network, no key): it inspects the plan, dry-runs a change, revises
after a rejection, and answers with a plan the app shows for approval. The project is never changed by the agent."""
import json
from types import SimpleNamespace as NS

from app.ai.agent import AnthropicAgentProvider
from app.ai.assistant import run_assistant
from app.designs import TEMPLATES, _make
from app.model.schema import BuildingModel


def _model():
    return BuildingModel.model_validate(_make(next(t for t in TEMPLATES if t[0] == "3bhk-66x66"))["model"])


def _plan(ops, reply="Widen the kitchen."):
    return {"reply": reply, "questions": [], "operations": ops, "requirement_updates": None, "generate": None,
            "site_updates": None, "history_action": None}


def _op(**kw):
    base = {"op": None, "room": None, "target_room": None, "side": None, "width_mm": None, "depth_mm": None, "delta_mm": None,
            "keep_unchanged": [], "name": None, "room_type": None, "kind": None, "offset_mm": None, "length_mm": None,
            "breadth_mm": None, "distance_mm": None, "road_width_mm": None, "expected_from_mm": None}
    return {**base, **kw}


class ScriptedClient:
    """Plays back Claude turns and records what the agent sent."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.sent = []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **kw):
        self.sent.append(json.loads(json.dumps(kw["messages"], default=lambda o: o.__dict__)))
        assert kw["model"] == "claude-opus-5-5" and kw["tools"] and kw["fallbacks"] == "default"
        return self.turns.pop(0)


def tool(id_, name, inp):
    return NS(type="tool_use", id=id_, name=name, input=inp)


def turn(*blocks, stop="tool_use"):
    return NS(stop_reason=stop, content=list(blocks))


def text(t):
    return NS(type="text", text=t)


def test_agent_inspects_tries_revises_and_answers():
    m = _model()
    before = m.model_dump()
    bad = _plan([_op(op="move_edge", room="No Such Room", delta_mm=600)])
    good = _plan([_op(op="move_edge", room="Kitchen", delta_mm=300)])
    client = ScriptedClient([
        turn(tool("t1", "inspect_plan", {})),
        turn(tool("t2", "try_plan", {"plan": bad})),
        turn(tool("t3", "try_plan", {"plan": good})),
        turn(text(json.dumps(good)), stop="end_turn"),
    ])
    agent = AnthropicAgentProvider("claude-opus-5-5", client=client)
    out = run_assistant(m, "the kitchen has less space", [], agent)
    assert m.model_dump() == before  # the agent never changes the project
    first_result = client.sent[1][-1]["content"][0]
    assert first_result["tool_use_id"] == "t1" and "Kitchen" in first_result["content"] and "problems" in first_result["content"]
    rejected = json.loads(client.sent[2][-1]["content"][0]["content"])
    assert rejected["all_ok"] is False
    accepted = json.loads(client.sent[3][-1]["content"][0]["content"])
    assert accepted["all_ok"] is True
    assert out["operations"] and out["operations"][0]["ok"]  # the proposal the user approves
    assert "Checked by the assistant" in out["reply"]


def test_agent_refusal_and_runaway_loops_end_safely():
    m = _model()
    refused = AnthropicAgentProvider("claude-opus-5-5", client=ScriptedClient([turn(stop="refusal")]))
    assert "declined" in run_assistant(m, "x", [], refused)["reply"]
    loop = ScriptedClient([turn(tool(f"t{i}", "inspect_plan", {})) for i in range(10)])
    out = run_assistant(m, "x", [], AnthropicAgentProvider("claude-opus-5-5", client=loop))
    assert "too many steps" in out["reply"] and out["operations"] == []


def test_a_bad_tool_input_is_reported_to_the_agent_not_raised():
    m = _model()
    client = ScriptedClient([
        turn(tool("t1", "try_plan", {"plan": {"operations": "not a list"}})),
        turn(text(json.dumps(_plan([], reply="I could not make that change."))), stop="end_turn"),
    ])
    out = run_assistant(m, "x", [], AnthropicAgentProvider("claude-opus-5-5", client=client))
    err = client.sent[1][-1]["content"][0]
    assert err.get("is_error") is True and "schema" in err["content"]
    assert out["reply"].startswith("I could not make that change")


def test_a_claude_key_selects_the_agent_and_the_model_is_configurable(monkeypatch):
    from app.ai.providers import get_provider
    monkeypatch.setenv("KBP_AI_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-used")
    monkeypatch.setenv("KBP_ANTHROPIC_MODEL", "claude-opus-5-5")
    monkeypatch.delenv("KBP_AI_FALLBACK", raising=False)
    p = get_provider()
    assert isinstance(p, AnthropicAgentProvider) and p.model == "claude-opus-5-5" and "(agent)" in p.name
    monkeypatch.setenv("KBP_ANTHROPIC_MODEL", "claude-fable-5-1")  # a newer model later: configuration only
    assert get_provider().model == "claude-fable-5-1"
    monkeypatch.setenv("KBP_AI_AGENT", "0")
    assert not isinstance(get_provider(), AnthropicAgentProvider)
