# Render speed-up plan for sequences (2026-12-11)

**Goal:** render frame-following sequences at the camera's real 100 FPS. A 6 s descent is 601 frames.
At the 2026-12-08 cost of ~57-62 s per frame, that is ~10 hours.

**Sources:**
- research prompt `docs/prompts/04-render-speedup-research.md`, run 2026-12-11 (CPU analysis + web);
- the source reading and measurements below.

**Labels:** MEASURED = run on this laptop; ESTIMATE = arithmetic from measured parts.

## Done

### 1. Wavelengths per ray separated from film bands (pbrt patch, MEASURED)

**Finding.** Our build made every camera ray carry 61 wavelengths: one jittered wavelength per 10 nm
band (`SampledWavelengths::SampleUniform`). That per-ray spectral state is what the kernels spend
their time on (`docs/performance.md`). 61 is also not a multiple of 4, so pbrt's SoA float4 loads were
off (`util/soa.h`).

**The patch.** `PBRT_S2R_LAMBDA_PER_RAY = K`:
- rays carry K stratified wavelengths over 395-1005 nm;
- the g-buffer film still bins them into 61 bands;
- each band is normalised by its expected hit count, K/61 per sample (`film.cpp`, `GetImage`).
- The EXR layout is unchanged, so ISET3d and ISETCam see no difference.
- Upstream pbrt-v4's `SpectralFilm` bins the same way.

**Grass pose:** f0009 of the descent, 1344 x 840 overscan, 128 spp, queue cap 524288. Each build runs
through the usual gates.

| build | pbrt s (warm) | sensor-weighted bias | worst band bias | per-pixel noise vs 61 | camera DN, rms vs ref (floor 0.372) | detector |
|---|---|---|---|---|---|---|
| 61 (`build_nir_s2r`) | 41.0-42.2 | -8.9e-6 (2nd run) | 2e-5 | 1.00 | 0.372 | 0.416 px, ID 7, margin 8.99 |
| **16 (`build_nir_k16`)** | **12.9** | -9.0e-6 | 6e-4 (650 nm) | 1.17 | 0.411 (x1.10) | 0.416 px, ID 7, margin 9.02 |
| 8 (`build_nir_k8`) | 11.3 | -3.9e-6 | 1.3e-3 (690 nm) | 1.32 | 0.436 (x1.17) | 0.416 px, ID 7, margin 9.01 |

- **Camera-DN column:** the camera stage ran with the same exposure and the same sensor-noise seed for
  every build, so the difference is render noise only. Mean DN agreed to 0.001.
- **CPU, small payload scene (16 spp):** K16 bias -2.7e-5, noise x1.35.
- **The CPU research agrees:** with jitter on, band errors stay within 0.05% down to 16 wavelengths.
  Wavelength noise at 128 spp is ~0.3 DN for K16, under the 1 DN read noise. Fixed (un-jittered)
  wavelengths would be 1-5% off because of the solar absorption bands, so jitter stays on.
- **Choice:** K = 16. That is 3.2x faster in pbrt, with no detectable change in the camera output or
  the detector. K = 8 buys only 12% more speed.

### 2. Lint reused within a sequence (sim2real, unit-tested)

`s2r.renderLocal` keeps a passed lint result when `S2R_LINT_CACHE=1`; `s2r.renderPayloadPoses` sets
it. The key covers:
- the main .pbrt file without its LookAt and comment lines (piWrite stamps the time in a comment);
- the names and sizes of every other scene file;
- the pbrt exe, the band count and the queue cap.

Host and GPU preflights still run on every frame. Lint went from 3.4-5 s to 0.0 s per frame
(MEASURED, descent frames 13-39).

### 3. Mono camera stage (sim2real, MEASURED)

`s2r.twinRender(..., 'mono', true)`, on by default in `s2r.renderPayloadPoses` (`Mono`, recorded in
pose.json as `mono_camera_stage`). The stage:
- sums the bands into photons x QE x band width;
- builds a single-wavelength scene, with sensor QE 1 (ISETCam integrates a single wavelength with bin
  width 1);
- uses one Gaussian with the signal-weighted mean variance of the per-band sigmas.

ISETCam pitfall: `pixelSet(...,'spectral qe', scalar)` multiplies the existing 31-sample curve, so
the pixel fields are set directly.

On the f0009 EXRs, with the same exposure and noise seed:

| | camera stage s | DN vs 61-band path (mean / rms / max) | detector |
|---|---|---|---|
| 61-band | 7.2-8.4 | | 0.416 px, ID 7 |
| mono | 1.5 | +0.005 / 0.166 / 3 (render noise floor: 0.372 rms) | 0.416 px, ID 7 |

With auto-exposure, the mono path solves 0.0550 ms against 0.0550 ms (ratio 0.99993); mean DN is the
same. Regression G1-G6 OK. In mono mode `1_scene_radiance.png` is a grey preview, and the `[twin]`
luminance figure is not meaningful.

### Result: the 2026-12-11 descent

Frames 12-39 rendered with steps 1-2 took 12.6 min for 28 frames (~27 s each, including MATLAB
start-up), against ~57 s on 2026-12-08. The tracking study found 40/40 frames: median error 0.25 px,
max 0.46 px, ID 7 on every frame (`../tracking_tests`).

### Result: the 2026-12-11 hover (steps 1-3)

20 frames at 5 m took 6.9 min in total, MATLAB start-up and the scene write included: ~19 s per frame
end to end (pbrt 14.6-15.4 s, gates 1.8 s), against ~57 s on 2026-12-08, so **3x**. Tracking: 20/20
found, median 0.32 px, ID 7; the shipped ROI tracker holds its ROI on 19/20 frames (2.7 ms vs 165 ms
for a full-frame search).

### 5. Keyframes + depth reprojection (sim2real, MEASURED)

`s2r.renderPayloadPoses(..., 'KeyEvery', N)` renders frames 1, 1+N, ... and the last as keyframes:
64 px more overscan (`KeyPad`), saving `key.mat` (mono signal, P.Z depth, LookAt). Every other
frame is `s2r.reprojectMono` from its two bracketing keyframes, weighted by time, followed by the
camera stage alone (no pbrt). The warp takes ~0.7 s.

How it works: each keyframe's pixels become 3-D points from their z-depth. They are z-buffered into
the target per keyframe, and each target pixel samples that keyframe (cubic) where its depth
agrees. Keyframes whose depths agree within 1% + 5 cm are blended. Otherwise a directly splatted
keyframe wins over a crack-filled one, and failing that the nearer surface. Camera axes are
`s2r.eval.field.camera_pose`: P.Z is z-depth, and u = f x/z at the grid centre with f = 914.513 px.

Tests:
- **Analytic scene** (ground plane + raised plate, keyframes 0.1 s apart on the descent):
  - a keyframe warped onto its own pose is exact (1e-14);
  - away from the plate outline, error is 5e-3 at 9.7 m and 2e-5 at 2.2 m;
  - cubic resampling cuts the fine-texture error 10x against bilinear.
- **Real scene** (`keytest_9m`, `keytest_2m`): keyframes 0.1 s apart (N = 10 at 100 FPS); the
  middle pose is also rendered twice (`RefRuns`, pbrt `--seed 1/2`); `docs/results/render_speedup/keycmp.m`,
  `keydet.py`.

| | 9.73 m | 2.20 m |
|---|---|---|
| pixels blended from both keys | 100% | 99.8% |
| signal bias vs render (floor) | +0.007% (+0.003%) | -0.022% (+0.015%) |
| DN rms vs render 1, same exposure and seed (render 2: floor) | 2.67 (2.42) | 3.18 (2.44) |
| payload registration (Lucas-Kanade on the payload disc) | 0.03 px | 0.003 px |
| detector: centre error / rings / ID (renders) | 0.40 px / 3 / 7 (0.26-0.30 / 3 / 7) | 0.19 px / 10 / 7 (0.08 / 10 / 7) |

Findings on the way:
- The first version shared one z-buffer between the two keyframes. It biased the 2.2 m grass by
  +0.7%: at blade edges the nearer of two noisy depths picks the sunlit blade over the shaded
  ground. Per-keyframe depth with a 1% + 5 cm agreement band removed the bias; a 0.2% + 0.5 cm band
  gave +1.5%.
- At 9.7 m the rendered rings are almost pixel-sharp (high-pass content 39% of the signal), so any
  sub-pixel resampling softens them. A half-pixel cubic round trip of the render itself loses 14.6%
  rms on the payload; the warp loses 12%. After the camera's 0.6 px blur: 5.0% vs 2.2% floor.
- Known limit: the payload's silhouette against the grass at low height. Its pixels mix two depths
  0.4 m apart; at 2.2 m a 2-3 px band at the rim is off by 18% rms after blur (floor 3%; ~2.6k px).
  Preferring the off-edge keyframe did not help, and not splatting edge pixels made it worse (it
  also drops grass-blade edges). Remedy: closer keyframes near the ground, where payload/ground
  parallax grows as 1/h² (7.6 px per 0.05 s at 2.2 m).
- Keyframe films are 1472x968, which raises the GPU estimate to 7.5 GiB at the 524288 queue cap.
  The host gate (estimate + 4 GiB commit) refused that, so keyframes run with `PBRT_MAX_SAMPLES` 327680.

### 5c. Accuracy check and 2x keyframes (2026-12-13/14, MEASURED)

Pass rules (`docs/results/render_speedup/keyacc.py`; the user asked for "100%" accuracy, set as
both rules):
- **A, detector-equivalent:** same found / ID / ring count as two full renders of the pose; centre
  within max(0.1 px, 2x the render-to-render scatter); DN within 1.5x render noise.
- **B, pixels within noise:** after the camera's 0.6 px blur, warp-vs-render rms ≤ 1.25x
  render-vs-render in the frame, the payload disc and the payload's outline.

`twinRender 'keySS', 2` renders keyframes at 2x with spp/4 (same rays per output pixel; the scene's
0.5 px box pixel filter makes 2x2 means exact). Frames are warped at 2x and averaged
(`reprojectMono 'ss'`). The mono EXR is read band by band (`s2r.readMonoEXR`), with DN identical to
the old path. pbrt takes 21-22 s per 2x keyframe vs 17-20 s at 1x; the warp takes 2.3 s.

| x render noise (blurred) | 9.7 m, 1x → 2x keys | 2.2 m, 1x → 2x keys | 2.2 m, 2x, N = 4 | 2.2 m, 2x, N = 2 |
|---|---|---|---|---|
| frame | 1.19 → 1.06 | 1.44 → 1.13 | 0.99 | 0.96 |
| payload | 2.74 → 1.26 | 1.44 → 1.06 | 1.01 | 1.01 |
| outline band | 2.84 → 1.22 | 5.50 → 2.31 | 1.78 | 1.59 |
| DN | 1.10 → 1.04 | 1.30 → 1.12 | 0.98 | 0.96 |
| detector centre off vs renders | 0.127 → 0.093 px | 0.239 → 0.014 px | 0.012 px | 0.021 px |
| A / B | FAIL → PASS / FAIL | FAIL → PASS / FAIL | PASS / FAIL | PASS / FAIL |

What is left: the outermost pixel of the payload's outline against the grass. Those pixels are a
sub-pixel mix of two surfaces 0.4 m apart, and the mix changes with viewpoint, so a 2-D warp cannot
recreate it. The error barely shrinks with spacing (N = 2 still 1.59x, with the payload moving
~0.8 px against the ground). Blending keys whose depths disagree helps at N = 2 (1.36-1.41x) but
hurts at N = 10 (2.4-3.0x); linear sampling is worse. The 9.7 m payload's 1.26x is inside the
measurement's own uncertainty (687 px, ±~0.08).

Bug found on the way: `renderLocal` chose the device by spp ≥ 80, so 32 spp 2x keyframes ran on the
CPU (367 s). It now uses total samples (≥ 2e7 -> GPU).

### Result: 0.5 s of the descent at 100 FPS (steps 1-3 + 5, N = 10)

51 frames (10 -> 9.33 m), 6 keyframes + 45 warped: 4.2 min in total, MATLAB start-up included, so
4.9 s per frame on average (keyframes ~25 s, warped frames ~2 s), against ~19 s for steps 1-3 and
~57 s on 2026-12-08: **12x**. No warped pixel needed inpainting. Tracking (`../tracking_tests`,
`descent100_A7_0p5s`): 51/51 found, the shipped ROI tracker stays in ROI on 50/51 (1.4 ms), median
error 0.28 px, ID 7 on every frame; keyframes 0.27 / 0.34 px, warped frames 0.28 / 0.43 px (median
/ max). At this rate the full 601-frame descent is ~50 min.

## Next, in order

| # | step | saving | risk | proof first |
|---|---|---|---|---|
| 4 | **piRead once per sequence;** host and GPU checks stay per frame. Now matters most on warped frames (~1 s of their ~2 s) | ~1 s | low | same frames before and after |
| 5b | **Keyframe spacing adaptive with height:** keep payload/ground parallax between a keyframe and its frames under a few px (the silhouette limit above) | quality low down | low | keytest_2m silhouette band vs N |
| 6 | **One pbrt process for many poses** (pbrt's interactive mode already moves the camera and resets the film without rebuilding the scene) | ~5 s per keyframe (start-up, BVH, parse) | medium: pbrt patch | 3 poses in one run vs 3 separate runs |
| 7 | spp trade (64 vs 128) | up to ~2x on pbrt | noise | DN noise vs the read-noise floor |

**Rejected or parked:**
- OptiX denoiser: RGB only, legacy HDR model, and our film misnames a shading-normal channel (`Nx.Z`).
- Mitsuba 3: published speed-ups over pbrt-v4 are 1.5-2x, not several-fold, and its spectral range
  needs checking past 830 nm.
- Importance-sampling wavelengths by sun x QE makes grass noisier (it misses the red edge).

## Expected per-frame cost (ESTIMATE, keyframe frames)

| | 2026-12-08 | after 1+2 (MEASURED) | + 3 | + 4 |
|---|---|---|---|---|
| pbrt | 40.5 | 12.5-14.9 | same | same |
| gates (lint, host, GPU, sampler) | 5.6 | 2.5 | 2.5 | 2.5 |
| camera stage + scene IO | ~11 | ~10 | ~3.5 (stage MEASURED 1.5) | ~2.5 |
| **frame** | **~57** | **~27** | **~20** | **~19** |

With reprojection at N = 10, a 601-frame sequence would take ~61 keyframes x ~18 s plus 601 warps x
~2.5 s ≈ 0.7 h, against ~10 h on 2026-12-08.

## Notes for the pbrt tree

- `film.cpp` `GBufferFilm::AddSample` reads `visibleSurface->materialId` outside the null check
  (ISET's code, pre-existing). Wavefront GPU renders always pass a surface, but a CPU path that passes
  `nullptr` would crash. Not changed.
- `readRadianceEXR.m` assumes 10 nm bands from the channel count. Fine while the film writes 61 bands.
