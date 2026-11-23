"""Accuracy check against a published Kerala plan (houseplansdaily.com, "Kerala house plan modern 35x40").

The room sizes from that page are typed into the assistant as a user would; the script then measures the
clear sizes in the saved model and in the exported DXF (DIMENSION entities) and reports the differences.

    python scripts/accuracy_kerala_plan.py
"""
from __future__ import annotations

import os

# deterministic and free by default: the offline assistant; set LIVE_AI=1 to use the key in backend/.env
if os.environ.get("LIVE_AI") != "1":
    os.environ["KBP_AI_PROVIDER"] = "offline"

import json
import tempfile
from pathlib import Path

import ezdxf

from app.ai.assistant import run_assistant
from pydantic import TypeAdapter

from app.ai.providers import OfflineProvider
from app.export.dxf_export import export_dxf
from app.geometry.derive import derive_model
from app.geometry.operations import Operation, apply_operations
from app.geometry.validate import validate_model
from app.model.schema import BuildingModel

IN = 25.4
FT = 304.8
OPS = TypeAdapter(list[Operation])
SOURCE = "https://www.houseplansdaily.com/kerala-house-plan-modern-1800-sq-ft-home-35x40-house-plans"
# ground floor rooms as published (width x length, feet-inches)
PUBLISHED = [("Master Bedroom", "14 feet 3 inches", "10 feet"), ("Living", "16 feet", "10 feet"),
             ("Dining", "10 feet 6 inches", "16 feet"), ("Kitchen", "10 feet", "16 feet")]


def mm(text: str) -> float:
    from app.geometry.units import parse_length
    return parse_length(text.replace(" feet", "'").replace(" inches", '"').replace("' ", "'"))


def main() -> dict:
    m = BuildingModel()
    m.project.display_units = "ft-in"
    # the published ground floor rooms, given in the design request as a contractor would say them;
    # plot assumed 50' x 55' with the road on the east (the page's main door faces east; its plot size is not stated)
    sizes = ", ".join(f"{n.lower()} {w} by {l}" for n, w, l in PUBLISHED)
    brief = f"build a 1 bedroom house with 1 attached toilet and 1 common toilet with {sizes}, plot 50 by 55 feet, road on the east 5 m wide"
    out = run_assistant(m, brief, [], OfflineProvider())
    rows = []
    if not out["alternatives"]:
        return {"source": SOURCE, "brief": brief, "reply": out["reply"], "conflicts": out["conflicts"], "rooms": []}
    m = BuildingModel.model_validate(out["alternatives"][0]["model"])
    d = derive_model(m)
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "a.dxf"
        export_dxf(m, p, "mm")
        texts = {t.dxf.text for t in ezdxf.readfile(p).modelspace().query("TEXT")}
    for name, w, l in PUBLISHED:
        room = next((r for r in d["floors"][0]["rooms"] if r["name"].lower() == name.lower()), None)
        want = sorted([mm(w), mm(l)])
        got = sorted([room["clear_width"], room["clear_depth"]]) if room else [0, 0]
        rows.append({"room": name, "published": f"{w} x {l}", "published_mm": [round(x) for x in want], "drawn_mm": [round(x) for x in got],
                     "error_mm": [round(g - w_, 1) for g, w_ in zip(got, want)],
                     "label_on_drawing": room["label"] if room else None,
                     "label_in_dxf": bool(room) and room["label"] in texts})
    issues = [i["message"] for i in validate_model(m, d) if i["severity"] == "error"]
    conflicts = m.generation.conflicts
    # the earlier way: resize after designing, which the engine refuses when neighbours get too small
    m0 = BuildingModel()
    m0.project.display_units = "ft-in"
    m0 = BuildingModel.model_validate(run_assistant(m0, "build a 2 bedroom house with 2 toilets, plot 50 by 55 feet, road on the east 5 m wide", [],
                                                    OfflineProvider())["alternatives"][0]["model"])
    later = run_assistant(m0, "make the kitchen 10 feet by 16 feet", [], OfflineProvider())
    return {"source": SOURCE, "brief": brief, "rooms": rows, "geometry_errors": issues, "generator_notes": conflicts,
            "builtup_sqft": round(d["totals"]["builtup"] / 1e6 * 10.7639),
            "resize_after_design": {"said": "make the kitchen 10 feet by 16 feet", "ok": all(o.get("ok") for o in later["operations"]),
                                    "reply": later["reply"][-260:]}}


if __name__ == "__main__":
    res = main()
    print(json.dumps(res, indent=2))
    Path(__file__).with_name("accuracy_results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
