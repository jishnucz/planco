"""Phase 12 end-to-end regression against real server processes.

Starts the backend (uvicorn) on a temporary data directory, drives it over HTTP,
restarts it, and records PASS / FAIL / BLOCKED per scenario in
``phase12_results.json`` (next to this script) and on stdout.

    python scripts/phase12_regression.py [--examples ../examples]
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import ezdxf
import httpx

ROOT = Path(__file__).resolve().parents[1]
FT = 304.8
RESULTS: list[dict] = []


def record(test: str, status: str, detail: str) -> None:
    RESULTS.append({"test": test, "status": status, "detail": detail})
    print(f"[{status}] {test}: {detail}")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, data_dir: Path, env: dict | None = None):
        self.port = free_port()
        self.data_dir = data_dir
        self.env = {**os.environ, "KBP_DATA_DIR": str(data_dir), "KBP_SEED_DEMO": "0", **(env or {})}
        self.proc = None

    def __enter__(self):
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:build", "--factory", "--port", str(self.port)],
                                     cwd=ROOT, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                if httpx.get(f"{self.url}/api/health", timeout=1).status_code == 200:
                    return self
            except httpx.HTTPError:
                time.sleep(0.2)
        raise RuntimeError("server did not start")

    def __exit__(self, *exc):
        self.proc.terminate()
        self.proc.wait(timeout=20)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"


def client(srv: Server, token: str | None = None) -> httpx.Client:
    return httpx.Client(base_url=srv.url, timeout=120, headers={"Authorization": f"Bearer {token}"} if token else {})


def assistant_apply(c: httpx.Client, pid: str, message: str) -> tuple[dict, dict]:
    """Ask the assistant, then apply its validated operations exactly as the UI's Approve button does."""
    proj = c.get(f"/api/projects/{pid}").json()
    plan = c.post(f"/api/projects/{pid}/assistant", json={"message": message}).json()
    ops = [o["operation"] for o in plan["operations"] if o["ok"] and o["operation"]]
    if not ops:
        return plan, proj
    res = c.post(f"/api/projects/{pid}/ops", json={"ops": ops, "base_revision": proj["revision"], "strict": True, "source": "assistant"}).json()
    return plan, res


def rooms_by_name(p: dict) -> dict:
    return {r["name"]: r for f in p["analysis"]["derived"]["floors"] for r in f["rooms"]}


def dxf_check(c: httpx.Client, pid: str, saved: dict, tmp: Path, tag: str) -> list[str]:
    """Export DXF (metres), re-open it with ezdxf and compare geometry with the saved project."""
    art = c.post(f"/api/projects/{pid}/exports", json={"kind": "dxf", "units": "m"}).json()
    path = tmp / f"{tag}.dxf"
    path.write_bytes(c.get(f"/api/artifacts/{art['id']}/download").content)
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    problems = []
    if doc.header.get("$INSUNITS") != 6:
        problems.append("units are not metres")
    from shapely.geometry import Polygon
    areas = sorted(round(Polygon([(p[0], p[1]) for p in e.get_points("xy")]).area * 1e6) for e in msp.query('LWPOLYLINE[layer=="A-AREA"]'))
    expected = sorted(round(Polygon(r["clear_rings"][0][0]).area) for f in saved["analysis"]["derived"]["floors"][:1]
                      for r in f["rooms"] if r.get("clear_rings"))
    if len(areas) != len(expected) or any(abs(a - b) > 5 for a, b in zip(areas, expected)):
        problems.append("room areas in the DXF differ from the saved project")
    roads = saved["analysis"]["derived"]["site"]["roads"]
    road_texts = [t.dxf.text for t in msp.query('TEXT[layer=="L-ROAD"]')]
    for r in roads:
        if r.get("label") and r["label"] not in road_texts:
            problems.append(f"road label '{r['label']}' missing from the DXF")
    outer = saved["analysis"]["derived"]["floors"][0]["footprint_rings"]
    width_mm = max(p[0] for ring in outer for p in ring[0]) - min(p[0] for ring in outer for p in ring[0])
    if not any(abs(d.get_measurement() * 1000 - width_mm) < 1 for d in msp.query("DIMENSION")):
        problems.append("overall width dimension missing or wrong")
    pdf = c.post(f"/api/projects/{pid}/exports", json={"kind": "pdf"}).json()
    if not c.get(f"/api/artifacts/{pdf['id']}/download").content.startswith(b"%PDF"):
        problems.append("PDF not produced")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--examples", default=str(ROOT.parent / "examples"))
    args = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="kbp12-"))
    data = tmp / "data"
    with Server(data) as srv:
        anon = client(srv)
        token = anon.post("/api/auth/register", json={"email": "reg@example.com", "password": "regression-pass-1", "name": "Regression"}).json()["token"]
        c = client(srv, token)
        p = c.post("/api/projects", json={"demo": True}).json()
        pid = p["id"]

        # Test A
        plan, res = assistant_apply(c, pid, "Change the living room to 15 by 12 feet")
        liv = rooms_by_name(res).get("Living")
        ok = liv and abs(max(liv["clear_width"], liv["clear_depth"]) - 15 * FT) < 1 and abs(min(liv["clear_width"], liv["clear_depth"]) - 12 * FT) < 1
        errs = [i for i in res["analysis"]["issues"] if i["severity"] == "error"]
        probs = dxf_check(c, pid, res, tmp, "testA")
        record("A Change room dimensions", "PASS" if ok and not errs and not probs else "FAIL",
               f"Living clear {liv['clear_width']:.0f} x {liv['clear_depth']:.0f} mm, area {liv['clear_area'] / 1e6:.2f} m2; "
               f"geometry errors {len(errs)}; DXF check: {'ok' if not probs else probs}. Engine report: {plan['operations'][0]['message'][:160]}")

        # Test B
        plan, res = assistant_apply(c, pid, "Add a road along the eastern side and set its width to 12 feet.")
        east = [r for r in res["analysis"]["derived"]["site"]["roads"] if r["side"] == "E"]
        probs = dxf_check(c, pid, res, tmp, "testB")
        record("B Change the road", "PASS" if east and abs(east[0]["width"] - 12 * FT) < 1 and not probs else "FAIL",
               f"East road width {east[0]['width'] / 1000:.2f} m, label '{east[0]['label']}'; DXF/PDF check: {'ok' if not probs else probs}" if east else "no east road")
        saved_c = c.get(f"/api/projects/{pid}").json()

        # Test D (undo / redo via the server)
        u = c.post(f"/api/projects/{pid}/undo", json={"base_revision": saved_c["revision"]}).json()
        no_road = not [r for r in u["analysis"]["derived"]["site"]["roads"] if r["side"] == "E"]
        r_ = c.post(f"/api/projects/{pid}/redo", json={"base_revision": u["revision"]}).json()
        back = bool([r for r in r_["analysis"]["derived"]["site"]["roads"] if r["side"] == "E"]) and r_["model"]["building"] == saved_c["model"]["building"]
        record("D Undo and redo", "PASS" if no_road and back else "FAIL", f"after undo east road removed={no_road}; after redo model identical={back}")
        saved_c = r_

        # Test E (impossible edit)
        before = c.get(f"/api/projects/{pid}").json()
        plan = c.post(f"/api/projects/{pid}/assistant", json={"message": "Move the building 1 feet away from the southern boundary"}).json()
        after = c.get(f"/api/projects/{pid}").json()
        rejected = plan["operations"] and not plan["operations"][0]["ok"]
        record("E Impossible edit", "PASS" if rejected and after["model"] == before["model"] else "FAIL",
               f"rejected={bool(rejected)}; reason: {plan['operations'][0]['message'][:160] if plan['operations'] else '-'}; model unchanged={after['model'] == before['model']}")

        # Test H (quantities follow edits)
        q0 = {i["id"]: i["quantity"] for i in c.get(f"/api/projects/{pid}/quantities").json()["items"]}
        plan, res = assistant_apply(c, pid, "Make bedroom two 10 feet wide and 12 feet long")
        q1 = {i["id"]: i["quantity"] for i in c.get(f"/api/projects/{pid}/quantities").json()["items"]}
        changed = sorted(k for k in q1 if abs(q1[k] - q0.get(k, 0)) >= 0.01)
        carpet_ok = abs(q1["area-carpet"] - res["analysis"]["derived"]["totals"]["carpet"] / 1e6) < 0.01
        record("H Contractor quantities", "PASS" if plan["operations"][0]["ok"] and changed and carpet_ok else "FAIL",
               f"edit ok={plan['operations'][0]['ok']}; quantities changed: {', '.join(changed)}; carpet matches geometry={carpet_ok}")
        saved_c = c.get(f"/api/projects/{pid}").json()

        # Test J (existing drawing)
        ex = Path(args.examples) / "Drawing1.dxf"
        if ex.exists():
            original_hash = hashlib.sha256(ex.read_bytes()).hexdigest()
            imp = c.post(f"/api/projects/{pid}/references", json={"filename": "Drawing1.dxf", "content_base64": base64.b64encode(ex.read_bytes()).decode(),
                                                                  "units_to_mm": 1000}).json()
            ref = imp["model"]["references"][-1]
            under = c.get(f"/api/projects/{pid}/references/{ref['id']}/underlay").json()
            ed = c.post(f"/api/projects/{pid}/references/{ref['id']}/edit",
                        json={"edits": [{"type": "replace_text", "find": "SITE PLAN", "replace": "SITE PLAN (REVISED)"}]}).json()
            out = tmp / "drawing1_edited.dxf"
            out.write_bytes(c.get(f"/api/artifacts/{ed['id']}/download").content)
            texts = [t.dxf.text for t in ezdxf.readfile(out).modelspace().query("TEXT")]
            unchanged = hashlib.sha256(ex.read_bytes()).hexdigest() == original_hash
            ok = ed["meta"]["edits"][0]["entities_changed"] > 0 and any("SITE PLAN (REVISED)" in t for t in texts) and unchanged and ed["meta"]["original_unchanged"]
            record("J Existing drawing", "PASS" if ok else "FAIL",
                   f"imported {sum(imp['import']['entity_counts'].values())} entities ({imp['import']['entity_counts']}); underlay {len(under['lines'])} line segments, "
                   f"{len(under['texts'])} texts; edited copy changed {ed['meta']['edits'][0]['entities_changed']} text entities and re-opened with "
                   f"{ed['meta']['audit_errors']} audit errors; original file unchanged={unchanged}. Line work is NOT converted into editable rooms.")
            # remove the reference again so later tests see the plain project
            c.put(f"/api/projects/{pid}/references/{ref['id']}", json={"base_revision": imp["revision"], "remove": True})
            saved_c = c.get(f"/api/projects/{pid}").json()
        else:
            record("J Existing drawing", "BLOCKED", f"{ex} not found")

    # Test C / G: restart the backend on the same data and reopen
    with Server(data) as srv:
        c = client(srv, token)
        again = c.get(f"/api/projects/{pid}").json()
        same = again["model"] == saved_c["model"] and again["revision"] == saved_c["revision"]
        hist = again["history"]["can_undo"]
        record("C Save and reopen after backend restart", "PASS" if same and hist else "FAIL",
               f"model identical={same}; revision {again['revision']}; undo history available={hist}")
        probs = dxf_check(c, pid, again, tmp, "testG")
        record("G Export integrity after restart", "PASS" if not probs else "FAIL", "DXF re-opened: units, room areas, road labels and overall dimension match the saved project; PDF produced" if not probs else str(probs))

    # Test I: misconfigured AI provider
    with Server(data, {"KBP_AI_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": "sk-ant-invalid-for-testing"}) as srv:
        c = client(srv, token)
        before = c.get(f"/api/projects/{pid}").json()
        plan = c.post(f"/api/projects/{pid}/assistant", json={"message": "Make the kitchen 10 by 10 feet"}).json()
        after = c.get(f"/api/projects/{pid}").json()
        ok = plan.get("error") and "failed" in plan["reply"] and not plan["operations"] and after["model"] == before["model"]
        record("I AI service failure", "PASS" if ok else "FAIL", f"provider={plan['provider']}; reply: {plan['reply'][:140]}; model unchanged={after['model'] == before['model']}")

    out = Path(__file__).with_name("phase12_results.json")
    out.write_text(json.dumps(RESULTS, indent=2), encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if all(r["status"] == "PASS" for r in RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
