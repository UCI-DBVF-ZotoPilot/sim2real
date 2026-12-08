"""Lens calibration with no printing: show a ChArUco board on this laptop's screen and auto-capture.

The laptop's LCD (AUO B180QAN01.0, 18" IPS, 2560 x 1600, 240 Hz) is flatter than any print, and its
pixel grid sets the board size exactly: square_mm = pixels per square x pixel pitch.

The same laptop shows the board and runs the camera, so there is no live preview to look at (it
would cover the board). Instead the script captures automatically: it saves a frame whenever the
camera sees enough corners and the image is still (you have paused), beeps, and prints progress in
the margin below the board. Move the camera around the screen; pause for each beep.

Notes:
  * Windows display scaling (150% here) would resample the board. The script makes itself
    DPI-aware so it draws at true native pixels, and checks that the window really is 2560 x 1600.
  * Screen brightness to maximum (LCD backlights often flicker at lower settings), dim room.
  * The absolute square size only scales the board-to-camera distances. It does NOT affect the
    lens intrinsics (focal length in pixels, image centre, distortion), so the ~0.2% uncertainty
    in pixel pitch does not matter for calibrating the lens.

Outputs (in --out, default %TEMP%\\sim2real\\captures\\<date-time>_screen):
  frame_###.png   saved camera frames (lossless, grey)
  board.json      the displayed board's definition, for the calibration step

Keys: Q or Esc quits.
usage: python -m s2r.measure.screen_charuco [--camera 1] [--pitch-mm 0.15144] [--target 40]
"""
import argparse
import ctypes
import json
import os
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--camera", type=int, default=1, help="OpenCV index of the B0332 (1 on this laptop)")
ap.add_argument("--pitch-mm", type=float, default=25.4 / 167.72,
                help="screen pixel pitch; default from the panel's 167.72 ppi (EDID says 387 x 242 mm, 0.1512)")
ap.add_argument("--squares", type=int, nargs=2, default=(10, 7), help="squares across and down")
ap.add_argument("--square-px", type=int, default=210, help="screen pixels per square")
ap.add_argument("--target", type=int, default=40, help="stop after this many saved frames")
ap.add_argument("--min-corners", type=int, default=15)
ap.add_argument("--out", type=Path, default=Path(os.environ.get("TEMP", ".")) / "sim2real" / "captures"
                / (datetime.now().strftime("%Y%m%d_%H%M%S") + "_screen"))
args = ap.parse_args()

# Draw at true native pixels: without this, Windows scales the window by the display-scaling factor.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)        # per-monitor DPI aware
except (AttributeError, OSError):
    ctypes.windll.user32.SetProcessDPIAware()
screen_w, screen_h = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)

sx, sy = args.squares
board_w, board_h = sx * args.square_px, sy * args.square_px
if board_w > screen_w or board_h > screen_h - 60:
    raise SystemExit(f"board {board_w}x{board_h} px does not fit the {screen_w}x{screen_h} screen")
square_mm = args.square_px * args.pitch_mm
marker_mm = 0.75 * square_mm
dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_5X5_100)
board = cv2.aruco.CharucoBoard((sx, sy), square_mm / 1000, marker_mm / 1000, dictionary)
board_img = board.generateImage((board_w, board_h), marginSize=0, borderBits=1)

canvas = np.full((screen_h, screen_w), 255, np.uint8)
x0, y0 = (screen_w - board_w) // 2, (screen_h - board_h) // 2 - 20
canvas[y0:y0 + board_h, x0:x0 + board_w] = board_img
status_y = y0 + board_h + 40                          # status text goes in the margin below the board

args.out.mkdir(parents=True, exist_ok=True)
(args.out / "board.json").write_text(json.dumps(dict(
    squares_x=sx, squares_y=sy, square_mm=round(square_mm, 4), marker_mm=round(marker_mm, 4),
    dictionary="DICT_5X5_100", legacy_pattern=False, source="screen", screen=f"{screen_w}x{screen_h}",
    square_px=args.square_px, pitch_mm=args.pitch_mm, opencv=cv2.__version__,
), indent=2))

cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
if not cap.isOpened():
    raise SystemExit(f"no camera at index {args.camera}")
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)               # size first, pixel format last (DirectShow)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 800)
cap.set(cv2.CAP_PROP_FPS, 10)
cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUY2"))   # uncompressed for calibration
detector = cv2.aruco.CharucoDetector(board)

win = "screen_charuco"
cv2.namedWindow(win, cv2.WINDOW_NORMAL)
cv2.setWindowProperty(win, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
cv2.imshow(win, canvas)
cv2.waitKey(300)
_, _, ww, wh = cv2.getWindowImageRect(win)
if (ww, wh) != (screen_w, screen_h):
    print(f"WARNING: window is {ww}x{wh}, not {screen_w}x{screen_h}: the board may be rescaled")

grid = np.zeros((6, 8), int)                          # camera-image coverage of saved corners
prev, saved, last_save = None, 0, 0.0
print(f"board {sx}x{sy}, square {square_mm:.3f} mm ({args.square_px} px), saving to {args.out}")
while saved < args.target:
    ok, frame = cap.read()
    if not ok:
        print("camera frame grab failed")
        break
    gray = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    moving = prev is not None and cv2.absdiff(gray, prev).mean() > 1.5
    prev = gray
    corners, ids, _, _ = detector.detectBoard(gray)
    n = 0 if ids is None else len(ids)
    if n >= args.min_corners and not moving and time.time() - last_save > 1.5:
        cv2.imwrite(str(args.out / f"frame_{saved:03d}.png"), gray)
        h, w = gray.shape
        for (x, y) in corners.reshape(-1, 2):
            grid[min(int(y * 6 / h), 5), min(int(x * 8 / w), 7)] += 1
        saved += 1
        last_save = time.time()
        try:
            import winsound
            winsound.Beep(1500, 80)
        except Exception:
            pass
    view = canvas.copy()
    empty = int((grid == 0).sum())
    msg = (f"saved {saved}/{args.target}   corners seen {n:2d}   {'MOVING' if moving else 'still'}   "
           f"empty image cells {empty}/48 (cover edges and corners, tilt 30-45 deg)   Q quits")
    cv2.putText(view, msg, (x0, status_y), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 0, 2, cv2.LINE_AA)
    cv2.imshow(win, view)
    if (cv2.waitKey(1) & 0xFF) in (ord("q"), 27):
        break

cap.release()
cv2.destroyAllWindows()
print(f"{saved} frames in {args.out}; empty image cells: {int((grid == 0).sum())}/48")
