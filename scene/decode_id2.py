"""ID decoder v2 (k white sectors): ellipse-rectified polar unwrap + coherent radial integration.

    .venv/Scripts/python.exe scene/decode_id2.py RENDER_DIR [--truth-k K] [--ks 3,5,7]

Differences from decode_id.py (v1, one circle at the best radius):
  1. Unwrap on the detected ellipse (largest in the concentric group: centre, a, b, major-axis angle from
     evaluate_payload.py), so the band stays on one row off nadir.
  2. Each row (normalised radius rho) is mean-removed and divided by its std: contrast and DN free.
  3. Sectors are radial, so their phase is the same on every row of the band, while grass texture's phase
     is random from row to row. Complex FFT coefficients are summed across a window of rows (coherent
     integration) and compared with the incoherent sum. A radial shadow edge is also coherent, but its
     spectrum is smooth in k, so the score also requires a peak vs the neighbouring harmonics.
  score_k = max over row windows of  |sum F_k|^2 / sum_rows sum_j |F_j|^2  x  peak(k), peak capped at 1.
Writes id_decode2.json per pose.
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("root")
ap.add_argument("--truth-k", type=int, default=0)
ap.add_argument("--ks", default="3,5,7")
a = ap.parse_args()
KS = tuple(int(v) for v in a.ks.split(","))
NA, NR = 256, 66
phi = np.arange(NA) * 2 * np.pi / NA
rho = np.linspace(0.30, 1.60, NR)
rows = []
for d in sorted(p for p in Path(a.root).iterdir() if p.is_dir()):
    ev = d / "payload_eval.json"
    if not ev.is_file():
        continue
    r = json.loads(ev.read_text())
    if not r.get("found") or "ang" not in r["group"][0]:
        rows.append((d.name, None)); continue
    img = cv2.imread(str(d / "3_mjpeg.png"), cv2.IMREAD_GRAYSCALE).astype(np.float32)
    # reference ellipse: the largest one consistent with the group (centre within 2 px + 3% of a of the median
    # centre, axis ratio within 5% of the median). The group's loose tolerance can admit a payload+shadow blob
    # (seen at 2 m: a 120 x 87 px ellipse took over as "largest" and the code was misread)
    G = r["group"]
    mcx, mcy = np.median([e["cx"] for e in G]), np.median([e["cy"] for e in G])
    mq = np.median([e["b"] / e["a"] for e in G])
    ok = [e for e in G if np.hypot(e["cx"] - mcx, e["cy"] - mcy) < 2 + 0.03 * e["a"] and e["b"] / e["a"] > 0.95 * mq]
    g = max(ok or G, key=lambda e: e["a"])
    t = np.radians(g["ang"])
    ex = rho[:, None] * g["a"] * np.cos(phi)[None]
    ey = rho[:, None] * g["b"] * np.sin(phi)[None]
    # unwrap centre: the group's mean centre, refined on a small grid. A centre off by delta px at radius
    # R px leaks the code's power into k-1 and k+1 (seen at 3 m: 2 px off at R 50 px halved the score)
    step = max(0.5, g["a"] / 50)
    best = None
    for dx in np.arange(-2, 3) * step:
        for dy in np.arange(-2, 3) * step:
            c0x, c0y = r["centre_px"][0] + dx, r["centre_px"][1] + dy
            mx = (c0x + ex * np.cos(t) - ey * np.sin(t)).astype(np.float32)
            my = (c0y + ex * np.sin(t) + ey * np.cos(t)).astype(np.float32)
            P = cv2.remap(img, mx, my, cv2.INTER_LINEAR)
            P = (P - P.mean(1, keepdims=True)) / (P.std(1, keepdims=True) + 1e-3)
            F = np.fft.rfft(P, axis=1)                           # NR x (NA/2+1)
            for w in (4, 8, 12):                                 # band widths in rows
                for i0 in range(0, NR - w + 1, 2):
                    S = F[i0:i0 + w].sum(0)
                    inc = (np.abs(F[i0:i0 + w, 1:NA // 4]) ** 2).sum()
                    coh = np.abs(S) ** 2 / (inc + 1e-9)
                    sc = np.array([coh[k] * min(coh[k] / (0.5 * (coh[k - 1] + coh[k + 1]) + 1e-9) / 20, 1)
                                   for k in KS])
                    if best is None or sc.max() > best[0].max():
                        best = (sc, float(rho[i0 + w // 2]), w)
    sc = best[0]
    o = np.argsort(sc)[::-1]
    res = dict(k=KS[o[0]], score=float(sc[o[0]]), second=float(sc[o[1]]), rho=best[1], rows=best[2],
               scores=dict(zip(map(str, KS), map(float, sc))))
    (d / "id_decode2.json").write_text(json.dumps(res, indent=1))
    rows.append((d.name, res))
print("| pose | k | score | 2nd | band rho | correct |")
print("|---|---|---|---|---|---|")
for n, res in rows:
    if res is None:
        print(f"| {n} | not localised / re-run evaluate_payload | | | | |"); continue
    tk = a.truth_k
    if tk < 0:                                   # --truth-k -1: from the folder name, e.g. "A7_h10.00_..._ae_050"
        tk = int(n.split("_")[0][1:])
    ok = "" if not tk else ("yes" if res["k"] == tk else "NO")
    print(f"| {n} | {res['k']} | {res['score']:.2f} | {res['second']:.3f} | {res['rho']:.2f} | {ok} |")
