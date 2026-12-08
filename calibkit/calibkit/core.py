"""Calibration maths: OpenCV does the fitting; this module adds the parts OpenCV lacks.

* fit()                cv2.calibrateCameraExtended (Levenberg-Marquardt, Zhang 2000 initialisation)
* covariance()         full intrinsics covariance with every board pose marginalised out (Schur
                       complement of J^T J). OpenCV only returns per-parameter standard deviations.
* projection_sigma()   how far (px) the projection of a fixed camera-frame ray could move, over a grid
                       spanning the whole image: the uncertainty measure of mrcal and of Calibration
                       Wizard (Peng & Sturm 2019), and what the capture stop rule uses.
* cross_validate(), compare()  held-out views and model-to-model projection differences.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .board import BoardSpec
from .detect import Detection

# name: (OpenCV flags, number of distortion coefficients, coefficient names)
MODELS = {
    "standard": (0, 5, ["k1", "k2", "p1", "p2", "k3"]),
    "rational": (cv2.CALIB_RATIONAL_MODEL, 8, ["k1", "k2", "p1", "p2", "k3", "k4", "k5", "k6"]),
    "thin_prism": (cv2.CALIB_RATIONAL_MODEL | cv2.CALIB_THIN_PRISM_MODEL, 12,
                   ["k1", "k2", "p1", "p2", "k3", "k4", "k5", "k6", "s1", "s2", "s3", "s4"]),
}
INTR = ["fx", "fy", "cx", "cy"]
CRIT = (cv2.TERM_CRITERIA_COUNT + cv2.TERM_CRITERIA_EPS, 200, 1e-12)


@dataclass
class View:
    name: str
    ids: np.ndarray
    obj: np.ndarray    # (n, 3) float64 board coordinates (mm)
    img: np.ndarray    # (n, 2) float64 pixels


def views_from(dets: list[Detection], spec: BoardSpec, min_corners: int = 6) -> list[View]:
    """min_corners = 6: below that a view cannot constrain its own 6-DoF pose plus anything else
    (each corner gives 2 equations; 6 corners -> 12 equations for 6 pose unknowns)."""
    obj = spec.object_points()
    return [View(d.name, d.ids, obj[d.ids], d.corners) for d in dets if d.n >= min_corners]


@dataclass
class Fit:
    model: str
    size: tuple[int, int]
    K: np.ndarray
    dist: np.ndarray
    rvecs: list
    tvecs: list
    views: list[View]
    rms: float
    cov: np.ndarray | None = None      # intrinsics covariance (fx fy cx cy dist...)
    sigma: float | None = None         # corner noise estimate (px, per axis)
    extra: dict = field(default_factory=dict)

    @property
    def names(self) -> list[str]:
        return INTR + MODELS[self.model][2]

    @property
    def params(self) -> np.ndarray:
        return np.r_[self.K[0, 0], self.K[1, 1], self.K[0, 2], self.K[1, 2], self.dist]

    def std(self) -> dict:
        return dict(zip(self.names, np.sqrt(np.diag(self.cov)))) if self.cov is not None else {}

    def residuals(self) -> list[np.ndarray]:
        out = []
        for v, rv, tv in zip(self.views, self.rvecs, self.tvecs):
            p = cv2.projectPoints(v.obj, rv, tv, self.K, self.dist)[0].reshape(-1, 2)
            out.append(p - v.img)
        return out


def fit(views: list[View], size: tuple[int, int], model: str = "standard", K0=None, dist0=None,
        with_cov: bool = True) -> Fit:
    flags, nd, _ = MODELS[model]
    if K0 is not None:
        flags |= cv2.CALIB_USE_INTRINSIC_GUESS
        d0 = np.zeros(nd) if dist0 is None else np.r_[dist0, np.zeros(max(0, nd - len(dist0)))][:nd]
    else:
        d0 = None
    rms, K, dist, rvecs, tvecs = cv2.calibrateCamera(
        [v.obj.astype(np.float32) for v in views], [v.img.astype(np.float32) for v in views], size,
        None if K0 is None else np.array(K0, float), d0, flags=flags, criteria=CRIT)
    f = Fit(model, tuple(size), K, dist.ravel()[:nd].astype(np.float64), [r.ravel() for r in rvecs],
            [t.ravel() for t in tvecs], list(views), float(rms))
    if with_cov:
        covariance(f)
    return f


def view_information(v: View, rvec, tvec, K, dist) -> tuple[np.ndarray, np.ndarray]:
    """One view's contribution to the intrinsics information matrix, its own pose marginalised out
    (Schur complement), plus its residuals. Views are independent given the intrinsics, so the
    total information is a plain sum: this is what makes next-best-view scoring cheap."""
    p, J = cv2.projectPoints(v.obj, np.asarray(rvec, float), np.asarray(tvec, float), K, dist)
    nd = len(dist)
    Je, Ji = J[:, :6], J[:, 6:10 + nd]
    A, B, C = Ji.T @ Ji, Ji.T @ Je, Je.T @ Je
    return A - B @ np.linalg.pinv(C) @ B.T, p.reshape(-1, 2) - v.img


def covariance(f: Fit) -> Fit:
    H, sq, n = 0.0, 0.0, 0
    for v, rv, tv in zip(f.views, f.rvecs, f.tvecs):
        Hi, r = view_information(v, rv, tv, f.K, f.dist)
        H, sq, n = H + Hi, sq + float((r ** 2).sum()), n + r.size
    dof = n - 6 * len(f.views) - len(f.params)
    f.sigma = float(np.sqrt(sq / max(dof, 1)))
    f.cov = f.sigma ** 2 * np.linalg.pinv(H)
    f.extra["info"] = H
    return f


def grid_pixels(size, nx: int = 33, ny: int = 21) -> np.ndarray:
    """Evaluation grid spanning the full image, extreme corners included."""
    w, h = size
    xs, ys = np.linspace(0, w - 1, nx), np.linspace(0, h - 1, ny)
    return np.stack(np.meshgrid(xs, ys), -1).reshape(-1, 2)


def unproject(K, dist, px: np.ndarray) -> np.ndarray:
    """Camera-frame rays (x, y, 1) that project to pixels px (iterative undistortion)."""
    xy = cv2.undistortPoints(np.asarray(px, np.float64).reshape(-1, 1, 2), K, dist, None, None, None,
                             (cv2.TERM_CRITERIA_COUNT + cv2.TERM_CRITERIA_EPS, 100, 1e-12)).reshape(-1, 2)
    return np.c_[xy, np.ones(len(xy))]


def ray_jacobian(K, dist, px: np.ndarray) -> np.ndarray:
    """d(projection)/d(intrinsics) for the camera-frame rays that currently land on pixels px."""
    pts = unproject(K, dist, px)
    _, J = cv2.projectPoints(pts, np.zeros(3), np.zeros(3), K, dist)
    return J[:, 6:10 + len(dist)].reshape(len(px), 2, -1)


def projection_sigma(K, dist, cov, size, nx=33, ny=21, Jr=None) -> np.ndarray:
    """Worst-direction 1-sigma projection uncertainty (px) on an ny x nx grid over the image.

    A fixed ray in the camera frame is what the landing estimator uses (the bearing to the target),
    so this is the uncertainty that turns into position error: at 9 m, 1 px ~ 1 cm for this lens."""
    if Jr is None:
        Jr = ray_jacobian(K, dist, grid_pixels(size, nx, ny))
    S = np.einsum("nip,pq,njq->nij", Jr, cov, Jr)
    tr, det = S[:, 0, 0] + S[:, 1, 1], S[:, 0, 0] * S[:, 1, 1] - S[:, 0, 1] ** 2
    lam = tr / 2 + np.sqrt(np.maximum(tr ** 2 / 4 - det, 0))
    return np.sqrt(lam).reshape(ny, nx)


def solve_pose(v: View, K, dist):
    ok, rv, tv = cv2.solvePnP(v.obj, v.img, K, dist, flags=cv2.SOLVEPNP_IPPE)
    if ok:
        rv, tv = cv2.solvePnPRefineLM(v.obj, v.img, K, dist, rv, tv)
    return rv.ravel(), tv.ravel()


def view_rms(v: View, K, dist) -> float:
    rv, tv = solve_pose(v, K, dist)
    p = cv2.projectPoints(v.obj, rv, tv, K, dist)[0].reshape(-1, 2)
    return float(np.sqrt(np.mean(np.sum((p - v.img) ** 2, 1))))


def cross_validate(views: list[View], size, model: str, folds: int = 5, K0=None, dist0=None) -> dict:
    """k-fold by view: fit on the rest, then error on each held-out view with the intrinsics fixed
    (only that view's pose is solved). Errors include the held-out pose fit, as usual."""
    errs = np.zeros(len(views))
    for k in range(folds):
        test = [i for i in range(len(views)) if i % folds == k]
        train = [views[i] for i in range(len(views)) if i % folds != k]
        f = fit(train, size, model, K0, dist0, with_cov=False)
        for i in test:
            errs[i] = view_rms(views[i], f.K, f.dist)
    return dict(rms=float(np.sqrt(np.mean(errs ** 2))), per_view=errs)


def compare(a: Fit, b: Fit, nx=33, ny=21, align_rotation: bool = True) -> dict:
    """Projection difference between two calibrations over the image (as mrcal's `show-projection-diff`).

    raw:     the same camera-frame ray projected by both models (pixels)
    aligned: after the small rotation that best aligns the two camera frames (mrcal's implied
             transformation, rotation only); what remains is the real lens-model difference."""
    assert tuple(a.size) == tuple(b.size)
    px = grid_pixels(a.size, nx, ny)
    rays = unproject(a.K, a.dist, px)
    pb = cv2.projectPoints(rays, np.zeros(3), np.zeros(3), b.K, b.dist)[0].reshape(-1, 2)
    raw = np.linalg.norm(pb - px, axis=1).reshape(ny, nx)
    out = dict(raw=raw)
    if align_rotation:
        rv = np.zeros(3)
        for _ in range(10):   # Gauss-Newton on the rotation
            p, J = cv2.projectPoints(rays, rv, np.zeros(3), b.K, b.dist)
            r = (p.reshape(-1, 2) - px).ravel()
            Jr = J[:, :3]
            rv = rv - np.linalg.lstsq(Jr, r, rcond=None)[0]
        p = cv2.projectPoints(rays, rv, np.zeros(3), b.K, b.dist)[0].reshape(-1, 2)
        out["aligned"] = np.linalg.norm(p - px, axis=1).reshape(ny, nx)
        out["rotation_deg"] = float(np.degrees(np.linalg.norm(rv)))
    return out


def board_tilt_deg(rvec) -> float:
    R = cv2.Rodrigues(np.asarray(rvec, float))[0]
    return float(np.degrees(np.arccos(min(1.0, abs(R[2, 2])))))


def nominal_K(size, hfov_deg: float) -> np.ndarray:
    w, h = size
    f = w / 2 / np.tan(np.radians(hfov_deg) / 2)
    return np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]])
