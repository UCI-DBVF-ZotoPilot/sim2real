"""Corner detection (OpenCV CharucoDetector, which refines every corner with cornerSubPix)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .board import BoardSpec


@dataclass
class Detection:
    name: str                 # e.g. "20261206_031747/frame_000.png"
    ids: np.ndarray           # (n,) int ChArUco corner ids
    corners: np.ndarray       # (n, 2) float64 pixel positions
    size: tuple[int, int]     # (w, h)
    clipped: np.ndarray       # (n,) fraction of saturated pixels (>= 250) in a 9x9 patch around each corner

    @property
    def n(self) -> int:
        return len(self.ids)


class Detector:
    def __init__(self, spec: BoardSpec):
        self.spec = spec
        self.board = spec.cv_board()
        self.det = cv2.aruco.CharucoDetector(self.board)
        self.obj = spec.object_points()

    def detect(self, gray: np.ndarray, name: str = "") -> Detection:
        h, w = gray.shape[:2]
        corners, ids, _, _ = self.det.detectBoard(gray)
        if ids is None or len(ids) == 0:
            return Detection(name, np.zeros(0, int), np.zeros((0, 2)), (w, h), np.zeros(0))
        ids, corners = ids.ravel().astype(int), corners.reshape(-1, 2).astype(np.float64)
        sat = (gray >= 250).astype(np.float32)
        frac = cv2.boxFilter(sat, -1, (9, 9), normalize=True)
        xi = np.clip(np.round(corners[:, 0]).astype(int), 0, w - 1)
        yi = np.clip(np.round(corners[:, 1]).astype(int), 0, h - 1)
        return Detection(name, ids, corners, (w, h), frac[yi, xi].astype(np.float64))


def load_gray(path: Path) -> np.ndarray:
    g = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if g is None:
        raise IOError(f"cannot read {path}")
    if g.ndim == 3:   # colour or MJPEG-decoded frames: use luma (MJPEG channels differ slightly)
        g = cv2.cvtColor(g, cv2.COLOR_BGR2GRAY)
    if g.dtype != np.uint8:
        g = (g >> (8 * g.itemsize - 8)).astype(np.uint8) if g.dtype == np.uint16 else g.astype(np.uint8)
    return g


def frame_files(folders: list[Path]) -> list[Path]:
    files = []
    for d in folders:
        d = Path(d)
        fs = sorted(d.glob("frame_*.png")) or sorted(p for p in d.glob("*.png") if not p.name.startswith("overlay"))
        files += fs
    return files


def detect_folders(spec: BoardSpec, folders: list[Path], cache: bool = True, workers: int = 8) -> list[Detection]:
    """Detect every frame. Results are cached per folder in .calibkit_detections.npz (keyed by board)."""
    out: list[Detection] = []
    key = f"{spec.squares_x}x{spec.squares_y}_{spec.dictionary}_{spec.legacy_pattern}_{cv2.__version__}"
    for d in folders:
        d = Path(d)
        files = frame_files([d])
        cpath = d / ".calibkit_detections.npz"
        if cache and cpath.exists():
            z = np.load(cpath, allow_pickle=True)
            if str(z["key"]) == key and list(z["names"]) == [f.name for f in files]:
                for i, f in enumerate(files):
                    out.append(Detection(f"{d.name}/{f.name}", z["ids"][i], z["corners"][i],
                                         tuple(z["size"]), z["clipped"][i]))
                continue
        import threading
        from concurrent.futures import ThreadPoolExecutor   # OpenCV releases the GIL in detectBoard
        local = threading.local()

        def one(f):
            if not hasattr(local, "det"):
                local.det = Detector(spec)                    # one detector per thread
            return local.det.detect(load_gray(f), f"{d.name}/{f.name}")
        with ThreadPoolExecutor(workers) as ex:
            dets = list(ex.map(one, files))
        out += dets
        if cache and dets:
            try:
                np.savez(cpath, key=key, names=np.array([f.name for f in files]), size=np.array(dets[0].size),
                         ids=np.array([x.ids for x in dets] + [None], dtype=object)[:-1],
                         corners=np.array([x.corners for x in dets] + [None], dtype=object)[:-1],
                         clipped=np.array([x.clipped for x in dets] + [None], dtype=object)[:-1])
            except OSError:
                pass
    return out
