"""Live reading of real plan images with the AI key in backend/.env (opt-in: makes paid/quota-limited calls).

    LIVE_AI=1 python scripts/live_vision_eval.py

Compares room names and sizes read by the vision model with GROUND_TRUTH.md. Appends to ../RECONSTRUCTION_METRICS.csv.
"""
from __future__ import annotations

import csv
import json
import os
import re
import time
from pathlib import Path

assert os.environ.get("LIVE_AI") == "1", "set LIVE_AI=1 to make live AI calls"

from app.ai.llm import resolve  # noqa: E402
from app.ai.vision import read_drawing  # noqa: E402

FT = 304.8
ROOT = Path(__file__).resolve().parents[1]
F = lambda f, i=0: f * FT + i * 25.4  # noqa: E731
GT = {
    "C04": ("hpd_35x40_ground.jpg", {"WASH AREA": (F(12, 6), F(3, 10)), "C.TOILET": (F(5), F(5)), "A.TOILET": (F(5), F(6)), "MASTER BEDROOM": (F(14, 3), F(10)),
                                     "DINING": (F(10, 6), F(16)), "KITCHEN": (F(10), F(16)), "LIVING ROOM": (F(16), F(10)), "FOYER": (F(5), F(6, 9)),
                                     "SITOUT": (F(10), F(5, 9)), "WORK AREA": (F(8), F(4))}),
    "D01": ("derived_hpd_ground_lowq.jpg", None),  # same as C04
    "C06": ("wmc_2bhk_bungalow.jpg", {"UTILITY": (F(14, 8), F(3)), "KITCHEN": (F(14), F(10)), "W/C": (F(4), F(3)), "BATH": (F(7), F(4)), "TOILET": (F(7), F(5)),
                                      "LIVING ROOM": (F(14), F(12, 8)), "DINING": (F(6, 9), F(9, 8)), "ENT. LOBBY": (F(7, 6), F(6)), "BED ROOM": (F(10), F(12)),
                                      "BED ROOM 2": (F(10), F(12))}),
    "C07": ("wmc_30x35_home_plan.jpg", None),  # no room sizes printed: overall size only
}
GT["D01"] = (GT["D01"][0], GT["C04"][1])
norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731


def score(cid, rooms_gt, reading):
    rows = []
    got = [(r.name, sorted([(r.width_m or 0) * 1000, (r.length_m or 0) * 1000])) for r in reading.rooms]
    used = set()
    for name, dims in rooms_gt.items():
        want = sorted(dims)
        i = next((k for k, (n, d) in enumerate(got) if k not in used and (norm(n) == norm(name) or norm(name).rstrip("2") == norm(n))
                  and (abs(d[0] - want[0]) < 400 or norm(n) == norm(name))), None)
        if i is None:
            rows.append({"drawing": cid, "room": name, "detected": "no", "gt_w_mm": round(want[0]), "gt_l_mm": round(want[1]), "w_mm": "", "l_mm": "",
                         "err_w_mm": "", "err_l_mm": "", "gt_area_m2": round(want[0] * want[1] / 1e6, 2), "area_m2": "", "area_err_m2": ""})
            continue
        used.add(i)
        d = got[i][1]
        rows.append({"drawing": cid, "room": name, "detected": "yes", "gt_w_mm": round(want[0]), "gt_l_mm": round(want[1]), "w_mm": round(d[0]), "l_mm": round(d[1]),
                     "err_w_mm": round(d[0] - want[0]), "err_l_mm": round(d[1] - want[1]), "gt_area_m2": round(want[0] * want[1] / 1e6, 2),
                     "area_m2": round(d[0] * d[1] / 1e6, 2), "area_err_m2": round((d[0] * d[1] - want[0] * want[1]) / 1e6, 2)})
    tp = len(used)
    p = tp / len(got) if got else 0
    r = tp / len(rooms_gt)
    f1 = 2 * p * r / (p + r) if tp else 0
    rows.append({"drawing": cid, "room": "SUMMARY", "detected": f"TP={tp} read={len(got)} gt={len(rooms_gt)} precision={p:.2f} recall={r:.2f} F1={f1:.2f} "
                 f"confidence={reading.confidence}", **{k: "" for k in ("gt_w_mm", "gt_l_mm", "w_mm", "l_mm", "err_w_mm", "err_l_mm", "gt_area_m2", "area_m2", "area_err_m2")}})
    return rows


if __name__ == "__main__":
    cfg = resolve()
    print("provider:", cfg.provider, cfg.vision_model or cfg.model)
    out, log = [], []
    for cid, (name, gt) in GT.items():
        data = (ROOT.parent / "testing" / "reference_plans" / "originals" / name).read_bytes()
        t0 = time.time()
        try:
            reading = read_drawing(data, "image/jpeg")
        except Exception as exc:  # noqa: BLE001 - record any live failure
            log.append({"id": cid, "ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}", "seconds": round(time.time() - t0, 1)})
            print(log[-1])
            continue
        entry = {"id": cid, "ok": True, "seconds": round(time.time() - t0, 1), "rooms_read": [(r.name, r.width_m, r.length_m) for r in reading.rooms],
                 "plot": reading.plot.model_dump(), "notes": reading.notes, "unreadable": reading.unreadable, "confidence": reading.confidence}
        log.append(entry)
        print(json.dumps(entry)[:600])
        if gt:
            out += score(cid, gt, reading)
    (ROOT.parent / "testing" / "results" / "live_vision_results.json").write_text(json.dumps({"provider": cfg.provider, "model": cfg.vision_model or cfg.model, "runs": log}, indent=2),
                                                                 encoding="utf-8")
    if out:
        path = ROOT.parent / "docs" / "reports" / "RECONSTRUCTION_METRICS.csv"
        with open(path, "a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(out[0]))
            w.writerows(out)
        for r in out:
            if r["room"] == "SUMMARY":
                print(r["drawing"], r["detected"])
