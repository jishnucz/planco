"""Typical Kerala house briefs driven end-to-end through a running server over HTTP.

Each brief is typed the way an owner or contractor would say it; the script signs up a fresh
user, asks the assistant, picks the first design, applies follow-up chat edits, and downloads
the PDF, DXF and K-SMART package. Results go to ``kerala_briefs_results.json`` and stdout.

    python scripts/kerala_briefs.py [--url http://127.0.0.1:8000]
"""
from __future__ import annotations

import os

# deterministic and free by default: the offline assistant; set LIVE_AI=1 to use the key in backend/.env
if os.environ.get("LIVE_AI") != "1":
    os.environ["KBP_AI_PROVIDER"] = "offline"

import argparse
import io
import json
import secrets
import tempfile
import zipfile
from pathlib import Path

import ezdxf
import httpx

# Plot sizes and room counts are the common ones in Kerala listings (3-10 cent plots, 2-4 BHK).
BRIEFS = [
    {"name": "2BHK on 3.5 cents",
     "say": "build a 2 bedroom house with 2 toilets on a 30 by 50 feet plot, road on the south 5 m wide",
     # if it does not fit with the assumed setbacks, the contractor gives the actual ones (values typed by the user, not verified rules)
     "setbacks": "front setback 1.8 m, rear setback 1 m, left setback 1 m, right setback 0.6 m",
     "edits": ["the kitchen has less space", "add a work area next to the kitchen"]},
    {"name": "3BHK on 5 cents",
     "say": "3 bedroom house with 3 attached toilets, plot 40 by 55 feet, road on the west 6 m wide",
     "edits": ["make bedroom 1 12 by 12 feet", "change the road width to 8 m"]},
    {"name": "3BHK on 10 cents",
     "say": "build a house with 3 bedrooms and 2 toilets, plot is 66 by 66 feet with road on the north 4 m wide",
     "edits": ["increase the living room by 2 feet", "undo the last change"]},
    {"name": "4BHK two storey on 8 cents",
     "say": "4 bedroom two storey house with 4 toilets, plot 50 by 70 feet, road on the east 6 m",
     "edits": ["kitchen is too small"]},
]


def run(url: str) -> list[dict]:
    c = httpx.Client(base_url=url, timeout=180)
    out: list[dict] = []
    email = f"briefs-{secrets.token_hex(4)}@example.com"
    r = c.post("/api/auth/register", json={"email": email, "password": "brief-pass-123", "name": "Brief tester"})
    r.raise_for_status()
    r = c.post("/api/auth/login", json={"email": email, "password": "brief-pass-123"})
    r.raise_for_status()
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert c.get("/api/auth/me", headers=h).json()["email"] == email
    print(f"signup + login OK ({email})")
    for b in BRIEFS:
        rec: dict = {"brief": b["name"], "said": b["say"], "steps": []}
        p = c.post("/api/projects", json={"name": b["name"]}, headers=h).json()
        pid = p["id"]
        a = c.post(f"/api/projects/{pid}/assistant", json={"message": b["say"]}, headers=h).json()
        rec["reply"] = a["reply"]
        alts = a["alternatives"]
        if not alts and b.get("setbacks") and a.get("proposed_plot"):
            cur = c.get(f"/api/projects/{pid}", headers=h).json()
            m = cur["model"]
            m["plot"] = a["proposed_plot"]
            m["requirements"].update(a.get("requirement_updates") or {})
            c.put(f"/api/projects/{pid}/model", json={"model": m, "base_revision": cur["revision"], "action": "site"}, headers=h)
            rec["first_reply"] = a["reply"]
            a = c.post(f"/api/projects/{pid}/assistant", json={"message": b["setbacks"]}, headers=h).json()
            rec["followup"] = b["setbacks"]
            rec["reply"] = a["reply"]
            alts = a["alternatives"]
        rec["designs_offered"] = len(alts)
        if not alts:
            rec["status"] = "FAIL"
            rec["detail"] = "no designs offered: " + " | ".join(a.get("questions", []) + a.get("conflicts", []))
            out.append(rec)
            print(f"[FAIL] {b['name']}: {rec['detail']}")
            continue
        best = alts[0]
        rec["design"] = {"label": best["label"], "errors": best["errors"], "warnings": best["warnings"]}
        cur = c.get(f"/api/projects/{pid}", headers=h).json()
        cur = c.put(f"/api/projects/{pid}/model", json={"model": best["model"], "base_revision": cur["revision"], "action": "design chosen"},
                    headers=h).json()
        for say in b["edits"]:
            r = c.post(f"/api/projects/{pid}/assistant", json={"message": say}, headers=h).json()
            step = {"said": say, "reply": r["reply"][:200]}
            ops = [o["operation"] for o in r["operations"] if o.get("ok") and o.get("operation")]
            if r.get("history_action"):
                path = {"undo": "undo", "redo": "redo", "restore_previous_version": "restore-previous"}[r["history_action"]]
                rev = c.get(f"/api/projects/{pid}", headers=h).json()["revision"]
                res = c.post(f"/api/projects/{pid}/{path}", json={"base_revision": rev}, headers=h)
                step["applied"] = res.status_code == 200
            elif ops:
                cur = c.get(f"/api/projects/{pid}", headers=h).json()
                res = c.post(f"/api/projects/{pid}/ops", json={"ops": ops, "base_revision": cur["revision"], "source": "assistant"},
                             headers=h).json()
                step["applied"] = all(x["ok"] for x in res["results"])
                step["messages"] = [x["message"] for x in res["results"]]
            elif r.get("site_updates"):
                cur = c.get(f"/api/projects/{pid}", headers=h).json()
                m = cur["model"]
                m["plot"] = r["proposed_plot"]
                c.put(f"/api/projects/{pid}/model", json={"model": m, "base_revision": cur["revision"], "action": "site"}, headers=h)
                step["applied"] = True
            else:
                step["applied"] = False
            rec["steps"].append(step)
        cur = c.get(f"/api/projects/{pid}", headers=h).json()
        tot = cur["analysis"]["derived"]["totals"]
        rec["built_up_sqm"] = round(tot["builtup"] / 1e6, 1)
        rec["errors_now"] = sum(1 for i in cur["analysis"]["issues"] if i["severity"] == "error")
        files = {}
        with tempfile.TemporaryDirectory() as td:
            for kind in ("pdf", "dxf", "package"):
                art = c.post(f"/api/projects/{pid}/exports", json={"kind": kind, "units": "m" if kind == "dxf" else None}, headers=h)
                if art.status_code != 200:
                    files[kind] = f"HTTP {art.status_code}: {art.text[:120]}"
                    continue
                data = c.get(f"/api/artifacts/{art.json()['id']}/download", headers=h).content
                if kind == "pdf":
                    files[kind] = f"{len(data)} bytes, starts %PDF: {data[:4] == b'%PDF'}"
                elif kind == "dxf":
                    fp = Path(td) / "x.dxf"
                    fp.write_bytes(data)
                    doc = ezdxf.readfile(fp)
                    files[kind] = f"{doc.dxfversion}, layouts {[lay.name for lay in doc.layouts]}, elevation entities {len(doc.modelspace().query('*[layer==\"A-ELEV\"]'))}"
                else:
                    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
                    files[kind] = names
        rec["files"] = files
        ok_edits = sum(1 for s in rec["steps"] if s["applied"])
        rec["status"] = "PASS" if ok_edits == len(b["edits"]) and all(not isinstance(v, str) or not v.startswith("HTTP") for v in files.values()) else "PARTIAL"
        out.append(rec)
        print(f"[{rec['status']}] {b['name']}: {best['label']}, {len(alts)} designs, edits {ok_edits}/{len(b['edits'])}, "
              f"errors now {rec['errors_now']}")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    res = run(ap.parse_args().url)
    (Path(__file__).with_name("kerala_briefs_results.json")).write_text(json.dumps(res, indent=2), encoding="utf-8")
