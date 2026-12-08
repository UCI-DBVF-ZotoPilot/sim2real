# Master prompt: a team-grade camera calibration utility

You are the team's camera calibration expert. Your job: **research the state of the art, then build
a calibration utility that anyone on the team can run correctly the first time**, with no prior
knowledge of calibration, and get a trustworthy lens model with stated uncertainty.

The first users are a drone team (UCI-DBVF-ZotoPilot) doing precision landing over a payload
(target ±2-5 cm lateral, ±2° yaw from ~30 ft down to touchdown). Later the utility moves into a
personal and team toolbox repo, so build it as a **standalone, camera-agnostic package** from the start.

## Why this exists (read this first)

A first calibration of an Arducam B0332 took far too long, and the person doing it had a bad
time. The maths was fine; the tooling around it failed. Each of these must be impossible in your design:

1. **Guidance didn't match the requirement.** The capture window showed a red coverage grid,
   and a cell cleared when any corner landed anywhere in it. The real requirement was corners in
   the outer ~10% of the image, plus views tilted >25°. That requirement appeared only in small
   text. The user followed the grid and got frames that didn't help.
2. **Hidden thresholds.** A tilt angle and an edge zone had to be met, and nothing said so in
   plain words or showed how close the user was.
3. **Verbose telemetry, but none of it useful** for deciding what to do next.
4. **Left/right confusion.** The preview isn't mirrored, so "move left" is ambiguous when you
   face the camera.
5. **The solver threw away the most valuable frames.** A median + 3·MAD outlier rule rejected the
   steep-tilt views (their RMS was 0.15-0.22 px against a typical 0.08). A "clipped board" filter
   (>2% of board pixels saturated) and a 20-corner minimum dropped the edge views. That threw away
   the data the extra capture was for. With them restored, fx moved 913.1 → 914.7 px, and the
   corner distortion changed by up to 3.5 px.
6. **SPACE auto-repeat** saved hundreds of duplicate frames (527 frames → 220 distinct poses).
7. **No stopping criterion.** The user couldn't tell when they were done or whether the result
   was good enough for the use case.

**The rule behind all of it: every number in this tool must exist for a stated, measured reason,
be set to what matters in practice, and be visible to the user only as a plain physical
instruction.** Don't add a knob without a justification you can cite or measure. Don't hide a
requirement from the user.

## Phase 1: research (write it down, concisely, with sources)

Survey and compare, then decide. Use primary sources (papers, official docs, source code). Cover:

- **Solvers and toolkits:**
  - OpenCV 5.x: `calibrateCamera` / `calibrateCameraRO`, the 5.x multiview calibration module, the `CharucoDetector` API;
  - mrcal (projection uncertainty, cross-validation, splined models; Linux only, so check WSL viability);
  - Kalibr; BabelCalib; calib.io / calib.io's camera calibrator; MATLAB Camera Calibrator; Basalt; COLMAP camera models.
- **Guided capture and next-best-pose:**
  - AprilCal (Richardson, Strom, Olson, IROS 2013);
  - Calibration Wizard (Peng & Sturm, ICCV 2019);
  - uncertainty-driven pose suggestion;
  - what "enough data" means in terms of *projection uncertainty in the region of the image we care about*, not frame counts.
- **Targets:** ChArUco vs checkerboard vs AprilGrid vs circle grids. Screen targets (tablets and
  laptop LCDs as "active targets"): cover-glass refraction, pixel-pitch accuracy, phase-shift
  coding. Print accuracy and flatness.
- **Corner detection accuracy:** subpixel refinement methods, behaviour under blur/defocus,
  saturation and foreshortening. Measure what each actually costs, so every filter threshold is
  set from evidence.
- **Distortion models:** Brown-Conrady 5-coefficient, rational 8, thin-prism, Kannala-Brandt fisheye,
  splined. How to choose (hold-out error, uncertainty, overfitting signs such as the cancelling
  ±50 coefficients the rational model produced here).
- **Practical factors:** focus locking, depth of field vs board distance, lighting/exposure (no
  clipping, no motion blur, global vs rolling shutter), and what changes intrinsics (focus,
  temperature, mode/resolution/binning, MJPEG vs raw).
- **Validation:** hold-out views, cross-validation between independent datasets
  (mrcal-style diff), checking against known geometry, reporting uncertainty usefully.

Output: `docs/research.md` in the package. No more than ~3 pages, with a decision table: what we adopt, what
we reject, and why, each with a citation.

## Phase 2: build the utility

**Package:** `%USERPROFILE%\projects\dbvf_studies\sim2real\calibkit\` (new folder, Python package
with `pyproject.toml`, OpenCV pinned to 5.1 like the rest of `sim2real`). It is self-contained,
because it will move to its own repo later.

**One command, few verbs.** Suggested shape (improve it if the research says so):
- `calibkit board`: make a target for a printer (exact-scale PDF) or a screen (native-resolution
  PNG for a named device, with presets including the iPad Pro 11" M2 and a laptop LCD). It writes
  the board JSON. Existing generators to reuse and absorb:
  `sim2real/calibration/make_charuco_board.py` and `make_tablet_board.py`.
- `calibkit capture`: guided capture (see the UI rules). Next-best-pose guidance, automatic
  saving, and a stop condition based on uncertainty, not on frame count.
- `calibkit solve`: calibration with model selection and justified outlier handling. Outputs
  intrinsics + uncertainty + report. Absorb `sim2real/calibration/calibrate.py`.
- `calibkit check`: validate a calibration (hold-out, a new short capture, or diff against another
  calibration) and say in one line whether it is good enough for a stated use.
- A **profile/config** per camera (index/backend, resolution, pixel format, FOURCC order quirks,
  exposure). Ship one for the B0332 on Windows DirectShow and one for Linux V4L2 (Jetson Orin Nano).

**Guided-capture UI rules (non-negotiable):**
- **One step at a time,** shown as "step N of M", with **one plain physical instruction** in two
  short lines at most. For example: "Move the iPad so the board covers the flashing box", or
  "Turn it like a door so its left side comes toward you, about 35°".
- **Show every requirement as a visual,** never as a number the user must remember: a flashing
  target region, a tilt bar with a threshold mark, and a clear status ("hold still",
  "SAVED - move on", "already have this spot - shift a little", "too little of the board visible").
- **Never rely on left/right words alone.** Point at the screen, or offer a mirrored preview.
- **Audio cue on save.** No keypress needed. One automatic save per pose; no key-repeat floods.
- **The terminal prints one short line per save and a final summary.** The rest goes to a log file.
- **Finish with a verdict:** "Done: calibration good to ±X px everywhere in the image" or "Not yet: need Y".
- **Every on-screen element is testable offline:** a replay mode that runs saved frames through
  the UI and writes the overlay images (see `--replay` in `sim2real/capture/live_capture.py`).

**Every threshold gets a reason.** Keep a table in the docs: threshold, value, why, evidence. Cover:
- the outlier rule;
- saturation tolerance;
- minimum corners;
- the stillness test;
- duplicate distance;
- edge-zone size;
- tilt threshold;
- the stop criterion.

Derive values from measurement on the existing data or from cited work. Defaults must be right for
most users with no flags.

**Tests:**
- Synthetic ground truth: render ChArUco views through a known camera model (with noise, blur and
  clipping) and show the pipeline recovers it within its stated uncertainty.
- Regression on the real data (below).
- Replay tests for the UI.

**Docs:**
- A README quick start that a teammate can follow in under 5 minutes: install, make a board,
  capture, solve, check.
- A short "what's going on" section for the curious.
- No walls of text.

## What exists now (inputs)

**Camera:**
- Arducam B0332: OV9281, 1 MP mono global shutter, 3 µm pixels, M12 lens (~70° HFOV), no IR-cut, UVC.
- On this Windows laptop it's OpenCV `CAP_DSHOW` index 1.
- Modes: YUY2 1280x800 at 10 fps (uncompressed); MJPEG 1280x800 at 100-120 fps.
- **Set width/height/fps first and FOURCC last**, or DirectShow silently falls back.
- MJPEG decodes with slightly unequal colour channels, so use luma.

**Current calibration** (the baseline to match or beat):
- 262 views, standard model, RMS 0.086 px, hold-out 0.086 px.
- fx 914.74, fy 914.51 (±0.11), cx 654.95, cy 408.22.
- k1 +0.0413, k2 -0.0560, p1 +0.00018, p2 +0.00036, k3 -0.0118.
- Weak spot: only ~3% of corners fall in the outer 10% of the image.
- File: `sim2real/calibration/results/combined/intrinsics.json`.

**Captures** (lossless grey PNG, iPad board):
- `%TEMP%\sim2real\captures\20261206_031747` (527 frames, mostly flat, centre);
- `20261206_033156` (13);
- `20261206_033821` (26, guided edges and tilts).
- `%TEMP%` can be cleaned, so **copy them into the package's test-data area first**, or to a
  non-temp folder the user approves if they are too big.

**Boards:**
- `sim2real/calibration/board/ipad_pro_11_m2_charuco.json`: 10x7 squares, 220 px at 264 ppi, which gives
  21.167 mm squares; DICT_5X5_100.
- `charuco_8x6_30mm_letter.json`: 30 mm print.

**Current scripts:**
- `sim2real/capture/live_capture.py` (manual + `--auto` guided capture + `--replay`);
- `sim2real/calibration/calibrate.py`;
- `sim2real/calibration/screen_charuco.py` (laptop-LCD target).

**Also available:** MATLAB R2026b (Computer Vision Toolbox, for a cross-check) and an RTX 5080.
Targets are a Windows laptop now and a Jetson Orin Nano (Linux, ARM) later.

## Constraints

- **Don't reinvent the wheel.** Use OpenCV / mrcal / existing libraries wherever they do the job;
  write code only for the glue, the UX and what's genuinely missing. Say which library does what.
- **Files you may touch:** create `sim2real/calibkit/`. Read anything else.
  - Don't edit other `sim2real` files: another session is working on the digital twin there.
  - The old scripts stay as they are until the user approves replacing them.
- **Git:** no commits, pushes, or remote repos. The user will review and decide.
- **Camera:** you may open it for tests. Only one process can use it at a time, so if it's busy,
  say so instead of fighting for it. Ask the user before any capture that needs them to move
  things, and give them the exact command plus a one-line description of what they'll see.
- **Communication:** plain, short, no jargon dumps. When you need the user, ask one clear question.

## Done means

1. `docs/research.md` with the decision table and citations.
2. `calibkit` installed in the `sim2real` venv, with `board`, `capture`, `solve` and `check` working.
   - Tests pass: synthetic ground truth, real-data regression, and UI replay.
3. `solve` on the existing captures reproduces the baseline within uncertainty, or explains with
   evidence why its answer is better.
4. The threshold table with reasons, plus a README quick start.
5. A final report to the user:
   - what was built;
   - the measured result;
   - what still needs a new capture, if anything, with the exact command;
   - a list of the files created.
