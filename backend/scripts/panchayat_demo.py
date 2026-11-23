"""End-to-end demo for a Grama Panchayat house, through the app's API, with the AI key in backend/.env.

    LIVE_AI=1 python scripts/panchayat_demo.py      (live AI; without LIVE_AI the offline assistant is used)

Writes panchayat_demo_results.json next to this script. All personal data is fictitious.
"""
from __future__ import annotations

import os

if os.environ.get("LIVE_AI") != "1":
    os.environ["KBP_AI_PROVIDER"] = "offline"

import base64  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import zipfile  # noqa: E402
from pathlib import Path  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
steps = []


def step(name, ok, detail):
    steps.append({"step": name, "ok": ok, "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + ": " + str(detail)[:300])


def ask(c, h, pid, text):
    t0 = time.time()
    a = c.post(f"/api/projects/{pid}/assistant", json={"message": text}, headers=h).json()
    return a, round(time.time() - t0, 1)


def main():
    from app.main import create_app
    from app.storage.db import Database
    td = Path(tempfile.mkdtemp())
    c = TestClient(create_app(Database(f"sqlite:///{(td / 't.db').as_posix()}", td / "files")))
    status = c.get("/api/ai/status").json()
    step("AI provider", True, f"{status['provider']} {status.get('model')}")
    tok = c.post("/api/auth/register", json={"email": "engineer@example.com", "password": "demo-pass-123", "name": "Er. Demo Engineer"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    c.put("/api/profile", json={"name": "Er. Demo Engineer", "role": "licensee", "licence_no": "DEMO/LIC/0001", "phone": "", "office_address": "", "company": ""}, headers=h)
    p = c.post("/api/projects", json={"name": "Panchayat demo house"}, headers=h).json()
    pid = p["id"]

    # 1. the AI agent turns a spoken-style request into designs
    say = "Plot is 40 by 60 feet, road on the south side, 5 metre road. Build a 3 bedroom house with 2 toilets and a sloping tiled roof."
    a, sec = ask(c, h, pid, say)
    live_ok = bool(a["alternatives"]) and not a.get("error")
    step("AI: request -> designs", live_ok, f"{a['provider']} in {sec}s; {len(a['alternatives'])} designs; reply: {a['reply'][:160]}")
    if not live_ok:  # this step only: continue with the offline assistant, clearly recorded
        live = os.environ.get("KBP_AI_PROVIDER", "auto")
        os.environ["KBP_AI_PROVIDER"] = "offline"
        a, sec = ask(c, h, pid, say)
        os.environ["KBP_AI_PROVIDER"] = live
        step("Offline assistant fallback (this step only)", bool(a["alternatives"]), f"{len(a['alternatives'])} designs")
    alt = a["alternatives"][0]
    cur = c.get(f"/api/projects/{pid}", headers=h).json()
    m = alt["model"]
    if a.get("roof_kind"):
        m["building"]["roof"]["kind"] = a["roof_kind"]
    cur = c.put(f"/api/projects/{pid}/model", json={"model": m, "base_revision": cur["revision"], "action": "design chosen"}, headers=h).json()
    step("Design chosen", True, f"{alt['label']}, roof {m['building']['roof']['kind']}, errors {alt['errors']}")

    # 2. title block details: a real Grama Panchayat from the list; other details fictitious
    lb = c.get("/api/jurisdictions/IN-KL/local-bodies").json()
    name = "Mala" if "Mala" in lb["districts"]["Thrissur"]["grama_panchayat"] else lb["districts"]["Thrissur"]["grama_panchayat"][0]
    m = cur["model"]
    m["plot"].update({"district": "Thrissur", "local_body_type": "panchayat", "local_body_name": name, "village": "Sample", "taluk": "Sample",
                      "survey_number": "000/0 (demo)", "block_number": "00", "thandaper_number": "0000"})
    m["project"].update({"applicant_name": "Demo Owner (fictitious)", "applicant_address": "Demo House\nSample Village\nThrissur - 000000"})
    cur = c.put(f"/api/projects/{pid}/model", json={"model": m, "base_revision": cur["revision"], "action": "title details"}, headers=h).json()
    step("Title details", "GRAMA PANCHAYATH" in cur["analysis"]["jurisdiction"]["title"], cur["analysis"]["jurisdiction"]["title"])
    route = cur["analysis"]["jurisdiction"]["route"]
    step("K-SMART route", route["key"] == "panchayat_low_risk", f"{route['label']} / {route['form']} / {route['why']}")

    # 3. services
    s = c.post(f"/api/projects/{pid}/services", json={"kinds": ["well", "septic_tank", "soak_pit", "rainwater_pit"], "base_revision": cur["revision"]}, headers=h).json()
    dist = s["analysis"]["derived"]["site"]["services"]["distances"]
    step("Well / septic / soak pit / rain pit placed", len(s["analysis"]["derived"]["site"]["services"]["items"]) == 4, dist)

    # 4. the AI agent edits the plan; the engine checks it; the user approves
    a, sec = ask(c, h, pid, "the kitchen is too small, make it bigger")
    ops = [o["operation"] for o in a["operations"] if o.get("ok") and o.get("operation")]
    if ops:
        r = c.post(f"/api/projects/{pid}/ops", json={"ops": ops, "base_revision": s["revision"], "source": "assistant"}, headers=h).json()
        step("AI: edit request -> checked operation -> applied", all(x["ok"] for x in r["results"]), f"{a['provider']} in {sec}s: {r['results'][0]['message'][:140]}")
    else:
        step("AI: edit request -> checked operation -> applied", False, f"{a['provider']} in {sec}s: {a['reply'][:200]}")

    # 5. the AI agent reads a plan image (CC BY-SA plan from the corpus)
    img = ROOT.parent / "testing" / "reference_plans" / "originals" / "wmc_2bhk_bungalow.jpg"
    if img.exists():
        t0 = time.time()
        r = c.post(f"/api/projects/{pid}/read-drawing", json={"filename": img.name, "content_base64": base64.b64encode(img.read_bytes()).decode()}, headers=h)
        sec = round(time.time() - t0, 1)
        if r.status_code == 200:
            rooms = r.json()["reading"]["rooms"]
            step("AI: plan image -> values for review", len(rooms) >= 8, f"{sec}s; {len(rooms)} rooms read, e.g. {[(x['name'], x['width_m'], x['length_m']) for x in rooms[:3]]}")
        else:
            step("AI: plan image -> values for review", False, f"HTTP {r.status_code} in {sec}s: {r.json().get('detail', '')[:200]}")

    # 6. K-SMART file set
    art = c.post(f"/api/projects/{pid}/exports", json={"kind": "package", "paper": "A3"}, headers=h).json()
    data = c.get(f"/api/artifacts/{art['id']}/download", headers=h).content
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    checklist = z.read("CHECKLIST.txt").decode("utf-8")
    details = z.read("application_details.txt").decode("utf-8")
    step("K-SMART ZIP contents", any(n.endswith("_A3.pdf") for n in names) and any(n.endswith(".dxf") for n in names), names)
    step("Checklist uses the official Panchayat low-risk list", "Appendix A1A" in checklist and "possession certificate" in checklist, checklist.split("3. K-SMART ROUTE")[1][:300])
    step("Application values (A1A order)", f"{name} GRAMA PANCHAYATH" in details and "DEMO/LIC/0001" in details, details.splitlines()[1])
    import pypdfium2
    pdf_name = next(n for n in names if n.endswith(".pdf"))
    doc = pypdfium2.PdfDocument(z.read(pdf_name))
    sheet = doc[0].get_textpage().get_text_range()
    step("Sheet: title, signatures, draft note", name.upper() in sheet and "DEMO/LIC/0001" in sheet and "DRAFT" in sheet, f"{len(doc)} pages")
    return steps


if __name__ == "__main__":
    out = main()
    (ROOT.parent / "testing" / "results" / "panchayat_demo_results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"{sum(s['ok'] for s in out)}/{len(out)} steps passed")
