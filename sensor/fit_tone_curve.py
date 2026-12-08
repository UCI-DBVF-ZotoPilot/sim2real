"""Recover the B0332's internal tone curve f from a flat sweep, in LINEAR space (pedestal-safe).

    .venv/Scripts/python.exe sensor/fit_tone_curve.py FLAT_CAPTURE_DIR [--gain 0]

Model: output z = f(a_b * t). t = exposure (2^e s, assumed exact), a_b = fixed relative illumination
of image block b (the flat varies ~+-35% over the frame), f monotone with f(0) = measured black
level. s = a_b * t is the signal above the sensor pedestal, so no pedestal value is needed
(Debevec-Malik in log space failed on it, sensor/VALIDATION.md). Alternating fit: f by isotonic
regression on (s, z); a_b by 1-D least squares per block; centre block a = 1 fixes the scale.
Units of s: centre-block signal at the shortest exposure = 1.

Then photon transfer through f: sigma_z = f'(s) sigma_s  =>  var_s = (sigma_z / f'(s))^2 =
s / k + r^2, with k = s-units -> electrons per s-unit is 1/slope.
Cross-check: the same f must linearise the other gains with ONE gain factor across exposures.
Writes assets/camera/sensor/tone_curve.json and tone_curve.png.
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.interpolate import PchipInterpolator

ap = argparse.ArgumentParser()
ap.add_argument("capture", type=Path)
ap.add_argument("--gain", type=int, default=0)
ap.add_argument("--block", type=int, default=40)
ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "assets" / "camera" / "sensor" / "tone_curve.json")
a = ap.parse_args()
meta = json.loads((a.capture / "meta.json").read_text())
dark = json.loads((a.out.parent / "dark.json").read_text())["per_gain"]
B = a.block


def load(s):
    fs = sorted((a.capture / s["folder"]).glob("frame_*.png"))
    return np.stack([cv2.imread(str(f), cv2.IMREAD_GRAYSCALE) for f in fs]).astype(np.float64)


def blocks(img):
    H, W = img.shape[-2:]
    h, w = H // B, W // B
    return img[..., :h * B, :w * B].reshape(*img.shape[:-2], h, B, w, B).mean((-3, -1))


def pav(y, w):
    """Weighted isotonic (non-decreasing) regression, pool-adjacent-violators."""
    v, ww, n = list(y), list(w), [1] * len(y)
    i = 0
    while i < len(v) - 1:
        if v[i] > v[i + 1]:
            tot = ww[i] + ww[i + 1]
            v[i] = (v[i] * ww[i] + v[i + 1] * ww[i + 1]) / tot
            ww[i] = tot; n[i] += n[i + 1]
            del v[i + 1], ww[i + 1], n[i + 1]
            i = max(i - 1, 0)
        else:
            i += 1
    return np.repeat(v, n)


sets = [s for s in meta["settings"] if s["gain"] == a.gain]
black = dark[str(a.gain)]["black"]
Z, T = [], []
for s in sets:
    st = load(s)
    Z.append(blocks(st.mean(0)))
    T.append(s["t_s"] / sets[0]["t_s"])                 # in units of the shortest exposure
Z, T = np.array(Z), np.array(T)                         # Z: (nExp, h, w)
nE, h, w = Z.shape
ok = (Z < 241.5)                                        # drop clipped (gain 0 plateau 243)
# initial a_b: ratio of block to centre at a mid exposure
mid = np.argmin(np.abs(Z.reshape(nE, -1).mean(1) - 90))
cb = (h // 2, w // 2)
A = (Z[mid] - black) / (Z[mid][cb] - black)
for it in range(30):
    S = A[None] * T[:, None, None]
    s, z = S[ok], Z[ok]
    o = np.argsort(s)
    s_sorted = np.r_[0.0, s[o]]
    z_fit = pav(np.r_[black, z[o]], np.r_[1e3, np.ones(len(o))])   # f(0) = black, heavily weighted
    # smooth monotone f: means of the isotonic fit in ~20 quantile bins, PCHIP through them
    edges = np.quantile(s_sorted[1:], np.linspace(0, 1, 21))
    bs = [0.0] + [s_sorted[1:][(s_sorted[1:] >= lo) & (s_sorted[1:] <= hi)].mean() for lo, hi in zip(edges[:-1], edges[1:])]
    bz = [black] + [z_fit[1:][(s_sorted[1:] >= lo) & (s_sorted[1:] <= hi)].mean() for lo, hi in zip(edges[:-1], edges[1:])]
    bs, bz = np.array(bs), np.maximum.accumulate(np.array(bz))
    pc = PchipInterpolator(bs, bz, extrapolate=False)
    nodes = np.linspace(0, bs[-1], 400)
    fz = pc(nodes)
    f = lambda x: np.interp(x, nodes, fz)
    # update a_b by grid search around current value
    grid = np.linspace(0.85, 1.15, 61)
    newA = A.copy()
    for i in range(h):
        for j in range(w):
            m = ok[:, i, j]
            if m.sum() < 2:
                continue
            err = [np.sum((f(A[i, j] * g * T[m]) - Z[m, i, j]) ** 2) for g in grid]
            newA[i, j] = A[i, j] * grid[int(np.argmin(err))]
    newA /= newA[cb]
    delta = np.abs(newA - A).max()
    A = newA
    if delta < 1e-4:
        break
res = Z[ok] - f((A[None] * T[:, None, None])[ok])
print(f"converged after {it + 1} iterations; residual rms {res.std():.2f} DN over {ok.sum()} block-points; "
      f"illumination range a = {A.min():.2f}..{A.max():.2f}")
smax = nodes[-1]
print("tone curve f(s)  [s = signal above pedestal, centre@0.12ms = 1]:")
for sv in (0, 0.5, 1, 2, 4, 8, 12, 16, 24, 32, min(40, smax)):
    print(f"  s={sv:5.1f} -> z={f(sv):6.1f}")

# ---- photon transfer through f, centre 100x100 patch, all gains -------------------------------------------
fd = lambda x, e=0.5: (f(x + e) - f(np.maximum(x - e, 0))) / (x + e - np.maximum(x - e, 0))
finv = lambda zz: np.interp(zz, fz, nodes)               # fz is non-decreasing
rows = []
for s in meta["settings"]:
    st = load(s)[:, 350:450, 590:690]
    if st.mean() > 240 or (st >= 255).mean() > 0.005:
        continue
    zm = st.mean()
    sv = float(finv(zm))
    slope = float(fd(sv))
    dz = np.diff(st, axis=0)
    varz = float(dz.var(axis=(1, 2)).mean() / 2)
    rows.append(dict(gain=s["gain"], t_ms=s["t_s"] * 1000, z=float(zm), s=sv, dzds=slope, var_z=varz,
                     var_s=varz / max(slope, 1e-6) ** 2))
print("\ngain  t_ms     z      s     dz/ds   var_z    var_s")
for r in rows:
    print(f"{r['gain']:4d} {r['t_ms']:6.2f} {r['z']:6.1f} {r['s']:6.2f} {r['dzds']:7.2f} {r['var_z']:7.2f} {r['var_s']:8.4f}")
print("\ngain structure: s at each gain inverted two ways; G = s_gain / s_gain0 at the same exposure")
print("  A: curve applied to everything (z = f(G s))   B: black offset added after the curve (z = f(G s) + db)")
s0 = {round(r["t_ms"], 3): r["s"] for r in rows if r["gain"] == 0}
law = {}
for r in rows:
    if r["gain"] == 0 or round(r["t_ms"], 3) not in s0:
        continue
    db = dark[str(r["gain"])]["black"] - black
    sB = float(finv(r["z"] - db))
    gA, gB = r["s"] / s0[round(r["t_ms"], 3)], sB / s0[round(r["t_ms"], 3)]
    law.setdefault(r["gain"], []).append((r["t_ms"], gA, gB))
for gn, v in law.items():
    print(f"  gain {gn:3d}: " + "  ".join(f"{t:.2f}ms A {ga:5.2f} B {gb:5.2f}" for t, ga, gb in v))
out = dict(capture=str(a.capture), gain=a.gain, black=black, s_nodes=nodes.tolist(), z_nodes=fz.tolist(),
           illumination=A.tolist(), residual_rms_dn=float(res.std()), ptc=rows,
           gain_law={str(k): v for k, v in law.items()})
a.out.write_text(json.dumps(out, indent=1))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
S = A[None] * T[:, None, None]
ax[0].plot(S[ok], Z[ok], ".", ms=2, alpha=0.3, label="blocks x exposures")
xx = np.linspace(0, smax, 400)
ax[0].plot(xx, f(xx), "r-", label="fitted f")
ax[0].set_xlabel("signal above pedestal s (centre @ 0.12 ms = 1)"); ax[0].set_ylabel("output DN")
ax[0].set_title(f"B0332 tone curve, gain {a.gain}, GAMMA 100 / CONTRAST 32", fontsize=9); ax[0].legend(fontsize=7)
for gn in sorted({r["gain"] for r in rows}):
    rr = [r for r in rows if r["gain"] == gn]
    ax[1].plot([r["s"] for r in rr], [r["var_s"] for r in rr], "o-", label=f"gain {gn}")
ax[1].set_xlabel("s"); ax[1].set_ylabel("temporal variance in s-units²")
ax[1].set_title("photon transfer through f", fontsize=9); ax[1].legend(fontsize=7)
fig.tight_layout(); fig.savefig(a.out.with_name("tone_curve.png"), dpi=110)
print("wrote", a.out)
