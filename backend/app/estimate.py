"""Plan and estimate for the Panchayat (and for a bank or LIFE Mission file): the estimated cost of construction by the
plinth-area method, its abstract by stages, the building permit fee and the construction workers' welfare cess.

Nothing is priced until the user picks a rate per sq ft. The rates and percentages are planning guides, not a
detailed estimate on the PWD schedule of rates: the engineer signing the estimate confirms them."""
from __future__ import annotations

from pathlib import Path

from app.model.schema import BuildingModel

SQFT_M2 = 0.09290304
# Rs per sq ft of built-up area, labour and material, Kerala 2025 (keralahousedesigns.com cost guides, nobroker.in):
# basic about 1,800-2,200, standard about 2,300-2,800, premium 2,500-4,000+. Middle values; the user can type their own.
RATE_PRESETS = {"basic": 2000, "standard": 2500, "premium": 3200}
# share of the cost by stage (rule of thumb for an abstract and stage payments; adds up to 100)
STAGES = [
    ("Earth work, foundation and plinth (rubble / laterite masonry, plinth beam)", 15),
    ("Walls up to roof level (masonry, lintels, sunshades)", 18),
    ("Roof slab and beams (RCC, shuttering, steel)", 17),
    ("Plastering inside and outside", 8),
    ("Flooring, skirting and wall tiling", 12),
    ("Doors, windows and ventilators (frames, shutters, grills)", 10),
    ("Electrification (wiring, switches, fittings)", 6),
    ("Plumbing and sanitary fittings, septic tank and soak pit", 6),
    ("Painting", 5),
    ("Stairs, water tank, miscellaneous and contingencies", 3),
]
# Grama Panchayat, residential A1: KPBR 2019 Schedules I and II as substituted by G.O.(P) No.54/2025/LSGD, 29 Oct 2025
# (Kerala Gazette; docs/research/sources/kpbr_amendment_2025_10_29.pdf, pp.94-96). Permit fee: Rs per sq m on the whole
# built-up area at the rate of its slab; application fee: Rs per application by the slab of the plot's total built-up area.
PERMIT_SLABS = [(80, 3.5), (150, 25), (300, 50), (float("inf"), 100)]
APPLICATION_SLABS = [(100, 150), (300, 500), (float("inf"), 2000)]
GO_FEES = "G.O.(P) No.54/2025/LSGD dated 29.10.2025 (KPBR Schedules I and II)"
CESS_PCT, CESS_FROM = 1.0, 50_00_000  # 1 % of the cost; houses under Rs 50 lakh exempt (labour codes, from 21 Nov 2025)


def panchayat_estimate(model: BuildingModel, derived: dict) -> dict:
    area = derived["totals"]["builtup"] / 1e6
    rate = model.building.estimate.plinth_rate_sqft
    cost = round(area / SQFT_M2 * rate) if rate else None
    floors = [{"floor": f.name, "plinth_m2": round(fd["areas"]["total_builtup"] / 1e6, 2), "carpet_m2": round(fd["areas"]["carpet"] / 1e6, 2)}
              for f, fd in zip(model.building.floors, derived["floors"])]
    panchayat = model.plot.local_body_type in ("panchayat", "unknown")
    fee_rate = next(r for top, r in PERMIT_SLABS if area <= top)
    app_fee = next(r for top, r in APPLICATION_SLABS if area <= top)
    # Schedule II note 6: no permit or application fee for a home up to 100 sq m and two storeys in a Category II panchayat
    free = model.plot.panchayat_category == "II" and area <= 100 and len(model.building.floors) <= 2
    fee = {"rate_per_m2": fee_rate, "amount": 0 if free else round(area * fee_rate), "application_fee": 0 if free else app_fee,
           "exempt": free, "applies": panchayat, "source": GO_FEES,
           "note": ("Grama Panchayat, residential (A1), from 29 Oct 2025: permit fee per m² of the whole built-up area at its slab's rate: "
                    "up to 80 m² Rs 3.5; 81-150 m² Rs 25; 151-300 m² Rs 50; over 300 m² Rs 100. Application fee: up to 100 m² Rs 150; "
                    "100-300 m² Rs 500; over 300 m² Rs 2,000. Category II panchayats: no fees for a home up to 100 m² and two storeys"
                    + ("" if model.plot.panchayat_category else " (enter the panchayat's category to check)") + ". Car sheds and other "
                    f"accessory buildings count. Source: {GO_FEES}."
                    if panchayat else "Municipality / corporation fees differ: ask the local body.")}
    cess = {"pct": CESS_PCT, "amount": round(cost * CESS_PCT / 100) if cost and cost >= CESS_FROM else 0, "applies": bool(cost and cost >= CESS_FROM),
            "note": "Building workers' welfare cess: 1 % of the construction cost. Houses costing under Rs 50 lakh are exempt for permits "
                    "after 21 Nov 2025 (central labour codes; the Kerala Labour Department's orders are awaited: confirm)."}
    stages = [{"item": s, "pct": p, "amount": round(cost * p / 100) if cost else None} for s, p in STAGES]
    return {"builtup_m2": round(area, 2), "builtup_sqft": round(area / SQFT_M2), "rate_sqft": rate, "presets": RATE_PRESETS,
            "cost": cost, "floors": floors, "stages": stages, "permit_fee": fee, "cess": cess,
            "note": "Plinth-area estimate for the application form and loan papers; not a detailed estimate on the schedule of rates. "
                    "The rate is yours; the engineer confirms it."}


def inr(v: float) -> str:
    """Indian digit grouping: 4955624 -> 49,55,624."""
    s = f"{round(v):d}"
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        tail = f"{head[-2:]},{tail}"
        head = head[:-2]
    return f"{head},{tail}" if head else tail


def export_estimate_pdf(model: BuildingModel, derived: dict, path: Path) -> dict:
    """One A4 page: ABSTRACT ESTIMATE with the area statement, stage abstract, fees and the engineer's signature block."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    e = panchayat_estimate(model, derived)
    if not e["cost"]:
        raise ValueError("Choose a rate per sq ft first: the estimate is priced only with a rate you pick.")
    p, pr = model.plot, model.project
    c = canvas.Canvas(str(path), pagesize=A4)
    W, H = A4
    y = H - 20 * mm
    rs = lambda v: f"Rs {inr(v)}"  # noqa: E731 (Helvetica has no rupee sign)

    def text(s, x=20 * mm, size=10, bold=False, right=False):
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        (c.drawRightString if right else c.drawString)(x, y, s)

    text("PLAN AND ESTIMATE - ABSTRACT", W / 2 + 40 * mm, 14, True, right=True)
    y -= 8 * mm
    text(f"Name of work: Construction of a residential building for {pr.applicant_name or '__________'}", size=10)
    y -= 5 * mm
    text(f"Site: Sy. No. {p.survey_number or '____'}, {p.village or '____'} village, {p.taluk or '____'} taluk, "
         f"{p.local_body_name or '____'} {('Panchayat' if model.plot.local_body_type in ('panchayat', 'unknown') else '')}", size=10)
    y -= 9 * mm
    text("Area statement", bold=True)
    y -= 5 * mm
    for f in e["floors"]:
        text(f"{f['floor']}", size=9)
        text(f"plinth {f['plinth_m2']:.2f} m²   carpet {f['carpet_m2']:.2f} m²", 190 * mm, 9, right=True)
        y -= 4.5 * mm
    text(f"Total plinth area {e['builtup_m2']:.2f} m² ({inr(e['builtup_sqft'])} sq ft)", bold=True, size=9)
    y -= 9 * mm
    text("Abstract of cost (plinth-area method)", bold=True)
    y -= 5 * mm
    text(f"{inr(e['builtup_sqft'])} sq ft x Rs {inr(e['rate_sqft'])} per sq ft", size=9)
    text(rs(e["cost"]), 190 * mm, 9, True, right=True)
    y -= 7 * mm
    for i, s in enumerate(e["stages"], 1):
        text(f"{i}. {s['item']}", size=9)
        text(f"{s['pct']} %", 165 * mm, 9, right=True)
        text(rs(s["amount"]), 190 * mm, 9, right=True)
        y -= 5 * mm
    c.line(20 * mm, y + 2 * mm, 190 * mm, y + 2 * mm)
    y -= 3 * mm
    text("Estimated cost of construction", bold=True)
    text(rs(e["cost"]), 190 * mm, 10, True, right=True)
    y -= 10 * mm
    text("Fees and cess (for information)", bold=True)
    y -= 5 * mm
    fee = e["permit_fee"]
    text(("Building permit fee: exempt (Category II panchayat, up to 100 m², two storeys)" if fee.get("exempt") else
          f"Building permit fee: {e['builtup_m2']:.2f} m² x Rs {fee['rate_per_m2']}/m²") if fee["applies"] else "Building permit fee: as fixed by the local body", size=9)
    text(rs(fee["amount"]) if fee["applies"] else "-", 190 * mm, 9, right=True)
    y -= 5 * mm
    if fee["applies"]:
        text("Application fee", size=9)
        text(rs(fee["application_fee"]), 190 * mm, 9, right=True)
        y -= 5 * mm
    text("Construction workers' welfare cess (1 %)" + ("" if e["cess"]["applies"] else ": exempt, cost under Rs 50 lakh"), size=9)
    text(rs(e["cess"]["amount"]), 190 * mm, 9, right=True)
    y -= 8 * mm
    for line in (e["note"], "Rates and stage shares are planning guides; fee and cess figures must be confirmed with the Panchayat."):
        text(line, size=7.5)
        y -= 4 * mm
    y -= 22 * mm
    text("Signature of the owner", size=9)
    text(f"{pr.designer_name or '(Registered Engineer / Supervisor)'}" + (f", Reg. No. {pr.designer_registration}" if pr.designer_registration else ""),
         190 * mm, 9, right=True)
    c.showPage()
    c.save()
    return {"pages": 1, "cost": e["cost"]}
