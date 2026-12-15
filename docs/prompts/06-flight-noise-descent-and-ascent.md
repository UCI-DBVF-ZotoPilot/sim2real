# Task prompt 6: literature-based flight noise for the descent and an ascent

To start: *"run sim2real/docs/prompts/06-flight-noise-descent-and-ascent.md"*.

Read first:
- `sim2real/RESUME.md`;
- `sim2real/docs/sensor/PIPELINE_AUDIT.md` (gap 8, "camera attitude: not modelled, always nadir"; gap 12, motion blur; gap 13, drone silhouette);
- `tracking_tests/frame_following/make_trajectory.py`;
- `sim2real/matlab/+s2r/renderPayloadPoses.m`;
- `tracking_tests/frame_following/truth.py`;
- prompt 05's output, `tracking_tests/frame_following/results/accuracy_pass_2/report.md`, if it exists. It may have changed the tracker.

All repos are under `%USERPROFILE%\projects\dbvf_studies\`.

## Hard rules

- **No rendering. The user said "don't rerun yet".**
  - Do not start pbrt or any GPU job.
  - Do not call `s2r.renderPayloadPoses` in a way that renders, nor `twinRender` or `renderLocal`.
  - The output of this task is trajectories, the code paths to render them, CPU-side verification, and a render plan with time estimates for the user to approve.
- **Never push anything anywhere.** `sim2real`, `payload_vision` and `tracking_tests` are local git repos with no remote. Commit locally only.
- **Small scale first; compatibility first.**
- **Test before committing.** Before any `sim2real` commit, the regression check `.venv\Scripts\python.exe tests\regression\run.py check --matlab` must print G1-G6 OK.
- **Edit tracked `sim2real` files with the editor tool, never `sed -i`.**
- **Keep the ISET repos unmodified.**
- **Log failures.** Append any mistake you make to `%USERPROFILE%\.claude\projects\C--Users-USER-AndroidStudioProjects-ProtoCam\memory\failure-log.md`, with the rule that prevents it.
- **Ask the user about judgement calls**, for example the camera mount and what "ascent" means for the mission (see Open questions).

## Goal

The current trajectories are smooth by construction:
- descent: an exponential convergence plus a 0.25 m, 0.6 Hz sine "wind wobble" and a linear 25 deg heading drift;
- the camera always looks straight down.

Real flight isn't like that. Build **literature-based flight noise** for:
- the **descent**: 10 -> 2 m, 6 s, 100 FPS, 601 frames, same start offset as `descent_100fps.csv`;
- an **ascent**: 2 -> 10 m, 100 FPS, the payload in view, e.g. a go-around or climb-out after an aborted landing.

Each is driven by a seeded noise model with parameters cited from papers, standards or flight logs.

## Part 1: literature (cite everything)

Find sources and extract parameters (values, spectra, frequency bands) for:
- **Wind and turbulence near the ground:**
  - Dryden / von Karman models (MIL-F-8785C, MIL-HDBK-1797) at low altitude (< 300 m);
  - their gust intensities for light, moderate and severe wind;
  - their length scales at 2-10 m.
- **Multirotor position-hold and descent error:**
  - published measurements for small multirotors (PX4 / ArduPilot class) with GNSS, and with RTK;
  - horizontal and vertical hold error;
  - descent-rate tracking.
- **Attitude disturbance:**
  - roll/pitch excursions while rejecting wind, with typical amplitudes and frequencies;
  - yaw hold error.
- **Vibration at the camera:**
  - propeller and motor vibration bands and amplitudes for a hard-mounted camera versus a damped or gimballed one;
  - with a global shutter at about 0.05 ms exposure, blur is negligible, but per-frame angular jitter is not.
- **Near-ground effects:** ground effect, roughly within one rotor diameter, and downwash; whether they matter at 2 m.
- **Navigation-estimate noise** (what the drone believes vs truth): GNSS, RTK and IMU noise. Keep it separate from the true pose: the render needs the true pose, while later sensor-fusion work needs the estimate.

Write `tracking_tests/frame_following/trajectories/noise_sources.md`. It must have:
- a parameter table with a value, unit, range and source for each parameter;
- each parameter labelled CITED or ASSUMPTION.

## Part 2: the noise model and trajectories

Extend `make_trajectory.py`, or add a module it uses:
- **Seeded and reproducible.** Every random draw comes from `--seed`.
- **Composition.** Nominal path + wind gusts (a Dryden filter, shaped noise sampled at 100 Hz) passed through a simple closed-loop multirotor response. A second-order position/attitude loop with cited bandwidths is enough. Small tilt = acceleration / g, plus vibration jitter and yaw noise.
- **Wind level:** `--wind calm|light|moderate|severe`, mapped to cited intensities.
- **Mount:** `--mount hard|gimbal`. A gimbal removes roll/pitch below its bandwidth but keeps the residual jitter.
- **New CSV columns** `cam_roll_deg` and `cam_pitch_deg`, keeping all the existing columns. Also write the drone's *estimated* pose to a separate `<name>_estimate.csv`.
- **Default outputs** to `frame_following/trajectories/`:
  - `descent_noisy_{light,moderate}_s1.csv` and `ascent_noisy_{light,moderate}_s1.csv`, 601 frames each, hard mount;
  - plus a gimbal variant of the moderate descent.
- **Plots** in `frame_following/results/flight_noise/`:
  - position, attitude and heading versus time;
  - PSDs of the gust and attitude series overlaid on the literature spectra;
  - image-plane motion of the payload per frame (px/frame), versus the current smooth trajectory.

  Report the max and 95th percentile px/frame, and how close the payload comes to the frame edge. This is what decides whether the ROI tracker keeps lock.

## Part 3: make tilted frames renderable and scoreable (no rendering)

Today `renderPayloadPoses` sets `to = [cam(1:2) 0]`, which means looking straight down, with the up vector from yaw only. `truth.ring_centre_px` also assumes nadir.

1. **`renderPayloadPoses`:** accept optional `cam_roll_deg` and `cam_pitch_deg` columns, defaulting to 0 so old CSVs give identical poses. Build `to` and `up` from yaw, pitch and roll with one clearly documented convention, matching `s2r.eval.field.camera_pose`: OpenCV x right, y down, z forward. Write the attitude into `pose.json`.
2. **`truth.py`:** use `camera_to_m` from `pose.json` when present, so tilt is scored correctly.
3. **Check on the CPU:**
   - with roll = pitch = 0, the poses and truth are byte-identical to the current `descent_100fps.csv` path (`pose.json` fields);
   - analytic projection checks with tilt, i.e. a known point projects where expected;
   - a dry run that writes pose files without rendering. Add a `DryRun` option if needed, and test it on a 3-frame CSV.
4. **Regression check G1-G6**, then commit locally.

## Part 4: render plan (for the user to approve; do not run)

Estimate:
- per-sequence render time, at about 19.5 s per frame for full renders on the RTX 5080 laptop (measured);
- GPU memory, using the host gate: estimate + 4 GiB commit, MATLAB about +1.5 GiB.

Propose an order, for example the moderate descent first, then the ascent, then the gimbal variant, and the commands to run it.

## When done

Report:
- the noise model and its sources, in a short table;
- the trajectories made, with their image-motion statistics versus the smooth descent;
- what changed in the renderer and truth, and how it was verified;
- the render plan with times.

Commit locally in `sim2real` (renderer, regression OK) and `tracking_tests` (generator, CSVs, plots, sources). Start no render.

## Open questions to put to the user, not guess

- **Camera mount:** hard-mounted or gimballed on the real drone? Make both, and default the report to whichever the user says.
- **Ascent:** a go-around from 2 m with the payload still on the ground, or a take-off with the payload picked up, so the payload leaves the scene? Build the go-around. Ask before building the other.
- **Wind for test days:** is the April field site windy? Light or moderate as the default?
