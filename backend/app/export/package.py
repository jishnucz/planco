"""Permit package: one ZIP with the drawings and a checklist for the applicant/engineer.

The package organises what this tool can produce and lists what must come from
the owner, the engineer and the local body. Requirements are from the
jurisdiction pack and are marked unverified; nothing is submitted anywhere.
"""
from __future__ import annotations

import datetime as dt
import tempfile
import zipfile
from pathlib import Path

from app.export.dxf_export import dwg_available, export_dwg, export_dxf
from app.export.pdf_export import export_pdf
from app.geometry.derive import derive_model
from app.geometry.validate import validate_model
from app.jurisdictions import drawing_title, get_pack
from app.model.schema import BuildingModel
from app.quantities import compute_quantities, quantities_csv
from app.rules.completeness import check_completeness


def submission_route(model: BuildingModel, derived: dict) -> dict:
    """Which K-SMART route applies (from the pack's official checklists) and why."""
    from app.rules.engine import building_height_m
    sub = (get_pack(model.plot.jurisdiction) or get_pack("IN-KL")).submission
    routes, lr = sub.get("routes", {}), sub.get("low_risk", {})
    if not routes:
        return {}
    h, area = building_height_m(model), derived["totals"]["builtup"] / 1e6
    storeys = sum(1 for f in model.building.floors if f.level >= 0)
    low = model.building.occupancy_group == "A1" and area < lr.get("max_builtup_m2", 0) and storeys <= lr.get("max_floors", 0)
    lbt = model.plot.local_body_type
    urban = lbt in ("municipality", "corporation")
    key = (("municipality_low_risk" if low and "municipality_low_risk" in routes else "municipality") if urban
           else ("panchayat_low_risk" if low else "panchayat"))
    why = (f"built-up {area:.0f} m² on {storeys} storey(s) is {'within' if low else 'over'} the low-risk limit "
           f"(less than {lr.get('max_builtup_m2'):.0f} m², up to {lr.get('max_floors')} storeys; height {h:.1f} m, no height limit since 29 Oct 2025)")
    return {"key": key, **routes[key], "why": why if key != "municipality" else "plot is in a municipality / corporation; " + why,
            "local_body_known": lbt in ("panchayat", "municipality", "corporation"), "low_risk_source": lr.get("source", ""),
            "after_permit": sub.get("after_permit", [])}


def _details(model: BuildingModel, derived: dict) -> str:
    """Values for the application form, in the order of Appendix A1A / A1 (K-SMART). Blank lines are for the owner / engineer."""
    from app.rules.engine import building_height_m
    p, pr, t = model.plot, model.project, derived["totals"]
    pack = get_pack(p.jurisdiction)
    lb = pack.local_body(p.local_body_type) if pack else None
    route = submission_route(model, derived)
    from app.estimate import inr, panchayat_estimate
    est = panchayat_estimate(model, derived)
    fill = "(fill in)"
    sb = derived["plot"].get("setbacks_measured", {}).get("relative", {})
    stairs = sum(1 for f in model.building.floors[:1] for r in f.rooms if r.type.value == "staircase")
    lines = [f"APPLICATION VALUES - {route.get('form', 'application form')} ({route.get('label', '')})",
             f"Local body: {p.local_body_name or fill} {lb.title_suffix if lb else ''}", "",
             f"1. Name (capital letters): {pr.applicant_name.upper() or fill}",
             f"2. Address of the owner: {pr.applicant_address.replace(chr(10), ', ') or fill}",
             f"3. Nature of construction: {'New construction' if 'PROPOSED' in pr.proposal.upper() else pr.proposal}",
             "4. Details of plot",
             f"   (i) Revenue village: {p.village or fill}",
             f"   (ii) Survey / Re-survey no.: {p.survey_number or fill}   Block no.: {p.block_number or '-'}   Thandaper no.: {p.thandaper_number or '-'}",
             f"   (iv) Taluk: {p.taluk or fill}   (v) District: {p.district or fill}",
             f"   (vi) Extent: {derived['plot']['area'] / 1e6:.2f} m² ({derived['plot']['area'] / 1e6 / 40.4686:.2f} cents) - from the drawn plot",
             f"   (vii) Nature of ownership / (viii) deed no. and date / (ix) registrar's office / (x) ward no.: {fill}",
             f"   (xi) Nearest building no.: {p.nearest_building_no or fill}   (xii) Nearest electric post no.: {p.electric_post_no or fill}",
             f"6. Usage of surrounding plots (N/E/S/W): " + (", ".join(f"{k}: {v}" for k, v in p.neighbours.items()) or fill),
             "8. Details of proposed building",
             f"   Occupancy: {model.building.occupancy_group} ({model.building.use}); height of the building (estimated): {building_height_m(model):.2f} m",
             "   Floor | use | built-up m² | parking inside m² | floor area m²"]
    for f, fd in zip(model.building.floors, derived["floors"]):
        a = fd["areas"]["total_builtup"] / 1e6
        lines.append(f"   {f.name} | residential | {a:.2f} | 0 | {fd['areas']['total_builtup'] / 1e6:.2f}")
    lines += [f"   (iii) Total built-up area: {t['builtup'] / 1e6:.2f} m²   (iv) Total covered area: {t['ground_coverage'] / 1e6:.2f} m²",
              f"   (vi) Total floor area: {t['builtup'] / 1e6:.2f} m²   (vii) Estimated cost of construction: "
              + (f"Rs {inr(est['cost'])} ({inr(est['builtup_sqft'])} sq ft x Rs {inr(est['rate_sqft'])}; see estimate_abstract.pdf)" if est["cost"] else fill),
              "9. Plot verification (provided by this design; required values to be confirmed by the engineer)",
              f"   Access width to the plot: {p.road_width_m or fill} m   Coverage: {(t['coverage_ratio'] or 0) * 100:.1f} %   FSI: "
              + (f"{t['far']:.2f}" if t.get("far") is not None else fill),
              "10. Building verification (provided)",
              "   Set backs (m): " + ", ".join(f"{k} {v / 1000:.2f}" for k, v in sb.items()) if sb else "   Set backs: (enter the plot)",
              f"   No. of staircases: {stairs}   Parking: {fill}   Rainwater storage capacity (litres): {fill}",
              f"12. Type of land as per BTR / Data Bank: {fill}",
              f"14. Fees paid (amount, receipt no. and date): {fill}"
              + (f"   [expected: permit fee Rs {inr(est['permit_fee']['amount'])} + application fee Rs {inr(est['permit_fee']['application_fee'])} ({est['permit_fee']['source']})]" if est["permit_fee"]["applies"] else ""),
              "16. NOCs obtained: " + fill,
              "17. Declaration: signed by the owner on K-SMART",
              f"18-19. Certificates by the empanelled licensee: {pr.designer_name or fill}, Reg. No. {pr.designer_registration or fill}"]
    return "\n".join(lines)


def build_package(model: BuildingModel, out: Path, revision: int, paper: str = "A3", cad_version: str = "R2000") -> dict:
    derived = derive_model(model)
    pack = get_pack(model.plot.jurisdiction) or get_pack("IN-KL")
    issues = validate_model(model, derived)
    errors = [i for i in issues if i["severity"] == "error"]
    comp = check_completeness(model)
    files: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        stem = "".join(ch if ch.isalnum() else "_" for ch in model.project.name)[:40] or "project"
        pdf_info = export_pdf(model, t / "drawings.pdf", paper)  # may move up a sheet size to keep 1:100
        (t / "drawings.pdf").rename(t / f"{stem}_drawings_{pdf_info['sheet']}.pdf")
        export_dxf(model, t / f"{stem}_drawings_metres.dxf", "m", cad_version, paper)
        if dwg_available():
            export_dwg(model, t / f"{stem}_drawings.dwg", "m")
        from app.export.ifc_export import export_ifc
        export_ifc(model, t / f"{stem}_model.ifc")
        (t / f"{stem}_quantities_preliminary.csv").write_text(quantities_csv(compute_quantities(model, derived)), encoding="utf-8")
        (t / "application_details.txt").write_text(_details(model, derived) + "\n", encoding="utf-8")
        if model.building.estimate.plinth_rate_sqft:
            from app.estimate import export_estimate_pdf
            export_estimate_pdf(model, derived, t / "estimate_abstract.pdf")
        sub = pack.submission
        lines = [
            f"PERMIT PACKAGE CHECKLIST - {model.project.name} (revision {revision}, {dt.date.today().isoformat()})",
            "",
            "STATUS: PRELIMINARY. These files help prepare an application; they are not a submission.",
            f"Portal: {sub.get('portal') or 'not configured'} {sub.get('url') or ''} (requirements NOT verified by this tool)",
            "",
            "1. PREPARED BY THIS TOOL (check every sheet before use)",
            f"   [x] Drawings PDF: {pdf_info['sheet']} sheet with front elevation, Section A-A, plans at 1:100 or larger, site plan, area and joinery tables"
            + (f" ({pdf_info['note']})" if pdf_info.get("note") else ""),
            "   [x] Drawings DXF (metres, AutoCAD 2000 format - opens in AutoCAD 2007 and later) for the engineer's CAD software",
            f"   [{'x' if dwg_available() else ' '}] Drawings DWG {'' if dwg_available() else '- not produced: ODA File Converter is not installed on the server'}",
            "   [x] application_details.txt - values to copy into the application form",
            ("   [x] estimate_abstract.pdf - plinth-area estimate (cost of construction, stage abstract, fee and cess) for the engineer to sign"
             if model.building.estimate.plinth_rate_sqft else "   [ ] Estimate of cost: pick a rate per sq ft in the app to add estimate_abstract.pdf"),
            "   [x] IFC model (open BIM: walls, doors, windows, slabs, rooms, stairs, roof, water tank) for BIM software such as Bonsai / BlenderBIM or That Open",
            "   [x] Preliminary quantities (CSV) - for your own planning, not for the permit",
            "",
            "2. TO BE DONE BY THE ENGINEER / LICENSEE",
            f"   [ ] Fix {len(errors)} drawing error(s) shown in the app" if errors else "   [x] No geometry errors in the drawing",
            "   [ ] Check setbacks, coverage, FAR and other rules against the official building rules (the tool's rule values are drafts)",
            "   [ ] Confirm the heights on the elevation and section (plinth, floor, slab and parapet are assumed values)",
            "   [ ] Service plan: add well / septic tank / soak pit / rainwater pit in the app (shown on the site plan); add plumbing lines in CAD",
            "   [ ] Key map and location sketch: not generated by this tool - attach them",
            "   [ ] Add structural details (foundation, beams, slab) where the local body asks for them - not designed by this tool",
            "   [ ] Sign the drawings and add registration / licence details",
            "",
        ]
        route = submission_route(model, derived)
        if route:
            lines += [f"3. K-SMART ROUTE: {route['label']}", f"   Form: {route['form']}; decision: {route['timeline']}", f"   Why: {route['why']}",
                      f"   Official checklist ({route['source']}):"]
            lines += [f"   [ ] {x}" for x in route["checklist"]]
            if not route["local_body_known"]:
                lines.append("   [ ] Choose the local body (Panchayat / Municipality / Corporation) in the app - the route depends on it")
            lines += ["   After the permit:"] + [f"   [ ] {x}" for x in route["after_permit"]]
        else:
            lines += ["3. DOCUMENTS USUALLY ASKED FROM THE OWNER (" + (sub.get("commonly_requested_note") or "confirm with the local body") + ")"]
            lines += [f"   [ ] {x}" for x in sub.get("commonly_requested", [])] or ["   [ ] (no list configured for this state)"]
        if comp["missing"] or comp["conflicts"]:
            lines += ["", "4. INFORMATION STILL MISSING IN THE PROJECT"]
            lines += [f"   [ ] {m['question']}" for m in comp["missing"]]
            lines += [f"   [ ] Resolve: {c['message']}" for c in comp["conflicts"]]
        lines += ["", "Nothing in this package has been submitted to any portal. Uploading, signatures and fees are done by the applicant/engineer."]
        (t / "CHECKLIST.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(t.iterdir()):
                z.write(f, f.name)
                files.append(f.name)
    return {"files": files, "errors": len(errors), "missing": len(comp["missing"])}
