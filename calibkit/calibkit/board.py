"""ChArUco board definitions and target generation (screen PNG or exact-scale PDF).

OpenCV draws the board (cv2.aruco.CharucoBoard.generateImage); Pillow writes the PDF. Board JSON is
compatible with the files in sim2real/calibration/board/.
"""
from __future__ import annotations

import json
import tomllib
from dataclasses import asdict, dataclass, field
from importlib import resources
from pathlib import Path

import cv2
import numpy as np


@dataclass
class BoardSpec:
    squares_x: int
    squares_y: int
    square_mm: float
    marker_mm: float
    dictionary: str = "DICT_5X5_100"
    legacy_pattern: bool = False
    extra: dict = field(default_factory=dict)   # provenance (device, ppi, ...), kept in the JSON

    @classmethod
    def load(cls, path: str | Path) -> "BoardSpec":
        d = json.loads(Path(path).read_text())
        keys = {"squares_x", "squares_y", "square_mm", "marker_mm", "dictionary", "legacy_pattern"}
        return cls(**{k: d[k] for k in keys if k in d}, extra={k: v for k, v in d.items() if k not in keys})

    def save(self, path: str | Path) -> None:
        d = asdict(self)
        d.update(d.pop("extra"))
        Path(path).write_text(json.dumps(d, indent=2))

    @property
    def n_corners(self) -> int:
        return (self.squares_x - 1) * (self.squares_y - 1)

    def cv_board(self) -> cv2.aruco.CharucoBoard:
        dic = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, self.dictionary))
        b = cv2.aruco.CharucoBoard((self.squares_x, self.squares_y), self.square_mm, self.marker_mm, dic)
        b.setLegacyPattern(bool(self.legacy_pattern))
        return b

    def object_points(self) -> np.ndarray:
        """(n_corners, 3) inner-corner coordinates in mm, indexed by ChArUco corner id."""
        return np.asarray(self.cv_board().getChessboardCorners(), np.float64).reshape(-1, 3)


def devices() -> dict:
    return tomllib.loads(resources.files("calibkit").joinpath("devices.toml").read_text())


def _check(spec: BoardSpec, img: np.ndarray) -> int:
    ids = cv2.aruco.CharucoDetector(spec.cv_board()).detectBoard(img)[1]
    found = 0 if ids is None else len(ids)
    if found != spec.n_corners:
        raise RuntimeError(f"self-check failed: OpenCV found {found}/{spec.n_corners} corners on the generated board")
    return found


def make_screen(device: str, out_dir: Path) -> tuple[Path, Path, str]:
    """Native-resolution PNG for a screen; shown full-screen it is pixel-for-pixel."""
    t = devices()["screen"][device]
    (w, h), (sx, sy), spx, ppi = t["resolution"], t["squares"], t["square_px"], t["ppi"]
    square_mm = spx * 25.4 / ppi
    spec = BoardSpec(sx, sy, round(square_mm, 4), round(0.75 * square_mm, 4),
                     extra=dict(source=device, resolution=f"{w}x{h}", ppi=ppi, square_px=spx, opencv=cv2.__version__))
    img = spec.cv_board().generateImage((sx * spx, sy * spx), marginSize=0, borderBits=1)
    page = np.full((h, w), 255, np.uint8)
    x0, y0 = (w - img.shape[1]) // 2, (h - img.shape[0]) // 2
    page[y0:y0 + img.shape[0], x0:x0 + img.shape[1]] = img
    _check(spec, page)
    out_dir.mkdir(parents=True, exist_ok=True)
    png, js = out_dir / f"{device}_charuco.png", out_dir / f"{device}_charuco.json"
    cv2.imwrite(str(png), page)
    spec.save(js)
    msg = (f"{t['label']}: {sx}x{sy} squares of {square_mm:.3f} mm ({spx} screen px), {spec.n_corners} corners.\n"
           f"Show {png.name} full-screen in landscape, no zoom; brightness max; auto-brightness, "
           f"True Tone, Night Shift and auto-lock OFF.")
    return png, js, msg


def make_paper(paper: str, out_dir: Path, px_per_square: int = 300) -> tuple[Path, Path, str]:
    """Exact-scale PDF: each square is px_per_square PDF pixels and the PDF dpi is set to match."""
    t = devices()["paper"][paper]
    (sx, sy), smm, (pw, ph) = t["squares"], t["square_mm"], t["page_mm"]
    spec = BoardSpec(sx, sy, smm, round(smm * 22 / 30, 4), extra=dict(source=f"paper_{paper}", opencv=cv2.__version__))
    dpi = px_per_square * 25.4 / smm
    page_px = (round(pw * dpi / 25.4), round(ph * dpi / 25.4))
    bw, bh = sx * px_per_square, sy * px_per_square
    if bw > page_px[0] or bh > page_px[1]:
        raise ValueError("board does not fit the page")
    img = spec.cv_board().generateImage((bw, bh), marginSize=0, borderBits=1)
    page = np.full((page_px[1], page_px[0]), 255, np.uint8)
    x0, y0 = (page_px[0] - bw) // 2, (page_px[1] - bh) // 2
    page[y0:y0 + bh, x0:x0 + bw] = img
    _check(spec, img)
    from PIL import Image
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"charuco_{sx}x{sy}_{smm:g}mm_{paper}"
    pdf, js = out_dir / f"{name}.pdf", out_dir / f"{name}.json"
    Image.fromarray(page).save(pdf, resolution=dpi)
    spec.save(js)
    msg = (f"{t['label']}: {sx}x{sy} squares of {smm:g} mm, {spec.n_corners} corners.\n"
           f"Print at 100% / actual size (never 'fit to page'); glue flat to a rigid board. "
           f"Measure {sx - 1} squares: they must be {(sx - 1) * smm:g} mm, else edit square_mm and marker_mm in the JSON.")
    return pdf, js, msg
