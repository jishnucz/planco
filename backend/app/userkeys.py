"""People's own AI keys ("bring your own key"): kept encrypted, used only for their own requests, never shown again.

Only services with a fixed official address are offered: a key for a custom address would let anyone make the server
call any address. The encryption key comes from KBP_SECRET_KEY (Render generates it), or, on your own computer, from a
key file next to the database. A public copy without KBP_SECRET_KEY does not store keys: its disk is wiped on restart,
so they could not be read back."""
from __future__ import annotations

import base64
import hashlib
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from app import config
from app.ai.llm import PRESETS, LLMConfig

PROVIDERS = ("gemini", "groq", "anthropic", "openrouter", "nvidia", "huggingface")
NAMES = {"gemini": "Google Gemini", "groq": "Groq", "anthropic": "Anthropic Claude", "openrouter": "OpenRouter (OpenAI GPT, Llama and others)",
         "nvidia": "NVIDIA", "huggingface": "Hugging Face"}


def _secret() -> Optional[str]:
    if config.SECRET_KEY:
        return config.SECRET_KEY
    if config.PUBLIC_COPY:
        return None
    f = config.DATA_DIR / "secret.key"  # your own computer: made once, kept with the database
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(Fernet.generate_key().decode(), encoding="utf-8")
    return f.read_text(encoding="utf-8").strip()


def can_store() -> bool:
    return bool(config.SECRET_KEY) or not config.PUBLIC_COPY  # without making the key file: that happens on the first save


def _fernet() -> Fernet:
    secret = _secret()
    if secret is None:
        raise RuntimeError("no secret key")
    # any secret string becomes a valid Fernet key (Render's generated values are not in Fernet's own format)
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def seal(api_key: str) -> str:
    return _fernet().encrypt(api_key.encode()).decode()


def unseal(token: str) -> Optional[str]:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, RuntimeError, ValueError):
        return None  # the server's secret changed: the person saves the key again


def config_for(stored: Optional[dict], provider: Optional[str] = None) -> Optional[LLMConfig]:
    """The person's chosen service with their key, or None (then the server's own setting applies)."""
    stored = stored or {}
    name = provider or stored.get("use")
    if name not in PROVIDERS or not stored.get(name):
        return None
    key = unseal(stored[name])
    if not key:
        return None
    if name == "anthropic":  # Claude through Anthropic's own SDK (app.ai.llm.anthropic_client), not an OpenAI-style address
        return LLMConfig("anthropic", "", key, config.ANTHROPIC_MODEL, config.ANTHROPIC_MODEL)
    base, model, vmodel, _env = PRESETS[name]
    return LLMConfig(name, base, key, model, vmodel or model)


def summary(stored: Optional[dict]) -> dict:
    """What the settings page shows: which services have a key (last four characters only) and which one is used."""
    stored = stored or {}
    saved = {}
    for name in PROVIDERS:
        key = unseal(stored[name]) if stored.get(name) else None
        if key:
            saved[name] = "…" + key[-4:]
    return {"providers": [{"id": p, "name": NAMES[p]} for p in PROVIDERS], "saved": saved,
            "use": stored.get("use") if stored.get("use") in saved else None, "can_save": can_store()}
