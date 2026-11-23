"""After the permit, on K-SMART: the permit's validity and fees for extension / renewal, the next step with its official
checklist, the property tax by the method of Form 2, and the follow-up forms pre-filled from the project.

Sources (copies in docs/research/sources): K-SMART "Know Your Approval" (services 6, 8-12); KPBR 2019 appendices D, E1, E3;
rule 15 as substituted by G.O.(P) No.54/2025/LSGD dated 29.10.2025; Form 2 of the Kerala Panchayat Raj (Property Tax,
Service Tax and Surcharge) Rules, 2011."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from app.model.schema import BuildingModel

KYA = "K-SMART 'Know Your Approval'"
STEPS = [  # (key in PermitRecord, title, what to submit, form, time, source)
    ("issued", "Building permit", "Application with land documents (deed, land tax receipt, possession certificate), the licensee's "
     "registration certificate, court case details if any, NOCs if any, and the plans", "Appendix A1 (A1A: low-risk, self-certified)",
     "same day for low-risk; otherwise 15 days with a site inspection", f"{KYA}, services 8 and 9"),
    ("work_started", "Notice to start work", "Notice of the date work starts, signed by the owner", "Appendix D",
     "before starting", "KPBR 2019 rule 17(5)(d), Appendix D"),
    ("plinth_reported", "Plinth level inspection", "Report in Appendix P signed by the licensee and the owner, the signed plans showing the "
     "plinth as built, and a dated photo of the work up to plinth level. Since 29 Oct 2025 the site is verified at this inspection, "
     "and a violation freezes the permit", "Appendix P", "remarks within 5 days of the report", f"{KYA}, service 10; G.O.(P) No.54/2025/LSGD"),
    ("completed", "Completion", "Completion certificate by the owner (E1) and by the licensee (E3), with the completion plan (drawings of the "
     "building as built)", "Appendix E1 and E3", "on completion", f"{KYA}, service 11; KPBR 2019 Appendices E1, E3"),
    ("occupancy", "Occupancy certificate", "Issued by the Secretary after inspection (Appendix F2); needed for permanent water and "
     "electricity connections, loans and sale", "Appendix F2 (issued by the Panchayat)", "15 days", f"{KYA}, service 11"),
    ("building_no", "Building number and property tax", "Property tax return in Form 2 with the occupancy certificate and the labour cess "
     "receipt; the building number is assigned on assessment", "Form 2", "10 days", f"{KYA}, service 6"),
]


def _date(s: str | None) -> dt.date | None:
    return dt.date.fromisoformat(s) if s else None


def permit_status(model: BuildingModel, derived: dict, today: dt.date | None = None) -> dict:
    from app.estimate import panchayat_estimate
    pr, today = model.project.permit, today or dt.date.today()
    fee = panchayat_estimate(model, derived)["permit_fee"]["amount"]
    issued = _date(pr.issued)
    validity = None
    if issued:
        expiry = issued.replace(year=issued.year + 5) if not (issued.month == 2 and issued.day == 29) else dt.date(issued.year + 5, 2, 28)
        validity = {"expires": expiry.isoformat(), "days_left": (expiry - today).days, "expired": today > expiry,
                    "extension_fee": round(fee * 0.10), "renewal_fee": round(fee * 0.50),
                    "note": "Valid 5 years from issue. Apply before expiry for a 5-year extension (10 % of the permit fee then in force); "
                            "after expiry, renewal (50 %). Beyond 10 years only through the District Level Committee, up to 15 years in all "
                            "(KPBR rule 15, G.O.(P) No.54/2025/LSGD). Fees here use today's permit fee for this plan."}
    steps, nxt = [], None
    for key, title, docs, form, time, src in STEPS:
        done = bool(getattr(pr, key))
        if not done and nxt is None:
            nxt = key
        steps.append({"key": key, "title": title, "documents": docs, "form": form, "time": time, "source": src,
                      "done": done, "value": getattr(pr, key) or "", "next": key == nxt})
    return {"validity": validity, "steps": steps, "next": nxt, "property_tax": property_tax(model, derived)}


def property_tax(model: BuildingModel, derived: dict) -> dict:
    """Annual basic property tax for a new house by Form 2: plinth area x the council's rate, less deductions (zone, narrow or no
    road, low-type roof; at most 75 %), plus additions (road 5 m or wider, costly floors over 250 sq m, central AC)."""
    pr, area = model.project.permit, derived["totals"]["builtup"] / 1e6
    road = model.plot.road_width_m
    low_roof = model.building.roof.kind != "flat"
    ded = {"zone": {"prime": 0, "secondary": 10, "tertiary": 20}[pr.tax_zone],
           "road": 0 if road is None or road > 1.5 else (10 if road > 0 else 20),
           "roof": 10 if low_roof else 0, "age": 0}
    add = {"road": 20 if road and road >= 5 else 0, "floor": 15 if pr.costly_floor and area > 250 else 0, "ac": 10 if pr.central_ac else 0}
    ded_pct, add_pct = min(sum(ded.values()), 75), sum(add.values())
    rate = pr.tax_rate_m2
    basic = area * rate if rate else None
    annual = round(basic - basic * ded_pct / 100 + basic * add_pct / 100) if basic is not None else None
    return {"plinth_m2": round(area, 2), "rate_m2": rate, "basic": round(basic) if basic is not None else None,
            "deductions": ded, "deduction_pct": ded_pct, "additions": add, "addition_pct": add_pct, "annual": annual,
            "roof": "low type (tile / sheet)" if low_roof else "concrete",
            "note": "Form 2 method (Kerala Panchayat Raj Property Tax Rules, 2011). The basic rate per m² is fixed by each council: ask the "
                    "panchayat. A sloping roof is counted as low type; if it is a concrete slab with tiles on it, it is a concrete roof. "
                    "Service cess, surcharge and library cess are added by the panchayat and are not included."}


def export_forms_pdf(model: BuildingModel, derived: dict, path: Path) -> dict:
    """The follow-up forms, pre-filled: Appendix D (notice to start), E1 and E3 (completion), and the Form 2 values."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    from app.estimate import inr
    p, pr, rec = model.plot, model.project, model.project.permit
    blank = lambda v, n=18: v or "." * n  # noqa: E731
    fmt = lambda s: dt.date.fromisoformat(s).strftime("%d-%m-%Y") if s else "." * 14  # noqa: E731
    body = "Panchayat" if p.local_body_type in ("panchayat", "unknown") else ("Municipality" if p.local_body_type == "municipality" else "Corporation")
    lb = f"{p.local_body_name or '.' * 24} {body}"
    c = canvas.Canvas(str(path), pagesize=A4)
    W, H = A4

    def page(title, ref, paras, sign):
        y = H - 28 * mm
        c.setFont("Helvetica-Bold", 13)
        c.drawCentredString(W / 2, y, title)
        y -= 6 * mm
        c.setFont("Helvetica", 9)
        c.drawCentredString(W / 2, y, ref)
        y -= 12 * mm
        c.setFont("Helvetica", 10.5)
        for para in paras:
            line = ""
            for word in para.split():
                if c.stringWidth(line + " " + word, "Helvetica", 10.5) > W - 50 * mm:
                    c.drawString(25 * mm, y, line.strip())
                    y -= 6 * mm
                    line = ""
                line += " " + word
            c.drawString(25 * mm, y, line.strip())
            y -= 10 * mm
        y -= 14 * mm
        c.setFont("Helvetica", 9.5)
        for i, s in enumerate(sign[:2]):  # place and date on the left, the signature lines on the right
            c.drawString(25 * mm, y - i * 6 * mm, s)
        for i, s in enumerate(sign[2:]):
            c.drawString(W / 2 - 5 * mm, y - i * 6 * mm, s[:62])
        c.setFont("Helvetica-Oblique", 7.5)
        c.drawString(25 * mm, 15 * mm, "Pre-filled from the project by PlanCo from the official form text. Check against the current form on "
                                       "K-SMART before signing.")
        c.showPage()

    permit = f"permit No. {blank(rec.permit_no)} dated {fmt(rec.issued)}"
    owner = f"{pr.applicant_name or '.' * 24}, {pr.applicant_address.replace(chr(10), ', ') or '.' * 30}"
    site = f"Sy. No. {blank(p.survey_number, 8)}, {blank(p.village, 12)} village"
    page("APPENDIX D", "[See rule 17(5)(d)]  NOTICE REGARDING THE INTENTION TO START WORK", [
        f"To the Secretary, {lb}.",
        f"I hereby give notice that I intend to start the construction of building at {site} on {fmt(rec.work_started)} as per {permit}."],
        ["Place:", "Date:", "Signature", f"Name and address of owner: {owner}"])
    page("APPENDIX E1", "[See rules 17(5)(e), 20(1) & 88(1)]  COMPLETION CERTIFICATE BY THE OWNER", [
        f"To the Secretary, {lb}.",
        f"Certified that the construction of building at {site} has been completed on {fmt(rec.completed)} as per the approved plan and {permit}."],
        ["Place:", "Date:", "Signature", f"Name and address of owner: {owner}"])
    page("APPENDIX E3", "[See rules 20(1) & 88(1)]  COMPLETION CERTIFICATE BY INSTITUTION, ARCHITECT, ENGINEER, ETC.", [
        f"To the Secretary, {lb}.",
        f"Certified that the construction of building at {site} has been supervised by me and has been completed on "
        f"{fmt(rec.completed)} as per the approved plan and {permit}."],
        ["Place:", "Date:", "Signature (seal)", f"Name: {pr.designer_name or '.' * 24}", f"Register No: {pr.designer_registration or '.' * 16}",
         "(Registered Institution / Architect / Engineer /", "Building Designer / Town Planner / Supervisor)"])
    t = property_tax(model, derived)
    floors = "; ".join(f"{f.name}: {fd['areas']['total_builtup'] / 1e6:.2f} sq m" for f, fd in zip(model.building.floors, derived["floors"]))
    road = p.road_width_m
    page("FORM 2 - VALUES FOR THE PROPERTY TAX RETURN", "[Kerala Panchayat Raj (Property Tax, Service Tax and Surcharge) Rules, 2011, rule 11(2)]", [
        f"Building number: {blank(rec.building_no, 10)}.  Owner: {owner}.  Survey number and village: {site}.",
        f"9(b) Type of road: " + ("width five metre or more" if road and road >= 5 else "less than five metre but more than one and half metre"
                                  if road and road > 1.5 else "pathway one and half metre or less" if road else "(enter the road width)") + ".",
        f"10(a) Plinth area: {floors}; total {t['plinth_m2']:.2f} sq m.",
        f"11 Type of roof: {t['roof']} (whole).  12 Age of the building: less than 10 years.",
        f"13 Floor: {'high quality (granite / marble / timber)' if rec.costly_floor else 'mosaic / tile / cement / red oxide (ordinary)'}.  "
        f"14 Centralised air conditioning: {'yes' if rec.central_ac else 'no'}.  15 Nature of use: residential.",
        ("Office estimate: basic tax {0} sq m x Rs {1} = Rs {2}; deductions {3} %; additions {4} %; annual basic property tax about Rs {5}."
         .format(t["plinth_m2"], t["rate_m2"], inr(t["basic"]), t["deduction_pct"], t["addition_pct"], inr(t["annual"]))
         if t["annual"] is not None else "Office estimate: enter the panchayat's basic rate per sq m in the app to estimate the tax."),
        "Attach: occupancy certificate and the labour cess receipt (K-SMART 'Know Your Approval', service 6)."],
        ["Place:", "Date:", "Signature of the owner of the building", f"Name: {pr.applicant_name or '.' * 24}"])
    c.save()
    return {"pages": 4, "media": "application/pdf"}
