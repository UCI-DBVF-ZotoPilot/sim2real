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
| sim2real | 62205bc3392418b351b9492dbedeaad582a964e3 |
| payload_vision | 972a314667dadd2937f52830be54ebf618ff5030 |
| tracking_tests | 50eb6c75cc9f360f3604d6122478b463931eaadb (this commit holds leftover trajectory CSVs) |
| pbrt-v4-cu129 | 367b3d9b4532726c273a95c7f6adae0f921518d0 |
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
| payload_vision | 64684d4, b40f516, 2aece37 | ring labelling: ≥ 3 sizes without a prior; anchor fallback (frame 599); drop an edge merged with the code band (2.5-3 m). 43 tests pass |
| sim2real | c04024f | lint: opt-in K16 memory model (`S2R_LINT_LAMBDA_PER_RAY=16`, default off); renderLocal refuses it for a non-K16 exe. G1-G6 OK before and after |
| tracking_tests | edb9901 | validation_07: scripts, data, report, trust_v2 |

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
recreate it: `git -C sim2real worktree add ../sim2real_orig_e76f256 e76f256`, then copy `config/sim2real.local.json`
(only the build_nir_s2r exe and the venv python), `work/scenes/paint_base` and `work/scenes/paint_base_whiteref`, and
create `work/renders`. No GPU job is left running. The rollback tags are untouched.
Open: the default lint under-estimates the 61-wavelength build (4.76 GiB est. vs 6.02 measured); pixel-level Monte
Carlo noise at 128 spp is 1.4-2.2x the sensor noise; outer-ring edge bias (dual conic) not attempted.
