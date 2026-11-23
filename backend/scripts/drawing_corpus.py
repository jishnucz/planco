"""Real-drawing test run: manifest, ingestion through the app's API, reconstruction metrics.

The corpus lives in testing/reference_plans/originals/ (git-ignored; third-party drawings are used locally for testing only).
Writes ../DRAWING_CORPUS_MANIFEST.csv and ../RECONSTRUCTION_METRICS.csv and prints the ingestion matrix.

    python scripts/drawing_corpus.py
"""
from __future__ import annotations

import os

# deterministic and free by default: the offline assistant; set LIVE_AI=1 to use the key in backend/.env
if os.environ.get("LIVE_AI") != "1":
    os.environ["KBP_AI_PROVIDER"] = "offline"

import base64
import csv
import hashlib
import io
import json
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT.parent / "testing" / "reference_plans" / "originals"
OUT = ROOT.parent / "docs" / "reports"
FT, IN = 304.8, 25.4

# id, file, source URL, licence / reuse, kind, notes on known dimensions
SOURCES = [
    ("C01", "jscad_floorplan.dxf", "https://raw.githubusercontent.com/jscad/sample-files/master/dxf/dxf-parser/floorplan.dxf",
     "MIT (sample-files README: imported from bjnortier/dxf)", "CAD floor plan (US house), DXF 2004", "17 labelled rooms with printed sizes; 63 DIMENSION entities; header says mm, drawing is in inches"),
    ("C02", "jscad_dimensions.dxf", "https://raw.githubusercontent.com/jscad/sample-files/master/dxf/dxf-parser/dimensions.dxf",
     "MIT", "DXF test file (lines + dimensions, not a building)", "2 DIMENSION entities; no rooms (negative case)"),
    ("C03", "sdma_tribal_housing.pdf", "https://sdma.kerala.gov.in/wp-content/uploads/2020/11/TribalHousingIllustrations.pdf",
     "Kerala SDMA / NIT Calicut / UNDP publication; reuse terms not stated (local test use only)", "PDF, 25 pages, Kerala flood-resilient tribal housing designs",
     "p.22 'Flood resilient Basic unit I': ground floor 18.82 x 10.51 (ft), Drawing 8.87 x 6, Kitchen 4.67 x 3.00, W/C 4 x 6, Sitout 3.94 x 6.00; first floor Hall 18.32 x 10; plan text is raster"),
    ("C04", "hpd_35x40_ground.jpg", "https://admin.houseplansdaily.com/uploads/images/202212/image_750x_639ac57a5672c.jpg",
     "All rights reserved (houseplansdaily.com); local test use only", "JPEG floor plan, irregular plot, Kerala-style east-facing house",
     "10 rooms with sizes (see GROUND_TRUTH.md); plot 44'6\" top, 59'9\" right, steps 21'/18'; built-up 1032 sq ft"),
    ("C05", "hpd_35x40_first.jpg", "https://admin.houseplansdaily.com/uploads/images/202212/image_750x_639ac83ae99a3.jpg",
     "All rights reserved; local test use only", "JPEG first floor plan of C04", "8 rooms with sizes; built-up 767 sq ft"),
    ("C06", "wmc_2bhk_bungalow.jpg", "https://commons.wikimedia.org/wiki/File:2_bhk_Bungalow_floor_plan.jpg",
     "CC BY-SA 4.0, Jithurad4539 (Wikimedia Commons)", "JPEG coloured 2BHK plan (India)", "10 rooms with sizes, e.g. Living 14'0\"x12'8\", Kitchen 14'0\"x10'0\""),
    ("C07", "wmc_30x35_home_plan.jpg", "https://commons.wikimedia.org/wiki/File:30BY35_home_plan_by_ER._AYUSH_TOMAR_9997233546.jpg",
     "CC0 1.0, Erayushtomar (Wikimedia Commons)", "JPEG CAD-style line plan (India), 35' x 30'", "overall 35' x 30'; chains 9', 3'10\", 2'3\", 10' / 12', 6', 9'4\"; labels PARKING, HALL, R1-R3, B, KIT"),
    ("C08", "khd_30x40_single.jpg", "https://www.keralahousedesigns.com/2017/05/30x40-single-floor-kerala-home.html",
     "All rights reserved; local test use only", "JPEG 3D rendering (not a plan)", "negative case: no plan drawn"),
    ("C09", "h99_30x40_plan.jpg", "https://www.99homeplans.com/p/ground-floor-house-plans-30x40-1310-sq-ft-homes/",
     "All rights reserved; local test use only", "JPEG 3D rendering (labelled as a plan on the site)", "negative case: no plan drawn"),
    ("C10", "h99_30x40_plan2.jpg", "https://www.99homeplans.com/p/ground-floor-house-plans-30x40-1310-sq-ft-homes/",
     "All rights reserved; local test use only", "JPEG (second image of C09)", "content to be checked"),
    ("D01", "derived_hpd_ground_lowq.jpg", "derived from C04 (downscaled 50 %, JPEG quality 20, rotated 1.5 degrees)", "as C04", "low-quality scan simulation", "as C04"),
    ("D02", "derived_wmc30x35_scan.pdf", "derived from C07 (raster image saved as a PDF page)", "CC0 as C07", "scanned PDF simulation (no text layer)", "as C07"),
]
FAILED = [
    ("F01", "https://mohua.gov.in/upload/uploadfiles/files/6csmc20-Kerala.pdf", "HTTP page '404 Page not found' (link no longer valid)"),
    ("F02", "https://cbri.res.in/wp-content/uploads/2020/11/pahal.pdf", "TLS certificate not trusted; not downloaded (verification was not bypassed)"),
    ("F03", "https://upload.wikimedia.org/.../Bolduc_House_Floor_Plan--Ste_Genevieve_MO.svg", "Wikimedia error page returned (request refused)"),
]

# ground truth for C01 read from the drawing's own room labels and size texts (feet-inches, clear sizes)
GT_C01 = {"MASTER BEDROOM": (13 + 8 / 12, 14), "MSTR. BATH": (7, 5 + 7 / 12), "TOIL.": (5, 5 + 7 / 12), "BATH": (5, 8 + 1 / 12),
          "W.I.C. (master)": (7, 5 + 11 / 12), "W.I.C. (hall)": (8 + 1 / 12, 3 + 4 / 12), "HALL": (16 + 3 / 12, 3 + 4 / 12),
          "BEDROOM 2": (13 + 6 / 12, 11), "BEDROOM 3": (11 + 6 / 12, 13), "GREAT ROOM": (17, 17 + 8 / 12), "DINING ROOM": (13 + 4 / 12, 12 + 8 / 12),
          "KITCHEN": (10 + 11 / 12, 12), "ENTRY": (7 + 6 / 12, 7), "Pantry": (4 + 4 / 12, 6 + 8 / 12), "UTIL.": (5 + 3 / 12, 6 + 8 / 12),
          "COVERED PORCH": (7 + 2 / 12, 4 + 4 / 12), "DECK": (14 + 4 / 12, 8 + 1 / 12), "2 CAR GARAGE": (21 + 2 / 12, 20 + 10 / 12)}
ALIASES = {"MASTER BEDROOM": ["MASTER BEDROOM"], "DECK": ["DECK COVERED", "DECK"], "W.I.C. (master)": ["W.I.C."]}


def make_derived():
    from PIL import Image
    src = CORPUS / "hpd_35x40_ground.jpg"
    if src.exists():
        im = Image.open(src).convert("RGB")
        im = im.resize((im.width // 2, im.height // 2)).rotate(1.5, expand=True, fillcolor="white")
        im.save(CORPUS / "derived_hpd_ground_lowq.jpg", quality=20)
    src = CORPUS / "wmc_30x35_home_plan.jpg"
    if src.exists():
        Image.open(src).convert("RGB").save(CORPUS / "derived_wmc30x35_scan.pdf", "PDF", resolution=150)


def manifest():
    rows = []
    for cid, name, url, lic, kind, known in SOURCES:
        f = CORPUS / name
        status, sha, size, pages = "missing", "", "", ""
        if f.exists():
            data = f.read_bytes()
            sha, size, status = hashlib.sha256(data).hexdigest(), len(data), "acquired" if cid.startswith("C") else "derived"
            if name.endswith(".pdf"):
                import pypdfium2
                pages = len(pypdfium2.PdfDocument(str(f)))
            elif name.endswith((".jpg", ".png")):
                pages = 1
        rows.append({"id": cid, "file": name, "source": url, "acquired": "2026-10-24", "sha256": sha, "bytes": size,
                     "format": name.rsplit(".", 1)[-1].upper(), "pages": pages, "kind": kind, "known_dimensions": known,
                     "licence_or_reuse": lic, "status": status})
    for fid, url, why in FAILED:
        rows.append({"id": fid, "file": "", "source": url, "acquired": "2026-10-24", "sha256": "", "bytes": "", "format": "", "pages": "",
                     "kind": "", "known_dimensions": "", "licence_or_reuse": "", "status": f"failed: {why}"})
    with open(OUT / "DRAWING_CORPUS_MANIFEST.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return rows


def ingest():
    from app.main import create_app
    from app.storage.db import Database
    td = Path(tempfile.mkdtemp())
    c = TestClient(create_app(Database(f"sqlite:///{(td / 't.db').as_posix()}", td / "files")))
    h = {"Authorization": "Bearer " + c.post("/api/auth/register", json={"email": "corpus@example.com", "password": "corpus-pass-1", "name": "C"}).json()["token"]}
    results, metrics = [], []
    for cid, name, *_ in SOURCES:
        f = CORPUS / name
        if not f.exists():
            continue
        p = c.post("/api/projects", json={"name": cid}, headers=h).json()
        b64 = base64.b64encode(f.read_bytes()).decode()
        row = {"id": cid, "file": name}
        if name.endswith(".dxf"):
            r = c.post(f"/api/projects/{p['id']}/references", json={"filename": name, "content_base64": b64}, headers=h)
            row["upload"] = r.status_code
            imp = r.json().get("import", {})
            row["units"] = f"{imp.get('units_to_mm')} mm/unit; {imp.get('units_note', '')[:120]}"
            proj = r.json()
            ref = proj["model"]["references"][0]["id"]
            u = c.get(f"/api/projects/{p['id']}/references/{ref}/underlay", headers=h).json()
            row["underlay"] = f"{len(u['lines'])} line segments, {len(u['texts'])} texts; '%%u' left in text: {any('%%' in t['text'] for t in u['texts'])}"
            rr = c.post(f"/api/projects/{p['id']}/references/{ref}/rooms", json={"base_revision": proj["revision"], "apply": True}, headers=h).json()
            row["reconstruction"] = f"{len(rr['report']['rooms'])} rooms" + (" applied as editable rooms" if rr.get("applied") else " (none applied)")
            if rr.get("applied"):
                from app.geometry.derive import derive_model
                from app.geometry.validate import validate_model
                from app.model.schema import BuildingModel
                m = BuildingModel.model_validate(rr["model"])
                iss = validate_model(m, derive_model(m))
                row["validation"] = {k: sum(1 for i in iss if i["code"] == k) for k in sorted({i["code"] for i in iss if i["severity"] == "error"})}
                for kind in ("pdf", "dxf"):
                    e = c.post(f"/api/projects/{p['id']}/exports", json={"kind": kind, "units": "m" if kind == "dxf" else None}, headers=h)
                    row[f"export_{kind}"] = e.status_code
                if cid == "C01":
                    metrics += c01_metrics(rr["report"])
        else:
            r = c.post(f"/api/projects/{p['id']}/read-drawing", json={"filename": name, "content_base64": b64}, headers=h)
            row["upload"] = r.status_code
            row["reconstruction"] = "vision reading: " + (r.json().get("detail", "") if r.status_code != 200 else "returned values for review")[:140]
        results.append(row)
    return results, metrics


def c01_metrics(rep):
    rows, used = [], set()
    rooms = rep["rooms"]
    for gt, (a, b) in GT_C01.items():
        names = ALIASES.get(gt, [gt])
        match = next((i for i, r in enumerate(rooms) if i not in used and any(n.lower() == r["name"].lower() for n in names)), None)
        want = sorted([a * FT, b * FT])
        if match is None:
            merged = next((r["name"] for r in rooms if gt.split(" (")[0].lower() in [n.lower() for n in r.get("names", [])]), None)
            rows.append({"drawing": "C01", "room": gt, "detected": "merged into " + merged if merged else "no", "gt_w_mm": round(want[0]),
                         "gt_l_mm": round(want[1]), "w_mm": "", "l_mm": "", "err_w_mm": "", "err_l_mm": "", "gt_area_m2": round(want[0] * want[1] / 1e6, 2),
                         "area_m2": "", "area_err_m2": ""})
            continue
        used.add(match)
        r = rooms[match]
        got = r["clear_mm"]
        rows.append({"drawing": "C01", "room": gt, "detected": "yes", "gt_w_mm": round(want[0]), "gt_l_mm": round(want[1]), "w_mm": got[0], "l_mm": got[1],
                     "err_w_mm": round(got[0] - want[0]), "err_l_mm": round(got[1] - want[1]), "gt_area_m2": round(want[0] * want[1] / 1e6, 2),
                     "area_m2": r["area_m2"], "area_err_m2": round(r["area_m2"] - want[0] * want[1] / 1e6, 2)})
    extra = [r["name"] or "(no name)" for i, r in enumerate(rooms) if i not in used]
    tp = sum(1 for x in rows if x["detected"] == "yes")
    precision = tp / len(rooms) if rooms else 0
    recall = tp / len(GT_C01)
    f1 = 2 * precision * recall / (precision + recall) if tp else 0
    rows.append({"drawing": "C01", "room": "SUMMARY", "detected": f"TP={tp} detected={len(rooms)} gt={len(GT_C01)} precision={precision:.2f} "
                 f"recall={recall:.2f} F1={f1:.2f}; other detected spaces: {', '.join(extra)}",
                 **{k: "" for k in ("gt_w_mm", "gt_l_mm", "w_mm", "l_mm", "err_w_mm", "err_l_mm", "gt_area_m2", "area_m2", "area_err_m2")}})
    return rows


if __name__ == "__main__":
    make_derived()
    man = manifest()
    res, met = ingest()
    if met:
        with open(OUT / "RECONSTRUCTION_METRICS.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(met[0]))
            w.writeheader()
            w.writerows(met)
    (ROOT.parent / "testing" / "results" / "drawing_corpus_results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    for r in res:
        print(json.dumps(r))
    for m in met:
        print(m["room"], m["detected"], m["err_w_mm"], m["err_l_mm"])
