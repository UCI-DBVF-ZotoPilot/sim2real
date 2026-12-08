"""Read the payload ID (k = 3/5/7 white sectors) from detected renders: angular FFT around the detected centre.

    .venv/Scripts/python.exe scene/decode_id.py RENDER_DIR [--truth-k K]

Run evaluate_payload.py first; it supplies the centre and the concentric ellipse group (payload_eval.json).
No absolute DN and no pose prior: the scale comes from the largest ellipse in the group, ellipticity off nadir
only adds even low harmonics (k = 2, 4), and the score is relative power.
  For radii 0.35-1.5 x the largest ellipse's semi-major axis, the MJPEG frame is sampled on a circle
  (bilinear, 256 angles) -> FFT over angle -> power at k = 3, 5, 7 divided by the total AC power at that
  radius. The radius with the strongest such fraction wins; ID = argmax k there.
  margin = best / second-best power. Ringless and plain-ring renders are the null set: they set the threshold.
Writes id_decode.json per pose and prints a table.
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("root")
ap.add_argument("--truth-k", type=int, default=0)
a = ap.parse_args()
KS = (3, 5, 7)
NA = 256
th = np.arange(NA) * 2 * np.pi / NA
rows = []
for d in sorted(Path(a.root).glob("h*")):
    ev = d / "payload_eval.json"
    if not ev.is_file():
        continue
    r = json.loads(ev.read_text())
    if not r.get("found"):
        rows.append((d.name, None)); continue
    img = cv2.imread(str(d / "3_mjpeg.png"), cv2.IMREAD_GRAYSCALE).astype(np.float32)
    cx, cy = r["centre_px"]
    amax = max(g["a"] for g in r["group"])
    best = None
    for rad in np.linspace(0.35, 1.5, 47) * amax:
        # (tried: max over a +-12% radial window for off-nadir ellipses; no better on codes, worse on the null set)
        mx = (cx + rad * np.cos(th)).astype(np.float32)[None]
        my = (cy + rad * np.sin(th)).astype(np.float32)[None]
        s = cv2.remap(img, mx, my, cv2.INTER_LINEAR)[0]
        F = np.abs(np.fft.rfft(s - s.mean())) ** 2
        ac = F[1:NA // 4].sum() + 1e-9
        # power fraction x peakedness (vs the neighbouring harmonics): a shadow edge or grass gives a smooth
        # spectrum, a k-sector code gives a peak at k
        p = np.array([F[k] / ac * min(F[k] / (0.5 * (F[k - 1] + F[k + 1]) + 1e-9), 20) / 20 for k in KS])
        if best is None or p.max() > best[1].max():
            best = (rad / amax, p)
    p = best[1]
    o = np.argsort(p)[::-1]
    res = dict(k=KS[o[0]], frac=float(p[o[0]]), margin=float(p[o[0]] / (p[o[1]] + 1e-9)),
               radius_rel=float(best[0]), powers=dict(zip(map(str, KS), map(float, p))))
    (d / "id_decode.json").write_text(json.dumps(res, indent=1))
    rows.append((d.name, res))
print("| pose | k | power fraction | margin | radius / outer | correct |")
print("|---|---|---|---|---|---|")
for n, res in rows:
    if res is None:
        print(f"| {n} | not localised | | | | |"); continue
    ok = "" if not a.truth_k else ("yes" if res["k"] == a.truth_k else "NO")
    print(f"| {n} | {res['k']} | {res['frac']:.2f} | {res['margin']:.1f} | {res['radius_rel']:.2f} | {ok} |")
