"""Live preview and frame capture for the Arducam B0332 (OV9281, UVC) with OpenCV 5.1.

Uses, all on the same window:
  * focusing:     the sharpness number (variance of the Laplacian in the centre) rises as the
                  lens comes into focus; turn the M12 lens to the maximum, then lock it.
  * calibration:  with --board, ChArUco corners are detected live, and a coverage grid shows which
                  parts of the image already have corners. Press SPACE to save.
  * guided calibration (--board --auto --intrinsics): no keys. The target zones are drawn on the
                  image (red = still needed, green = done) with one "NEXT:" instruction; a frame is
                  saved, with a beep, whenever the board is still and fills a needed target.
  * plain capture: dark frames (tape over the lens), LED tests, anything else.

Keys:  SPACE save frame   S open the driver's settings dialog (exposure, gain, ...)   Q quit

Frames are saved losslessly as PNG (grey, as the sensor is mono) to --out, which by default is
%TEMP%\\sim2real\\captures\\<date-time> (outside the repo: calibration images are large).

usage:
  python -m s2r.measure.live_capture --index 1                                   # the B0332 was index 1 on this laptop
  python -m s2r.measure.live_capture --index 1 --board assets\\targets\\ipad_pro_11_m2_charuco.json
  python -m s2r.measure.live_capture --index 1 --board <board.json> --auto --intrinsics <intrinsics.json>
  python -m s2r.measure.live_capture --index 1 --format MJPG --fps 120           # flight mode (MJPEG, ~120 fps measured)
"""
import argparse
import json
import os
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--index", type=int, default=0, help="camera index (the laptop's own cameras are usually 0 and 1)")
ap.add_argument("--format", choices=["MJPG", "YUY2"], default="YUY2", help="YUY2 = uncompressed (max 10 fps)")
ap.add_argument("--width", type=int, default=1280)
ap.add_argument("--height", type=int, default=800)
ap.add_argument("--fps", type=float, default=10)
ap.add_argument("--board", type=Path, help="ChArUco board JSON from calibration/make_*_board.py")
ap.add_argument("--min-corners", type=int, default=12, help="with --board: only save frames with at least this many corners")
ap.add_argument("--auto", action="store_true", help="with --board: guided capture, saves automatically")
ap.add_argument("--intrinsics", type=Path, help="with --auto: intrinsics.json from s2r.measure.calibrate (adds tilt targets)")
ap.add_argument("--per-target", type=int, default=3, help="with --auto: frames wanted per target")
ap.add_argument("--tilt-deg", type=float, default=25, help="with --auto: tilt that counts for a tilt target")
ap.add_argument("--replay", type=Path, help="test the overlay on saved frames: writes overlay_###.png, no camera")
ap.add_argument("--out", type=Path, default=Path(os.environ.get("TEMP", ".")) / "sim2real" / "captures"
                / datetime.now().strftime("%Y%m%d_%H%M%S"))
args = ap.parse_args()

if args.replay:
    replay = iter(sorted(args.replay.glob("frame_*.png")))
else:
    # DirectShow exposes the UVC controls (and the settings dialog) on Windows.
    cap = cv2.VideoCapture(args.index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        raise SystemExit(f"no camera at index {args.index} (is another capture window still open?)")
    # Order matters with DirectShow: set the size and rate first, the pixel format LAST. Setting MJPG
    # first is silently undone (the B0332 falls back to YUY2 at ~5-10 fps instead of MJPEG at ~120).
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    cap.set(cv2.CAP_PROP_FPS, args.fps)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*args.format))
    fourcc = int(cap.get(cv2.CAP_PROP_FOURCC)).to_bytes(4, "little").decode(errors="replace")
    print(f"camera {args.index}: {int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))}x{int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))} "
          f"{fourcc} @ {cap.get(cv2.CAP_PROP_FPS):g} fps requested")

detector, board, grid = None, None, None
if args.board:
    b = json.loads(args.board.read_text())
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, b["dictionary"]))
    board = cv2.aruco.CharucoBoard((b["squares_x"], b["squares_y"]), b["square_mm"] / 1000, b["marker_mm"] / 1000, dictionary)
    detector = cv2.aruco.CharucoDetector(board)
    grid = np.zeros((6, 8), int)   # coverage: corners seen in saved frames, per image cell

# ---- guided capture (--auto) -----------------------------------------------------------------
# Edge zones: the outer 12% of the image, where lens distortion is largest. A zone counts when at
# least 3 board corners land inside it. Tilt targets: the board turned more than --tilt-deg with
# each side nearer the camera in turn (tilts separate focal length from distance).
EDGE = 0.12
ZONES = {  # name: (x0, y0, x1, y1) as fractions of the image
    "top-left": (0, 0, EDGE, EDGE), "top": (0.3, 0, 0.7, EDGE), "top-right": (1 - EDGE, 0, 1, EDGE),
    "right": (1 - EDGE, 0.3, 1, 0.7), "bottom-right": (1 - EDGE, 1 - EDGE, 1, 1),
    "bottom": (0.3, 1 - EDGE, 0.7, 1), "bottom-left": (0, 1 - EDGE, EDGE, 1), "left": (0, 0.3, EDGE, 0.7),
}
TILTS = ["left side nearer", "right side nearer", "top nearer", "bottom nearer"]
K = dist = None
if args.intrinsics:
    cal = json.loads(args.intrinsics.read_text())
    K, dist = np.array(cal["camera_matrix"]), np.array(cal["dist_coeffs"])
hits = {z: 0 for z in ZONES} | ({t: 0 for t in TILTS} if K is not None else {})
saved_pos, prev_gray, last_auto = [], None, 0.0


def zones_hit(pts, w, h, need=3):
    x, y = pts[:, 0] / w, pts[:, 1] / h
    return [z for z, (x0, y0, x1, y1) in ZONES.items() if ((x >= x0) & (x < x1) & (y >= y0) & (y < y1)).sum() >= need]


def tilt_of(corners, ids):
    """Board tilt (deg) and which side of the board (in the image) is nearer the camera."""
    obj, img = board.matchImagePoints(corners.reshape(-1, 1, 2), ids.reshape(-1, 1))
    _, rvec, _ = cv2.solvePnP(obj, img, K, dist)
    n = cv2.Rodrigues(rvec)[0][:, 2]                      # board normal in camera coordinates
    tilt = float(np.degrees(np.arccos(min(1.0, abs(n[2])))))
    gx, gy = -n[0] / n[2], -n[1] / n[2]                   # depth change per unit x (right) and y (down)
    if abs(gx) > abs(gy):
        side = "right side nearer" if gx < 0 else "left side nearer"
    else:
        side = "bottom nearer" if gy < 0 else "top nearer"
    return tilt, side


def current_target():
    """The one target to work on now: edge boxes first, then tilts."""
    for t in hits:
        if hits[t] < args.per_target:
            return t
    return None


def instructions(t):
    """Two plain lines for the current target. Directions refer to the PREVIEW, which is not
    mirrored: when you face the camera, its left is your right, so watch the screen, not words."""
    if t is None:
        return ["ALL DONE.", "Press Q to finish."]
    if t in ZONES:
        return [f"Move the iPad so the board covers the flashing box ({t}).",
                "Watch the preview. Board facing the camera; part of it may go off-screen."]
    side = t.replace(" nearer", "")
    return [f"Keep the board in the middle and turn it so its {side.upper()} comes toward the camera.",
            f"Like opening a door, about 35 deg. Keep turning until the bar goes green (> {args.tilt_deg:.0f} deg)."]


def draw_guide(view, live_zones, tilt, side, status):
    h, w = view.shape[:2]
    t = current_target()
    total = len(hits) * args.per_target
    done = sum(min(c, args.per_target) for c in hits.values())
    blink = int(time.time() * 3) % 2 == 0
    # edge boxes: green when done, the current one flashes red; the others are just outlined
    shade = view.copy()
    for z, (x0, y0, x1, y1) in ZONES.items():
        p0, p1 = (int(x0 * w), int(y0 * h)), (int(x1 * w) - 1, int(y1 * h) - 1)
        if hits[z] >= args.per_target:
            cv2.rectangle(shade, p0, p1, (0, 200, 0), -1)
        elif z == t and blink:
            cv2.rectangle(shade, p0, p1, (0, 0, 255), -1)
    cv2.addWeighted(shade, 0.45, view, 0.55, 0, view)
    for z, (x0, y0, x1, y1) in ZONES.items():
        p0, p1 = (int(x0 * w), int(y0 * h)), (int(x1 * w) - 1, int(y1 * h) - 1)
        col = (0, 0, 255) if z == t else (0, 255, 255) if z in live_zones else (160, 160, 160)
        cv2.rectangle(view, p0, p1, col, 4 if z == t else 1)
    # tilt bar, only while a tilt is the current target
    if t in TILTS and K is not None:
        x0, y0, bw, bh = int(0.3 * w), int(0.45 * h), int(0.4 * w), 28
        frac = 0 if tilt is None else min(tilt / 45, 1)
        good = tilt is not None and tilt > args.tilt_deg and side == t
        cv2.rectangle(view, (x0, y0), (x0 + bw, y0 + bh), (60, 60, 60), -1)
        cv2.rectangle(view, (x0, y0), (x0 + int(frac * bw), y0 + bh), (0, 220, 0) if good else (0, 200, 255), -1)
        tx = x0 + int(args.tilt_deg / 45 * bw)
        cv2.line(view, (tx, y0 - 6), (tx, y0 + bh + 6), (255, 255, 255), 2)
        label = "board not seen" if tilt is None else (
            f"{tilt:.0f} deg" + ("" if side == t or tilt < 8 else f"  - wrong way: {side.replace(' nearer', '')} is nearer"))
        cv2.putText(view, label, (x0, y0 - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
    # header: step counter and save status; footer: the two instruction lines
    head = f"step {min(done + 1, total)} of {total}    {status}"
    cv2.rectangle(view, (int(0.13 * w), 0), (int(0.87 * w), 40), (0, 0, 0), -1)
    cv2.putText(view, head, (int(0.13 * w) + 10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                (0, 255, 0) if status.startswith("SAVED") else (255, 255, 255), 2, cv2.LINE_AA)
    lines = instructions(t)
    y = int(0.70 * h)
    cv2.rectangle(view, (int(0.13 * w), y - 34), (int(0.87 * w), y + 46), (0, 0, 0), -1)
    for i, line in enumerate(lines):
        cv2.putText(view, line, (int(0.13 * w) + 10, y + i * 36), cv2.FONT_HERSHEY_SIMPLEX, 0.72 if i else 0.8,
                    (0, 255, 0) if t is None else ((0, 255, 255) if i == 0 else (255, 255, 255)), 2, cv2.LINE_AA)


args.out.mkdir(parents=True, exist_ok=True)
saved, n_view, t_last, fps_est = 0, 0, time.perf_counter(), 0.0
print(f"saving to {args.out}")
while True:
    if args.replay:
        f = next(replay, None)
        if f is None:
            break
        ok, frame = True, cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)
    else:
        ok, frame = cap.read()
    if not ok:
        print("frame grab failed")
        break
    now = time.perf_counter()
    fps_est = 0.9 * fps_est + 0.1 / max(now - t_last, 1e-6)
    t_last = now
    gray = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    view = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

    # focus metric in the central third
    c = gray[h // 3:2 * h // 3, w // 3:2 * w // 3]
    sharp = cv2.Laplacian(c, cv2.CV_64F).var()

    n_corners, corners, ids = 0, None, None
    if detector is not None:
        corners, ids, _, _ = detector.detectBoard(gray)
        if ids is not None:
            n_corners = len(ids)
            # OpenCV 5.1 returns corners as (N, 2); the drawing function expects (N, 1, 2)
            cv2.aruco.drawDetectedCornersCharuco(view, corners.reshape(-1, 1, 2),
                                                 None if args.auto else ids.reshape(-1, 1), (0, 255, 0))
        if not args.auto:                                 # coverage grid (manual mode only)
            gh, gw = grid.shape
            for r in range(gh):
                for q in range(gw):
                    if grid[r, q] == 0:
                        cv2.rectangle(view, (q * w // gw, r * h // gh), ((q + 1) * w // gw - 1, (r + 1) * h // gh - 1),
                                      (0, 0, 255), 1)

    if args.auto and detector is not None:
        moving = prev_gray is not None and cv2.absdiff(gray, prev_gray).mean() > 1.5 and not args.replay
        prev_gray = gray
        tilt = side = None
        live = []
        if n_corners >= max(args.min_corners, 8):
            pts = corners.reshape(-1, 2)
            live = zones_hit(pts, w, h)
            if K is not None:
                tilt, side = tilt_of(corners, ids)
        got = live + ([side] if tilt is not None and tilt > args.tilt_deg else [])
        needed = [t for t in got if t in hits and hits[t] < args.per_target]
        if n_corners < args.min_corners:
            status = "board not seen" if n_corners == 0 else "too little of the board visible"
        elif not needed:
            status = "not in a needed position yet"
        elif moving:
            status = "in position: HOLD STILL"
        else:
            status = "in position: hold still"
        if now - last_auto < 1.2 and saved:
            status = "SAVED - move to a new spot"
        if n_corners >= args.min_corners and needed and not moving and (now - last_auto > 1.0 or args.replay):
            pos = dict(zip(ids.ravel(), corners.reshape(-1, 2)))
            novel = True
            for sp in saved_pos:                          # same pose as an earlier save?
                common = [i for i in pos if i in sp]
                if len(common) >= 0.7 * len(pos) and np.median([np.linalg.norm(pos[i] - sp[i]) for i in common]) < 25:
                    novel = False
                    break
            if not novel:
                status = "already saved this spot: shift it a little"
            if novel:
                if not args.replay:
                    cv2.imwrite(str(args.out / f"frame_{saved:03d}.png"), gray)
                saved += 1
                last_auto = now
                saved_pos.append(pos)
                for t in got:
                    hits[t] += 1
                left = sum(1 for c in hits.values() if c < args.per_target)
                print(f"saved {saved - 1:03d}: +{', '.join(needed)}   ({left} targets left)", flush=True)
                if not args.replay:
                    try:
                        import winsound
                        winsound.Beep(1500, 80)
                    except Exception:
                        pass
        draw_guide(view, live, tilt, side, status)
    else:
        hud = f"{fps_est:5.1f} fps  sharpness {sharp:7.1f}  saved {saved}"
        if detector is not None:
            hud += f"  corners {n_corners}  empty cells {int((grid == 0).sum())}/{grid.size}"
        cv2.putText(view, hud, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2, cv2.LINE_AA)

    if args.replay:
        cv2.imwrite(str(args.out / f"overlay_{n_view:03d}.png"), view)
        n_view += 1
        continue
    cv2.imshow("live_capture (SPACE save, S settings, Q quit)", view)

    key = cv2.waitKey(1) & 0xFF
    if key in (ord("q"), 27):
        break
    if key == ord("s"):
        cap.set(cv2.CAP_PROP_SETTINGS, 1)                 # driver dialog: exposure, gain, ...
    if key == ord(" ") and not args.auto:
        if detector is not None and n_corners < args.min_corners:
            print(f"not saved: only {n_corners} corners (need {args.min_corners})")
            continue
        path = args.out / f"frame_{saved:03d}.png"
        cv2.imwrite(str(path), gray)
        saved += 1
        if corners is not None and n_corners:
            gh, gw = grid.shape
            for (x, y) in corners.reshape(-1, 2):
                grid[min(int(y * gh / h), gh - 1), min(int(x * gw / w), gw - 1)] += 1
        print(f"saved {path.name}" + (f" ({n_corners} corners)" if detector is not None else ""))

if not args.replay:
    cap.release()
    cv2.destroyAllWindows()
print(f"{saved} frames in {args.out}")
