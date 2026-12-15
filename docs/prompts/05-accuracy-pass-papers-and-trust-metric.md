# Task prompt 5: second accuracy pass, literature mining, and a trust metric for the render sequence

To start: *"run sim2real/docs/prompts/05-accuracy-pass-papers-and-trust-metric.md"*.

Read first:
- `sim2real/RESUME.md` (state);
- `sim2real/docs/sensor/PIPELINE_AUDIT.md` (ranked fidelity gaps; every pipeline parameter with its status MEASURED / CITED / APPROXIMATE / PLACEHOLDER);
- `sim2real/docs/speedup-plan.md` §5c;
- `tracking_tests/frame_following/results/descent100_full/report.md`;
- `payload_vision/README.md`.

All repos are under `%USERPROFILE%\projects\dbvf_studies\`.

## Hard rules

- **No rendering. The user said "don't rerun yet".**
  - Do not start pbrt or any GPU job.
  - Do not call `s2r.renderPayloadPoses`, `twinRender` or `renderLocal`.
  - CPU-only work on images that already exist is fine: re-tracking, image-space perturbation, MATLAB camera-stage re-runs from saved EXRs.
  - If a question can only be answered by a render, write it down as a proposed render with an estimated time, and stop there.
- **Never push anything anywhere.** `sim2real`, `payload_vision` and `tracking_tests` are local git repos with no remote. Commit locally only, with small commits and before/after numbers in the message.
- **Small scale first.** Prove each change on a handful of frames before running all of them.
- **Test before committing.**
  - Before any `payload_vision` commit: `%USERPROFILE%\projects\dbvf_studies\sim2real\.venv\Scripts\python.exe -m pytest -q tests` in `payload_vision`, all passing. Add a test that fails without your change.
  - Before any `sim2real` commit: the regression check `.venv\Scripts\python.exe tests\regression\run.py check --matlab` must print G1-G6 OK.
- **Keep the ISET repos unmodified.**
- **Don't run `sed -i` on tracked `sim2real` files**: use the editor tool.
- **Log failures.** Append any mistake you make to `%USERPROFILE%\.claude\projects\C--Users-USER-AndroidStudioProjects-ProtoCam\memory\failure-log.md`, with the rule that prevents it.
- **Ask about judgement calls** that change the payload design or the detector's interface.
- **The user authorised accuracy fixes in `payload_vision` for this task.** Keep each fix a separate commit, measured before and after on all four sequences (below).

## Data you have (all rendered, read-only)

`tracking_tests/frame_following/renders/` holds four sequences:
- `descent100_full`: 601 frames, 100 FPS, 10 -> 2 m in 6 s, heading drifts 25 deg, every frame a full render;
- `descent_A7`: 40 frames;
- `hover_A7`: 20 frames at 5 m;
- `descent100_A7_0p5s`: 51 frames.

Each frame folder `fNNNN/` contains:
- `1_scene_radiance.png`: a visualisation, not the physical radiance;
- `2_sensor_dn.png`;
- `3_mjpeg.png` / `.jpg`: what the detector sees;
- `pose.json`: camera from/up, payload position, ring heights, rings spec, exposure and more.

Truth is `tracking_tests/frame_following/truth.py`. It is the ring centre projected with the calibrated K and distortion, in **distorted** pixels.

The tracker is run by `tracking_tests/frame_following/run_tracking.py <sequence> --out <dir>`, about 2 min for 601 frames. It compares `tracker`, `tracker_cv` and `per_frame`.

Current result on `descent100_full`, from the 2026-12-14 fixes in payload_vision 614edcf:
- tracker = per-frame;
- centre error median 0.25 px, max 0.56 px;
- ID 7 on every frame.

Saved spectral EXRs, usable for physically correct camera-stage re-runs on the CPU (MATLAB `s2r.twinRender` camera stage only, never the render), exist for some static poses:
- `sim2real/renders/payload_idx_A{5,7,9}/h{10,2}m`;
- other `renders/payload_*` folders: check which have `radiance.exr` or `key.mat`.

## Part 1: find where accuracy is still lost, and fix what you can

The per-frame error is not random. Plotted against height it is a smooth wave between about 0.05 and 0.5 px (`results/descent100_full/error_vs_height.png`). That means a systematic bias dominates and noise is small. Find its cause(s) and remove them.

Leads to test, not conclusions:
- **Perspective bias of a projected circle's centre.** The centre of the imaged ellipse is not the image of the circle's centre. The bias grows with tilt and off-axis position. Concentric circles allow a closed-form correction. Is truth the projected centre? Yes. Is the detector the median of the ellipse centres? Yes.
- **Lens distortion.** The detector fits ellipses in distorted pixels, where a circle is no longer an ellipse. `detect(..., camera=)` can refit on undistorted points, but the tracker in `run_tracking.py` doesn't pass a camera. Compare in a consistent frame: undistort, correct, re-distort.
- **Pixel phase.** Check whether the error correlates with the fractional part of the true centre, or with ring radius in pixels (edges crossing the pixel grid).
- **Edge localisation.** `cv2.fitEllipse` on integer contour points from an adaptive threshold. Alternatives:
  - sub-pixel edge points (gradient-based, Zernike moments);
  - a geometric or algebraic fit with a bias correction;
  - weighting the rings by edge count or strength instead of a median of centres.
- **MJPEG.** 8x8 block quantisation near the ring edges: compare `2_sensor_dn.png` against `3_mjpeg.png`.
- **The ring set used** changes with height (`decode_id` notes that which edges are found changes with height). Check whether the jumps in the wave line up with rings entering or leaving the group.

For each lead:
1. Quantify it on the existing frames.
2. If it is real, fix it in `payload_vision` with a test.
3. Report before/after on all four sequences: median, 95th percentile, max error, and ms per frame by height band.

Also keep the 100 FPS budget in view. Today the ROI tracker takes 1-5 ms median and 8 ms worst on the laptop, and the Orin Nano is estimated at 4-6x slower. Report each fix's cost.

## Part 2: literature, and what we can take from it

Search for papers, theses and well-documented open-source projects on:
- concentric-circle / ring fiducials:
  - centre-bias correction;
  - eccentricity error;
  - ellipse fitting accuracy;
  - CCTag;
  - WhyCon / WhyCode;
  - RUNE-Tag;
- drone precision landing on visual markers (AprilTag / ArUco / nested markers), including reported accuracy versus altitude;
- sub-pixel edge and ellipse detection;
- tracking-by-ROI at high frame rate on embedded hardware;
- sim-to-real validation of synthetic camera data for vision tasks: physically based rendering fidelity metrics, and how others quantify trust in synthetic frames.

For each useful source:
- give the citation and link;
- give the one idea worth taking;
- say whether you tried it, with the result;
- or say why not.

Implement the ideas that help on our data (same rules as Part 1). Write the reading list to `tracking_tests/frame_following/results/accuracy_pass_2/sources.md`.

## Part 3: a trust metric for this render sequence

The user wants a number for **how much we can trust the `descent100_full` renders**, meaning how far the detector's accuracy and reliability on these frames could differ on the real camera. Design it, justify it from the literature in Part 2, compute it, and explain it plainly.

A suggested shape; improve it if the literature suggests better:
- **Sensitivity.** For each fidelity gap in `PIPELINE_AUDIT.md` that has a plausible range, perturb the existing frames within that range and re-track. Gaps include:
  - PSF scale and NIR focus;
  - exposure and auto-exposure target;
  - black and white reflectance, meaning ring contrast;
  - noise and full-well;
  - vignetting;
  - MJPEG quality;
  - shadow darkness;
  - small camera tilt.

  Prefer physically correct camera-stage re-runs from saved EXRs where they exist. Otherwise use image-space approximations, and label them as approximations.
- **Per gap, record:**
  - the change in centre error (px, and mm at each height);
  - the change in detection and ID rate;
  - the change in tracker continuity.
- **Combine** into:
  - a per-height **sim-to-real uncertainty bound**: the centre error you'd expect on the real camera, as an interval;
  - a **reliability margin**: how far each parameter can move before detection or ID fails;
  - a single **trust score** with an explicit formula, for example fidelity status weighted by sensitivity.
- **Say what it cannot cover.** There is no real footage yet, so this measures robustness and internal consistency, not validated realism. List the measurements that would raise the score most, for example the outdoor grey-card capture, a slanted edge at 3-10 m, and NIR reflectance of the printed part.

Deliverables, in `tracking_tests/frame_following/results/accuracy_pass_2/`:
- `report.md`:
  - findings;
  - fixes with before/after tables;
  - the trust metric definition;
  - its value per height band;
  - a plain-language summary the user can forward;
- `sources.md`;
- scripts:
  - the perturbation harness, re-runnable on any sequence;
  - the trust computation;
- `trust.json`: machine-readable.

Commit:
- `payload_vision` fixes, one per commit;
- `tracking_tests` results and scripts.

Do not commit the render folders.

## When done

Report:
- what was fixed (before/after);
- what was found but not fixed, and why;
- the trust score and bounds;
- the top three measurements or renders that would most improve trust, with time estimates.

Do not start any render; the user decides.
