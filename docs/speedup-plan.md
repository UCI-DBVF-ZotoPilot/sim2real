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
- the main .pbrt file without its LookAt line;
- the names and sizes of every other scene file;
- the pbrt exe, the band count and the queue cap.

Host and GPU preflights still run on every frame. Saves ~3.4 s per frame.

## Next, in order

| # | step | saving | risk | proof first |
|---|---|---|---|---|
| 3 | **Mono collapse in the camera stage:** QE-weight the 61 bands into one signal right after the EXR read, then warp, blur and run the sensor on one plane. The per-band diffraction blur becomes one matched Gaussian: at most 0.18 DN on a 255 DN edge (research, CPU). | camera stage 9.1 s → ~1-2 s (ESTIMATE) | medium: changes a validated ISETCam stage; ISETCam's single-band behaviour is unverified | rerun `twinRender` with `opts.exr` on the f0009 EXRs; DN within 0.2 of the 61-band path |
| 4 | **piRead once per sequence;** host and GPU checks stay per frame | ~1 s | low | same frames before and after |
| 5 | **Keyframes + depth reprojection:** render every Nth pose with depth (`P` channels, world space) and overscan; warp the mono signal from the two bracketing keyframes into every 100 FPS pose; camera stage per frame. N ≈ 8-10 (disocclusion ≤ 7 px around the payload, scale change ≤ 3%), adaptive with height. Bidirectional reprojection: Yang et al., ACM TOG 2011. Tools in the venv: `cv2.remap`, `scipy.ndimage.map_coordinates`. | 601 frames → 61-76 pbrt renders | medium: glossy black plastic and the payload's parallax need measuring | 2 keyframes + the middle pose rendered twice (noise floor) at 2 m and at 9 m; warped vs rendered per region; tracker identical |
| 6 | **One pbrt process for many poses** (pbrt's interactive mode already moves the camera and resets the film without rebuilding the scene) | ~5 s per keyframe (start-up, BVH, parse) | medium: pbrt patch | 3 poses in one run vs 3 separate runs |
| 7 | spp trade (64 vs 128) | up to ~2x on pbrt | noise | DN noise vs the read-noise floor |

**Rejected or parked:**
- OptiX denoiser: RGB only, legacy HDR model, and our film misnames a shading-normal channel (`Nx.Z`).
- Mitsuba 3: published speed-ups over pbrt-v4 are 1.5-2x, not several-fold, and its spectral range
  needs checking past 830 nm.
- Importance-sampling wavelengths by sun x QE makes grass noisier (it misses the red edge).

## Expected per-frame cost (ESTIMATE, keyframe frames)

| | 2026-12-08 | after 1+2 | + 3 + 4 |
|---|---|---|---|
| pbrt | 40.5 | 12.9 | 12.9 |
| gates (lint, host, GPU, sampler) | 5.6 | 2.2 | 2.2 |
| camera stage + scene IO | ~11 | ~11 | ~3 |
| **frame** | **~57** | **~26** | **~18** |

With reprojection at N = 10, a 601-frame sequence would take ~61 keyframes x ~18 s plus 601 warps x
~2.5 s ≈ 0.7 h, against ~10 h on 2026-12-08.

## Notes for the pbrt tree

- `film.cpp` `GBufferFilm::AddSample` reads `visibleSurface->materialId` outside the null check
  (ISET's code, pre-existing). Wavefront GPU renders always pass a surface, but a CPU path that passes
  `nullptr` would crash. Not changed.
- `readRadianceEXR.m` assumes 10 nm bands from the channel count. Fine while the film writes 61 bands.
