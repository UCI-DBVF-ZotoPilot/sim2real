# Render speed: where the time goes

Measured 2026-12-08 on the RTX 5080 Laptop (16 GB) with the native pbrt-v4 NIR build (61 bands).
Since then the film fix below (`build_nir_devfilm`) has cut pbrt's time per grass pose from 65 s to 46 s.

## How to measure

- Every `s2r.renderLocal` call prints a `[timing]` line: lint, host check, GPU check, pbrt, VRAM sampler.
- `S2R_PBRT_PROFILE=1` (environment variable, set before starting MATLAB) also makes pbrt write its
  kernel statistics and a verbose, timestamped log to `<scene>/renderings/<name>_pbrt.log`.
- Peak GPU memory per render is appended to `work/renders/vram_log.csv`.

## One grass pose (payloadGrassSweep pose 1: 10 m, 128 spp, 1344 x 840 overscan film)

89 s in total with the original build (`build_nir`):

| stage | s | notes |
|---|---|---|
| pbrt: rendering (GPU kernels) | 38.8 | grass blade material (DiffuseTransmission) 44%, ray tracing 33% |
| pbrt: acceleration structures for the 50 grass-blade definitions | 9.7 | rebuilt every frame |
| pbrt: film → output pixels | 6.7 | EXR write itself 0.7 |
| pbrt: create film | 6.2 | |
| pbrt: CUDA/OptiX start-up, parse, exit | ~5 | scene parse 0.6 |
| camera stage (`s2r.twinRender` after pbrt) | 9.1 | ISETCam `oiCompute` (OTF per band) 5.1, warps 1.3, EXR read 1.0 |
| safety gates | 8.3 → 6.7 | lint 2.4, host check 1.7 → 0.4, GPU check 3.7 → 1.3, VRAM sampler 0.5 |
| scene writer + `piRead` + `piWrite` | ~1 | not the bottleneck (the earlier guess) |

The white-reference render (64 x 40 px, CPU) costs ~2 s once per sweep run: not worth caching.
The distortion warp (61 `interp2` calls) costs 0.6 s per frame: not worth replacing.

With the device-memory film (`build_nir_devfilm`, same scene, same queue cap 524288), pbrt takes
46 s instead of 65 s:

| pbrt stage | `build_nir` s | `build_nir_devfilm` s |
|---|---|---|
| create film | 5.9 | 0.002 |
| acceleration structures for the 50 grass-blade definitions | 9.1 | 2.5 |
| rendering (GPU kernels) | 38.7 | 38.5 |
| film → output pixels | 6.3 | 0.9 |
| whole pbrt process | 64.5 | 46.1 |

The acceleration structures got faster too: building them no longer competes with the film's
managed-memory page traffic.

## Why pbrt had ~25 s of fixed overhead per frame

The same scene on the CPU build path (1 spp) creates the film in 0.2 s, builds all acceleration
structures in 0.9 s and converts the film in 1.4 s. On the GPU those take 6.2, 9.7 and 6.7 s.

pbrt's GPU path allocates **everything** with `cudaMallocManaged` (`src/pbrt/gpu/memory.cpp`). On
Windows (WDDM), CUDA managed memory has no on-demand page migration or prefetch, so:

- **Film (6.2 + 6.7 s):** the 61-band g-buffer film is ~600 B per pixel, ~0.7 GB for 1344 x 840. It is
  default-constructed by the CPU in managed memory, written by the GPU, then read back pixel by pixel
  by the CPU.
- **Grass acceleration structures (9.7 s):** the 50 definitions are already built in parallel
  (`ParallelFor` in `src/pbrt/gpu/aggregate.cpp`), but each takes ~200 ms for ~17k triangles, which
  points at per-mesh managed allocations and stream synchronisation rather than the OptiX build. Not yet
  proven: needs an instrumented build.

## Done: film pixels in device memory (2026-12-08)

`renderer/pbrt-win/devfilm_gbuffer-device-memory.patch` (on top of the tree's other local patches)
changes only `GBufferFilm` in `src/pbrt/film.h/.cpp`. For non-interactive GPU renders, the pixels are
`cudaMalloc`'d and zeroed with `cudaMemset`; all-zero bytes are exactly the value-initialised pixel the
original code built. Before output, the whole buffer comes back in one `cudaMemcpy`. CPU renders and
the GUI/display server keep the original allocation. Build: `build_win_gpu_cu129_nir_devfilm.cmd` →
`build_nir_devfilm/pbrt.exe`; `build_nir` stays as the fallback candidate in `sim2real.local.json`.

How it was checked: images were compared over all 67 EXR channels, old build against new, with
two runs of the old build as the noise floor.

| check | old vs old (relative L1) | old vs new (relative L1) |
|---|---|---|
| payload scene, 672 x 420, 16 spp, GPU | 2.0e-6 | 2.0e-6 to 2.3e-6 |
| same, CPU | 2.8e-5 | 2.8e-5 |
| grass pose 1, GPU | overall 1.43e-3, worst band 8.7e-2 | 1.43e-3 and 8.7e-2 (same) |

- On the grass scene, each run of the original build is an independent noise realisation. Position
  channels are bit-identical.
- The new build lands exactly on that noise floor.
- The payload was found with a 0.07 px centre error.
- A new pbrt binary's first GPU run compiles its OptiX kernels (~45 s, once). Later runs use the
  driver's cache.

## Options (not done; each changes the renderer or the camera model, so they need a decision)

| option | expected saving per frame | cost / risk |
|---|---|---|
| pbrt patch: time `buildBVHForTriangles` per mesh, then pool its allocations | up to ~9 s | needs the instrumented build first |
| apply the Gaussian lens blur ourselves (separable filter per band) instead of ISETCam's OTF path | ~4 s | replaces a validated ISETCam stage; must match it pixel-for-pixel within noise |
| larger queue cap (2 passes instead of 3) | ~1.5 s | needs ~2.5 GiB more free host RAM (host-RAM gate) |
| render several poses per pbrt process | most of the ~25 s | pbrt has one camera per run: a large patch |

## Memory limits (what can refuse a render)

- **GPU budget (lint):** the card's VRAM from nvidia-smi − 3 GiB (12.9 GiB here). The lint refuses a scene
  whose estimate exceeds it, and names the largest `PBRT_MAX_SAMPLES` that fits.
- **GPU in-use check (`s2r.renderLocal`):** 1.25 × estimate + VRAM already in use must fit on the card.
- **Host RAM (`host_preflight.ps1`):** free RAM and free commit charge must each be ≥ estimate + 4 GiB.
  With the default cap (1048576) the grass scene's estimate is 8.5 GiB, so it needs 12.5 GiB free; with
  `PBRT_MAX_SAMPLES=524288` it is 6.0 GiB (7.2 GiB measured peak) and needs 10 GiB free.
