"""Find the payload's concentric white rings in mock B0332 frames and score the centre estimate.

    .venv/Scripts/python.exe -m s2r.eval.payload work/renders/payload_sweep [--scene payload_scene]

Detector (generic, and it never uses an absolute DN threshold, because the camera's tone curve, AE
and GAMMA move every level):
  1. adaptive threshold: each pixel against the mean of its 41x41 neighbourhood (+ a margin of
     0.5 x that neighbourhood's std), both polarities, so only LOCAL contrast matters;
  2. contours -> ellipse fits; keep closed, ellipse-shaped ones (area within 25% of the fitted
     ellipse, axis ratio > 0.6, 3-60 px semi-major);
  3. group ellipses whose centres agree within 2 px + 15% of the larger radius; a group with >= 2
     ellipses of different sizes is a concentric-ring candidate; the best group has the most ring
     sizes, then the largest total edge strength (gradient along the contours / the frame's median
     gradient), so weak noise blobs on flat ground lose to real ring edges.
     The centre is the mean of the group's ellipse centres.
Truth: the funnel's axis at the rings' mean height, projected through the calibrated camera
(pose from scene_meta.json; K + distortion from the intrinsics, as s2r.eval.field does).
Also reports the ring contrast: white band vs the black cone beside it, in DN and as CNR.
Writes <variant>/payload_eval.json + overlay_payload.png, and <sweep>/summary.md.
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from s2r.eval.field import camera_pose, project
from s2r.paths import INTRINSICS, SCENES
from s2r.scene.payload_model import GEOMETRY

ap = argparse.ArgumentParser()
ap.add_argument("sweep", type=Path)
ap.add_argument("--scene", default="payload_scene", help="scene name under work/scenes, or a scene folder")
a = ap.parse_args()
meta = json.loads((SCENES / a.scene / "scene_meta.json").read_text())   # an absolute a.scene wins
cal = json.loads((INTRINSICS).read_text())
K = np.array(cal["camera_matrix"], float)
dist = np.array(cal["dist_coeffs"], float).ravel()
bands = meta.get("ring_bands_m") or []
Z_RING = GEOMETRY["ring_z_m"]                         # funnel cone height at r ~ 9 cm (assets/payload/geometry.json)


def truth(h, ox, oy, lift=0.0):
    """True ring centre (px) and px per metre at the rings, camera straight down at height h above the
    soil; offsets are payload minus camera; lift = payload resting height (on grass)."""
    z = Z_RING + lift
    R, t = camera_pose([0, 0, h], [0, 0, 0], [0, 1, 0])
    return project([[ox, oy, z]], R, t, K, dist)[0][0], K[0, 0] / (h - z)


def ellipses(img):
    g = img.astype(np.float32)
    mu = cv2.blur(g, (41, 41))
    sd = np.sqrt(np.maximum(cv2.blur(g * g, (41, 41)) - mu * mu, 0))
    margin = 0.5 * sd
    # edge strength, relative to the frame's typical gradient: scores each contour (rings are strong
    # edges; noise blobs on flat ground are weak), so it stays free of absolute DN
    grad = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    gscale = float(np.median(grad)) + 1e-3
    out = []
    for pol in (1, -1):
        bw = ((pol * (g - mu)) > margin).astype(np.uint8)
        cs, _ = cv2.findContours(bw, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        for c in cs:
            if len(c) < 10:
                continue
            (cx, cy), (A, B), ang = cv2.fitEllipse(c)
            a_, b_ = max(A, B) / 2, min(A, B) / 2
            if not (3 <= a_ <= 150) or b_ / a_ < 0.6:
                continue
            area = cv2.contourArea(c)
            if abs(area - np.pi * a_ * b_) > 0.25 * np.pi * a_ * b_:
                continue
            pts = c[:, 0, :]
            strength = float(grad[pts[:, 1], pts[:, 0]].mean() / gscale)
            out.append((cx, cy, a_, b_, pol, strength, ang if A >= B else ang + 90.0))   # last: major-axis angle, deg
    return out


def best_group(E):
    best = None
    for i, e in enumerate(E):
        # centres agree within 2 px + 15% of the larger ellipse (parallax of the sloped cone and the
        # payload's side wall shift the outer ring's centre off nadir)
        grp = [f for f in E if np.hypot(f[0] - e[0], f[1] - e[1]) < 2.0 + 0.15 * max(e[2], f[2])]
        sizes = sorted({round(f[2]) for f in grp})
        if len(sizes) < 2:
            continue
        key = (len(sizes), sum(f[5] for f in grp))   # then total edge strength
        if best is None or key > best[0]:
            best = (key, grp)
    return best[1] if best else None


def band_contrast(img, c_true, px_per_m):
    """White band vs black cone, sampled on annuli around the TRUE centre."""
    yy, xx = np.mgrid[:img.shape[0], :img.shape[1]]
    rr = np.hypot(xx - c_true[0], yy - c_true[1]) / px_per_m          # plan-view metres
    w = np.zeros(img.shape, bool)
    for r0, r1 in bands:
        w |= (rr >= r0 + 0.005) & (rr < r1 - 0.005)                     # band interiors
    k = (rr >= 0.077) & (rr < 0.093)                                     # black gap between the bands
    if w.sum() < 5 or k.sum() < 5:
        return {}
    white, black = img[w].astype(float), img[k].astype(float)
    sd = max(black.std(), white.std(), 1e-6)
    return dict(white_dn=float(np.median(white)), black_dn=float(np.median(black)),
                contrast_dn=float(np.median(white) - np.median(black)),
                cnr=float((np.median(white) - np.median(black)) / sd),
                white_clipped=float(np.mean(white >= 241)))


rows = []
for v in sorted(p for p in a.sweep.iterdir() if (p / "3_mjpeg.png").is_file()):
    img = cv2.imread(str(v / "3_mjpeg.png"), cv2.IMREAD_GRAYSCALE)
    pj = v / "pose.json"
    pose = json.loads(pj.read_text()) if pj.is_file() else dict(height_m=meta["height_m"], offset_m=meta["offset_m"])
    c_true, px_per_m = truth(pose["height_m"], *pose["offset_m"], pose.get("lift_m", 0.0))
    E = ellipses(img)
    grp = best_group(E)
    res = dict(variant=v.name, truth_px=c_true.tolist(), n_ellipses=len(E), pose=pose,
               ring_radius_px=float(max((b[1] for b in bands), default=0) * px_per_m), **band_contrast(img, c_true, px_per_m))
    vj = v / "variant.json"
    if vj.is_file():
        res["exposure_ms"] = json.loads(vj.read_text())["exposure_s"] * 1000
    ov = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if grp:
        c = np.mean([[f[0], f[1]] for f in grp], 0)
        err = float(np.hypot(*(c - c_true)))
        res.update(found=bool(err < 3 or err / px_per_m < 0.03), centre_px=c.tolist(), err_px=err, err_cm=err / px_per_m * 100,
                   group=[dict(cx=f[0], cy=f[1], a=f[2], b=f[3], pol=f[4], strength=f[5], ang=f[6]) for f in grp])
        for f in grp:
            cv2.ellipse(ov, ((f[0], f[1]), (2 * f[2], 2 * f[3]), f[6]), (0, 255, 0) if f[4] > 0 else (255, 128, 0), 1)
    else:
        res.update(found=False)
    cv2.drawMarker(ov, tuple(int(round(x)) for x in c_true), (0, 0, 255), cv2.MARKER_CROSS, 8, 1)
    hw = int(max(40, 0.3 * px_per_m))                                    # 30 cm half-window
    x0, y0 = max(int(c_true[0]) - hw, 0), max(int(c_true[1]) - hw, 0)
    crop = ov[y0:y0 + 2 * hw, x0:x0 + 2 * hw]
    cv2.imwrite(str(v / "overlay_payload.png"), cv2.resize(crop, (320, 320), interpolation=cv2.INTER_NEAREST))
    (v / "payload_eval.json").write_text(json.dumps(res, indent=1))
    rows.append(res)

md = [f"# {a.sweep.name}: payload ring detection", "",
      f"Truth: funnel axis at z = {Z_RING} m, projected through the calibrated camera; bands {bands} m.", "",
      "| variant | height m | off nadir deg | yaw | outer ring px | exposure ms | white / black DN | CNR | white clipped | ellipses | found | centre error |",
      "|---|---|---|---|---|---|---|---|---|---|---|---|"]
for r in rows:
    ps = r["pose"]
    md.append(f"| {r['variant']} | {ps['height_m']:.2f} | {ps.get('off_nadir_deg', 0):.1f} | {ps.get('yaw_deg', 0):.0f} | "
              f"{r['ring_radius_px']:.1f} | {r.get('exposure_ms', ps.get('exposure_s', float('nan')) * 1000):.3f} | "
              f"{r.get('white_dn', float('nan')):.0f} / {r.get('black_dn', float('nan')):.0f} | {r.get('cnr', float('nan')):.1f} | "
              f"{100 * r.get('white_clipped', 0):.0f}% | {r['n_ellipses']} | {'yes' if r['found'] else 'no'} | "
              + (f"{r['err_px']:.2f} px = {r['err_cm']:.1f} cm |" if 'err_px' in r else "- |"))
(a.sweep / "summary.md").write_text("\n".join(md) + "\n")
print("\n".join(md))
