"""`calibkit check`: is a calibration still good, and good enough for the stated use?

  check CAL.json                      the verdict stored with the calibration
  check CAL.json --frames FOLDER      new frames (held out): fit only each frame's pose, measure the
                                      error the calibration adds beyond the corner noise
  check CAL.json --against OTHER.json projection difference between two calibrations over the image
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import core, rules
from .board import BoardSpec
from .detect import detect_folders
from .solve import dedupe


def load_cal(path: Path) -> core.Fit:
    d = json.loads(Path(path).read_text())
    model = d.get("model", "standard")
    f = core.Fit(model, tuple(d["image_size"]), np.array(d["camera_matrix"], float), np.array(d["dist_coeffs"], float),
                 [], [], [], float(d.get("rms_px", np.nan)))
    if "covariance" in d:
        f.cov = np.array(d["covariance"], float)
    elif "std_dev" in d:   # older files: diagonal only (optimistic: ignores correlations)
        names = core.INTR + core.MODELS[model][2]
        f.cov = np.diag([d["std_dev"].get(n, 0.0) ** 2 for n in names])
        f.extra["diag_only"] = True
    f.extra["json"] = d
    return f


def check_frames(cal: core.Fit, spec: BoardSpec, folders: list[Path], budget: float = rules.BUDGET_PX) -> tuple[str, dict]:
    dets = [d for d in detect_folders(spec, folders) if d.n >= rules.MIN_CORNERS]
    dets, _ = dedupe(dets)
    views = core.views_from(dets, spec, rules.MIN_CORNERS)
    if not views:
        return "No usable frames (board not found).", {}
    if tuple(dets[0].size) != tuple(cal.size):
        return f"Frames are {dets[0].size}, calibration is for {cal.size}: different camera mode.", {}
    errs = np.array([core.view_rms(v, cal.K, cal.dist) for v in views])
    hold = float(np.sqrt(np.mean(errs ** 2)))
    ref = cal.extra["json"].get("cv_rms_px") or cal.extra["json"].get("holdout_rms_px") or cal.rms
    excess = float(np.sqrt(max(0.0, hold ** 2 - ref ** 2)))
    good = rules.K95 * excess <= budget
    line = (f"{'Good' if good else 'NOT good'}: {len(views)} new views fit with {hold:.3f} px RMS "
            f"(calibration's own: {ref:.3f}); extra error {rules.K95 * excess:.2f} px (95%) vs budget {budget} px.")
    if not good:
        line += " Focus, resolution or mode may have changed: recalibrate."
    return line, dict(holdout_rms_px=hold, reference_rms_px=ref, excess95_px=rules.K95 * excess, per_view=errs.tolist(),
                      views=[v.name for v in views], good=good)


def check_against(a: core.Fit, b: core.Fit, budget: float = rules.BUDGET_PX) -> tuple[str, dict]:
    if tuple(a.size) != tuple(b.size):
        return "Different image sizes: not comparable.", {}
    c = core.compare(a, b)
    worst = float(c["aligned"].max())
    raw = float(c["raw"].max())
    exp = None
    if a.cov is not None and b.cov is not None:
        exp = rules.K95 * np.sqrt(core.projection_sigma(a.K, a.dist, a.cov, a.size) ** 2 +
                                  core.projection_sigma(b.K, b.dist, b.cov, b.size) ** 2)
    good = worst <= budget
    line = (f"{'Agree' if good else 'DISAGREE'}: worst projection difference {worst:.2f} px over the image "
            f"(after a {c['rotation_deg']:.3f} deg frame alignment; {raw:.2f} px without), budget {budget} px.")
    info = dict(worst_aligned_px=worst, worst_raw_px=raw, median_aligned_px=float(np.median(c["aligned"])),
                rotation_deg=c["rotation_deg"])
    if exp is not None:
        frac = float((c["aligned"] <= exp).mean())
        info["within_stated_uncertainty_fraction"] = frac
        line += f" {100 * frac:.0f}% of the image is within the two calibrations' stated 95% uncertainty."
    return line, info
