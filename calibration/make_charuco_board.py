"""Generate a size-accurate ChArUco calibration board on a US Letter page (OpenCV 5.1 + Pillow).

The board is drawn by OpenCV (`cv2.aruco.CharucoBoard.generateImage`) and written to PDF by
Pillow at a resolution chosen so that one square is exactly SQUARE_MM on paper: each square is a
whole number of pixels (PX_PER_SQUARE) and the PDF's DPI is set to match, so nothing is rounded or
resampled. The page holds only the board, centred on white.

Outputs (next to this script, in ./board):
  charuco_8x6_30mm_letter.pdf    print at 100% / actual size
  charuco_8x6_30mm_letter.json   board definition for the calibration step

usage: make_charuco_board.py
"""
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

SQUARES_X, SQUARES_Y = 8, 6          # 7 x 5 = 35 inner corners
SQUARE_MM, MARKER_MM = 30.0, 22.0    # marker sits inside each white square
DICTIONARY = "DICT_5X5_100"          # 24 markers needed, 100 available
PX_PER_SQUARE = 300                  # whole pixels per square -> exact scaling
PAGE_MM = (279.4, 215.9)             # US Letter, landscape

dpi = PX_PER_SQUARE * 25.4 / SQUARE_MM                       # 254 dpi: 300 px == 30.000 mm
page_px = tuple(round(mm * dpi / 25.4) for mm in PAGE_MM)    # (2794, 2159), exact at 254 dpi
board_px = (SQUARES_X * PX_PER_SQUARE, SQUARES_Y * PX_PER_SQUARE)

dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, DICTIONARY))
board = cv2.aruco.CharucoBoard((SQUARES_X, SQUARES_Y), SQUARE_MM / 1000, MARKER_MM / 1000, dictionary)
board_img = board.generateImage(board_px, marginSize=0, borderBits=1)

page = np.full((page_px[1], page_px[0]), 255, np.uint8)
x0, y0 = (page_px[0] - board_px[0]) // 2, (page_px[1] - board_px[1]) // 2
page[y0:y0 + board_px[1], x0:x0 + board_px[0]] = board_img

out = Path(__file__).resolve().parent / "board"
out.mkdir(exist_ok=True)
name = f"charuco_{SQUARES_X}x{SQUARES_Y}_{SQUARE_MM:g}mm_letter"
Image.fromarray(page).save(out / f"{name}.pdf", resolution=dpi)
(out / f"{name}.json").write_text(json.dumps(dict(
    squares_x=SQUARES_X, squares_y=SQUARES_Y, square_mm=SQUARE_MM, marker_mm=MARKER_MM,
    dictionary=DICTIONARY, legacy_pattern=False, opencv=cv2.__version__,
), indent=2))

# Check: OpenCV must find every inner corner on the generated board.
ids = cv2.aruco.CharucoDetector(board).detectBoard(board_img)[1]
expected = (SQUARES_X - 1) * (SQUARES_Y - 1)
found = 0 if ids is None else len(ids)
print(f"{out / name}.pdf: {SQUARES_X}x{SQUARES_Y} squares of {SQUARE_MM} mm, page {PAGE_MM[0]} x {PAGE_MM[1]} mm "
      f"at {dpi:g} dpi, margins {x0 * 25.4 / dpi:.1f} / {y0 * 25.4 / dpi:.1f} mm; corners {found}/{expected}")
if found != expected:
    raise SystemExit("detection check failed")
