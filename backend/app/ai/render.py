"""AI-enhanced house pictures: a 3D picture made from the plan, turned into a lifelike illustration by an image model.

The image model is told to keep the house exactly as drawn (shape, floors, roof, every window and door, the camera) and to
change only materials, light and surroundings. It can still get details wrong, so the result is always shown as an
illustration next to the drawing-based picture, never as the design. Needs a Gemini key (GEMINI_API_KEY); the model is
KBP_IMAGE_MODEL (default gemini-3.1-flash-image)."""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request

DEFAULT_MODEL = "gemini-3.1-flash-image"

STYLES = {
    "day": "Bright late-morning sunlight, clear blue sky with a few soft clouds.",
    "evening": "Dusk: a deep blue sky with a warm orange glow at the horizon, warm interior lights glowing through the windows, "
               "wall lights washing the stone and timber with soft cones of light, low garden lights along the path.",
    "monsoon": "Overcast Kerala monsoon light, wet ground with a few puddles, lush deep-green plants, soft diffuse shadows.",
}

PROMPT = """This picture is a 3D render of a planned house in Kerala, India, made from its architectural drawing.
Turn it into a photorealistic architectural visualisation photograph of the same house.

Keep EXACTLY as in the picture: the building's shape and size, the number of floors, the roof form, every window, door,
pillar, sunshade and the stair room on the roof, with their positions, sizes and colours; the compound wall and gate;
the camera position, angle and framing. Do not add or remove floors, rooms, windows, doors, balconies, columns, roofs
or any structure, and do not move anything.

Improve only how it looks, keeping every material where the picture shows it: smooth painted plaster in the same colours,
natural stone cladding and timber panelling where the render has them, realistic glass, wooden doors and frames,
concrete and tile textures, a neat green lawn, a paved path, a few tropical plants and coconut palms beside (not in
front of) the house, natural light with realistic shadows. {style} No text, no labels, no watermark, no people."""


class ImageUnavailable(RuntimeError):
    """The image service cannot be used (no key, busy, refused)."""


def image_model() -> str:
    return os.environ.get("KBP_IMAGE_MODEL", DEFAULT_MODEL)


def _gemini_key() -> str:
    """The signed-in person's own Gemini key (inside llm.using), else the server's."""
    from app.ai.llm import resolve
    cfg = resolve()
    return cfg.api_key if cfg.provider == "gemini" and cfg.api_key else os.environ.get("GEMINI_API_KEY", "")


def image_available() -> bool:
    return bool(_gemini_key())


def enhance(png: bytes, style: str = "day", timeout: float = 150.0) -> tuple[bytes, str]:
    """A lifelike version of a house picture: (image bytes, mime type)."""
    key = _gemini_key()
    if not key:
        raise ImageUnavailable("Lifelike pictures need a Gemini API key on the server (GEMINI_API_KEY in backend/.env).")
    body = {
        "contents": [{"role": "user", "parts": [
            {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(png).decode()}},
            {"text": PROMPT.format(style=STYLES.get(style, STYLES["day"]))},
        ]}],
        "generationConfig": {"responseModalities": ["IMAGE"]},
    }
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{image_model()}:generateContent",
                                 data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = json.load(e).get("error", {}).get("message", "")[:400]
        except Exception:  # noqa: BLE001 - the body is only for the message
            pass
        if e.code == 429:
            if "limit: 0" in detail or "free_tier" in detail.replace(" ", "_").lower():
                raise ImageUnavailable("This Gemini key has no free allowance for picture models: turn on billing for the key's Google "
                                       "project (Google AI Studio → Billing), then try again.") from None
            raise ImageUnavailable(f"The picture service is busy or its limit was reached. Try again in a minute. ({detail})") from None
        if e.code in (401, 403):
            raise ImageUnavailable(f"The picture service refused the key ({detail or e.code}). Image models may need billing on the Google account.") from None
        raise ImageUnavailable(f"The picture service failed ({e.code}: {detail}).") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise ImageUnavailable(f"Could not reach the picture service ({e}).") from None
    for cand in out.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"]), inline.get("mimeType") or inline.get("mime_type") or "image/png"
    reason = (out.get("promptFeedback") or {}).get("blockReason") or next((c.get("finishReason") for c in out.get("candidates", [])), "no image")
    raise ImageUnavailable(f"The picture service returned no picture ({reason}).")
