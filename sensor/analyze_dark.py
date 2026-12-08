"""Dark-frame analysis: black level, temporal read noise, DSNU (pixel fixed pattern), row/column
fixed pattern, and dark-signal growth with exposure, per gain. Input: a ptc_capture.py dark sweep.

    .venv/Scripts/python.exe sensor/analyze_dark.py CAPTURE_DIR [--out assets/camera/sensor/dark.json]

DSNU: the spatial std of the per-pixel mean over N frames, with the temporal part removed
(var_fpn = var_spatial(mean image) - var_temporal / N). Row/column FPN: std of the row/column
means of that mean image (same temporal correction, over 1280 or 800 pixels per line).
8-bit output quantizes at 1 DN, so values well below ~0.3 DN are bounds, not measurements.
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("capture", type=Path)
ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "assets" / "camera" / "sensor" / "dark.json")
a = ap.parse_args()
meta = json.loads((a.capture / "meta.json").read_text())
rows = []
for s in meta["settings"]:
    fs = sorted((a.capture / s["folder"]).glob("frame_*.png"))
    st = np.stack([cv2.imread(str(f), cv2.IMREAD_GRAYSCALE) for f in fs]).astype(np.float64)
    n = len(st)
    m = st.mean(0)
    vt = st.var(0, ddof=1).mean()                       # temporal variance per pixel, averaged
    dsnu2 = m.var() - vt / n
    row2 = m.mean(1).var() - vt / n / m.shape[1]
    col2 = m.mean(0).var() - vt / n / m.shape[0]
    hot = int((m > np.median(m) + 10).sum())
    rows.append(dict(gain=s["gain"], t_ms=s["t_s"] * 1000, black=float(m.mean()), temporal=float(np.sqrt(vt)),
                     dsnu=float(np.sqrt(max(dsnu2, 0))), row_fpn=float(np.sqrt(max(row2, 0))),
                     col_fpn=float(np.sqrt(max(col2, 0))), hot_pixels=hot))
print("gain   t_ms   black  temporal  DSNU   rowFPN colFPN  hot(>10DN)")
for r in rows:
    print(f"{r['gain']:4d} {r['t_ms']:7.2f} {r['black']:7.2f} {r['temporal']:8.2f} {r['dsnu']:6.2f} "
          f"{r['row_fpn']:6.2f} {r['col_fpn']:6.2f} {r['hot_pixels']:6d}")
summ = {}
for g in sorted({r["gain"] for r in rows}):
    rr = [r for r in rows if r["gain"] == g]
    summ[g] = {k: float(np.median([r[k] for r in rr])) for k in ("black", "temporal", "dsnu", "row_fpn", "col_fpn")}
    summ[g]["black_rise_over_exposure"] = float(rr[-1]["black"] - rr[0]["black"]) if rr[0]["t_ms"] < rr[-1]["t_ms"] \
        else float(rr[0]["black"] - rr[-1]["black"])
print("per-gain medians:", json.dumps(summ, indent=1))
a.out.parent.mkdir(parents=True, exist_ok=True)

# Fixed-pattern offset maps for the twin: per gain, the mean of ALL dark frames over all exposures
# (dark signal is negligible: <0.7 DN rise over 0.12-62.5 ms), minus its mean -> DN offsets.
# Residual temporal noise in the map: temporal / sqrt(n_frames) ~ 0.1 DN at gain 0.
from scipy.io import savemat
maps = {}
for g in sorted({s["gain"] for s in meta["settings"]}):
    acc, n = 0.0, 0
    for s in meta["settings"]:
        if s["gain"] != g:
            continue
        for f in sorted((a.capture / s["folder"]).glob("frame_*.png")):
            acc = acc + cv2.imread(str(f), cv2.IMREAD_GRAYSCALE).astype(np.float64)
            n += 1
    m = acc / n
    maps[f"fpn_g{g:03d}"] = (m - m.mean()).astype(np.float32)
    print(f"gain {g}: FPN map from {n} frames, std {maps[f'fpn_g{g:03d}'].std():.2f} DN, "
          f"col {maps[f'fpn_g{g:03d}'].mean(0).std():.2f}, row {maps[f'fpn_g{g:03d}'].mean(1).std():.2f}")
maps["gains"] = np.array(sorted({s["gain"] for s in meta["settings"]}), float)
savemat(a.out.with_name("dark_fpn.mat"), maps)
print("wrote", a.out.with_name("dark_fpn.mat"))
a.out.write_text(json.dumps(dict(capture=str(a.capture), rows=rows, per_gain=summ), indent=1))
print("wrote", a.out)
