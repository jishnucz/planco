"""Site inspection report: every recorded problem with where it is, who fixes it, where it stands, and its photos."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

STATUS_LABEL = {"open": "Open", "in_progress": "Being fixed", "awaiting_inspection": "Ready for inspection", "resolved": "Fixed"}


def _wrap(text: str, n: int) -> list[str]:
    out, line = [], ""
    for w in (text or "").split():
        if len(line) + len(w) + 1 > n:
            out.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    return out + ([line] if line else [])


def write_report(path: Path, project_name: str, issues: list[dict], photo_path) -> None:
    """``issues``: dicts with number, title, location, details, assigned_to, status, photos, history, created_at;
    ``photo_path(photo) -> Path`` finds a stored photo."""
    c = canvas.Canvas(str(path), pagesize=A4)
    W, H = A4
    y = H - 20 * mm

    def line(text, size=10, bold=False, x=18 * mm, gap=5.2):
        nonlocal y
        if y < 25 * mm:
            c.showPage()
            y = H - 20 * mm
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        c.drawString(x, y, text)
        y -= gap * mm

    line("Site inspection report", 16, True, gap=8)
    line(f"Project: {project_name}", 11)
    line(f"Printed: {dt.datetime.now().strftime('%d %b %Y, %H:%M')}", 9)
    counts = {k: sum(i["status"] == k for i in issues) for k in STATUS_LABEL}
    line("  ".join(f"{STATUS_LABEL[k]}: {v}" for k, v in counts.items()), 10, gap=8)
    order = {"open": 0, "in_progress": 1, "awaiting_inspection": 2, "resolved": 3}
    for i in sorted(issues, key=lambda x: (order.get(x["status"], 9), x["number"])):
        line(f"#{i['number']}  {i['title']}", 11, True)
        line(f"Where: {i['location'] or 'not given'}    Who fixes it: {i['assigned_to'] or 'not assigned'}    Status: {STATUS_LABEL.get(i['status'], i['status'])}", 9)
        for ln in _wrap(i["details"], 105):
            line(ln, 9, gap=4.4)
        last = (i.get("history") or [])[-1:]
        if last:
            h = last[0]
            line(f"Last update: {h['at'][:16].replace('T', ' ')} by {h['by']}: {STATUS_LABEL.get(h['status'], h['status'])}"
                 + (f" - {h['note']}" if h.get("note") else ""), 8)
        x = 18 * mm
        for ph in i["photos"][:3]:
            p = photo_path(ph)
            if p is None or not p.exists():
                continue
            try:
                img = ImageReader(str(p))
                iw, ih = img.getSize()
                h = 40 * mm
                w = min(h * iw / ih, 58 * mm)
                if y - h < 20 * mm:
                    c.showPage()
                    y = H - 20 * mm
                c.drawImage(img, x, y - h, width=w, height=h, preserveAspectRatio=True)
                x += w + 4 * mm
            except Exception:  # a damaged photo is skipped, the report still prints
                continue
        if x > 18 * mm:
            y -= 44 * mm
        y -= 3 * mm
    c.setFont("Helvetica", 7)
    c.drawString(18 * mm, 12 * mm, "Recorded in PlanCo. Photos and notes as entered on site.")
    c.save()
