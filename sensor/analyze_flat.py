"""Flat-field photon-transfer analysis of a ptc_capture.py flat sweep.

    .venv/Scripts/python.exe sensor/analyze_flat.py CAPTURE_DIR [--dark assets/camera/sensor/dark.json]

Per setting: mean DN, frame-to-frame mean std (light/backlight flicker or drift), temporal noise
from frame pairs (removes fixed pattern), spatial non-uniformity of the averaged frame (centre vs
corners: vignetting + illumination), and the saturated fraction. Writes assets/camera/sensor/flat.json
and a noise-vs-mean / mean-vs-exposure plot (flat_ptc.png).
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("capture", type=Path)
ap.add_argument("--dark", type=Path, default=Path(__file__).resolve().parents[1] / "assets" / "camera" / "sensor" / "dark.json")
ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "assets" / "camera" / "sensor" / "flat.json")
a = ap.parse_args()
meta = json.loads((a.capture / "meta.json").read_text())
dark = json.loads(a.dark.read_text())["per_gain"]
rows = []
for s in meta["settings"]:
    fs = sorted((a.capture / s["folder"]).glob("frame_*.png"))
    st = np.stack([cv2.imread(str(f), cv2.IMREAD_GRAYSCALE) for f in fs]).astype(np.float64)
    H, W = st.shape[1:]
    c = st[:, H // 2 - 50:H // 2 + 50, W // 2 - 50:W // 2 + 50]          # 100 x 100 centre patch
    fm = c.mean((1, 2))                                                    # per-frame centre mean
    d = np.diff(c, axis=0)                                                 # successive differences
    temporal = float(np.sqrt(d.var(axis=(1, 2)).mean() / 2))
    m = st.mean(0)
    corners = [m[:100, :100], m[:100, -100:], m[-100:, :100], m[-100:, -100:]]
    rows.append(dict(gain=s["gain"], t_ms=s["t_s"] * 1000, mean=float(c.mean()),
                     signal=float(c.mean() - dark[str(s["gain"])]["black"]),
                     flicker=float(fm.std(ddof=1)), temporal=temporal,
                     corner_ratio=float(np.mean([x.mean() for x in corners]) / c.mean().clip(1e-9)),
                     sat=float((st >= 255).mean() * 100), maxdn=float(st.max())))
print("gain  t_ms    mean  signal  flick  temporal  corner/centre  sat%  max")
for r in rows:
    print(f"{r['gain']:4d} {r['t_ms']:6.2f} {r['mean']:7.1f} {r['signal']:7.1f} {r['flicker']:6.2f} "
          f"{r['temporal']:8.2f}  {r['corner_ratio']:13.3f} {r['sat']:5.1f} {r['maxdn']:4.0f}")
a.out.parent.mkdir(parents=True, exist_ok=True)
a.out.write_text(json.dumps(dict(capture=str(a.capture), rows=rows), indent=1))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
for g in sorted({r["gain"] for r in rows}):
    rr = [r for r in rows if r["gain"] == g and r["sat"] < 1 and r["mean"] < 250]
    ax[0].loglog([r["t_ms"] for r in rr], [max(r["signal"], 0.1) for r in rr], "o-", label=f"gain {g}")
    ax[1].plot([r["signal"] for r in rr], [r["temporal"] ** 2 for r in rr], "o-", label=f"gain {g}")
t = np.array([0.12, 4])
ax[0].loglog(t, 8.1 * t / 0.122, "k--", lw=0.8, label="slope 1 (linear)")
ax[0].set_xlabel("exposure (ms)"); ax[0].set_ylabel("signal above black (DN)"); ax[0].legend(fontsize=7)
ax[1].set_xlabel("signal above black (DN)"); ax[1].set_ylabel("temporal variance (DN²)")
ax[1].set_title("photon transfer: linear sensor = straight rising line", fontsize=9)
ax[1].legend(fontsize=7)
fig.tight_layout()
fig.savefig(a.out.with_name("flat_ptc.png"), dpi=110)
print("wrote", a.out, a.out.with_name("flat_ptc.png"))
