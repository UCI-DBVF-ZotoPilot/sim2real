"""`calibkit solve`: frames -> intrinsics + uncertainty + verdict + report.

Pipeline (every number is in rules.py, with its evidence in docs/thresholds.md):
  1. detect   OpenCV CharucoDetector on every frame (cached next to the frames).
  2. keep     views with >= 6 corners. No saturation filter and no per-view error filter: on the
              real data, views with clipped boards fit as well as the rest, and the steep/edge views
              that a per-view error rule rejects are the ones that pin down focal length and distortion.
  3. dedupe   a frame within 2 px (median corner shift) of an already-kept frame is the same pose:
              residuals of such pairs are 55-82% correlated, so counting them twice fakes confidence.
  4. fit      OpenCV calibrateCamera for each candidate model.
  5. outliers per corner: drop a corner whose residual exceeds 5 sigma of its OWN view's noise.
  6. choose   the model with the smallest worst-case total error over the image: its 95% projection
              uncertainty plus the bias its cross-validated error reveals against the best model.
              (Lowest cross-validation alone picks over-flexible models whose coefficients cancel.)
  7. verdict  coverage + tilt + uncertainty (quality.py), with the uncertainty inflated by the
              split-half repeatability factor measured on the data itself.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import core, quality, rules
from .board import BoardSpec
from .detect import Detection, detect_folders

log = logging.getLogger("calibkit")


def dedupe(dets: list[Detection], dup_px: float = rules.DUP_PX) -> tuple[list[Detection], int]:
    kept: list[Detection] = []
    for d in dets:
        if not any(is_same_pose(d.ids, d.corners, k.ids, k.corners, dup_px) for k in reversed(kept)):
            kept.append(d)
    return kept, len(dets) - len(kept)


def is_same_pose(ids_a, pts_a, ids_b, pts_b, dup_px: float = rules.DUP_PX) -> bool:
    common, ia, ib = np.intersect1d(ids_a, ids_b, return_indices=True)
    if len(common) < 0.5 * len(ids_a):
        return False
    return bool(np.median(np.linalg.norm(pts_a[ia] - pts_b[ib], axis=1)) < dup_px)


def reject_outliers(f: core.Fit) -> tuple[list[core.View], dict]:
    """Corner-level rejection against each view's own robust noise level (floored at the global one)."""
    out, n_corners, bad_views = [], 0, []
    for v, r in zip(f.views, f.residuals()):
        sv = max(1.4826 * np.median(np.abs(r)), f.sigma or 0)
        bad = np.linalg.norm(r, axis=1) > rules.OUTLIER_SIGMA * sv
        if bad.mean() > rules.BAD_VIEW_FRACTION or (~bad).sum() < rules.MIN_CORNERS:
            bad_views.append(v.name)
            continue
        n_corners += int(bad.sum())
        out.append(core.View(v.name, v.ids[~bad], v.obj[~bad], v.img[~bad]))
    return out, dict(corners=n_corners, views=bad_views)


def split_half(views: list[core.View], size, model: str, f_all: core.Fit) -> dict:
    """Fit the first and second half of the poses separately and compare them where both have data
    (central 80% of the image). Observed difference / predicted difference -> inflation factor for
    effects the noise model leaves out (mrcal's cross-validation idea). Never below 1."""
    half = len(views) // 2
    if half < 6:
        return dict(factor=1.0, ratio=float("nan"), note="too few poses for a split-half check")
    try:
        a = core.fit(views[:half], size, model, f_all.K, f_all.dist)
        b = core.fit(views[half:], size, model, f_all.K, f_all.dist)
    except cv2.error:
        return dict(factor=1.0, ratio=float("nan"), note="split-half fit failed")
    d = core.compare(a, b)["aligned"]
    pred = np.sqrt(core.projection_sigma(a.K, a.dist, a.cov, size) ** 2 + core.projection_sigma(b.K, b.dist, b.cov, size) ** 2)
    ny, nx = d.shape
    inner = (slice(int(0.1 * ny), int(0.9 * ny) + 1), slice(int(0.1 * nx), int(0.9 * nx) + 1))
    ratio = float(np.median(d[inner] / np.maximum(pred[inner], 1e-9)))
    # |2-D Gaussian difference| has a median of ~1.18 of its per-axis sigma (Rayleigh median)
    return dict(factor=max(1.0, ratio / 1.18), ratio=ratio, diff_inner_max_px=float(d[inner].max()))


@dataclass
class SolveResult:
    fit: core.Fit
    models: dict
    dets: list
    n_duplicates: int
    rejected: dict
    inflation: dict
    verdict: quality.Verdict


def solve(spec: BoardSpec, folders: list[Path], models=("standard", "rational"), folds: int = 5,
          dets: list[Detection] | None = None, budget: float = rules.BUDGET_PX, say=print) -> SolveResult:
    dets = dets if dets is not None else detect_folders(spec, folders)
    if not dets:
        raise SystemExit(f"no frames found in {[str(f) for f in folders]}")
    size = tuple(int(x) for x in dets[0].size)
    usable = [d for d in dets if d.n >= rules.MIN_CORNERS]
    kept, n_dup = dedupe(usable)
    say(f"{len(dets)} frames: board seen in {len(usable)}, {len(kept)} distinct poses ({n_dup} duplicates skipped)")
    views = core.views_from(kept, spec, rules.MIN_CORNERS)
    if len(views) < 4:
        raise SystemExit("need at least 4 distinct board poses")
    results = {}
    for m in models:
        f = core.fit(views, size, m)
        clean, rej = reject_outliers(f)
        f = core.fit(clean, size, m, f.K, f.dist)
        cv_ = core.cross_validate(clean, size, m, folds, f.K, f.dist) if len(clean) >= 2 * folds else dict(rms=f.rms)
        unc = rules.K95 * core.projection_sigma(f.K, f.dist, f.cov, size)
        results[m] = dict(fit=f, cv=cv_, rejected=rej, worst95=float(unc.max()))
        log.info("%s: rms %.4f cv %.4f worst95 %.3f, rejected %d corners / %d views", m, f.rms, cv_["rms"],
                 unc.max(), rej["corners"], len(rej["views"]))
    best_cv = min(r["cv"]["rms"] for r in results.values())
    for r in results.values():
        r["bias"] = float(np.sqrt(max(0.0, r["cv"]["rms"] ** 2 - best_cv ** 2)))
        r["score"] = r["worst95"] + rules.K95 * r["bias"]
    chosen = min(results, key=lambda m: results[m]["score"])
    f = results[chosen]["fit"]
    infl = split_half(f.views, size, chosen, f)
    verdict = quality.assess(size, [v.img for v in f.views], f.rvecs, f.K, f.dist, f.cov, infl["factor"], budget)
    return SolveResult(f, results, dets, n_dup, results[chosen]["rejected"], infl, verdict)


def to_json(res: SolveResult, spec: BoardSpec, folders) -> dict:
    f = res.fit
    w, h = f.size
    tilts = np.array([core.board_tilt_deg(r) for r in f.rvecs])
    dists = np.array([np.linalg.norm(t) for t in f.tvecs]) / 1000          # board units are mm
    v = res.verdict
    return dict(
        model=f.model, image_size=[w, h], camera_matrix=f.K.tolist(), dist_coeffs=f.dist.tolist(),
        dist_names=core.MODELS[f.model][2], std_dev={k: float(s) for k, s in f.std().items()},
        covariance=f.cov.tolist(), covariance_order=f.names, corner_sigma_px=f.sigma, rms_px=f.rms,
        cv_rms_px=res.models[f.model]["cv"]["rms"],
        verdict=v.line(), done=v.done, needs=v.needs,
        projection_uncertainty_95_px=dict(worst=v.worst95, median=float(np.median(v.unc95)),
                                          inflation_factor=res.inflation["factor"]),
        split_half=res.inflation, uncovered_zones={k: g for k, g in v.gaps.items() if g > 0},
        best_tilt_deg=v.tilts,
        fov_deg=[float(np.degrees(2 * np.arctan(w / 2 / f.K[0, 0]))), float(np.degrees(2 * np.arctan(h / 2 / f.K[1, 1])))],
        n_frames=len(res.dets), n_duplicates=res.n_duplicates, views_used=[x.name for x in f.views],
        rejected=res.rejected, tilt_deg=dict(median=float(np.median(tilts)), max=float(tilts.max())),
        board_distance_m=dict(min=float(dists.min()), max=float(dists.max())),
        models_tried={m: dict(rms_px=r["fit"].rms, cv_rms_px=r["cv"]["rms"], worst95_px=r["worst95"],
                              bias_px=r["bias"], score_px=r["score"], dist_coeffs=r["fit"].dist.tolist())
                      for m, r in res.models.items()},
        board={k: v_ for k, v_ in spec.__dict__.items()}, frames=[str(p) for p in folders],
        opencv=cv2.__version__, tool="calibkit 0.1",
    )


def write_outputs(res: SolveResult, spec: BoardSpec, folders, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    (out / "intrinsics.json").write_text(json.dumps(to_json(res, spec, folders), indent=2))
    cv2.imwrite(str(out / "report.png"), report_image(res))
    return out


def report_image(res: SolveResult, budget: float = rules.BUDGET_PX) -> np.ndarray:
    """Left: 95% projection uncertainty (green good -> red at 2x budget), uncovered areas hatched,
    saved corners as dots. Right: residuals magnified 50x."""
    f = res.fit
    w, h = f.size
    s = res.verdict.unc95
    m = cv2.resize(np.clip(s / (2 * budget), 0, 1).astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    col = np.zeros((h, w, 3), np.uint8)
    col[..., 1] = (255 * np.clip(2 * (1 - m), 0, 1)).astype(np.uint8)
    col[..., 2] = (255 * np.clip(2 * m, 0, 1)).astype(np.uint8)
    left = (0.5 * col + 0.5 * 255).astype(np.uint8)
    pts = np.vstack([v.img for v in f.views])
    gap = quality.coverage_distance(f.size, [v.img for v in f.views]) > rules.cover_px(f.size)
    hatch = ((np.add.outer(np.arange(h), np.arange(w)) // 6) % 2 == 0) & gap
    left[hatch] = (0, 0, 160)
    for x, y in pts.astype(int):
        left[min(y, h - 1), min(x, w - 1)] = (30, 30, 30)
    over = (s > budget).astype(np.uint8) * 255
    cnts, _ = cv2.findContours(cv2.resize(over, (w, h), interpolation=cv2.INTER_NEAREST), cv2.RETR_EXTERNAL,
                               cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(left, cnts, -1, (0, 0, 200), 2)
    for i, t in enumerate([res.verdict.line(),
                           f"95% projection uncertainty: worst {s.max():.2f} px, median {np.median(s):.2f} px "
                           f"(red line = {budget} px; hatched = no corner within {rules.cover_px(f.size):.0f} px)"]):
        cv2.putText(left, t, (10, 24 + 24 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
    right = np.full((h, w, 3), 255, np.uint8)
    for v, r in zip(f.views, f.residuals()):
        for p, d in zip(v.img, r):
            cv2.line(right, tuple(np.int32(p)), tuple(np.int32(p + 50 * d)), (180, 0, 0), 1, cv2.LINE_AA)
    cv2.putText(right, f"{f.model}: RMS {f.rms:.3f} px, cross-validated {res.models[f.model]['cv']['rms']:.3f} px, "
                f"{len(f.views)} poses; residuals x50", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
    return np.hstack([left, right])


def summary_lines(res: SolveResult) -> list[str]:
    f = res.fit
    std = f.std()
    lines = [f"model {f.model}: RMS {f.rms:.3f} px (cross-validated {res.models[f.model]['cv']['rms']:.3f}), "
             f"{len(f.views)} poses, {res.rejected['corners']} outlier corners dropped",
             f"fx {f.K[0,0]:.2f} ± {std['fx']:.2f}   fy {f.K[1,1]:.2f} ± {std['fy']:.2f}   "
             f"cx {f.K[0,2]:.2f} ± {std['cx']:.2f}   cy {f.K[1,2]:.2f} ± {std['cy']:.2f}",
             "dist " + "  ".join(f"{n} {d:+.5f}" for n, d in zip(core.MODELS[f.model][2], f.dist))]
    for m, r in res.models.items():
        if m != f.model:
            lines.append(f"(not chosen: {m}, worst-case error {r['score']:.2f} px vs {res.models[f.model]['score']:.2f})")
    lines.append(res.verdict.line())
    return lines
