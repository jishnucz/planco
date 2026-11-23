"""Live check of every AI service with a key in backend/.env (opt-in; makes real, quota-limited calls).

    LIVE_AI=1 python scripts/ai_live_check.py

For each service: connection, a design request, an edit request (checked by the geometry engine) and reading a
CC BY-SA plan image (scored against GROUND_TRUTH.md). Writes ai_live_check_results.json next to this script.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

assert os.environ.get("LIVE_AI") == "1", "set LIVE_AI=1 to make live AI calls"

from app import config  # noqa: E402,F401  (loads backend/.env)
from app.ai.assistant import run_assistant  # noqa: E402
from app.ai.llm import PRESETS, OpenAICompatible, resolve  # noqa: E402
from app.ai.providers import get_provider  # noqa: E402
from app.ai.vision import read_drawing  # noqa: E402
from app.demo import demo_model  # noqa: E402
from app.model.schema import BuildingModel  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GT = {"utility": 4.47, "kitchen": 4.27, "wc": 1.22, "w/c": 1.22, "bath": 2.13, "toilet": 2.13, "livingroom": 4.27, "dining": 2.95,
      "entlobby": 2.29, "bedroom": 3.66}  # longer side in metres, from GROUND_TRUTH.md (C06)


def timed(fn):
    t0 = time.time()
    try:
        return fn(), None, round(time.time() - t0, 1)
    except Exception as exc:  # noqa: BLE001 - record the live failure
        return None, f"{type(exc).__name__}: {str(exc)[:160]}", round(time.time() - t0, 1)


def check(name):
    os.environ["KBP_AI_PROVIDER"] = name
    os.environ.pop("KBP_AI_FALLBACK", None)
    cfg = resolve()
    row = {"service": name, "model": cfg.model, "vision_model": cfg.vision_model}
    r, err, s = timed(lambda: OpenAICompatible(cfg, timeout=60).ping())
    row["connection"] = {"ok": bool(r and r.get("ok")), "error": err, "seconds": s}
    m = BuildingModel()
    m.project.display_units = "ft-in"
    out, err, s = timed(lambda: run_assistant(m, "Plot 40 by 60 feet, road on the south, 5 m road. Build a 3 bedroom house with 2 toilets.", [], get_provider()))
    row["design_request"] = {"ok": bool(out and out["alternatives"]), "designs": len(out["alternatives"]) if out else 0,
                             "reply": (out or {}).get("reply", err or "")[:160], "seconds": s}
    out, err, s = timed(lambda: run_assistant(demo_model(), "the kitchen feels small, can you give it more space", [], get_provider()))
    ops = [o for o in (out or {}).get("operations", []) if o.get("ok")]
    row["edit_request"] = {"ok": bool(ops), "operations": [o.get("flat") for o in (out or {}).get("operations", [])][:2],
                           "reply": (out or {}).get("reply", err or "")[:160], "seconds": s}
    img = ROOT.parent / "testing" / "reference_plans" / "originals" / "wmc_2bhk_bungalow.jpg"
    if img.exists():
        reading, err, s = timed(lambda: read_drawing(img.read_bytes(), "image/jpeg"))
        if reading:
            hits = 0
            for rm in reading.rooms:
                key = rm.name.lower().replace(" ", "").replace(".", "")
                want = next((v for k, v in GT.items() if k.replace(".", "") == key), None)
                if want and max(rm.width_m or 0, rm.length_m or 0) and abs(max(rm.width_m or 0, rm.length_m or 0) - want) < 0.05:
                    hits += 1
            row["read_plan_image"] = {"ok": hits >= 8, "rooms_read": len(reading.rooms), "rooms_with_correct_size": hits, "of": 10, "seconds": s}
        else:
            row["read_plan_image"] = {"ok": False, "error": err, "seconds": s}
    return row


if __name__ == "__main__":
    services = [n for n, p in PRESETS.items() if n != "openai_compatible" and os.environ.get(p[3])]
    rows = []
    for n in services:
        rows.append(check(n))
        print(json.dumps(rows[-1])[:900])
    (ROOT.parent / "testing" / "results" / "ai_live_check_results.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
