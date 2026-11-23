"""Draw a rough hand-sketch-style plan with known sizes, read it with the live AI service, and score the result.

    LIVE_AI=1 python scripts/hand_sketch_check.py [out_dir]

Wobbly pencil lines, handwriting font, slight rotation and paper tint; nothing private is used.
"""
from __future__ import annotations

import io
import json
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
assert os.environ.get("LIVE_AI") == "1", "set LIVE_AI=1 to make live AI calls"

from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

from app.ai.vision import read_drawing  # noqa: E402

# ground truth: plot 30 x 50 ft, road on the bottom side 4 m; rooms in feet (width x depth)
PLOT = (30, 50)
ROOMS = {"Sit out": (8, 6), "Living": (12, 14), "Bedroom": (11, 10), "Kitchen": (10, 8), "Toilet": (5, 7)}
LAYOUT = {"Sit out": (10, 8), "Living": (6, 14), "Bedroom": (18, 14), "Kitchen": (6, 28), "Toilet": (18, 24)}  # ft from plot SW corner
S = 16  # px per ft
rnd = random.Random(4)


def font(size):
    for f in ("C:/Windows/Fonts/Inkfree.ttf", "C:/Windows/Fonts/segoepr.ttf", "C:/Windows/Fonts/comic.ttf"):
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def wobble(d, a, b, w=3):
    n = 8
    pts = [(a[0] + (b[0] - a[0]) * k / n + rnd.uniform(-2.5, 2.5), a[1] + (b[1] - a[1]) * k / n + rnd.uniform(-2.5, 2.5)) for k in range(n + 1)]
    d.line(pts, fill=(45, 45, 60), width=w, joint="curve")


def sketch() -> bytes:
    W, H = 900, 1150
    img = Image.new("RGB", (W, H), (246, 242, 230))
    d = ImageDraw.Draw(img)
    ox, oy = 150, 150
    X = lambda ft: ox + ft * S  # noqa: E731
    Y = lambda ft: oy + (PLOT[1] - ft) * S  # noqa: E731  (y up in feet)
    corners = [(X(0), Y(0)), (X(PLOT[0]), Y(0)), (X(PLOT[0]), Y(PLOT[1])), (X(0), Y(PLOT[1]))]
    for i in range(4):
        wobble(d, corners[i], corners[(i + 1) % 4], 2)
    f, fs = font(26), font(21)
    d.text((X(PLOT[0] / 2) - 30, Y(0) + 10), "30'", font=f, fill=(30, 30, 90))
    d.text((X(PLOT[0] / 2) - 30, Y(PLOT[1]) - 40), "30'", font=f, fill=(30, 30, 90))
    d.text((X(0) - 60, Y(PLOT[1] / 2)), "50'", font=f, fill=(30, 30, 90))
    d.text((X(PLOT[0]) + 15, Y(PLOT[1] / 2)), "50'", font=f, fill=(30, 30, 90))
    d.text((X(4), Y(0) + 60), "ROAD  4 m wide", font=f, fill=(30, 30, 90))
    for name, (w, dep) in ROOMS.items():
        x0, y0 = LAYOUT[name]
        r = [(X(x0), Y(y0)), (X(x0 + w), Y(y0)), (X(x0 + w), Y(y0 + dep)), (X(x0), Y(y0 + dep))]
        for i in range(4):
            wobble(d, r[i], r[(i + 1) % 4], 3)
        cx, cy = X(x0 + w / 2), Y(y0 + dep / 2)
        d.text((cx - 45, cy - 22), name, font=f, fill=(40, 40, 40))
        d.text((cx - 40, cy + 8), f"{w}' x {dep}'", font=fs, fill=(40, 40, 40))
    d.text((40, 40), "Plan - Manu's plot (rough)", font=font(30), fill=(20, 20, 20))
    img = img.rotate(-2.2, expand=True, fillcolor=(246, 242, 230)).filter(ImageFilter.GaussianBlur(0.6))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    data = sketch()
    (out / "hand_sketch.jpg").write_bytes(data)
    r = read_drawing(data, "image/jpeg")
    got = {x.name.lower(): x for x in r.rooms}
    right = 0
    for name, (w, dep) in ROOMS.items():
        g = next((v for k, v in got.items() if name.lower().split()[0] in k), None)
        dims = sorted([round(g.width_m / 0.3048, 1), round(g.length_m / 0.3048, 1)]) if g and g.width_m and g.length_m else None
        ok = dims is not None and all(abs(a - b) <= 0.5 for a, b in zip(dims, sorted([w, dep])))
        right += ok
        print(f"{name:8s} truth {w}x{dep} ft  read {dims}  {'OK' if ok else 'WRONG'}")
    print("plot:", r.plot.model_dump(exclude_none=True))
    print("kind", r.kind, "units", r.units_seen, "confidence", r.confidence, "rooms right", f"{right}/{len(ROOMS)}")
    print(json.dumps(r.notes[:3]))


if __name__ == "__main__":
    main()
