"""Printable slanted-edge target (ISO 12233 style) for measuring the lens PSF / MTF.

Two US Letter portrait pages. On each, the left part is solid black and the right part white;
the boundary is one straight line tilted ANGLE degrees from vertical. The line continues from
page 1 (top) onto page 2 (bottom), so the pages taped end to end give one longer edge for far
distances (5-10 m). One page alone is enough up to ~3 m.

Printing notes (they matter for NIR):
  * print in GREYSCALE / black ink only: carbon-black pigment ink absorbs NIR. A composite
    (CMY) black can look white at 850-940 nm.
  * print at 100% / actual size. A 50 mm ruler bar is printed at the bottom to check the scale.

usage: python -m s2r.measure.make_edge_target [--out assets/targets] [--angle 5] [--dpi 600]
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from s2r.paths import ROOT

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--out", type=Path, default=ROOT / "assets" / "targets")
ap.add_argument("--angle", type=float, default=5.0, help="edge tilt from vertical, degrees")
ap.add_argument("--dpi", type=int, default=600)
ap.add_argument("--margin-mm", type=float, default=8.0, help="unprinted border (printers cannot print to the edge)")
args = ap.parse_args()

W_MM, H_MM = 215.9, 279.4
dpi = args.dpi
mm = dpi / 25.4
W, H = round(W_MM * mm), round(H_MM * mm)
m = args.margin_mm * mm
t = math.tan(math.radians(args.angle))

# the edge line over the two stacked pages: x(y) = W/2 + (y - H) * t, y measured from the top of
# page 1 (page 2 continues at y = H..2H). It crosses the page join at the page centre.
pages = []
for p in range(2):
    y = np.arange(H)[:, None] + p * H
    x = np.arange(W)[None, :]
    xe = W / 2 + (y - H) * t
    black = (x < xe) & (x >= m) & (x < W - m) & (np.arange(H)[:, None] >= m * (p == 0)) & (np.arange(H)[:, None] < H - m * (p == 1))
    # page 1: margin at the top only; page 2: margin at the bottom only, so the join keeps the edge
    # (the printer's own unprintable band at the join leaves a small white gap; the analysis skips it)
    img = np.where(black, 0, 255).astype(np.uint8)
    im = Image.fromarray(img).convert("1")
    d = ImageDraw.Draw(im)
    if p == 1:   # 50 mm scale bar with 10 mm ticks, lower right, clear of the edge
        x0, yb = round(W - m - 60 * mm), round(H - m - 12 * mm)
        d.rectangle([x0, yb, x0 + round(50 * mm), yb + round(1.0 * mm)], fill=0)
        for k in range(6):
            xk = x0 + round(10 * k * mm)
            d.rectangle([xk, yb - round(4 * mm), xk + round(0.4 * mm), yb], fill=0)
    d.text((round(W - m - 60 * mm), round(m * (p == 0) + 4 * mm if p == 0 else H - m - 30 * mm)),
           f"slanted edge {args.angle:g} deg  page {p + 1}/2  print 100%, greyscale", fill=0)
    pages.append(im)

args.out.mkdir(parents=True, exist_ok=True)
name = f"slanted_edge_{args.angle:g}deg_letter"
pdf = (args.out / f"{name}.pdf").resolve()
pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=dpi)
spec = dict(page_mm=[W_MM, H_MM], pages=2, angle_deg=args.angle, dpi=dpi, margin_mm=args.margin_mm,
            edge="x(y) = W/2 + (y - H) tan(angle), y from the top of page 1; black on the left",
            scale_bar_mm=50, note="print greyscale (pigment black) at 100%")
(args.out / f"{name}.json").write_text(json.dumps(spec, indent=2))
print(f"wrote {pdf}")
