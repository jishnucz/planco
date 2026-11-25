"""LLM provider abstraction.

``AnthropicProvider`` asks Claude for an ``AIPlan`` using structured outputs;
``OfflineProvider`` uses the deterministic parser. The geometry engine, not the
provider, decides whether any proposed operation is valid.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Protocol

from pydantic import ValidationError

from app import config
from app.ai.offline import parse_instruction
from app.ai.plan import AIPlan, plan_json_schema

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the design assistant inside a residential drafting application for Kerala, India.
Engineers and architects describe changes in natural language; you translate them into structured drafting
operations that a deterministic geometry engine validates before anything is applied.

How the drawing works:
- Units are millimetres. The sheet has +X to the right (east side "E") and +Y up (north side "N"); sides are sheet sides.
- Rooms are wall-centreline polygons. Sizes you set with set_room_size are CLEAR internal sizes: width_mm is along X,
  depth_mm is along Y. "12 by 12 feet" means width_mm = depth_mm = 3657.6.
- move_edge moves one wall of a room outward by delta_mm (negative shrinks); neighbours sharing that wall line move with it.
  Put rooms that must not change in keep_unchanged (names, or a type such as "bedrooms"). If unsure which side, leave side null
  and the engine will try each wall.
- place_adjacent moves a room next to a target by exchanging places with a room that already adjoins the target.
- Locked rooms carry user-approved dimensions; never change them unless the user explicitly asks.
- set_room_length_width: length_mm is the room's longer side, breadth_mm the shorter side (clear sizes); the engine
  maps them onto the drawing. Use it for "15 by 12 feet", "length to 15 feet", "10 feet wide and 12 feet long".
- Site edits: add_road (side, road_width_mm), update_road (road_width_mm, optional side), delete_road (side),
  set_plot_size (length_mm = away from the road, breadth_mm = along the road; expected_from_mm when the user states the
  old value), set_boundary_distance (side, distance_mm from the building's outer face), move_building (side, distance_mm),
  move_main_entrance (side), add_room_beside (target_room, room_type, optional side / length_mm / breadth_mm).
- history_action: "undo", "redo" or "restore_previous_version" when the user asks for that.
- If a required value is missing (e.g. the width of a new road), ask in `questions` instead of guessing it.

Rules for your answer:
- Use only rooms listed in the context, referring to them by their exact names.
- Never invent site data, setbacks, rule values or structural information. If something needed is missing, ask a short,
  focused question in `questions` instead of guessing.
- Site measurements the user reports (plot size, road side and width, setbacks, local body, village, district) go in
  site_updates, in millimetres for lengths. plot_width_mm is the frontage along the road ("40 feet wide"), plot_depth_mm
  the length away from the road; the app turns the plot to the road side.
- Extra rooms asked for without a size (pooja / prayer room, study, store room) go in requirement_updates.extra_rooms.
- Use requirement_updates + generate for whole-layout requests ("create a 3-bedroom house", "give me alternatives");
  use operations for edits to the current plan. Leave fields null when not needed.
- Malayalam and Manglish requests are welcome; reply in the user's language.
- Vague requests ("the kitchen has less space", "change the layout") must still map to operations: enlarge the named
  room (move_edge with a reasonable delta, e.g. 600 mm, side null) or request new alternatives (generate). Explain what you chose.
- Do not claim compliance with building rules, permit acceptance or professional approval.
- Keep `reply` brief and factual: what you understood and what you propose. The engine reports the results."""


class Provider(Protocol):
    name: str

    def plan(self, message: str, context: dict, history: list[dict]) -> AIPlan: ...


class OfflineProvider:
    name = "offline"

    def plan(self, message: str, context: dict, history: list[dict]) -> AIPlan:
        return parse_instruction(message, context.get("units_display", "ft-in"))


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model: str = config.ANTHROPIC_MODEL):
        import anthropic

        self.anthropic = anthropic
        from app.ai.llm import anthropic_client
        self.client = anthropic_client()  # the person's own Claude key when they saved one
        self.model = model

    def _call(self, messages: list[dict]):
        return self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=messages,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": plan_json_schema()}},
        )

    def plan(self, message: str, context: dict, history: list[dict]) -> AIPlan:
        messages = [{"role": h["role"], "content": h["content"]} for h in history[-10:] if h.get("role") in ("user", "assistant")]
        messages.append({"role": "user", "content": f"Current design context (JSON):\n{json.dumps(context)}\n\nRequest: {message}"})
        for attempt in range(2):
            response = self._call(messages)
            if response.stop_reason == "refusal":
                return AIPlan(reply="The model declined this request. Please rephrase it as a drafting instruction.")
            if response.stop_reason == "max_tokens":
                return AIPlan(reply="The model response was cut off before it was complete; please try a shorter request.")
            text = next((b.text for b in response.content if b.type == "text"), "")
            try:
                return AIPlan.model_validate(json.loads(text))
            except (json.JSONDecodeError, ValidationError) as exc:
                log.warning("AI plan failed validation (attempt %s): %s", attempt + 1, exc)
                messages = messages + [
                    {"role": "assistant", "content": text or "(empty)"},
                    {"role": "user", "content": f"That output did not match the required schema ({str(exc)[:400]}). Return a corrected plan."},
                ]
        return AIPlan(reply="The AI response could not be validated after a retry; no changes were proposed.")


class OpenAICompatProvider:
    """Gemini / Groq / NVIDIA / any OpenAI-compatible chat service."""

    def __init__(self, cfg):
        from app.ai.llm import OpenAICompatible
        self.cfg = cfg
        self.client = OpenAICompatible(cfg)
        self.name = cfg.label

    def plan(self, message: str, context: dict, history: list[dict]) -> AIPlan:
        messages = [{"role": h["role"], "content": h["content"]} for h in history[-10:] if h.get("role") in ("user", "assistant")]
        messages.append({"role": "user", "content": f"Current design context (JSON):\n{json.dumps(context)}\n\nRequest: {message}"})
        return self.client.json_call(SYSTEM_PROMPT, messages, plan_json_schema(), AIPlan.model_validate)


class FallbackProvider:
    """Tries the configured service, then the backups the user named (KBP_AI_FALLBACK)."""

    def __init__(self, providers):
        self.providers = providers
        self.name = providers[0].name

    def plan(self, message: str, context: dict, history: list[dict]) -> AIPlan:
        from app.ai.llm import worth_retrying_elsewhere
        errors = []
        for p in self.providers:
            try:
                out = p.plan(message, context, history)
                self.name = p.name if not errors else f"{p.name} (after {'; '.join(errors)})"
                return out
            except Exception as exc:  # noqa: BLE001 - try the next configured service, report all failures
                errors.append(f"{p.name}: {str(exc)[:80]}")
                if not worth_retrying_elsewhere(exc):
                    break
        raise RuntimeError("all configured AI services failed: " + " | ".join(errors))


def get_provider() -> Provider:
    from app.ai.llm import resolve, resolve_chain
    chain = resolve_chain()
    if len(chain) > 1 and chain[0].provider != "anthropic":
        return FallbackProvider([OpenAICompatProvider(c) for c in chain])
    cfg = resolve()
    if cfg.provider == "anthropic":
        try:
            if os.environ.get("KBP_AI_AGENT", "1") != "0":  # Claude as an agent that checks its proposal first
                from app.ai.agent import AnthropicAgentProvider
                p = AnthropicAgentProvider(cfg.model)
                p.name = f"{cfg.label} (agent)"
                return p
            p = AnthropicProvider(cfg.model)
            p.name = cfg.label
            return p
        except Exception as exc:  # missing SDK or credentials
            log.warning("Anthropic provider unavailable (%s); using offline parser", exc)
            return OfflineProvider()
    if cfg.provider != "offline":
        return OpenAICompatProvider(cfg)
    return OfflineProvider()
