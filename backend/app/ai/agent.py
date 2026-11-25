"""The design assistant as a tool-using Claude agent.

Instead of answering in one shot, Claude looks at the plan and tries its proposal on a copy before answering:

  inspect_plan  -> rooms, clear sizes, neighbours, problems the checks found, suggested fixes
  try_plan      -> a dry run of a candidate plan through the geometry engine (each operation: ok or why not,
                   and the new problems it would cause). Nothing is saved; the project is never changed here.

The final answer is the same AIPlan the app already shows for approval, so the user still approves every change.
The model is configurable (KBP_ANTHROPIC_MODEL, default claude-opus-5-5; KBP_AGENT_EFFORT, default high), so a
newer or larger Claude model is a configuration change, not a code change.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Optional

from pydantic import ValidationError

from app import config
from app.ai.plan import AIPlan, compile_plan, plan_json_schema, preview_plan
from app.ai.providers import SYSTEM_PROMPT
from app.model.schema import BuildingModel

log = logging.getLogger(__name__)

MAX_STEPS = 6  # tool rounds before the agent must answer

AGENT_PROMPT = SYSTEM_PROMPT + """

Working method (you are an agent with tools):
1. Call inspect_plan to see the current plan, its problems and the suggested fixes before you decide anything.
2. For edits to the current plan, call try_plan with your candidate plan. It runs your operations through the geometry
   engine on a copy and tells you which ones work, why others are rejected, and what new problems they would cause.
   Revise and try again when an operation fails or creates errors (at most a few attempts).
3. Then give your final answer as the plan JSON. Only include operations that try_plan accepted; mention in `reply`
   anything you could not do and why. The user approves the final plan; nothing you try is saved.
Whole-house briefs (requirement_updates + generate) and pure questions do not need try_plan."""

TOOLS = [
    {
        "name": "inspect_plan",
        "description": "The current plan: every room with clear sizes, area and neighbours on each side, the problems the "
                       "checks found (errors and warnings) and the suggested fixes. Call it first.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "try_plan",
        "description": "Dry-run a candidate plan (same JSON shape as your final answer) on a copy of the project. Returns, "
                       "for each operation, whether it applied and the engine's message, plus the errors the result would "
                       "have. Never changes the project.",
        "input_schema": {"type": "object", "properties": {"plan": plan_json_schema()}, "required": ["plan"], "additionalProperties": False},
    },
]


def _inspect(model: BuildingModel, context: dict) -> dict:
    from app.geometry.derive import derive_model
    from app.geometry.suggest import suggestions, terrace_access, ventilation_table
    from app.geometry.validate import validate_model
    d = derive_model(model)
    issues = [{"severity": i["severity"], "message": i["message"]} for i in validate_model(model, d) if i["severity"] != "info"]
    vent = ventilation_table(model, d, 0.1)
    sugg = suggestions(model, d, vent, terrace_access(model, d))
    return {**context, "problems": issues[:40],
            "suggested_fixes": [{"title": s["title"], "fix": s["proposal"]["label"] if s["proposal"] else s["no_fix"]} for s in sugg if not s["dismissed"]]}


def _try(model: BuildingModel, raw: Any) -> dict:
    plan = AIPlan.model_validate(raw)
    if not plan.operations:
        return {"note": "No operations to try. Whole-house requests (generate) are designed by the app after approval."}
    results = preview_plan(model, compile_plan(model, plan))
    return {"operations": [{"ok": r["ok"], "message": r["message"], "new_errors": r.get("conflicts", [])} for r in results],
            "all_ok": all(r["ok"] for r in results)}


class AnthropicAgentProvider:
    """Claude as an agent over the drafting engine. ``bind`` gives it the current model before ``plan`` is called."""

    name = "anthropic-agent"

    def __init__(self, model: str = config.ANTHROPIC_MODEL, client: Any = None, effort: Optional[str] = None):
        if client is None:
            from app.ai.llm import anthropic_client
            client = anthropic_client()  # the person's own Claude key when they saved one
        self.client = client
        self.model = model
        self.effort = effort or os.environ.get("KBP_AGENT_EFFORT", "high")
        self.building: Optional[BuildingModel] = None
        self.trace: list[str] = []  # what the agent did, for the reply and the logs

    def bind(self, building: BuildingModel) -> None:
        self.building = building

    def _call(self, messages: list[dict]):
        return self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            system=AGENT_PROMPT,
            tools=TOOLS,
            messages=messages,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # if Opus declines, the server retries on another model
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": plan_json_schema()}},
        )

    def _run_tool(self, name: str, raw: Any, context: dict) -> tuple[str, bool]:
        try:
            if self.building is None:
                return "No plan is loaded.", True
            if name == "inspect_plan":
                self.trace.append("looked at the plan")
                return json.dumps(_inspect(self.building, context)), False
            if name == "try_plan":
                out = _try(self.building, (raw or {}).get("plan"))
                self.trace.append("tried a change: " + ("all operations worked" if out.get("all_ok") else "some operations were rejected"))
                return json.dumps(out), False
            return f"Unknown tool {name}.", True
        except ValidationError as exc:
            return f"The plan did not match the schema: {str(exc)[:600]}", True
        except Exception as exc:  # noqa: BLE001 - a failing dry run is reported to the agent, never raised to the user
            log.warning("agent tool %s failed: %s", name, exc)
            return f"The tool failed: {type(exc).__name__}: {str(exc)[:300]}", True

    def plan(self, message: str, context: dict, history: list[dict]) -> AIPlan:
        self.trace = []
        messages: list[dict] = [{"role": h["role"], "content": h["content"]} for h in history[-10:] if h.get("role") in ("user", "assistant")]
        messages.append({"role": "user", "content": f"Request: {message}"})
        for _ in range(MAX_STEPS + 1):
            response = self._call(messages)
            if response.stop_reason == "refusal":
                return AIPlan(reply="The model declined this request. Please rephrase it as a drafting instruction.")
            if response.stop_reason == "max_tokens":
                return AIPlan(reply="The model response was cut off before it was complete; please try a shorter request.")
            messages.append({"role": "assistant", "content": response.content})  # unchanged, thinking blocks included
            if response.stop_reason == "pause_turn":
                continue
            uses = [b for b in response.content if b.type == "tool_use"]
            if not uses:
                text = next((b.text for b in response.content if b.type == "text"), "")
                try:
                    out = AIPlan.model_validate(json.loads(text))
                except (json.JSONDecodeError, ValidationError) as exc:
                    log.warning("agent answer failed validation: %s", exc)
                    return AIPlan(reply="The AI answer could not be validated; no changes were proposed.")
                if self.trace:
                    out.reply = out.reply.rstrip() + f" (Checked by the assistant: {'; '.join(self.trace)}.)"
                return out
            results = []
            for b in uses:  # all results of one turn go back in one message
                content, err = self._run_tool(b.name, b.input, context)
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": content, **({"is_error": True} if err else {})})
            messages.append({"role": "user", "content": results})
        return AIPlan(reply="The assistant needed too many steps for this request; no changes were proposed. Try a more specific request.")
