"""Synthetic ChArUco views through a known camera: ground truth for tests and threshold studies.

Each output pixel's ray (through the true distortion, computed once per camera with
cv2.undistortPoints) is intersected with the board plane and the OpenCV-drawn board texture is
sampled there, at 2x supersampling, then blurred, gained (to clip), noised and quantised.
"""
from __future__ import annotations

import cv2
import numpy as np

from .board import BoardSpec

TRUE_K = np.array([[914.7, 0, 655.0], [0, 914.5, 408.2], [0, 0, 1.0]])
TRUE_DIST = np.array([0.0412, -0.0556, 0.00018, 0.00036, -0.0125])
SIZE = (1280, 800)


class Renderer:
    def __init__(self, spec: BoardSpec, K=TRUE_K, dist=TRUE_DIST, size=SIZE, ss: int = 2, tex_px_per_mm: float = 12.0):
        self.spec, self.K, self.dist, self.size, self.ss = spec, K, dist, size, ss
        w, h = size
        u, v = np.meshgrid((np.arange(w * ss) + 0.5) / ss - 0.5, (np.arange(h * ss) + 0.5) / ss - 0.5)
        pts = np.stack([u, v], -1).reshape(-1, 1, 2).astype(np.float64)
        xy = cv2.undistortPoints(pts, K, dist, None, None, None,
                                 (cv2.TERM_CRITERIA_COUNT + cv2.TERM_CRITERIA_EPS, 50, 1e-10)).reshape(h * ss, w * ss, 2)
        self.rays = np.dstack([xy, np.ones((h * ss, w * ss))]).astype(np.float64)
        self.margin_mm = spec.square_mm * 0.5
        sq = spec.square_mm
        self.tex_scale = tex_px_per_mm
        bw, bh = spec.squares_x * sq, spec.squares_y * sq
        tw, th = int(round((bw + 2 * self.margin_mm) * tex_px_per_mm)), int(round((bh + 2 * self.margin_mm) * tex_px_per_mm))
        m = int(round(self.margin_mm * tex_px_per_mm))
        self.tex = spec.cv_board().generateImage((tw, th), marginSize=m, borderBits=1).astype(np.float32)

    def render(self, rvec, tvec, blur_px: float = 0.6, gain: float = 1.0, noise: float = 1.5, black: float = 25.0,
               white: float = 215.0, rng=None) -> np.ndarray:
        rng = rng or np.random.default_rng()
        R = cv2.Rodrigues(np.asarray(rvec, float))[0]
        t = np.asarray(tvec, float).ravel()
        n = R[:, 2]
        d = self.rays @ n                                   # ray-plane intersection: X = s*ray, n.(X - t) = 0
        s = (n @ t) / np.where(np.abs(d) < 1e-12, 1e-12, d)
        X = self.rays * s[..., None] - t                    # in camera frame relative to board origin
        bx, by = X @ R[:, 0], X @ R[:, 1]                   # board coordinates (mm)
        mx = ((bx + self.margin_mm) * self.tex_scale - 0.5).astype(np.float32)
        my = ((by + self.margin_mm) * self.tex_scale - 0.5).astype(np.float32)
        valid = s > 0
        mx[~valid] = -10
        img = cv2.remap(self.tex, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=60.0)
        img = cv2.resize(img, self.size, interpolation=cv2.INTER_AREA)
        img = black + (white - black) * img / 255.0
        if blur_px > 0:
            img = cv2.GaussianBlur(img, (0, 0), blur_px)
        img = img * gain + rng.normal(0, noise, img.shape)
        return np.clip(np.round(img), 0, 255).astype(np.uint8)

    def true_corners(self, rvec, tvec) -> np.ndarray:
        return cv2.projectPoints(self.spec.object_points(), np.asarray(rvec, float), np.asarray(tvec, float),
                                 self.K, self.dist)[0].reshape(-1, 2)


def random_poses(spec: BoardSpec, n: int, rng, K=TRUE_K, dist=TRUE_DIST, size=SIZE, max_tilt=50.0,
                 dist_range=(0.25, 0.55)) -> list[tuple[np.ndarray, np.ndarray]]:
    """Poses spread over the whole image (boards may hang off the edge), tilts up to max_tilt."""
    w, h = size
    obj = spec.object_points()
    centre = obj.mean(0)
    out = []
    while len(out) < n:
        u, v = rng.uniform(-0.05, 1.05) * w, rng.uniform(-0.05, 1.05) * h
        ray = cv2.undistortPoints(np.array([[[u, v]]], float), K, dist).ravel()
        ray = np.r_[ray, 1.0]
        tilt = np.radians(rng.uniform(0, max_tilt))
        az = rng.uniform(0, 2 * np.pi)
        rv = tilt * np.array([np.cos(az), np.sin(az), 0]) + np.array([0, 0, rng.uniform(-0.3, 0.3)])
        R = cv2.Rodrigues(rv)[0]
        tv = ray / np.linalg.norm(ray) * rng.uniform(*dist_range) * 1000 - R @ centre
        p = cv2.projectPoints(obj, rv, tv, K, dist)[0].reshape(-1, 2)
        inside = (p[:, 0] > 2) & (p[:, 0] < w - 3) & (p[:, 1] > 2) & (p[:, 1] < h - 3)
        if inside.sum() >= 12 and (R @ np.array([0, 0, 1.0]))[2] > 0.3:
            out.append((rv, tv))
    return out
