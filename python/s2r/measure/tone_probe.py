"""Tone-curve probe: which UVC controls shape the B0332's output curve, and is any setting linear?

Same flat setup as s2r.measure.ptc_capture flat. At gain 0 and a few exposures, sweeps GAMMA and CONTRAST
(one at a time, the other at its default) and records the centre mean and what the camera reads
back. If a setting makes signal-above-black double with each exposure doubling, that setting
gives linear output for photon-transfer measurements.

  s2r.measure.ptc_capture's defaults: GAMMA 100, CONTRAST 32, BRIGHTNESS 0, SHARPNESS 0.
usage: python -m s2r.measure.tone_probe [--index 1]  -> assets/camera/sensor/tone_probe.json
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from s2r.paths import CAMERA

ap = argparse.ArgumentParser()
ap.add_argument("--index", type=int, default=1)
ap.add_argument("--out", type=Path, default=CAMERA / "sensor" / "tone_probe.json")
a = ap.parse_args()
cap = cv2.VideoCapture(a.index, cv2.CAP_DSHOW)
if not cap.isOpened():
    raise SystemExit("camera not available")
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 800)
cap.set(cv2.CAP_PROP_FPS, 10); cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUY2"))
base = {"SHARPNESS": 0, "GAMMA": 100, "CONTRAST": 32, "BRIGHTNESS": 0, "BACKLIGHT": 0}
for k, v in base.items():
    cap.set(getattr(cv2, "CAP_PROP_" + k), v)
cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)
cap.set(cv2.CAP_PROP_GAIN, 0)


def centre_mean(n=4, settle=5):
    for _ in range(settle):
        cap.read()
    v = []
    for _ in range(n):
        ok, f = cap.read()
        if not ok:
            raise SystemExit("grab failed")
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)[350:450, 590:690]
        v.append(g.mean())
    return float(np.mean(v))


res = {"base": base, "sweeps": {}}
exps = [-12, -11, -10, -9]
for ctrl, values in (("GAMMA", [1, 50, 72, 100, 150, 200, 300, 500]),
                     ("CONTRAST", [0, 16, 32, 48, 64, 95])):
    rows = []
    for val in values:
        okset = cap.set(getattr(cv2, "CAP_PROP_" + ctrl), val)
        rb = cap.get(getattr(cv2, "CAP_PROP_" + ctrl))
        means = []
        for e in exps:
            cap.set(cv2.CAP_PROP_EXPOSURE, e)
            means.append(centre_mean())
        rows.append(dict(value=val, accepted=bool(okset), readback=rb, means=means))
        print(f"{ctrl:8s} {val:4d} set={okset!s:5s} readback={rb:6.1f}  centre mean at 2^{exps} s: "
              + " ".join(f"{m:6.1f}" for m in means), flush=True)
    cap.set(getattr(cv2, "CAP_PROP_" + ctrl), base[ctrl])
    res["sweeps"][ctrl] = rows
res["exposures"] = exps
cap.release()
a.out.parent.mkdir(parents=True, exist_ok=True)
a.out.write_text(json.dumps(res, indent=1))
print("DONE ->", a.out)
