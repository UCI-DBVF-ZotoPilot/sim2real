# How the twin got here (2026-12-06)

Written before the 2026-12-08 refactor, so it uses the old file names (`scene/*.m`, `scene/*.py`,
`piRenderLocalWin.m`); `RESUME.md` maps them to the current ones.

A short record of the path, so the dead ends aren't repeated.

## 1. Measure the camera
- **Lens:** ChArUco calibration (iPad board, 262 views): RMS 0.086 px, fx 914.7, FOV 69.96 x 47.25°.
- **Sharpness:** slanted edges gave σ 0.43 px in focus, flat across the image; a defocus fit
  extrapolates ~0.6 px at 30 ft.
- **Compression:** the camera's own MJPEG quant tables (≈ IJG quality 64).
- **Noise:** black level and read noise from 50 dark-frame settings. Full well, gain law and QE are
  still mock values until the flat frames are shot.

## 2. Render with ISET3d (followed `iset3d/docs/setting-up-iset3d.md`)
- **Docker CPU image:** `digitalprodev/pbrt-v4-cpu:latest` crashes with SIGILL (it needs
  AVX-512); `:test` works, as the docs warn.
- **ISET3d's local render** mounts `C:\..:C:\..` into a Linux container, so it fails on native
  Windows (the docs support Windows only via MATLAB inside WSL2). `scene/piRenderLocalWin.m`
  replaces that single render step. The ISET repos themselves are unmodified.
- **Speed:** the CPU twin worked end to end, but at ~100 s per 256 spp frame.

## 3. GPU: what failed
- **Docker GPU image** (`vistalab/pbrt-v4-gpu:intel-cuda12.4`): built for sm_80 only, so it can't
  run on the RTX 5080 (sm_120).
- **WSL2:** ships no Linux OptiX library (7804/7805 errors). Copying driver files in is
  unofficial and wasn't done.
- **Native build with CUDA 13.4 + VS 2026:** compiled after API patches and a ptxas workaround,
  and every kernel ran, but every image was black (`renderer/pbrt-win/ARCHIVE_*.patch`).

## 4. GPU: what worked
- **Control build:** upstream mmp/pbrt-v4 with the same toolchain rendered correctly. Its commit
  b3428aa ("work around recent-MSVC device miscompile causing black GPU image") was the cause:
  `std::min/max({...})` initializer-list overloads miscompile in device code. CUDA 13 was not the
  culprit.
- **Final build:** ISET's fork (scienstanford/pbrt-v4 @ db02147, the source of ISET's GPU image) +
  b3428aa + the same rewrite applied to the fork's own `min/max({...})` calls. Toolchain: CUDA 12.9
  + MSVC 14.44 + OptiX 8.0.0, sm_120.
  - Patch: then a single diff, `iset-db02147_win-sm120_cuda12.9.patch`; since 2026-12-08 a commit
    series, `renderer/pbrt-win/patches/` (see `renderer/pbrt-win/README.md`)
  - Build script: `build_win_gpu_cu129.cmd` (now in the tree's `sim2real/` folder)
  - Tree: `%USERPROFILE%\projects\pbrt-v4-cu129` (now a standalone repo).
- **Check:** GPU output matches CPU on test scenes.
- **Speed** (1280x800):

  | spp | CPU | GPU |
  |---|---|---|
  | 32 | 8 s | 15.5 s |
  | 256 | 69 s | 27 s |

  The GPU has ~12 s of fixed overhead per frame. `piRenderLocalWin` picks CPU or GPU by spp.

## 5. Lessons
- Check the project's own docs/recipes, and the upstream repo, before building around a problem.
  A control build of upstream located the bug in one step.
- Build the GPU recipe for the actual architecture (`PBRT_GPU_SHADER_MODEL`); ISET's Dockerfile
  says to edit it.

## 6. Course scene, NIR, the unpredictable field (2026-12-06)
- **Course from RFP v2.** Fig. 2 is identical to the v1 map. Past-event photos show no marks, so
  the paint style is an assumption: `scene/field/SOURCES.md`.
- **Grass.** A flat textured plane looked fake, so it became instanced blade geometry. Spectrum
  `mix` textures crash the GPU build, so dryness uses mix materials driven by world-space image
  maps.
- **NIR.** The B0332 has no IR-cut filter, so the fork was widened to 395-1005 nm (61 bands). Three
  silent ISET pitfalls turned up on the way: `piEXR2ISET` (31 bands only), `piSceneCreate` (wave
  re-set after photons), and `sensorSet('wave')` (filters zeroed outside 400-700 nm). The
  ablation shows NIR is 72% of the signal and changes exposure 3.8x.
- **Weeds from the user's photos.** Mustard, dandelions, tall tufts, tan patches and pool noodles
  are now tile types and objects, with per-seed randomisation.
- **GPU incident.** The spectrum-mix bisect re-ran a known crasher on the GPU eight times (Xid
  13/153 bursts). pbrt was then terminated mid-render, and the process stuck in the driver for
  about 40 min.
- **Response:** a toolchain compatibility matrix (`renderer/COMPATIBILITY.md`), an allowlist
  scene linter with a memory model read from pbrt's source, the `PBRT_MAX_SAMPLES` queue cap,
  a launch preflight, no kill path, and a small-first smoke test in the render queue.
- **Lesson:** prove every feature small, read the allocation code before trusting a budget, and
  never bisect by re-crashing the GPU.

## 7. Field realism: sward and spray paint (prompt 01, 2026-12-06)
- **Sward (`scene/sward.py`).** Tillered shoots of a bluegrass/ryegrass/tall-fescue mix, with
  mowing height plus regrowth, droop, folded blades, cut vs pointed tips, mower lanes,
  clippings, and PROSPECT-D leaf spectra per seed.
- **Paint used to be a sheet.** An alpha-masked strip floated at the canopy top. It was buried
  by any taller growth, so a stopgap mowed a 1 m strip along every mark.
- **Paint is now a deposition model (`scene/paint.py`).**
  - Strokes (can or striper) are simulated into a 1 cm world-space coverage map A(x, y).
  - An exposure profile Q(z) per tile kind is ray-cast through the actual tiles.
  - Every material gets a painted variant, mix(M, mix(M, paint, A), Q), so paint coats tall
    tufts, mustard and flowers.
  - Ageing, regrowth and post-paint mowing lower Q.
  - The stopgap is gone.
- **A silent GPU discrepancy was found on the way.**
  - The GPU image textures always sRGB-decode and ignore `"encoding"`, so every `"linear"` mix
    amount was biased low on the GPU.
  - The bisect was CPU-vs-GPU on tiny scenes; there was no crash.
  - Maps are now stored sRGB-encoded, and the lint enforces it (`renderer/COMPATIBILITY.md`).
- **Small first.**
  - A CPU patch test checked the turf.
  - A CPU look test (`scene/paint_view_test.py`) checked the paint at 5-30 ft and on the
    weeds nearest a line.
  - Then lint, then the queue's GPU smoke test.

## Removed in cleanup
- The CUDA 13 tree (`pbrt-v4-win`) and the upstream control tree. Their patch is archived here.
- The unusable Docker images (`vistalab/pbrt-v4-gpu`, `pbrt-v4-cpu:latest`).
- A stray file from the OptiX-in-WSL experiments.
