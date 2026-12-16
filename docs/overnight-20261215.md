# Overnight run, 2026-12-15

The user went to sleep at about 03:30 PST and asked for this chain:
1. A validation pass (speed and accuracy) against the original ISETCam setup, plus continuing research
   passes on accuracy and speed. This is prompt 07.
2. More realistic noise and jitter for a downward camera on a descending drone, using a reference video.
   This is prompt 08.
3. Decide what makes sense next, run it in its own thread, and end the night with an attempted render.
   VRAM use may go near max: 14-15 GiB measured, never above 15.

## Rollback point

The annotated tag `overnight-start-20261215` is local only:

| repo | commit |
|---|---|
| sim2real | ab9e40d523bc7fd02bb711f193a42d896996d490 |
| payload_vision | 1b4dca3c9f88ff893ddef004312c33c4d9dbfbf0 |
| tracking_tests | b5b5b518cea69edc924f589b24e59ce75bead061 (this commit holds leftover trajectory CSVs) |
| pbrt-v4-cu129 | a195226537d6b0db5bc7f5ac10a86f1de996d13b |
| ProtoCam | e2732db8851ea1940b05e08a08dfe45b7e28c59d |

To roll back one repo:

```powershell
git -C <repo> reset --hard overnight-start-20261215
```

Untracked files and the videos are left untouched.

## Progress

Each session appends a dated section below.

### Note from the user before sleeping (03:40)

Good next steps after this chain: simulate **more times of day** and the **drone's shadow**. The user
called both "extremely important" and will ask for them anyway. Pick whatever makes sense tonight;
these two can be done later.

### Prompt 07: validation and research passes (03:30-04:45), done

Report: `tracking_tests/frame_following/results/validation_07/report.md` (plain-language summary at the top).

Commits (local, nothing pushed):

| repo | commit | what |
|---|---|---|
| payload_vision | 5ff8c2c, d56f114, 2f4567a | ring labelling: ≥ 3 sizes without a prior; anchor fallback (frame 599); drop an edge merged with the code band (2.5-3 m). 43 tests pass |
| sim2real | 1be2301 | lint: opt-in K16 memory model (`S2R_LINT_LAMBDA_PER_RAY=16`, default off); renderLocal refuses it for a non-K16 exe. G1-G6 OK before and after |
| tracking_tests | 168233d | validation_07: scripts, data, report, trust_v2 |

Results:
* **Accuracy:** with sensor noise held fixed, today's render (K16, 128 spp) moves the detected centre by 0.000 px on
  average and at most +0.031 px against a 1024 spp reference. The original 61-wavelength render: -0.004 / +0.012 px.
  Seed-to-seed spread is 0.002-0.078 px. ID 7 on every frame. Today's pipeline is as accurate as the original, and
  without its 0.3 % magnification (up to 0.36 px at 10 m).
* **Speed:** pbrt 40.4 → 14.6 s/frame, wall 54.1 → 21.6 s (2.5x), VRAM 6.0 → 3.4 GiB, pbrt host commit 7.8 → 5.0 GiB.
  It all comes from 16 instead of 61 wavelengths per ray.
* **Queue cap sweep (K16):** 4 / 3 / 2 / 1 passes gave 13.4 / 13.1 / 13.0 / 13.3 s pbrt at 3.4 / 3.7 / 4.9 / 7.1 GiB VRAM,
  so there is no gain. About 7.3 s of each pbrt call is fixed start-up. 64 spp saves 4 s but moved the labelled centre
  by up to 0.20 px, so it was dropped.
* **Trust:** T 0.655 → 0.725 (render noise measured, tilt modelled, contrast no longer fails, PSF margin tighter).

**Recommended for tonight's final render:** `build_nir_k16`, 128 spp, `PBRT_MAX_SAMPLES=327680`, optionally
`S2R_LINT_LAMBDA_PER_RAY=16` (lint 3.88 instead of 4.76 GiB, so the host gate needs ~0.9 GiB less commit). Measured:
pbrt 13.4-14.6 s and ~21.6 s wall per frame, VRAM peak 3500 MiB, pbrt host commit 5.0 GiB plus ~1-1.5 GiB for MATLAB.
A 601-frame sequence takes ≈ 3.6 h. Run nothing that allocates > 0.5 GiB beside it: at 03:38 commit free fell to
0.98 GiB mid-render while CPU jobs ran (the gate only checks at launch). The 14-15 GiB VRAM target is not useful for a
1344x840 film: one pass needs only 7.1 GiB and is not faster.

Housekeeping: the original-code worktree `sim2real_orig_e76f256` was removed (only ignored copies were in it). To
recreate it: `git -C sim2real worktree add ../sim2real_orig_e76f256 5f185b2` (e76f256 before the 2026-12-15 history cleanup; the folder keeps the old name), then copy `config/sim2real.local.json`
(only the build_nir_s2r exe and the venv python), `work/scenes/paint_base` and `work/scenes/paint_base_whiteref`, and
create `work/renders`. No GPU job is left running. The rollback tags are untouched.
Open: the default lint under-estimates the 61-wavelength build (4.76 GiB est. vs 6.02 measured); pixel-level Monte
Carlo noise at 128 spp is 1.4-2.2x the sensor noise; outer-ring edge bias (dual conic) not attempted.

### Prompt 08: mounted-camera descent noise (04:30-05:05), done

Report: `tracking_tests/frame_following/results/flight_noise_mounted/report.md` (forwardable summary at the top).
CPU only: nothing rendered, no GPU job, nothing pushed.

Commits (local):

| repo | commit | what |
|---|---|---|
| tracking_tests | 8c31828 | `flight_noise.py` profile `mounted_realistic`, `make_trajectory.py descent_mounted` / `--profile`, `noise_sources.md` (new sources + parameter tables) |
| tracking_tests | 2d3b453 | `descent_mounted_light_s1` and `descent_mounted_moderate_s1` (+ `_estimate.csv`, `_meta.json`) |
| tracking_tests | 7c1ac78 | `results/flight_noise_mounted/`: video statistics, 06-vs-new comparison, checks, plots, scripts, render plan, report |
| sim2real | (this block) | overnight log |

**Video.** youtube-dl failed on YouTube ("The page needs to be reloaded"). yt-dlp 2026.12.12 fetched the 720p
video-only stream into `dbvf_studies\_untrusted\ytdl\video\` (not versioned anywhere; the dbvf_studies root repo
lists `_untrusted/` as untracked, so do not add it). Findings:
- one frame in five is dropped and long freezes occur, so only 0.2-5 Hz is usable;
- the camera is hard-mounted (it yaws and tilts with the airframe);
- the rolling-shutter shear is as large as the frame motion but uncorrelated with it, so it is vibration
  seen through the readout. It was fitted separately and excluded.

**How accurate was 06?** Its amplitudes were about right (light-wind jitter 0.80° vs the video's 0.95-1.04° above
0.5 Hz), but four shapes were wrong:
- image-rate spectrum slope −2.0 vs −1.1, with too little 1-3 Hz attitude content;
- Gaussian (kurtosis 3.2 vs 4.4-9.5);
- constant-speed descent (time-to-contact slope −0.96 vs −0.3 to −0.7), and the descent speed varied a third to
  half as much as the video's (CV 0.06 vs 0.16-0.19);
- half the yaw rate.

Its vibration amplitude is consistent with the video.

**New profile.** It adds:
- a land-mode taper, 1.73 → 1.0 m/s, 10 → 2 m in 6 s, below the VRS onset;
- PX4's default vertical cascade on noisy estimates (surging; CV 0.10);
- a closed-loop attitude band near the 20 rad/s crossover with gust-scale bursts (slope −1.5, kurtosis 4.4);
- yaw wander.

The 06 profile is byte-identical (all 15 files of the five 06 trajectories regenerate unchanged).

**Checks passed:**
- DryRun of both new CSVs (601 pose.json each);
- `check_tilt.py --dryrun-tilt`: LookAt to 3.6e-15, and truth matches the generator;
- footprint inside the grass (light: 13.7 m margin).

**For the final render:** `descent_mounted_light_s1`, 601 frames.
- The payload is never out of view: the outer ring stays ≥ 175 px from the edge and the image moves at most
  4.6 px/frame.
- Settings: K16, 128 spp, `PBRT_MAX_SAMPLES=327680` (optional `S2R_LINT_LAMBDA_PER_RAY=16`).
- Expected time: ≈ 3 h 36 min.
- The exact command and the first-frame checks are in `results/flight_noise_mounted/render_plan.md`.

The moderate variant (out of view on frames 248-326) is generated, not planned.

Judgement calls are listed in the report. The main ones:
- HFOV 90° assumed for the video;
- land speeds compressed to fit 601 frames;
- 06's cited attitude band kept, with the fast band added on top (rate RMS 1.25 × the cited flight);
- the burst parameter chosen with the video's kurtosis in view.

### 05:05 Decision: next step and final render (orchestrator)

**Chosen:** render `descent_mounted_light_s1` (prompt 08's realistic hard-mount descent, light wind)
with prompt 07's measured configuration, then track it and make the team videos.

**Why this over times of day or the drone's shadow:**
- It closes tonight's chain: the new noise model, then the validated, faster pipeline, then the improved
  tilt-aware tracker.
- It is fully prepared: DryRun, truth, coverage and render plan were all checked on the CPU.
- It fits the remaining night (~3.6 h).
- Times of day and the drone's shadow need new scene and lighting work, and a design conversation with
  the user about drone geometry and the sun schedule. They are better started with the user awake.

**VRAM:** prompt 07 measured that queue caps above 327680 aren't faster at this film size. One pass
fits in 7.1 GiB, at 13.0-13.4 vs 13.4-14.6 s/frame. So the 14-15 GiB target buys nothing here, and
the render runs at ~3.5 GiB.

**Thread:** the session "Overnight render: mounted light descent".

### 08:15 Prompt 09: final render done, tracked, videos made

**Render:** `descent_mounted_light_s1` rendered 601/601 frames, 05:03 -> 08:10 (3 h 07 min).
- The exact plan command (K16, 128 spp, `PBRT_MAX_SAMPLES=327680`, `S2R_LINT_LAMBDA_PER_RAY=16`).
- `--gpu` and `gpucheck` on every frame; pbrt status 0 on all frames.
- pbrt 14.1 s mean, wall **18.7 s/frame** (plan: 21.6).
- GPU peak 3502 MiB. Host commit free never below 5.54 GiB (5 s sampler); nothing else ran beside it.
- System log since boot: 0 nvlddmkm / WHEA / Kernel-Power 41 events, before and after.
- No GPU job is left running.

**Tracking:** payload_vision 2f4567a, on the CPU.
- Found on 601/601 frames: no lock loss, no lost frames, no false locks.
- ID 7 accepted on all 601 frames, with 0 wrong.

Centre error, median / p95 / max:

| tracker setting | centre error |
|---|---|
| labelling off | 0.111 / 0.434 / 0.581 px |
| labelling on, no attitude | 0.361 / 0.715 / 0.895 px |
| labelling on + `gravity_cam` | **0.042 / 0.223 / 0.375 px** |

With attitude, every frame below 4 m is at most 0.085 px. The errors above 0.2 px are all at
10.0-7.2 m, on inner-ring labels at about 10-11° roll. Without attitude, labelling is worse than
the plain centre at every height, so labelling needs `gravity_cam` under tilt.

**Files:**
- Report: `tracking_tests/frame_following/results/flight_noise_mounted/render_result.md`
  (tracking_tests daa18df).
- Videos, not committed:
  - `results/flight_noise_mounted/video/mounted_descent_raw_realtime.mp4` (100 fps);
  - `results/flight_noise_mounted/video/mounted_descent_annotated_labelled.mp4` (30 fps);
  - a `README.txt` beside them.
