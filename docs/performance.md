# Render speed: where the time goes

Measured 2026-12-08 on the RTX 5080 Laptop (16 GB) with the native pbrt-v4 NIR build (61 bands).
Since then two pbrt patches (device-memory film, register cap 255; build `build_nir_s2r`) have cut pbrt's
time per grass pose from 65 s to 40 s.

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

Same scene, same queue cap (524288). The patches went in one after the other: the device-memory film
first, then the register cap on top of it.

| pbrt stage | `build_nir` (original) s | + device film s | + register cap 255 (`build_nir_s2r`) s |
|---|---|---|---|
| create film | 5.9 | 0.002 | 0.002 |
| acceleration structures for the 50 grass-blade definitions | 9.1 | 2.5 | 2.5 |
| rendering (GPU kernels) | 38.7 | 38.5 | 33.5 |
| film → output pixels | 6.3 | 0.9 | 0.9 |
| whole pbrt process | 64.5 | 46.1 | 40.4 |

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

Patch 0005 in `renderer/pbrt-win/patches/` changes only `GBufferFilm` in `src/pbrt/film.h/.cpp`. The
CUDA calls are in `src/pbrt/sim2real/device_film.cpp`. For non-interactive GPU renders, the pixels are
`cudaMalloc`'d and zeroed with `cudaMemset`; all-zero bytes are exactly the value-initialised pixel the
original code built. Before output, the whole buffer comes back in one `cudaMemcpy`. CPU renders and
the GUI/display server keep the original allocation. The current build is `build_nir_s2r/pbrt.exe`;
the original `build_nir` stays as the fallback candidate in `sim2real.local.json`.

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

## Done: CUDA register cap 255 for the NIR build (2026-12-08)

The 31-band build is much faster than the 61-band one on the same small grass scene (336 x 210, 4
spp; average per kernel launch):

| kernel | 31 bands, ms | 61 bands, ms | ratio |
|---|---|---|---|
| ray tracing (closest hit) | 0.33 | 1.77 | 5.4 |
| DiffuseTransmission material | 0.53 | 1.73 | 3.3 |
| film update | 0.47 | 1.16 | 2.5 |

- **Why the material kernels slow down:** each 61-band spectrum is 244 bytes. The kernels sit at
  pbrt's 128-register cap with a 12–15 KB stack per thread (`cuobjdump --dump-resource-usage`), so
  spectral data spills to local memory.
- **The change:** patch 0006 makes the cap a CMake cache option, `PBRT_CUDA_MAXRREGCOUNT`
  (default 128, as upstream). The NIR build script sets 255.
- **Result on the grass pose:**
  - DiffuseTransmission material: 17.0 → 14.0 s;
  - diffuse material: 1.1 → 0.6 s;
  - film update: 2.3 → 1.9 s;
  - whole pbrt process: 46.1 → 40.4 s.
- **Accuracy:** images match within the run-to-run noise (relative L1 1.44e-3, against 1.43e-3
  old vs old).
- **What is left:** the remaining kernel time is mostly the spectral data itself (grass material
  14 s, ray tracing 12 s). Nsight Compute could tell the two apart, but it needs GPU
  performance-counter access, which is off on this machine (ERR_NVGPUCTRPERM).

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

## Camera stage: background steps (2026-12-19)

In a sequence job (`s2r.renderPayloadPoses`, mono, no keyframes) these things run beside MATLAB's main
thread (`s2r.frameAsync`): the next frame's EXR is read, the two PNGs are written, one Python process
encodes every frame's MJPEG, and the exposure search runs while the main thread starts the next frame
(below). The rest of the camera stage (warp, blur, noise draws) stays on the main thread, and the noise
draws stay in frame order, so the numbers and the random stream are those of the in-line code.
`S2R_FRAME_ASYNC=0` runs every step in line. So does a MATLAB whose `backgroundPool` has fewer than
three workers (a frame can keep three busy; the job's first `[sequence]` line prints the count).

**File order.** A frame's `3_mjpeg.png` marks it as done. Its MJPEG request is sent only after the
frame's two PNGs have been written without error, in frame order, and the frame's EXR is deleted when
that request is sent. A failed write stops the job at the next frame; that frame is not marked done and
its EXR is still there. If another program still has an EXR open when it is to be deleted (seen once in
125 frames, with Windows' real-time virus scanning on), the deletion is tried again at every later frame
and for 3 s at the end of the sequence; a file that is still there is named in a `[frame]` line.

**What the band sums rest on.** The reading thread also runs `s2r.readMonoEXR`'s band loop and returns
S and the 61 band sums. S is built element by element, so its bits cannot depend on the thread. A sum's
last bits depend on how MATLAB splits it over its computation threads, and this is the one place where
the camera stage rests on a MEASURED property of the MATLAB release (R2026b), not a documented one:

- the number of computation threads is one setting for the whole MATLAB process: `maxNumCompThreads`
  reads the same on a background worker, and follows the main thread's when that is changed;
- a sum's bits follow that setting and the data, not the thread that asks or the load beside it.
  Measured: 0 of 26,352 sums differ in the planner's test and 0 of 63,318 in the validator's (quiet,
  busy main thread, 24 readers at once, a saturated pool, a second MATLAB loading every core); with the
  main thread set to 12 threads the worker's sums equal the main thread's 12-thread sums, and 42 of 61
  differ from the 24-thread ones, so the test can see a difference;
- MathWorks' pages on `backgroundPool` and `maxNumCompThreads` say nothing about it.

So it is checked while it is used, bit for bit, and both checks stay on:

- every frame, the thread hands over one band's plane (another band each frame) and the main thread
  takes its sum again (a few milliseconds);
- on a job's first frame and every `S2R_BAND_CHECK`-th (default 16; 1 = every frame) the main thread
  runs the whole loop and compares S and all sums.

On a difference the main thread's values are used, a warning names the frame, and the rest of the
session sums on the main thread. Each job prints one `[sequence] band sums:` line with the counts.
`S2R_BAND_ASYNC=0` turns the thread's loop off. If a check ever failed without being seen, a band sum
would be off in its last place and the blur width with it by about one part in 1e16: a loss of
bit-identity, not of accuracy. For the first production sweep set `S2R_BAND_CHECK=1` and
`S2R_AE_CHECK=1`.

**The blur's short path.** `s2r.twinOptics` runs ISETCam's own functions in ISETCam's order without two
pieces of work whose results `oiCompute(..., 'crop', true)` discards. `S2R_OPTICS=iset` calls
`oiCompute` itself. Regression case G7 requires both to give the same optical image struct and DN image
(multi-band and mono), so an ISETCam update that changes `oiCompute` shows up there. G7 also parses every
`.m` file under `matlab/`.

**The exposure search beside the next frame.** With four or more background workers a frame runs in two
halves (`s2r.twinRender(..., 'aeAsync', true)` returns after the first; `T.finish()` is the second):

- first half, main thread: EXR data, warp, preview, blur, and the start of the exposure search. It draws
  nothing from the random stream (regression case G7 requires that);
- the search (`s2r.aeExposure`'s `'solve'`) runs on a background thread while the main thread does the
  next frame's first half;
- second half, main thread, in frame order: the exposure is taken, then `sensorCompute` with its noise
  draws, FPN, tone curve, the DN PNG, `pose.json` and the MJPEG request. While MATLAB waits for pbrt, a
  frame whose search has finished gets its second half at once (`s2r.renderLocal`'s `onIdle`).

So frame k's noise is drawn after frame k-1's and before frame k+1's, as in line. The search's
arithmetic is means over the image, so it rests on the same measured property as the band sums and is
checked the same way, bit for bit:

- every frame, the thread also returns the last power mean it evaluated (the one that certifies the
  result) and the exposure it was taken at; the main thread takes that power mean again and compares;
- on a job's first frame and every `S2R_AE_CHECK`-th (default 16) the main thread runs the bisection
  too and compares the exposure, as it did before.

On a difference, or if the background task fails, the main thread's value is used, a warning names the
call, and the rest of the session searches on the main thread. The job's `[sequence] auto-exposure:`
line counts the searches on a thread and the thread mismatches. `S2R_AE_ASYNC=0` turns it off. What
the every-frame check cannot see is a thread that returns a wrong exposure with a right power mean on a
frame without the full check; like the band sums, that would be a loss of bit-identity in the last
place, not of accuracy. It pays only where pbrt renders a frame faster than the camera stage's 0.55 s
(8 wavelengths, sun-only 64 spp: frames 32.8 s against 35.7 s for 61, at pbrt's pace).

**White-reference reuse (`S2R_WREF_CACHE`, off unless set).** See `s2r.whiteReferenceScale`. A sweep
that sets it must end as failed when its folder holds a `WREF_DIFFERS_*.txt` file.

## Several jobs in one MATLAB session (`s2r.renderJobs`, 2026-12-19)

`s2r.renderJobs({{args of job 1}, {args of job 2}, ...})`, or a text file with one argument list per
line, runs `s2r.renderPayloadPoses` jobs one after another in one MATLAB. A sweep that starts MATLAB
once per job pays 7 to 8 s per start and about 3 s of first-use work in each job. Measured on the
61-frame job (sun-only 64 spp, uncompressed EXR): 55.6 s as a job of a session against 66.5 s as a
process of its own.

Each job gives the files it gives in a MATLAB of its own (five jobs in one session, every file of every
frame compared). What makes that so:

- before each job the random stream is set to `rng('default')`, which is the state MATLAB starts with
  (`startup_sim2real` and ISETCam's start draw nothing: measured, not documented; if one of them ever
  drew a number, a job's noise would be another draw of the same noise model, in both forms);
- the running checks start again: each job's first frame and every 16th get the full checks;
- every job's scenes are linted again. `s2r.renderPayloadPoses` sets a value of its own in
  `S2R_LINT_CACHE` for the length of the call, and `s2r.renderLocal` reuses a passed lint only under
  the same value, so a lint passed in one job is never reused in the next. The host and GPU preflights
  are never reused in any case;
- what stays from job to job is the same on every call: the empty scene and sensor templates,
  calibration tables (read again when their file changes), keyframe files (loaded again when written
  again), and the note that a pbrt.exe has sequence mode.

The first job that fails ends the session: its error is printed, no later job starts, and MATLAB exits
with a failure. `work/STOP_SWEEP` stops between frames and before the next job. With
`'MinFreeCommitGiB'` the session waits before each job as `run_sweep.ps1` does. A check that found a
difference keeps its safe path for the rest of the session, so later jobs run it too.
