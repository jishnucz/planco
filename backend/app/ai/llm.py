"""Provider-neutral LLM access.

Supported back ends (chosen with KBP_AI_PROVIDER in backend/.env):
  anthropic            Claude via the Anthropic SDK (ANTHROPIC_API_KEY)
  gemini | groq | nvidia | openai_compatible
                       any OpenAI-compatible /chat/completions endpoint (KBP_LLM_API_KEY or
                       GEMINI_API_KEY / GROQ_API_KEY / NVIDIA_API_KEY)
  offline              no LLM: the deterministic parser only
  auto                 the first configured of the above (default)

Every response is parsed as JSON and validated against the caller's schema;
invalid output gets one corrective retry. Nothing from a model is applied
without the geometry engine's validation and the user's approval.
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Optional

import httpx

PRESETS = {
    # base URL, default text model, default vision model (override with KBP_LLM_MODEL / KBP_VISION_MODEL)
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.8-flash", "gemini-3.8-flash", "GEMINI_API_KEY"),
    "groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b", "qwen/qwen3.8-27b", "GROQ_API_KEY"),
    "nvidia": ("https://integrate.api.nvidia.com/v1", "nvidia/nemotron-3.5-super-vl-120b-a12b", "nvidia/nemotron-3.5-super-vl-120b-a12b", "NVIDIA_API_KEY"),
    "huggingface": ("https://router.huggingface.co/v1", "Qwen/Qwen3.6-35B-A3B", "Qwen/Qwen3.6-35B-A3B", "HF_TOKEN"),
    # one key for many services (OpenAI GPT, Claude, Llama, Mistral...); "auto" picks a model per request, billed at its price
    "openrouter": ("https://openrouter.ai/api/v1", "openrouter/auto", "openrouter/auto", "OPENROUTER_API_KEY"),
    "openai_compatible": ("", "", "", "KBP_LLM_API_KEY"),
}


class LLMError(RuntimeError):
    pass


@dataclass
class LLMConfig:
    provider: str
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    vision_model: str = ""

    @property
    def label(self) -> str:
        return f"{self.provider}:{self.model}" if self.model else self.provider


_person: ContextVar[Optional["LLMConfig"]] = ContextVar("person_llm", default=None)


@contextmanager
def using(cfg: Optional["LLMConfig"]):
    """Within this block every AI call uses the signed-in person's own key (None: the server's setting)."""
    token = _person.set(cfg)
    try:
        yield
    finally:
        _person.reset(token)


def resolve() -> LLMConfig:
    """Which LLM is configured: the signed-in person's own key inside `using`, else the environment (backend/.env)."""
    if (mine := _person.get()) is not None:
        return mine
    choice = os.environ.get("KBP_AI_PROVIDER", "auto").strip().lower()
    if choice == "offline":
        return LLMConfig("offline")
    has_claude = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
    if choice == "anthropic" or (choice == "auto" and has_claude):
        if not has_claude:
            return LLMConfig("offline")
        model = os.environ.get("KBP_ANTHROPIC_MODEL", "claude-opus-5-5")
        return LLMConfig("anthropic", model=model, vision_model=model)
    order = [choice] if choice in PRESETS else ["gemini", "groq", "nvidia", "huggingface", "openai_compatible"] if choice == "auto" else []
    for name in order:
        base, model, vmodel, key_env = PRESETS[name]
        key = os.environ.get("KBP_LLM_API_KEY") or os.environ.get(key_env, "")
        if not key:
            continue
        base = os.environ.get("KBP_LLM_BASE_URL", base).rstrip("/")
        model = os.environ.get("KBP_LLM_MODEL", model)
        if not (base and model):
            continue
        return LLMConfig(name, base, key, model, os.environ.get("KBP_VISION_MODEL", vmodel or model))
    return LLMConfig("offline")


def anthropic_client():
    """The Anthropic (Claude) client: the signed-in person's own Claude key inside `using`, else the server's ANTHROPIC_API_KEY."""
    import anthropic
    cfg = resolve()
    return anthropic.Anthropic(api_key=cfg.api_key) if cfg.provider == "anthropic" and cfg.api_key else anthropic.Anthropic()


def resolve_chain() -> list[LLMConfig]:
    """The configured service, then the backups named in KBP_AI_FALLBACK ("all" = every other service with a key).
    Backups are only used when explicitly configured, so a paid service is never used silently."""
    first = resolve()
    chain = [first]
    if first.provider == "offline" or _person.get() is not None:  # a person's own key: no backups on the server's keys
        return chain
    wanted = os.environ.get("KBP_AI_FALLBACK", "").strip().lower()
    names = [n for n in PRESETS if n != "openai_compatible"] if wanted == "all" else [n.strip() for n in wanted.split(",") if n.strip()]
    for name in names:
        if name == first.provider or name not in PRESETS:
            continue
        base, model, vmodel, key_env = PRESETS[name]
        if os.environ.get(key_env):  # backups use their own key and default models (overrides apply to the main service only)
            chain.append(LLMConfig(name, base, os.environ[key_env], model, vmodel or model))
    return chain


def worth_retrying_elsewhere(exc: Exception) -> bool:
    """Busy, rate-limited, timed out or unreachable: another service may answer. A rejected key is a setup error to show."""
    msg = str(exc)
    return not ("rejected the API key" in msg)


def _extract_json(text: str) -> dict:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def _plan_pages(pdf, max_pages: int) -> list[int]:
    """Which pages to send: pages whose text mentions a plan first, then pages with the most drawing on them (a scanned
    plan book starts with a cover and blank pages)."""
    scored = []
    for i in range(min(len(pdf), 30)):
        page = pdf[i]
        text = page.get_textpage().get_text_range().upper()
        img = page.render(scale=24 / 72).to_pil().convert("L")
        ink = sum(img.histogram()[:160]) / max(img.width * img.height, 1)
        scored.append(((" PLAN" in f" {text}" or "FLOOR" in text) and ink > 0.02, ink, -i, i))
    return sorted(i for *_, i in sorted(scored, reverse=True)[:max_pages])


def to_images(data: bytes, media_type: str, max_pages: int = 2) -> list[tuple[bytes, str]]:
    """Images for vision models; PDF pages are rendered to PNG."""
    if media_type != "application/pdf":
        return [(data, media_type)]
    import io

    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(data)
    out = []
    for i in _plan_pages(pdf, max_pages):
        page = pdf[i]
        scale = min(200 / 72, 2600 / max(page.get_width(), page.get_height()))
        img = page.render(scale=scale).to_pil()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        out.append((buf.getvalue(), "image/png"))
    return out


class OpenAICompatible:
    """Chat-completions client for Gemini / Groq / NVIDIA and other OpenAI-compatible services."""

    def __init__(self, cfg: LLMConfig, timeout: float = 120.0):
        self.cfg = cfg
        self.http = httpx.Client(timeout=timeout, headers={"Authorization": f"Bearer {cfg.api_key}"})

    def _post(self, payload: dict) -> str:
        try:
            r = self.http.post(f"{self.cfg.base_url}/chat/completions", json=payload)
        except httpx.HTTPError as exc:
            raise LLMError(f"Could not reach {self.cfg.provider}: {exc}") from exc
        if r.status_code == 400 and "response_format" in payload:
            # some services do not support JSON mode; the prompt still asks for JSON
            payload = {k: v for k, v in payload.items() if k != "response_format"}
            r = self.http.post(f"{self.cfg.base_url}/chat/completions", json=payload)
        for wait in (3, 8):  # "busy" (503) and rate limits are usually brief: two short retries before giving up
            if r.status_code not in (429, 503):
                break
            time.sleep(wait)
            try:
                r = self.http.post(f"{self.cfg.base_url}/chat/completions", json=payload)
            except httpx.HTTPError as exc:
                raise LLMError(f"Could not reach {self.cfg.provider}: {exc}") from exc
        if r.status_code in (401, 403):
            raise LLMError(f"{self.cfg.provider} rejected the API key ({r.status_code}).")
        if r.status_code == 429:
            raise LLMError(f"{self.cfg.provider} rate limit reached; try again in a minute.")
        if r.status_code in (502, 503, 504):
            raise LLMError(f"{self.cfg.provider} is busy or unavailable right now ({r.status_code}); try again in a few minutes. Nothing was changed.")
        if r.status_code >= 400:
            raise LLMError(f"{self.cfg.provider} error {r.status_code}: {r.text[:300]}")
        data = r.json()
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected reply from {self.cfg.provider}: {str(data)[:300]}") from exc

    def json_call(self, system: str, messages: list[dict], schema: dict, validate, model: Optional[str] = None):
        """Ask for JSON matching ``schema``; ``validate(dict)`` returns the parsed object or raises."""
        sys_msg = system + "\n\nReply with ONE JSON object only (no prose, no code fences) that matches this JSON schema:\n" + json.dumps(schema)
        msgs = [{"role": "system", "content": sys_msg}] + messages
        last_err = ""
        for _ in range(2):
            text = self._post({"model": model or self.cfg.model, "messages": msgs, "temperature": 0.2,
                               "max_tokens": 8000, "response_format": {"type": "json_object"}})
            try:
                return validate(_extract_json(text))
            except Exception as exc:  # noqa: BLE001 - any parse/validation problem gets one corrective retry
                last_err = str(exc)[:400]
                msgs = msgs + [{"role": "assistant", "content": text or "(empty)"},
                               {"role": "user", "content": f"That was not valid for the schema ({last_err}). Return only the corrected JSON object."}]
        raise LLMError(f"The AI reply could not be validated after a retry: {last_err}")

    def vision_json(self, prompt: str, images: list[tuple[bytes, str]], schema: dict, validate):
        content = [{"type": "text", "text": prompt}] + [
            {"type": "image_url", "image_url": {"url": f"data:{mt};base64,{base64.b64encode(b).decode()}"}} for b, mt in images]
        return self.json_call("You read architectural drawings and site sketches precisely.", [{"role": "user", "content": content}],
                              schema, validate, model=self.cfg.vision_model)

    def ping(self) -> dict:
        t0 = time.time()
        out = self.json_call("Health check.", [{"role": "user", "content": 'Return {"ok": true}.'}],
                             {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]},
                             lambda d: d if d.get("ok") is True else (_ for _ in ()).throw(ValueError("ok is not true")))
        return {"ok": bool(out), "latency_ms": round((time.time() - t0) * 1000)}
