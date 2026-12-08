"""Lens distortion map for the twin: for every pixel of the real (distorted) B0332 image, where to
sample the ideal pinhole render.

The render is a pinhole camera with the principal point at the image centre and the focal length set
by PBRT's fov. The real camera has the calibrated K and Brown-Conrady distortion
(assets/camera/calibration/combined/intrinsics.json). For each real pixel we undistort it with the real
K/dist (OpenCV, iterative) and project it with the render K.

Output: assets/camera/distortion/map_<W>x<H>.mat with mapx, mapy (0-based pixel coordinates in the render),
plus the render K and the real K/dist used. render_payload.m warps the optical image with it before
the sensor, so distortion happens in the optics, as in the real camera.

    python scene/distortion_map.py [--width 1280 --height 800]
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.io import savemat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=800)
    ap.add_argument("--intrinsics", default=str(ROOT / "assets/camera/calibration/combined/intrinsics.json"))
    ap.add_argument("--meta", default=str(HERE / "payload_scene/scene_meta.json"),
                    help="scene_meta.json from write_pbrt_scene.py (render fov)")
    args = ap.parse_args()

    cal = json.load(open(args.intrinsics))
    K = np.array(cal["camera_matrix"], float)
    dist = np.array(cal["dist_coeffs"], float).ravel()
    W, H = args.width, args.height
    s = W / 1280.0                              # preview resolutions: same die, binned pixels
    Kr = K.copy()
    Kr[:2, :] *= s
    Kr[0, 2] = (K[0, 2] + 0.5) * s - 0.5        # pixel-centre convention under binning
    Kr[1, 2] = (K[1, 2] + 0.5) * s - 0.5

    meta = json.load(open(args.meta))
    vfov = float(next(meta[k] for k in ("fov_short_deg", "fov_deg", "fov") if k in meta))
    f_render = (H / 2) / np.tan(np.radians(vfov) / 2)
    Krender = np.array([[f_render, 0, (W - 1) / 2], [0, f_render, (H - 1) / 2], [0, 0, 1]])

    u, v = np.meshgrid(np.arange(W, dtype=np.float64), np.arange(H, dtype=np.float64))
    pts = np.stack([u.ravel(), v.ravel()], axis=1).reshape(-1, 1, 2)
    crit = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 50, 1e-10)
    und = getattr(cv2, "undistortPointsIter", None)          # OpenCV 4 name; OpenCV 5 takes criteria directly
    norm = (und(pts, Kr, dist, None, None, crit) if und else
            cv2.undistortPoints(pts, Kr, dist, None, None, criteria=crit)).reshape(-1, 2)   # ideal x/z, y/z
    mapx = (Krender[0, 0] * norm[:, 0] + Krender[0, 2]).reshape(H, W)
    mapy = (Krender[1, 1] * norm[:, 1] + Krender[1, 2]).reshape(H, W)

    # round-trip: re-distort the normalized rays with the real model; must land on the real pixels
    obj = np.column_stack([norm, np.ones(len(norm))])
    back, _ = cv2.projectPoints(obj, np.zeros(3), np.zeros(3), Kr, dist)
    err = np.abs(back.reshape(-1, 2) - pts.reshape(-1, 2)).max()

    inside = (mapx >= 0) & (mapx <= W - 1) & (mapy >= 0) & (mapy <= H - 1)
    out = ROOT / "assets" / "camera" / "distortion"
    out.mkdir(exist_ok=True)
    fn = out / f"map_{W}x{H}.mat"
    savemat(fn, {"mapx": mapx.astype(np.float32), "mapy": mapy.astype(np.float32),
                 "Krender": Krender, "Kreal": Kr, "dist": dist, "render_vfov_deg": vfov})
    print(f"render f {f_render:.2f} px (vfov {vfov:.3f} deg); real fx {Kr[0,0]:.2f} fy {Kr[1,1]:.2f} "
          f"cx {Kr[0,2]:.2f} cy {Kr[1,2]:.2f}")
    print(f"map x {mapx.min():.1f}..{mapx.max():.1f}, y {mapy.min():.1f}..{mapy.max():.1f} "
          f"(render 0..{W-1} x 0..{H-1}); real pixels inside the render: {inside.mean()*100:.2f}%")
    print(f"round-trip error {err:.2e} px")
    print(f"wrote {fn}")


if __name__ == "__main__":
    main()
