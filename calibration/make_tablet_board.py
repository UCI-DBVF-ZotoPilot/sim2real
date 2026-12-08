"""ChArUco board images for showing full-screen on a tablet (OpenCV 5.1).

Each image is exactly the tablet's native resolution, so it displays pixel-for-pixel (no resampling)
when opened full-screen in landscape. Square size = pixels per square x the panel's pixel pitch.
As with any calibration target, the absolute square size only scales distances; the lens
intrinsics do not depend on it.

Tablet setup: brightness to maximum, auto-brightness / True Tone / Night Shift OFF, auto-lock OFF.
Open the PNG in Photos, rotate to landscape, and do not zoom.

Outputs (./board next to this script): ipad_<model>_charuco.png and ipad_<model>_charuco.json
usage: make_tablet_board.py
"""
import json
from pathlib import Path

import cv2
import numpy as np

# native landscape resolution, pixel density, squares (x, y), pixels per square
TABLETS = {
    "ipad_pro_11_m2": dict(res=(2388, 1668), ppi=264, squares=(10, 7), square_px=220),
    "ipad_pro_12.9_m2": dict(res=(2732, 2048), ppi=264, squares=(10, 7), square_px=260),
}
out = Path(__file__).resolve().parent / "board"
out.mkdir(exist_ok=True)
dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_5X5_100)

for name, t in TABLETS.items():
    (w, h), (sx, sy), spx = t["res"], t["squares"], t["square_px"]
    square_mm = spx * 25.4 / t["ppi"]
    board = cv2.aruco.CharucoBoard((sx, sy), square_mm / 1000, 0.75 * square_mm / 1000, dictionary)
    img = board.generateImage((sx * spx, sy * spx), marginSize=0, borderBits=1)
    page = np.full((h, w), 255, np.uint8)
    x0, y0 = (w - img.shape[1]) // 2, (h - img.shape[0]) // 2
    page[y0:y0 + img.shape[0], x0:x0 + img.shape[1]] = img
    cv2.imwrite(str(out / f"{name}_charuco.png"), page)
    (out / f"{name}_charuco.json").write_text(json.dumps(dict(
        squares_x=sx, squares_y=sy, square_mm=round(square_mm, 4), marker_mm=round(0.75 * square_mm, 4),
        dictionary="DICT_5X5_100", legacy_pattern=False, source=name, resolution=f"{w}x{h}",
        ppi=t["ppi"], square_px=spx, opencv=cv2.__version__), indent=2))
    ids = cv2.aruco.CharucoDetector(board).detectBoard(page)[1]
    print(f"{name}: {w}x{h}, {sx}x{sy} squares of {square_mm:.3f} mm ({spx} px), "
          f"corners {0 if ids is None else len(ids)}/{(sx - 1) * (sy - 1)}")
