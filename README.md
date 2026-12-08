# sim2real: make the simulator match the real OV9281

The studies in this repo use a modelled camera with assumed lens, noise, sharpness and
compression values. `sim2real` replaces those assumptions with measurements from the real Arducam
B0332 (OV9281), then checks the simulator against real footage. The goal is a calibrated
"digital twin": simulated results we can trust before flying.

| Step | Measures | Status |
|---|---|---|
| 1. Lens and intrinsics | focal length, image centre, distortion (ChArUco board) | done (0.086 px RMS) |
| 2. Noise and response | gain, read noise, black level, tone curve, vignetting (flat and dark frames, uncompressed YUY2) | to do |
| 3. LED sensitivity | signal per mA for the actual 660 / 850 nm LEDs | to do |
| 4. Sharpness | PSF from a slanted edge, centre and corners, visible and 850 nm | near range done (`optics/edge_sharpness.py`): σ 0.43 px in focus, flat across the image; flight-distance edge still to shoot |
| 5. Timing | exposure-to-arrival latency, trigger mode (MCU-timed LED) | to do |
| 6. Compression | MJPEG quantization tables read from real frames | done (`capture/probe_camera.py` → `assets/camera/mjpeg/b0332_probe.json`): fixed tables, ≈ IJG quality 64, 4:2:2 |
| 7. Validation | real vs simulated known scenes, compared statistically | to do |

## Setup (Windows)

```powershell
py -m venv sim2real\.venv
sim2real\.venv\Scripts\python -m pip install -r sim2real\requirements.txt
```

This folder uses **OpenCV 5.1** (the latest stable release, pinned in `requirements.txt`), with its
own environment separate from `led_sim`.

## Step 1: the calibration board

```powershell
sim2real\.venv\Scripts\python sim2real\calibration\make_charuco_board.py
```

This writes `calibration/board/charuco_8x6_30mm_letter.pdf` (the page to print) and
`charuco_8x6_30mm_letter.json` (the board definition the calibration step loads).

- **The board:** a chessboard of 8 x 6 squares, 30 mm each, with 22 mm ArUco markers
  (`DICT_5X5_100`) in the white squares, giving 35 inner corners. The markers let OpenCV find the
  board even when part of it is out of frame.
- **How it's made:** OpenCV draws the board (`CharucoBoard.generateImage`) and Pillow writes the
  PDF. Each square is exactly 300 px and the PDF is set to 254 dpi, so a square is exactly
  30.000 mm on a US Letter page, with no rounding or resampling. The page contains only the board.
- **Check:** the script confirms that OpenCV detects all 35 corners on the generated board.

**Printing:**
1. Print the PDF at **100% / actual size**, never "fit to page", on US Letter.
2. Glue it flat onto foam board or a clipboard.
3. Measure across several squares with a ruler: 7 squares should be 210 mm. If the printer
   scaled it, put the measured square size in the JSON's `square_mm` and scale `marker_mm` by
   the same factor.

**Shooting.** Lock the lens focus first (focus far away, tape the ring). Then either:
- **Free capture:** `capture\live_capture.py --index 1 --board <board.json>`, press SPACE per pose.
  Cover the whole image, edges and corners included, with some views tilted 30-45°.
- **Guided capture** (after a first calibration, for the edges and tilts it missed):
  `capture\live_capture.py --index 1 --board <board.json> --auto --intrinsics <intrinsics.json>`.
  The window gives one step at a time ("step 5 of 36"): move the board into the flashing box, or
  turn it like a door until the bar goes green. It saves on its own when you hold still.
  The preview isn't mirrored, so watch the screen rather than going by left/right.

The iPad board (`make_tablet_board.py`, shown full-screen) works as well as the print and needs
no printer.

**Calibrating:**
```powershell
sim2real\.venv\Scripts\python sim2real\calibration\calibrate.py <capture folder> [more folders] --board <board.json>
```
It removes near-duplicate frames and outliers, fits the standard and the rational distortion
model, checks on held-out views, and writes `assets/camera/calibration/<name>/intrinsics.json` plus a
coverage/residual image.

**Result (2026-12-06, iPad board, 262 views):** RMS 0.086 px (hold-out 0.086), fx 914.74 /
fy 914.51 ± 0.11 px, centre (654.95, 408.22), FOV 69.96 x 47.25°, k1 +0.0413, k2 -0.0560,
k3 -0.0118. The edge and tilted views mattered: without them fx was 913.1 and the corner
distortion was off by up to 3.5 px.

Reference: OpenCV's [ChArUco detection](https://docs.opencv.org/4.x/df/d4a/tutorial_charuco_detection.html)
and [calibration](https://docs.opencv.org/4.x/da/d13/tutorial_aruco_calibration.html) tutorials.
Use the current `CharucoDetector` API; ignore older posts that use `interpolateCornersCharuco`.
