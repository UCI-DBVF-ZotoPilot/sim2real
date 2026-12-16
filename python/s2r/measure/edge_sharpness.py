"""Lens sharpness from the calibration frames: edge blur vs distance and position in the image.

Each perimeter black square of the ChArUco board has an outer edge against the white screen
margin. That is a straight black-to-white edge at a known pose (from the calibration). For every
such edge, pixels near it are binned by their signed distance to the edge line (the slanted-edge
idea), and an error-function edge is fitted:

    I(d) = a + b * (1 + erf((d - d0) / (sqrt(2) * sigma))) / 2

sigma (in camera pixels) is the width of an equivalent Gaussian blur. MTF50 for a Gaussian is
0.1874 / sigma cycles/pixel. The residual near the edge shows sharpening overshoot, if any.

Then sigma is fitted against distance with a defocus model:
    sigma^2 = s0^2 + (G * |1/z - 1/z_focus|)^2
where s0 is the in-focus blur (lens + pixel + camera processing) and G sets the defocus growth.

Caveats, all of which make the measured blur an upper bound on the lens's own blur:
  * the frames are gamma-encoded (camera tone curve) and sharpened (SHARPNESS=3);
  * the iPad's matte protector blurs the target by ~0.1-0.2 mm, worth ~0.2-0.5 camera px at 0.3 m;
  * the board was 0.22-0.8 m away, much closer than flight distance.
For the flight PSF, image an edge at 5-10 m (see the README).

usage: python -m s2r.measure.edge_sharpness <intrinsics.json> [--out assets/camera/optics/edge_sharpness]
"""
import argparse
import json
import os
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.special import erf
from s2r.paths import CAMERA

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("intrinsics", type=Path, help="intrinsics.json from s2r.measure.calibrate (lists the frames used)")
ap.add_argument("--captures", type=Path, help="folder holding the capture folders (default: their recorded paths)")
ap.add_argument("--out", type=Path, default=CAMERA / "optics" / "edge_sharpness")
args = ap.parse_args()

cal = json.loads(args.intrinsics.read_text())
K, dist = np.array(cal["camera_matrix"]), np.array(cal["dist_coeffs"])
b = cal["board"]
sx, sy = b["squares_x"], b["squares_y"]
D = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, b["dictionary"]))
board = cv2.aruco.CharucoBoard((sx, sy), b["square_mm"], b["marker_mm"], D)
det = cv2.aruco.CharucoDetector(board)
S = b["square_mm"]
roots = {Path(p).name: Path(os.path.expandvars(p)) for p in cal["frames"]}   # stored as %USERPROFILE%\...

# perimeter squares and the outer edge of each: (square col, row, edge as two board points, outward normal)
edges = []
for i in range(sx):
    edges.append((i, 0, (i, 0), (i + 1, 0), (0, -1)))
    edges.append((i, sy - 1, (i, sy), (i + 1, sy), (0, 1)))
for j in range(sy):
    edges.append((0, j, (0, j), (0, j + 1), (-1, 0)))
    edges.append((sx - 1, j, (sx, j), (sx, j + 1), (1, 0)))


def fit_edge(d, v):
    """Fit the erf edge; return sigma, amplitude, residual overshoot, rms."""
    lo, hi = np.percentile(v, 5), np.percentile(v, 95)
    p0 = [lo, hi - lo, 0.0, 1.0]
    f = lambda p: p[0] + p[1] * 0.5 * (1 + erf((d - p[2]) / (np.sqrt(2) * abs(p[3]))))
    r = least_squares(lambda p: f(p) - v, p0, loss="soft_l1", f_scale=3.0)
    p = r.x
    res = v - f(p)
    near = np.abs(d - p[2]) < 4 * abs(p[3]) + 1
    # overshoot: mean residual on the bright side just past the edge, relative to the step
    bright = (d - p[2]) * np.sign(p[1]) > 0
    zone = near & bright & (np.abs(d - p[2]) > abs(p[3]))
    over = float(np.mean(res[zone]) / abs(p[1])) if zone.sum() > 10 else np.nan
    return abs(p[3]), p[1], over, float(np.sqrt(np.mean(res ** 2)))


rows = []
for name in cal["views_used"]:
    folder, fname = name.split("/")
    root = (args.captures / folder) if args.captures else roots[folder]
    g = cv2.imread(str(root / fname), cv2.IMREAD_GRAYSCALE)
    if g is None:
        continue
    c, ids, _, _ = det.detectBoard(g)
    if ids is None or len(ids) < 12:
        continue
    obj, img = board.matchImagePoints(c.reshape(-1, 1, 2), ids.reshape(-1, 1))
    ok, rvec, tvec = cv2.solvePnP(obj, img, K, dist)
    R = cv2.Rodrigues(rvec)[0]
    h, w = g.shape
    for (ci, cj, p, q, n) in edges:
        p, q, n = np.array(p, float), np.array(q, float), np.array(n, float)
        # keep only black perimeter squares: sample the square centre and the margin outside
        centre = (np.array([ci + 0.5, cj + 0.5]))
        outside = (p + q) / 2 + 0.15 * n
        pts = np.array([[*centre, 0], [*outside, 0]]) * S
        im = cv2.projectPoints(pts, rvec, tvec, K, dist)[0].reshape(-1, 2)
        if not ((im >= 2).all() and (im[:, 0] < w - 2).all() and (im[:, 1] < h - 2).all()):
            continue
        vc, vo = int(g[int(im[0, 1]), int(im[0, 0])]), int(g[int(im[1, 1]), int(im[1, 0])])
        if not (vo > vc + 60):
            continue
        # band around the middle 70% of the edge: 0.25 squares outward (margin), 0.4 inward (black)
        t = q - p
        a, bpt = p + 0.15 * t, p + 0.85 * t
        quad = np.array([a + 0.25 * n, bpt + 0.25 * n, bpt - 0.4 * n, a - 0.4 * n])
        qi = cv2.projectPoints(np.c_[quad, np.zeros(4)] * S, rvec, tvec, K, dist)[0].reshape(-1, 2)
        x0, y0 = np.floor(qi.min(0)).astype(int)
        x1, y1 = np.ceil(qi.max(0)).astype(int)
        if x0 < 0 or y0 < 0 or x1 >= w or y1 >= h:
            continue
        mask = np.zeros((y1 - y0 + 1, x1 - x0 + 1), np.uint8)
        cv2.fillConvexPoly(mask, np.round(qi - [x0, y0]).astype(np.int32), 1)
        yy, xx = np.nonzero(mask)
        vals = g[yy + y0, xx + x0].astype(float)
        if (vals >= 250).mean() > 0.02:
            continue                                      # clipped white side: edge shape unreliable
        # the edge line in the image (locally straight over 70% of a square)
        e = cv2.projectPoints(np.array([[*a, 0], [*bpt, 0]]) * S, rvec, tvec, K, dist)[0].reshape(-1, 2)
        dvec = e[1] - e[0]
        L = np.linalg.norm(dvec)
        if L < 15:
            continue
        nrm = np.array([-dvec[1], dvec[0]]) / L
        dd = (np.c_[xx + x0, yy + y0] - e[0]) @ nrm
        out_im = cv2.projectPoints(np.array([[*((a + bpt) / 2 + 0.2 * n), 0]]) * S, rvec, tvec, K, dist)[0].reshape(2)
        if (out_im - e[0]) @ nrm < 0:
            dd = -dd                                      # positive = towards the white margin
        ang = np.degrees(np.arctan2(dvec[1], dvec[0])) % 90
        if min(ang, 90 - ang) < 2:
            continue                                      # too close to the pixel grid for sub-pixel sampling
        sigma, amp, over, rms = fit_edge(dd, vals)
        mid = (e[0] + e[1]) / 2
        zc = (R @ np.array([*((a + bpt) / 2), 0]) * S + tvec.ravel())[2]
        # obliquity: how steeply the board is seen at this edge (foreshortening across the edge)
        rows.append(dict(frame=name, x=float(mid[0]), y=float(mid[1]), z_m=float(zc / 1000), sigma=sigma,
                         step=float(amp), overshoot=over, rms=rms, angle=float(ang),
                         r_norm=float(np.hypot((mid[0] - K[0, 2]) / K[0, 0], (mid[1] - K[1, 2]) / K[1, 1]))))

args.out.mkdir(parents=True, exist_ok=True)
(args.out / "edges.json").write_text(json.dumps(rows, indent=1))
z = np.array([r["z_m"] for r in rows])
s = np.array([r["sigma"] for r in rows])
rn = np.array([r["r_norm"] for r in rows])
ov = np.array([r["overshoot"] for r in rows])
good = (s > 0.2) & (s < 6)
print(f"{len(rows)} edges from {len(set(r['frame'] for r in rows))} frames ({(~good).sum()} implausible fits dropped)")
z, s, rn, ov = z[good], s[good], rn[good], ov[good]

for lo, hi in [(0.2, 0.26), (0.26, 0.3), (0.3, 0.35), (0.35, 0.45), (0.45, 0.6), (0.6, 0.85)]:
    m = (z >= lo) & (z < hi)
    if m.sum():
        print(f"  z {lo:.2f}-{hi:.2f} m: n={m.sum():4d}  sigma median {np.median(s[m]):.2f} px "
              f"(IQR {np.percentile(s[m], 25):.2f}-{np.percentile(s[m], 75):.2f})  MTF50 {0.1874 / np.median(s[m]):.3f} cy/px")
mid = (z > 0.27) & (z < 0.34)
for lo, hi in [(0, 0.2), (0.2, 0.4), (0.4, 0.55), (0.55, 0.9)]:
    m = mid & (rn >= lo) & (rn < hi)
    if m.sum():
        print(f"  at 0.27-0.34 m, image radius {lo:.2f}-{hi:.2f} (x focal length): n={m.sum():4d}  sigma {np.median(s[m]):.2f} px")
print(f"  sharpening overshoot (bright side, fraction of step): median {np.nanmedian(ov):+.3f}")


def model(p, z):
    s0, G, inv_zf = p
    return np.sqrt(s0 ** 2 + (G * np.abs(1 / z - inv_zf)) ** 2)


fit = least_squares(lambda p: model(p, z) - s, [1.0, 0.5, 0.2], loss="soft_l1", f_scale=0.2,
                    bounds=([0, 0, 0], [5, 50, 1 / 0.2]))
s0, G, inv_zf = fit.x
zf = np.inf if inv_zf < 1e-3 else 1 / inv_zf
print(f"\ndefocus fit: in-focus blur s0 = {s0:.2f} px, G = {G:.3f} px*m, focus distance {zf:.2f} m")
for zz in [0.3, 1.0, 3.0, 9.14]:
    print(f"  predicted sigma at {zz:5.2f} m: {model(fit.x, zz):.2f} px   (MTF50 {0.1874 / model(fit.x, zz):.3f} cy/px)")
summary = dict(n_edges=int(good.sum()), s0_px=s0, G_px_m=G, focus_m=zf,
               predicted_sigma_px={str(zz): float(model(fit.x, zz)) for zz in [0.3, 1.0, 3.0, 9.14]},
               overshoot_median=float(np.nanmedian(ov)), caveats="upper bound: gamma-encoded, sharpened, "
               "matte-protector blur on target, 0.22-0.8 m only")
(args.out / "summary.json").write_text(json.dumps(summary, indent=2))

# plot: sigma vs distance with the fit (cv2 drawing, no matplotlib)
W, H = 900, 520
img = np.full((H, W, 3), 255, np.uint8)
zx = lambda v: int(70 + (v - 0.2) / 0.65 * (W - 100))
sy_ = lambda v: int(H - 50 - v / 4.0 * (H - 90))
for v in np.arange(0, 4.01, 0.5):
    cv2.line(img, (70, sy_(v)), (W - 30, sy_(v)), (230, 230, 230), 1)
    cv2.putText(img, f"{v:.1f}", (30, sy_(v) + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1)
for v in np.arange(0.2, 0.86, 0.1):
    cv2.putText(img, f"{v:.1f}", (zx(v) - 12, H - 25), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1)
for zi, si in zip(z, s):
    cv2.circle(img, (zx(zi), sy_(si)), 2, (200, 120, 40), -1)
zs = np.linspace(0.2, 0.85, 200)
cv2.polylines(img, [np.array([(zx(a), sy_(model(fit.x, a))) for a in zs], np.int32)], False, (0, 0, 200), 2)
cv2.putText(img, "edge blur sigma (px) vs board distance (m); red = defocus fit", (70, 25),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1)
cv2.imwrite(str(args.out / "sigma_vs_distance.png"), img)
print(f"wrote {args.out}")
