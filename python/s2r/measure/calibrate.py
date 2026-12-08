"""Lens calibration from ChArUco frames (OpenCV 5.1): intrinsics, distortion, and a quality report.

Steps:
  1. vet      detect corners in every frame. Reject frames with too few corners or a clipped board
              (saturated white squares bias the corner positions).
  2. dedupe   drop near-duplicate frames (same board position to within --dup-px). Holding SPACE
              saves many copies of one pose, which would weight that pose unfairly.
  3. fit      cv2.calibrateCameraExtended, then repeatedly drop views whose reprojection error is
              an outlier (median + 3 x MAD) and refit.
  4. check    hold-out test: refit without every 5th view and measure the error on those views.
              Report coverage (where corners landed in the image) and tilt diversity (needed to
              separate focal length from distance).

Both the standard 5-coefficient distortion model and the 8-coefficient rational model are fitted.
The standard model is saved unless --model rational is given. The report says whether the
rational model is worth it.

Outputs (assets/camera/calibration/<capture folder name>/):
  intrinsics.json   camera matrix, distortion, uncertainties, errors, everything used
  report.png        coverage of the image, plus residual vectors (magnified) for every used corner
usage: python -m s2r.measure.calibrate <capture folder> [more folders] --board assets/targets/ipad_pro_11_m2_charuco.json [--model standard|rational]
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from s2r.paths import CAMERA

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("frames", type=Path, nargs="+", help="folder(s) of frame_###.png from s2r.measure.live_capture")
ap.add_argument("--board", type=Path, required=True, help="board JSON (from make_*_board.py)")
ap.add_argument("--model", choices=["standard", "rational"], default="standard")
ap.add_argument("--min-corners", type=int, default=12, help="edge views often show only part of the board")
ap.add_argument("--max-board-sat", type=float, default=15.0,
                help="max %% of board pixels at >= 250 (tested: including frames up to ~6%% clipped "
                     "moved the result < 0.1 px)")
ap.add_argument("--dup-px", type=float, default=4.0, help="frames whose shared corners moved less than this are duplicates")
ap.add_argument("--out", type=Path, help="default: assets/camera/calibration/<frames folder name>")
args = ap.parse_args()

b = json.loads(args.board.read_text())
dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, b["dictionary"]))
board = cv2.aruco.CharucoBoard((b["squares_x"], b["squares_y"]), b["square_mm"], b["marker_mm"], dictionary)
board.setLegacyPattern(bool(b.get("legacy_pattern", False)))
detector = cv2.aruco.CharucoDetector(board)
n_total = (b["squares_x"] - 1) * (b["squares_y"] - 1)

# ---- 1. vet ---------------------------------------------------------------------------------
files = [f for d in args.frames for f in sorted(d.glob("frame_*.png"))]
if not files:
    raise SystemExit(f"no frame_*.png in {args.frames}")
views, rejected = [], {"few corners": 0, "clipped board": 0}
size = None
for f in files:
    g = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)
    size = g.shape[::-1]
    corners, ids, _, _ = detector.detectBoard(g)
    if ids is None or len(ids) < args.min_corners:
        rejected["few corners"] += 1
        continue
    corners, ids = corners.reshape(-1, 2), ids.ravel()
    mask = np.zeros_like(g)
    cv2.fillConvexPoly(mask, cv2.convexHull(corners.astype(np.int32)), 255)
    if (g[mask > 0] >= 250).mean() * 100 > args.max_board_sat:
        rejected["clipped board"] += 1
        continue
    views.append(dict(file=f"{f.parent.name}/{f.name}", ids=ids, corners=corners))
print(f"vet: {len(files)} frames, {len(views)} pass, rejected {rejected}")

# ---- 2. dedupe ------------------------------------------------------------------------------
kept = []
for v in views:
    pos = dict(zip(v["ids"], v["corners"]))
    dup = False
    for k in kept[-30:]:                                   # compare with recent kept frames
        common = [i for i in v["ids"] if i in k["pos"]]
        if len(common) >= 0.8 * len(v["ids"]):
            d = np.linalg.norm(np.array([pos[i] for i in common]) - np.array([k["pos"][i] for i in common]), axis=1)
            if np.median(d) < args.dup_px:
                dup = True
                break
    if not dup:
        v["pos"] = pos
        kept.append(v)
views = kept
print(f"dedupe: {len(views)} distinct views (duplicates closer than {args.dup_px} px removed)")


# ---- 3. fit ---------------------------------------------------------------------------------
def points(v):
    obj, img = board.matchImagePoints(v["corners"].reshape(-1, 1, 2), v["ids"].reshape(-1, 1))
    return obj.astype(np.float32), img.astype(np.float32)


for v in views:
    v["obj"], v["img"] = points(v)

FLAGS = {"standard": 0, "rational": cv2.CALIB_RATIONAL_MODEL}


def fit(vs, flags):
    rms, K, dist, rvecs, tvecs, std_in, _, per_view = cv2.calibrateCameraExtended(
        [v["obj"] for v in vs], [v["img"] for v in vs], size, None, None, flags=flags,
        criteria=(cv2.TERM_CRITERIA_COUNT + cv2.TERM_CRITERIA_EPS, 200, 1e-12))
    return dict(rms=rms, K=K, dist=dist.ravel(), rvecs=rvecs, tvecs=tvecs, std=std_in.ravel(), per_view=per_view.ravel())


def view_errors(vs, K, dist):
    """Per-view RMS error with the intrinsics fixed (pose solved per view)."""
    out = []
    for v in vs:
        ok, rvec, tvec = cv2.solvePnP(v["obj"], v["img"], K, dist, flags=cv2.SOLVEPNP_ITERATIVE)
        proj = cv2.projectPoints(v["obj"], rvec, tvec, K, dist)[0].reshape(-1, 2)
        out.append(np.sqrt(np.mean(np.sum((proj - v["img"].reshape(-1, 2)) ** 2, axis=1))))
    return np.array(out)


results = {}
for name, flags in FLAGS.items():
    vs = list(views)
    dropped = []
    for _ in range(10):
        r = fit(vs, flags)
        e = r["per_view"]
        # Outlier = clearly worse than typical. Not median + 3 MAD alone: when most views are flat
        # and central the spread is tiny, and that rule would drop the steep and edge views,
        # which are the most informative ones.
        med, mad = np.median(e), np.median(np.abs(e - np.median(e))) * 1.4826
        bad = e > max(med + 3 * mad, 3 * med)
        if not bad.any():
            break
        dropped += [v["file"] for v, x in zip(vs, bad) if x]
        vs = [v for v, x in zip(vs, bad) if not x]
    # ---- 4. hold-out check
    test = vs[::5]
    train = [v for i, v in enumerate(vs) if i % 5]
    rt = fit(train, flags)
    held = view_errors(test, rt["K"], rt["dist"])
    results[name] = dict(fit=r, views=vs, dropped=dropped, holdout_rms=float(np.sqrt(np.mean(held ** 2))),
                         train_rms=rt["rms"])

# ---- report ---------------------------------------------------------------------------------
w, h = size
std_names = ["fx", "fy", "cx", "cy", "k1", "k2", "p1", "p2", "k3", "k4", "k5", "k6"]
for name, R in results.items():
    r = R["fit"]
    K, dist, std = r["K"], r["dist"], r["std"]
    print(f"\n[{name}] {len(R['views'])} views used, {len(R['dropped'])} outlier views dropped")
    print(f"  RMS reprojection error {r['rms']:.3f} px   hold-out {R['holdout_rms']:.3f} px (train {R['train_rms']:.3f})")
    print(f"  fx {K[0,0]:.2f} ± {std[0]:.2f}   fy {K[1,1]:.2f} ± {std[1]:.2f}   "
          f"cx {K[0,2]:.2f} ± {std[2]:.2f}   cy {K[1,2]:.2f} ± {std[3]:.2f}")
    nd = 8 if name == "rational" else 5
    print("  dist " + "  ".join(f"{n} {d:+.5f}±{s:.5f}" for n, d, s in zip(std_names[4:], dist[:nd], std[4:4 + nd])))
    print(f"  FOV {np.degrees(2*np.arctan(w/2/K[0,0])):.2f} x {np.degrees(2*np.arctan(h/2/K[1,1])):.2f} deg (pinhole, centre)")

chosen = results[args.model]
r, vs = chosen["fit"], chosen["views"]
K, dist = r["K"], r["dist"]

# tilt diversity and distance
tilts, dists = [], []
for rv, tv in zip(r["rvecs"], r["tvecs"]):
    Rm = cv2.Rodrigues(rv)[0]
    tilts.append(np.degrees(np.arccos(abs(Rm[2, 2]))))     # angle between board normal and optical axis
    dists.append(float(np.linalg.norm(tv)) / 1000)          # board units are mm
tilts, dists = np.array(tilts), np.array(dists)
print(f"\nchosen model: {args.model}")
print(f"tilt (board vs image plane): median {np.median(tilts):.1f} deg, max {tilts.max():.1f}, "
      f"views over 20 deg: {(tilts > 20).sum()}, over 35 deg: {(tilts > 35).sum()}")
print(f"distance: {dists.min():.2f} to {dists.max():.2f} m (median {np.median(dists):.2f})")

# coverage of the image by used corners (8 x 5 grid)
gw, gh = 8, 5
grid = np.zeros((gh, gw), int)
allpts = np.vstack([v["img"].reshape(-1, 2) for v in vs])
for x, y in allpts:
    grid[min(int(y * gh / h), gh - 1), min(int(x * gw / w), gw - 1)] += 1
print("corner coverage (rows = image top to bottom):")
for row in grid:
    print("  " + " ".join(f"{c:5d}" for c in row))
# coverage of the outer ring of the image: where distortion is largest
xs, ys = allpts[:, 0] / w, allpts[:, 1] / h
edge = (xs < 0.1) | (xs > 0.9) | (ys < 0.1) | (ys > 0.9)
print(f"corners in the outer 10% border of the image: {edge.sum()} of {len(allpts)}")

# report image: coverage heat + residual vectors (x50)
rep = np.full((h, w, 3), 255, np.uint8)
mx = grid.max()
for r_ in range(gh):
    for q in range(gw):
        shade = 255 - int(120 * grid[r_, q] / mx) if grid[r_, q] else 255
        col = (shade, shade, 255) if grid[r_, q] == 0 else (shade, 255, shade)
        cv2.rectangle(rep, (q * w // gw, r_ * h // gh), ((q + 1) * w // gw, (r_ + 1) * h // gh), col, -1)
        cv2.rectangle(rep, (q * w // gw, r_ * h // gh), ((q + 1) * w // gw, (r_ + 1) * h // gh), (200, 200, 200), 1)
for v, rv, tv in zip(vs, r["rvecs"], r["tvecs"]):
    proj = cv2.projectPoints(v["obj"], rv, tv, K, dist)[0].reshape(-1, 2)
    for p, q in zip(v["img"].reshape(-1, 2), proj):
        cv2.line(rep, tuple(np.int32(p)), tuple(np.int32(p + 50 * (q - p))), (180, 0, 0), 1, cv2.LINE_AA)
        cv2.circle(rep, tuple(np.int32(p)), 1, (0, 0, 0), -1)
cv2.putText(rep, f"{args.model}: RMS {r['rms']:.3f} px, hold-out {chosen['holdout_rms']:.3f} px, {len(vs)} views; "
            f"residuals x50, red cells = no corners", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1, cv2.LINE_AA)

out = args.out or CAMERA / "calibration" / "+".join(d.name for d in args.frames)
out.mkdir(parents=True, exist_ok=True)
cv2.imwrite(str(out / "report.png"), rep)
nd = 8 if args.model == "rational" else 5
(out / "intrinsics.json").write_text(json.dumps(dict(
    model=args.model, image_size=[w, h],
    camera_matrix=K.tolist(), dist_coeffs=dist[:nd].tolist(),
    std_dev={n: float(s) for n, s in zip(std_names[:4 + nd], r["std"][:4 + nd])},
    rms_px=float(r["rms"]), holdout_rms_px=chosen["holdout_rms"],
    fov_deg=[float(np.degrees(2 * np.arctan(w / 2 / K[0, 0]))), float(np.degrees(2 * np.arctan(h / 2 / K[1, 1])))],
    views_used=[v["file"] for v in vs], outlier_views=chosen["dropped"],
    tilt_deg_median=float(np.median(tilts)), tilt_deg_max=float(tilts.max()),
    distance_m=[float(dists.min()), float(dists.max())],
    other_model={k: dict(rms_px=float(R["fit"]["rms"]), holdout_rms_px=R["holdout_rms"])
                 for k, R in results.items() if k != args.model},
    board=b, frames=[str(d) for d in args.frames], opencv=cv2.__version__,
), indent=2))
print(f"\nwrote {out / 'intrinsics.json'} and report.png")
