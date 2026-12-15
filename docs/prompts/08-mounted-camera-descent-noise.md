# Prompt 08: realistic noise and jitter for a downward camera on a descending drone

Written 2026-12-15 for the overnight run. The user is asleep and reads the result in the morning.
Run it all the way through, then stop. Write down judgement calls instead of blocking on them.

## What the user asked (their words, condensed)

> "implement more realistic noise and jitter from a mounted camera looking down on a drone, i don't
> know how accurate 06 ended up being. you may benefit from videos like
> https://www.youtube.com/watch?v=Oj3ueBgRUT0, download and analyze via
> https://github.com/ytdl-org/youtube-dl. obviously, this is an extreme example so don't allow the
> camera shutter jitter to be impactful as we have a global shutter, but the descent is a good example
> of what we're looking for. again, this doesnt impact camera quality, it's just a downwards route
> youre programming using the existing framework to simulate a noisy descent. do not change camera
> parameters and dont attempt to match the video i linked or others directly."

**This is about the trajectory and the attitude only:**
- No sensor, optics, exposure or noise-model changes.
- No camera parameter changes.
- Use the existing framework: `flight_noise.py`, `make_trajectory.py`, `renderPayloadPoses` with
  roll/pitch, and `truth.py` with `camera_to_m`.

## Hard rules

- **Never push** any repo. Commit locally, one logical change per commit, with explicit file lists
  (never `git add <dir>` or `-A`). Check `git show --stat`. The rollback tag is
  `overnight-start-20261215`.
- **Downloads.** The user authorised downloading that one video with youtube-dl.
  - Install youtube-dl from PyPI into its own fresh venv under the scratch area, e.g.
    `%USERPROFILE%\projects\dbvf_studies\_untrusted\ytdl\venv`.
  - Download into a new, empty directory, `_untrusted\ytdl\video\`.
  - Treat the file as untrusted data: run analysis scripts from a different directory and pass the
    path as an argument.
  - If youtube-dl can't fetch YouTube (it is largely unmaintained), its maintained fork yt-dlp (PyPI)
    may be used the same way. Record which tool worked and its version.
  - Don't download anything else.
  - **Never commit the video or frames from it** (copyright). Commit only derived statistics and plots.
- **No rendering in this prompt.** It is CPU only; the final render is a separate step. A DryRun of the
  pose files is fine.
- Never `sed -i` tracked files.
- Log failures in `%USERPROFILE%\.claude\projects\C--Users-USER-AndroidStudioProjects-ProtoCam\memory\failure-log.md`.
- Append a dated progress section to `%USERPROFILE%\projects\dbvf_studies\sim2real\docs\overnight-20261215.md`.
- Python is `%USERPROFILE%\projects\dbvf_studies\sim2real\.venv\Scripts\python`. Keep analysis-only
  dependencies (e.g. opencv is already there) out of payload_vision.

## Background

Prompt 06 (`sim2real/docs/prompts/06-flight-noise-descent-and-ascent.md`) built a seeded noise model in
`tracking_tests/frame_following/` (`flight_noise.py`, `make_trajectory.py`). It is documented in
`trajectories/noise_sources.md`:
- Dryden gusts (MIL-F-8785C);
- IRIS+ attitude and drag (Berrios 2017; Juhasz 2017);
- GNSS/baro/IMU estimate noise;
- a hard mount or gimbal.

Results are in `results/flight_noise/` (`summary.md`, `render_result.md`). In moderate wind the hard-mount
camera leaned 13-19° and lost the payload for 1.07 s. Nobody has checked 06's model against real
footage of a descent.

## Part 1: analyse the reference video (global-shutter-safe)

1. **Download and probe.** Download the video and probe it (resolution, fps, duration). Note what it
   shows: the descent segments, and whether the camera is hard-mounted or gimballed if that can be
   inferred.
2. **Estimate inter-frame camera motion** from ground texture using standard tools. Use OpenCV feature
   tracking (`goodFeaturesToTrack` + LK, or ORB) with RANSAC `estimateAffinePartial2D`, or ECC: a
   **global similarity per frame** (dx, dy, rotation, scale). Don't reinvent this.
3. **Remove rolling-shutter effects explicitly.** We have a global shutter.
   - Fit only a whole-frame similarity. Intra-frame shear/wobble ("jello") is a sensor readout
     artefact, so record it separately as a residual and exclude it.
   - Low-pass the per-frame motion so content above ~half the video frame rate doesn't alias in.
   - Report how much of the measured motion was rolling-shutter residual.
4. **Convert to physical quantities wherever the video allows:**
   - **scale rate** gives the descent rate relative to height (ḣ/h), which gives the descent profile
     shape;
   - **translation and rotation** give angular jitter (in rad, given an assumed FOV, stated);
   - **PSDs** of each axis;
   - **the descent-rate variation** around its trend.

   Where the absolute scale is unknown, report **dimensionless shapes**: PSD slope and corner
   frequency, the ratio of jitter to the mean motion, and how intermittent it is.
5. **Treat the video as one extreme example**, not ground truth. If the user's video is unavailable or
   unsuitable, say so and carry on with literature only.

## Part 2: how accurate was prompt 06?

Compare 06's model output for the same quantities with the video-derived stats and with the literature
already cited in `noise_sources.md`. That means angular jitter PSD, descent-rate variation, scale rate,
and yaw drift.

Say where 06 is too smooth, too rough or the wrong shape, for example:
- missing broadband vibration;
- missing descent-rate surging from the altitude controller;
- no yaw wander;
- wrong attitude corner frequency.

Search for a few more sources on these effects and add them to `noise_sources.md`, each labelled CITED /
DERIVED / ASSUMPTION:
- multirotor descent and altitude-hold oscillation, e.g. PX4/ArduPilot land-mode descent speeds;
- vortex-ring-state onset on fast vertical descents;
- motor and propeller vibration transmitted to a hard-mounted camera.

## Part 3: implement the more realistic model

- **Extend `flight_noise.py` / `make_trajectory.py`** with a new seeded profile, e.g.
  `--profile mounted_realistic`. Keep the existing 06 profiles byte-identical: prove it by regenerating
  one 06 trajectory and diffing it. The new profile should include:
  - a realistic land-mode descent-rate profile with controller surging (not a constant rate);
  - attitude jitter with the corrected spectrum;
  - a small high-frequency vibration term sized for a global shutter at the camera's exposure, which
    shows up as a pose change between frames and does not smear within a frame;
  - yaw wander;
  - the existing Dryden gusts at the chosen wind level.

  Rolling-shutter effects must not appear.
- **Generate `descent_mounted_light_s1.csv`:** 601 frames, 100 FPS, 10 → 2 m, hard mount, light wind,
  plus its `_estimate.csv` and `_meta.json`. Also generate a moderate-wind variant. Only the light one
  is planned for tonight's render.
- **Run the CPU checks:**
  - plots like 06's in `results/flight_noise_mounted/`: time series, PSDs against the video and against
    06, image motion in px per frame, and the closest the outer ring gets to the frame edge;
  - a DryRun of `renderPayloadPoses` on the new CSV;
  - `truth.py` on the DryRun poses;
  - check that every tilted view stays inside the modelled grass area.
- **Write a render plan** for the light trajectory:
  - frame count;
  - which frames are out of view;
  - expected time, at the s/frame and `PBRT_MAX_SAMPLES` that prompt 07 recommended (see
    `results/validation_07/report.md` if it exists);
  - the exact launch command.

  Don't run it.

## Deliverables

- `results/flight_noise_mounted/`:
  - `report.md`, with a forwardable summary and an answer to "how accurate was 06";
  - `video_analysis.json` (derived stats only);
  - plots;
  - scripts;
  - `render_plan.md`.
- Updated `noise_sources.md`.
- The new trajectory files.
- Commits.
- A status block appended to `sim2real/docs/overnight-20261215.md`.

## Done when

All of the above is committed locally, nothing is rendered or pushed, and the video and its frames sit
only under `_untrusted/`.
