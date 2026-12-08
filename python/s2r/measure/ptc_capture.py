"""Photon-transfer capture: dark or flat frames over a sweep of exposure times and gains.

Fully automatic once the scene is set up. All camera processing that can be fixed is fixed
(manual exposure, fixed gain, sharpening off, defaults for gamma/contrast/brightness), so every
setting is known. For each (gain, exposure) it discards a few frames while the camera settles,
then saves --frames frames losslessly (uncompressed YUY2, 1280 x 800).

  dark: lens cap on (plus tape if light leaks), room dim. Measures black level, read noise,
        dark signal and fixed-pattern noise.
  flat: lens cap off, one sheet of plain paper flat over the lens, the iPad showing a white image
        at full brightness pressed against the paper. Measures gain (DN per electron), the tone
        curve, saturation and photon noise. Vignetting from this setup is only approximate.

Output: <out>/g<gain>_e<exposure>/frame_##.png and <out>/meta.json
usage: python -m s2r.measure.ptc_capture dark|flat [--gains 0 50 100] [--frames 8]
"""
import argparse
import json
import os
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("mode", choices=["dark", "flat"])
ap.add_argument("--index", type=int, default=1)
ap.add_argument("--gains", type=int, nargs="+", default=[0, 25, 50, 75, 100])
ap.add_argument("--exposures", type=int, nargs="+", default=list(range(-13, -3)),
                help="DirectShow exposure values: 2**e seconds (-13 = 0.12 ms ... -4 = 62.5 ms)")
ap.add_argument("--sharpness", type=int, default=0, help="camera sharpening (0 = off; default camera value is 3)")
ap.add_argument("--frames", type=int, default=8, help="frames saved per setting")
ap.add_argument("--settle", type=int, default=6, help="frames discarded after each change")
ap.add_argument("--out", type=Path)
args = ap.parse_args()
out = args.out or (Path(os.environ.get("TEMP", ".")) / "sim2real" / "captures"
                   / f"{datetime.now():%Y%m%d_%H%M%S}_ptc_{args.mode}")
out.mkdir(parents=True, exist_ok=True)

cap = cv2.VideoCapture(args.index, cv2.CAP_DSHOW)
if not cap.isOpened():
    raise SystemExit(f"no camera at index {args.index} (is another program using it?)")
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 800)
cap.set(cv2.CAP_PROP_FPS, 10)
cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUY2"))   # FOURCC last (DirectShow)
fixed = {"SHARPNESS": args.sharpness, "GAMMA": 100, "CONTRAST": 32, "BRIGHTNESS": 0, "BACKLIGHT": 0}
for k, v in fixed.items():
    cap.set(getattr(cv2, "CAP_PROP_" + k), v)
cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)                         # manual exposure


def grab(n):
    frames = []
    for _ in range(n):
        ok, f = cap.read()
        if not ok:
            raise SystemExit("camera frame grab failed")
        frames.append(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY))
    return frames


meta = dict(mode=args.mode, fixed=fixed, frames=args.frames, settings=[], started=f"{datetime.now():%Y-%m-%d %H:%M:%S}")
total = len(args.gains) * len(args.exposures)
print(f"{args.mode} sweep: {total} settings x {args.frames} frames, about {total * (args.frames + args.settle) / 10 / 60:.0f} min. "
      f"Don't touch the camera or the scene until it says DONE.")
k = 0
for g in args.gains:
    cap.set(cv2.CAP_PROP_GAIN, g)
    for e in args.exposures:
        cap.set(cv2.CAP_PROP_EXPOSURE, e)
        grab(args.settle)
        frames = grab(args.frames)
        d = out / f"g{g:03d}_e{e:+03d}"
        d.mkdir(exist_ok=True)
        for i, f in enumerate(frames):
            cv2.imwrite(str(d / f"frame_{i:02d}.png"), f)
        st = np.stack(frames).astype(float)
        mean, sat = float(st.mean()), float((st >= 255).mean() * 100)
        temporal = float(np.sqrt(np.var(st[0] - st[1]) / 2))       # pair difference removes fixed pattern
        readback = dict(gain=cap.get(cv2.CAP_PROP_GAIN), exposure=cap.get(cv2.CAP_PROP_EXPOSURE))
        meta["settings"].append(dict(gain=g, exposure=e, t_s=2.0 ** e, folder=d.name, mean=mean,
                                     temporal_noise=temporal, saturated_pct=sat, readback=readback))
        k += 1
        print(f"  [{k:2d}/{total}] gain {g:3d}  exposure 2^{e} s = {2.0 ** e * 1000:7.2f} ms   "
              f"mean {mean:6.1f}  noise {temporal:5.2f}  saturated {sat:5.1f}%", flush=True)

cap.release()
(out / "meta.json").write_text(json.dumps(meta, indent=1))
means = [s["mean"] for s in meta["settings"]]
print(f"DONE. {k} settings saved to {out}")
if args.mode == "dark":   # black level depends on gain; a light leak shows as a rise with exposure at one gain
    rise = max(max(s["mean"] for s in meta["settings"] if s["gain"] == g) -
               min(s["mean"] for s in meta["settings"] if s["gain"] == g) for g in args.gains)
    if rise > 3:
        print(f"CHECK: dark level rises {rise:.1f} DN with exposure: light may be leaking past the cap. Add tape and rerun.")
if args.mode == "flat":
    sats = [s["saturated_pct"] for s in meta["settings"]]
    if max(sats) < 50:
        print("CHECK: never reached saturation: remove a paper layer or raise the iPad brightness, then rerun.")
    if min(means) > 120:
        print("CHECK: too bright even at the shortest exposure: add a sheet of paper, then rerun.")
