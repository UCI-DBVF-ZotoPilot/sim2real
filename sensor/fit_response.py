"""Recover the B0332's tone curve, then do photon transfer on LINEARISED values.

    .venv/Scripts/python.exe sensor/fit_response.py FLAT_CAPTURE_DIR

The camera applies an internal tone curve f (UVC GAMMA/CONTRAST shape it; even the 22 DN black
level is f's output for the sensor pedestal), so output DN is not proportional to light.
1. Debevec-Malik (OpenCV CalibrateDebevec) on the gain-0 exposure sweep: exposure times 2^e s
   (assumed exact), pixels spread over the flat's ~40% illumination range -> the inverse response
   g = f^-1 on 0..255, up to a scale. Scale fixed so that linear units = output DN near black
   (unit slope at the black level), offset so that the black level maps to 0.
2. Photon transfer: for each unsaturated setting, map pixels through g, then temporal variance of
   frame pairs vs mean linear signal. var = mean * c + read^2, with c = linear units per electron
   in the shot-noise regime -> conversion gain, read noise in electrons, full well = linear value
   at the gain-0 plateau / c.
3. Gain law: linear signal at fixed exposure for each gain / gain 0.
Writes assets/camera/sensor/response.json (+ response.png).
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("capture", type=Path)
ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "assets" / "camera" / "sensor" / "response.json")
a = ap.parse_args()
meta = json.loads((a.capture / "meta.json").read_text())
dark = json.loads((a.out.parent / "dark.json").read_text())["per_gain"]


def load(s):
    fs = sorted((a.capture / s["folder"]).glob("frame_*.png"))
    return np.stack([cv2.imread(str(f), cv2.IMREAD_GRAYSCALE) for f in fs])


# ---- 1. inverse response from the gain-0 sweep (frames mean-averaged per exposure) ----
g0 = [s for s in meta["settings"] if s["gain"] == 0 and s["mean"] < 242]
imgs = [np.repeat(load(s).mean(0).round().astype(np.uint8)[:, :, None], 3, 2) for s in g0]
times = np.array([s["t_s"] for s in g0], np.float32)
cal = cv2.createCalibrateDebevec(samples=600, lambda_=20.0, random=True)
resp = cal.process(imgs, times)[:, 0, 0].astype(np.float64)       # linear radiance*time per DN, arbitrary scale
lnE = np.log(resp)
black = dark["0"]["black"]
zb = int(round(black))
# unit slope at black: d(lin)/dz = 1 there
slope = (resp[zb + 3] - resp[zb - 3]) / 6
lin = (resp - np.interp(black, np.arange(256), resp)) / slope        # g(z): linear DN-equivalents, 0 at black
print(f"used exposures (ms): {np.round(times * 1000, 3).tolist()}")
print("inverse response g(z) (linear DN-equivalents above black):")
for z in (10, 22, 30, 40, 60, 80, 100, 130, 160, 190, 220, 243, 255):
    print(f"  z={z:3d} -> {lin[z]:8.1f}   (slope dg/dz {np.gradient(lin)[z]:5.2f})")


# ---- 2. photon transfer on linearised values ----
def g(z):
    return lin[z]


rows = []
for s in meta["settings"]:
    if s["mean"] >= 240 or s["saturated_pct"] > 0.5:
        continue
    st = load(s)[:, 350:450, 590:690]
    L = g(st)                                                       # linear per pixel
    d = np.diff(L, axis=0)
    var = float(d.var(axis=(1, 2)).mean() / 2)
    blk = g(np.array(int(round(dark[str(s["gain"])]["black"]))).clip(0, 255)) if s["gain"] == 0 else None
    rows.append(dict(gain=s["gain"], t_ms=s["t_s"] * 1000, mean_dn=float(st.mean()),
                     lin=float(L.mean()), var_lin=var))
print("\ngain  t_ms   meanDN   linear   var_lin   var/lin")
for r in rows:
    print(f"{r['gain']:4d} {r['t_ms']:6.2f} {r['mean_dn']:7.1f} {r['lin']:8.1f} {r['var_lin']:9.2f} "
          f"{r['var_lin'] / max(r['lin'], 1e-9):8.4f}")

out = dict(capture=str(a.capture), black_dn=black, inverse_response=lin.tolist(),
           exposures_ms=(times * 1000).tolist(), ptc=rows)
r0 = [r for r in rows if r["gain"] == 0 and r["lin"] > 5]
if len(r0) >= 3:
    A = np.c_[[r["lin"] for r in r0], np.ones(len(r0))]
    (c, rd2), *_ = np.linalg.lstsq(A, [r["var_lin"] for r in r0], rcond=None)
    plateau = float(lin[243])
    out["gain0"] = dict(lin_per_e=float(c), e_per_lin=float(1 / c) if c > 0 else None,
                        read_var_lin=float(rd2), full_well_e=float(plateau / c) if c > 0 else None,
                        plateau_lin=plateau)
    print(f"\ngain 0: var = {c:.4f} * lin + {rd2:.2f}  ->  {1 / c:.1f} e- per linear DN; "
          f"plateau (243 DN) = {plateau:.0f} linear -> full well ~{plateau / c:.0f} e-")
# ---- 3. gain law at fixed exposure ----
law = {}
for t in sorted({r["t_ms"] for r in rows}):
    base = [r for r in rows if r["t_ms"] == t and r["gain"] == 0]
    if not base or base[0]["lin"] < 5:
        continue
    law[f"{t:.3f}"] = {r["gain"]: r["lin"] / base[0]["lin"] for r in rows if r["t_ms"] == t}
print("\ngain law (linear signal / gain-0 signal) per exposure:", json.dumps(law, indent=None))
out["gain_law"] = law
a.out.write_text(json.dumps(out, indent=1))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
z = np.arange(256)
ax[0].plot(lin[z], z, "b-")
ax[0].plot([0, lin[243]], [black, 243], "k--", lw=0.8, label="linear through black..plateau")
ax[0].set_xlabel("linear signal (DN-equivalents above black)"); ax[0].set_ylabel("output DN")
ax[0].set_title("recovered tone curve f (GAMMA 100, CONTRAST 32)", fontsize=9); ax[0].legend(fontsize=7)
for gn in sorted({r["gain"] for r in rows}):
    rr = [r for r in rows if r["gain"] == gn]
    ax[1].plot([r["lin"] for r in rr], [r["var_lin"] for r in rr], "o-", label=f"gain {gn}")
ax[1].set_xlabel("linear signal"); ax[1].set_ylabel("temporal variance (linear units²)")
ax[1].set_title("photon transfer after linearising: straight lines = shot noise", fontsize=9)
ax[1].legend(fontsize=7)
fig.tight_layout(); fig.savefig(a.out.with_name("response.png"), dpi=110)
print("wrote", a.out)
