# Prompt 07: validation pass (speed + accuracy vs the original ISETCam setup) and continuing research passes

Written 2026-12-15 for the overnight run. The user is asleep and will read the result in the morning.
Run it all the way through, then stop. Write down any judgement call you face; don't block on it.

## Hard rules

- **Never push** any repo: sim2real, payload_vision, tracking_tests, the pbrt tree. Commit locally, one
  logical change per commit, and list every file explicitly (`git add <files>`). Never `git add <dir>`
  and never `git add -A`. Run `git show --stat` after each commit.
- **Rollback point** is the annotated tag `overnight-start-20261215` in every repo. Don't move or
  delete it.
- **ISET repos stay unmodified.** Never `sed -i` tracked sim2real files. Use Edit, or a short Python
  edit.
- **GPU work is allowed tonight, with these rules:**
  - vet crash logs first (`%USERPROFILE%\.claude\projects\C--Users-USER-AndroidStudioProjects-ProtoCam\memory\crash-vetting.md`);
  - one GPU job at a time;
  - check that the first `[render]` line shows `--gpu`;
  - never kill pbrt or its MATLAB parent: stop only via `sim2real/work/STOP_SWEEP`;
  - host RAM gate: the estimate + 4 GiB commit, plus ~1-1.5 GiB for MATLAB.
- **VRAM:** the user allowed near-max use tonight. Aim for a *measured* peak (nvidia-smi) of 14-15 GiB
  on the 16 GiB card, and never above 15 GiB measured. Ramp up in steps: lint estimate, then one frame
  measured, then raise. Don't jump straight to the cap. Lint's budget is currently card − 3 GiB. If
  you need more, add an explicit opt-in override (e.g. an env var, default off), never a silent default
  change, and document it.
- **Don't change camera parameters** (sensor, optics, exposure model). Speed work must not change what
  a frame looks like beyond the documented noise floor, unless you measure and report it.
- **Regression:** run sim2real regression G1-G6 before and after any sim2real change. Run payload_vision
  pytest (`%USERPROFILE%\projects\dbvf_studies\sim2real\.venv\Scripts\python -m pytest -q` in
  payload_vision) with a test that fails before the change and passes after.
- **Logging:**
  - every failure goes in `%USERPROFILE%\.claude\projects\C--Users-USER-AndroidStudioProjects-ProtoCam\memory\failure-log.md`;
  - read that file first;
  - append a dated progress section to `sim2real/docs/overnight-20261215.md` after each part.
- **Small scale first:** prove every new flag or path on 1-3 frames before any long run.
- **Leave these alone:** the video folders (`results/*/video/`) and `trajectories/` (prompt 08 works
  there next).

## Background

The DBVF precision-landing twin is an Arducam B0332 (OV9281 mono NIR, global shutter) looking down at the
payload from 10 → 2 m. Read `sim2real/RESUME.md`, `docs/speedup-plan.md` and
`docs/sensor/PIPELINE_AUDIT.md` first.

**The original ISETCam setup** is the stock ISET3d/ISETCam pipeline from before the speed-up work. Check
the git history and `docs/speedup-plan.md` for the starting point. It ran at ~57-62 s/frame on
2026-12-08, before:
- the K-wavelength pbrt patch;
- `PBRT_MAX_SAMPLES`;
- the GPU device rule;
- the band-wise EXR reader;
- the optics magnification fix (62205bc).

**Current state:**
- ~20 s/frame;
- the tracker uses gradient refit plus tilt-aware ring labelling (payload_vision 972a314);
- labelling is off by default; `gravity_cam` is optional;
- the trust score was 0.655 (`tracking_tests/frame_following/results/accuracy_pass_2/`);
- the 6.5 mm "height offset" turned out to be a 0.3 % optics magnification, now fixed.

## Part 1: validation pass (speed and accuracy vs the original setup)

1. **Choose a validation set.** Pick ~6-10 poses spanning 10 → 2 m, including at least 2 tilted poses
   from `descent_noisy_moderate_s1`.
2. **Render them three ways:**
   - **(a)** the original setup. Reproduce it with its settings, from the git history, a tag or a
     worktree of the old commit. Never by changing the ISET repos.
   - **(b)** the current pipeline.
   - **(c)** a high-sample reference. Use more spp, enough that render noise is negligible.

   Record per-frame time, measured VRAM peak, and host RAM.
3. **Compare (b) and (a) to (c):**
   - pixel statistics against the noise floor (re-use `keyacc.py`-style metrics);
   - detector centre error against truth, with labelling off and on (with attitude for tilted poses);
   - ID result;
   - the optics-scale check (`check_render_scale.py`).
4. **Answer plainly:**
   - Is the current pipeline at least as accurate as the original?
   - How much faster is it, and where did the time go?
   - Did any speed-up cost accuracy?
5. **Write** `tracking_tests/frame_following/results/validation_07/report.md` with tables, the
   numbers, the scripts used, and a forwardable plain-language summary.

## Part 2: research passes (keep raising accuracy and speed)

Iterate until about 2 hours have passed or there are no more wins. Each pass is: hypothesis → literature
or source check → small-scale test → keep or drop. Log every pass in the report, including the ones you
drop.

**Accuracy leads**, open from prompt 05 and the tilt work:
- outer-ring edge bias next to NIR-bright grass: dual-conic fit (Ouellet & Hébert), partial-area edges;
- require ≥3 ring sizes before labelling without a prior (frames 357-358 mislabel; a scratch test gave
  4-10 m max 0.71 → 0.62);
- the frame-599 fallback at 1.97 m (no labels);
- 2.8-3.0 m frames at 0.25-0.32 px;
- update the trust metric (`scripts/trust.py`) for the post-magnification-fix baseline and the tilt
  data, and say how the score moves.

**Speed leads:**
- larger `PBRT_MAX_SAMPLES` / fewer wavefront passes, now that 14-15 GiB is allowed. Measure s/frame
  against the measured VRAM peak at 3-4 settings and pick the best. This is the main lever for tonight's
  final render.
- per-frame MATLAB/ISET overhead: piRead once per sequence (speed-up plan item 4);
- anything else in `docs/speedup-plan.md` still marked open.

Detector changes go in payload_vision:
- behind config flags when they alter outputs;
- existing defaults must not get worse on the four nadir sequences plus `descent_noisy_moderate_s1`.

## Deliverables

- `results/validation_07/`:
  - `report.md`;
  - `sources.md`, if new papers were used;
  - scripts;
  - JSON data.
- Commits in the relevant repos.
- A **recommended render configuration for tonight's final render**, written into the report:
  - `PBRT_MAX_SAMPLES`;
  - expected s/frame;
  - measured VRAM peak (14-15 GiB target, ≤15 GiB);
  - host RAM.
- A short status block appended to `sim2real/docs/overnight-20261215.md`.

## Done when

- Part 1's comparison is complete.
- At least 3 research passes are logged, with outcomes.
- The render configuration is recommended and measured.
- Everything is committed locally.
- No GPU job is left running.
