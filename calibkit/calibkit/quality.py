"""Is a calibration good enough? Three measured requirements, shared by capture, solve and check.

1. coverage   every image point has a saved corner within rules.cover_px (40 px at 1280x800),
              or lies inside the corner hull of a saved view.
              Measured: inside that distance the predicted uncertainty is honest (error/predicted
              p95 <= 1.35); beyond ~80 px the polynomial model extrapolates 4-16x worse than it claims.
2. tilt       at least one view tilted >= 35 deg with each board edge nearer the camera.
              Measured: without views beyond 30 deg, fx was biased by 1.6-3.2 px (5 sigma).
3. uncertainty the 95% projection uncertainty (inflated by the split-half factor) is below
              rules.BUDGET_PX everywhere in the image.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from . import core, rules

# Image zones used to word instructions: 3 x 3, the outer bands 20% wide.
ZONE_EDGES = (0.0, 0.2, 0.8, 1.0)
ZONE_NAMES = [["top-left", "top", "top-right"], ["left", "centre", "right"], ["bottom-left", "bottom", "bottom-right"]]


def coverage_distance(size, point_sets) -> np.ndarray:
    """Distance (px) from every pixel to the nearest saved corner; 0 inside any view's corner hull
    (between corners the model interpolates; the measured failure is extrapolation beyond them)."""
    w, h = size
    m = np.full((h, w), 255, np.uint8)
    any_pts = False
    for pts in point_sets:
        if len(pts) == 0:
            continue
        any_pts = True
        p = np.clip(np.round(pts).astype(np.int32), 0, [w - 1, h - 1])
        if len(p) >= 3:
            cv2.fillConvexPoly(m, cv2.convexHull(p), 0)
        m[p[:, 1], p[:, 0]] = 0
    if not any_pts:
        return np.full((h, w), np.inf, np.float32)
    return cv2.distanceTransform(m, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)


def zone_slices(size):
    w, h = size
    xs = [int(round(e * w)) for e in ZONE_EDGES]
    ys = [int(round(e * h)) for e in ZONE_EDGES]
    for r in range(3):
        for c in range(3):
            yield ZONE_NAMES[r][c], (slice(ys[r], ys[r + 1]), slice(xs[c], xs[c + 1]))


def gap_zones(size, dist_map: np.ndarray) -> dict[str, float]:
    """Fraction of each zone that is uncovered (0 = done)."""
    gap = dist_map > rules.cover_px(size)
    return {name: float(gap[sl].mean()) for name, sl in zone_slices(size)}


def tilt_direction(rvec) -> tuple[float, str]:
    """Board tilt (deg) and which board edge, as seen in the image, is nearer the camera."""
    R = cv2.Rodrigues(np.asarray(rvec, float))[0]
    n = R[:, 2]
    tilt = float(np.degrees(np.arccos(min(1.0, abs(n[2])))))
    gx, gy = -n[0] / n[2], -n[1] / n[2]       # depth change per unit image x (right) / y (down)
    if abs(gx) >= abs(gy):
        return tilt, ("right" if gx < 0 else "left")
    return tilt, ("bottom" if gy < 0 else "top")


def tilt_status(rvecs) -> dict[str, float]:
    best = {d: 0.0 for d in rules.TILT_DIRECTIONS}
    for rv in rvecs:
        t, d = tilt_direction(rv)
        best[d] = max(best[d], t)
    return best


@dataclass
class Verdict:
    done: bool
    worst95: float
    gaps: dict
    tilts: dict
    needs: list = field(default_factory=list)
    unc95: np.ndarray | None = None      # 95% uncertainty map (grid)

    def line(self, budget: float = rules.BUDGET_PX) -> str:
        if self.done:
            return f"Done: calibration good to ±{self.worst95:.2f} px (95%) everywhere in the image."
        return "Not yet: need " + "; ".join(self.needs) + "."


def assess(size, point_sets, rvecs, K=None, dist=None, cov=None, inflation: float = 1.0,
           budget: float = rules.BUDGET_PX) -> Verdict:
    dmap = coverage_distance(size, point_sets)
    gaps = gap_zones(size, dmap)
    tilts = tilt_status(rvecs)
    needs = []
    g = [z for z, f in gaps.items() if f > 0]
    if g:
        needs.append("corners near the " + ", ".join(g) + " of the image")
    t = [d for d, v in tilts.items() if v < rules.TILT_DEG]
    if t:
        needs.append("a tilt of >= %d deg with the %s edge nearer" % (rules.TILT_DEG, "/".join(t)))
    worst, unc = np.inf, None
    if cov is not None:
        unc = rules.K95 * inflation * core.projection_sigma(K, dist, cov, size)
        worst = float(unc.max())
        if worst > budget:
            needs.append(f"more views: uncertainty {worst:.2f} px > {budget} px")
    return Verdict(not needs, worst, gaps, tilts, needs, unc)
