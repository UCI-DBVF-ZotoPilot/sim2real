"""Auto-exposure probe: what output DN does the B0332's own AE converge to, and how does it meter?

    .venv/Scripts/python.exe -m s2r.measure.ae_probe --label room [--index 1] [--seconds 6]

Processing at the same defaults as the tone-curve fit (GAMMA 100, CONTRAST 32, BRIGHTNESS 0,
SHARPNESS 0), AE on. Waits 4 s for AE to settle, then records per frame: full-frame mean and median,
centre-weighted means (centre 1/2 and 1/4 of the frame), percentiles, and the exposure/gain the driver
reads back. Saves the stats and one averaged frame to %TEMP%/sim2real/captures/<time>_ae_<label>/
(the frame stays local: it shows the user's room). Several scenes of different brightness and
layout tell whether the target is constant and which region it meters.
"""
import argparse
import json
import os
import time
from pathlib import Path

import cv2
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--label", required=True)
ap.add_argument("--index", type=int, default=1)
ap.add_argument("--seconds", type=float, default=6)
a = ap.parse_args()
out = Path(os.environ["TEMP"]) / "sim2real" / "captures" / f"{time.strftime('%Y%m%d_%H%M%S')}_ae_{a.label}"
out.mkdir(parents=True)

cap = cv2.VideoCapture(a.index, cv2.CAP_DSHOW)
if not cap.isOpened():
    raise SystemExit("camera not available")
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 800)
cap.set(cv2.CAP_PROP_FPS, 10); cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUY2"))
for k, v in {"SHARPNESS": 0, "GAMMA": 100, "CONTRAST": 32, "BRIGHTNESS": 0, "BACKLIGHT": 0}.items():
    cap.set(getattr(cv2, "CAP_PROP_" + k), v)
ae_ok = cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.75)            # DSHOW: 0.75 = auto, 0.25 = manual


def grab():
    ok, f = cap.read()
    if not ok:
        raise SystemExit("grab failed")
    return cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float64)


t0 = time.time()
while time.time() - t0 < 4:
    grab()
rows, acc, n = [], None, 0
t0 = time.time()
while time.time() - t0 < a.seconds:
    g = grab()
    H, W = g.shape
    c2 = g[H // 4:3 * H // 4, W // 4:3 * W // 4]
    c4 = g[3 * H // 8:5 * H // 8, 3 * W // 8:5 * W // 8]
    rows.append(dict(t=time.time() - t0, mean=g.mean(), median=float(np.median(g)), centre_half=c2.mean(),
                     centre_quarter=c4.mean(), p5=float(np.percentile(g, 5)), p95=float(np.percentile(g, 95)),
                     clipped_pct=float((g >= 243).mean() * 100),
                     exposure_rb=cap.get(cv2.CAP_PROP_EXPOSURE), gain_rb=cap.get(cv2.CAP_PROP_GAIN)))
    acc = g if acc is None else acc + g
    n += 1
cap.release()
cv2.imwrite(str(out / "mean_frame.png"), (acc / n).round().astype(np.uint8))
summ = {k: float(np.mean([r[k] for r in rows])) for k in rows[0] if k != "t"}
summ["drift_mean"] = float(rows[-1]["mean"] - rows[0]["mean"])
(out / "ae.json").write_text(json.dumps(dict(label=a.label, ae_set_accepted=bool(ae_ok), frames=n,
                                             summary=summ, rows=rows), indent=1))
print(f"{a.label}: {n} frames | mean {summ['mean']:.1f} median {summ['median']:.1f} centre-1/2 "
      f"{summ['centre_half']:.1f} centre-1/4 {summ['centre_quarter']:.1f} | p5 {summ['p5']:.0f} p95 "
      f"{summ['p95']:.0f} clipped {summ['clipped_pct']:.1f}% | exposure readback {summ['exposure_rb']:.2f} "
      f"gain readback {summ['gain_rb']:.0f} | drift {summ['drift_mean']:+.1f} DN")
print("->", out)
