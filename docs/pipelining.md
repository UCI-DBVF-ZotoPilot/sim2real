# Concurrent renders (CPU/GPU pipelining across workers)

**Status 2026-12-17:** in use. 3 workers give 2.1x on the drone sweep, with outputs bit-identical to serial (results at the end).
Brief: `docs/prompts/10-cpu-gpu-pipelining.md`. The plan was reviewed by a separate validator before
coding.

## In plain words

A frame spends most of its ~17 s on the CPU: lint, gates, scene copy, pbrt's own scene set-up, EXR
read, camera model and MJPEG. The GPU is busy only part of that time. So `run_sweep.ps1 -Workers N`
renders N whole jobs at once, each in its own MATLAB with its own scene folder. While one worker's pbrt
is on the GPU, the others do their CPU work.

Each job's frames go through exactly the serial code, in the same order, in a fresh MATLAB. So the
camera noise sequence, and with it every output, matches a serial run of that job (E2 checks this).
The user lifted the one-GPU-job rule on 2026-12-17 and approved replacing "no other pbrt" with the
VRAM-total check below.

## What changed

| where | change |
|---|---|
| `s2r.renderPayloadPoses` | `'SceneName'` option (default `payload_grass`): own scene folder, `payload_field --out`, ISET3d local folder, white-reference folder. `setpref` only when the value differs. |
| `s2r.whiteReferenceScale` | optional `outName` for the render folder (default unchanged) |
| `s2r.renderLocal` | with `S2R_MAX_PBRT` > 1, `launch_gate.ps1` replaces the host and GPU preflights and the VRAM check. The serial path is unchanged. A render that runs alone to be measured samples VRAM with a sampler stopped by its own PID. Rows go to `work/renders/vram_log_concurrent.csv` (exe, reservation, exclusive). |
| `private/launch_gate.ps1` | new; see below |
| `tracking_tests/.../run_sweep.ps1` | `-Workers N`: longest job first, ~20 s stagger, one total-VRAM sampler, event-log watch that creates STOP_SWEEP |
| `tracking_tests/.../concurrency_test.ps1`, `compare_ctest.py` | E0-E2 harness |

## The launch gate

Every render in flight has a ledger entry in `work/gpu_ledger/`. The entry is written under a
machine-wide mutex before pbrt starts and deleted after pbrt exits. Entries whose MATLAB is gone are
dropped.

A launch waits until all of the following hold:

- **Count:** entries < N, and pbrt.exe processes < N.
- **VRAM, total:** used now + the reservations not yet allocated + this render's reservation ≤ card −
  3 GiB (28.84 GiB). The 3 GiB is the user's 2026-12-08 reserve, applied to the sum.
  - A reservation R = the kind's measured pbrt peak + 0.5 GiB. A "kind" is exe + scene (without the
    worker suffix) + queue cap + lint estimate.
  - "Not yet allocated" = R − that pbrt's own VRAM, from the WDDM counter
    `\GPU Process Memory(pid_*)\Dedicated Usage`. nvidia-smi's per-process memory is N/A under WDDM.
- **Unmeasured kinds run alone once,** to be measured. A pending marker keeps others from starting
  meanwhile.
  - Why not trust the lint estimate: on this card it is low by 1.10× for 1-pass frames, 1.24× for
    4-pass frames, 1.41× for the white reference, and 1.72× for the 61-wavelength build.
- **Host:** available RAM ≥ H + 8 GiB + the outstanding pbrt host memory. Commit free ≥ H + 4 GiB
  + the same outstanding amount.
  - H = the kind's measured peak of pbrt's private bytes + 1.5 GiB (`host_gib` beside `r_gib` in the
    measured file). `private/host_peak.ps1` reads it when pbrt exits, the first time a kind has none;
    until then H is the lint estimate. Before 2026-12-19 H was always the lint estimate, which is of
    VRAM: 23.3 GiB for a K16 sequence that holds 13.7-14.1 GiB of host memory.
  - "Outstanding" = H − that pbrt's private bytes, so it falls as pbrt allocates.
- **Finding each entry's pbrt** (`private/find_pbrt.ps1`): a single frame's pbrt is MATLAB's grandchild;
  a sequence's is launched with `start /b`, has no link to MATLAB, and is known by its batch file
  `<scene>_seq.cmd`. Until 2026-12-19 sequences were not found: their full reservation stayed on top
  of what they already used (VRAM counted twice), and sequence renders never ran side by side.
- **Driver health,** as `gpu_preflight.ps1`. These failures fail at once instead of waiting:
  - no nvlddmkm, WHEA, Kernel-Power or BugCheck errors since boot;
  - nvidia-smi answers within 15 s.

Seeded kinds (RTX 5090, K16, cap 1,146,880):

| kind | pbrt peak | R |
|---|---|---|
| payload_grass | 8.45 GiB | 8.97 GiB |
| white reference | 2.30 GiB | 2.80 GiB |

Fits (0.95 GiB desktop):

| setting | total |
|---|---|
| 3 workers, 1 pass | 27.9 GiB |
| 4 workers, 2 passes | ~26.6 GiB (E1 measures the 2-pass kind) |

Nothing ever kills pbrt or MATLAB. A driver error stops new launches, and the sweep script creates
STOP_SWEEP.

## Experiments (to run with the GPU otherwise idle)

- **E0:** `concurrency_test.ps1 -Tag e0 -Frames 1 -Profile`. Splits pbrt into set-up vs GPU time,
  which gives the throughput ceiling.
- **E1:** 8-frame subsets of 3-4 jobs at N = 1, 2, 3, 4 and caps 1,146,880 and 589,824. Measures
  s/frame, peak total VRAM, min host RAM and commit, CPU %, and gate waits.
- **E2:** the same 5 frames serial twice (the run-to-run floor), then as one of 3 concurrent workers.
  `compare_ctest.py` must say IDENTICAL wherever the serial pair is identical.

## Results (RTX 5090 desktop, 2026-12-17)

**Plain summary:**
- With 3 concurrent workers, the drone sweep renders a frame every ~7.7 s, against 16.6 s serial
  (2.1x).
- The outputs are bit-identical to a serial run.
- 4 workers give no further gain: the GPU becomes the bottleneck, because concurrent pbrt runs slow
  each other down.

**E0, one frame alone** (`-Profile`; pbrt 8.9 s wall):

| step | time |
|---|---|
| process + CUDA start | ~0.9 s |
| scene parse | 0.75 s |
| OptiX set-up | 0.1 s |
| IASes for the 50 grass instance definitions | 1.9 s |
| 83,200 instances + top-level IAS | 0.3 s |
| light sampler / launch | 0.4 s |
| **GPU render (128 spp, 1 pass)** | **3.2 s** |
| film write + exit | ~1.2 s |

The rest of the 16.6 s frame is MATLAB/Python CPU work:

| stage | time |
|---|---|
| lint (only when the drone include changes size) | 2.2 s |
| gates | 1.9 s |
| sampler stop | 1.0 s |
| scene copy, EXR read, camera stage, MJPEG | ~3 s |

**E2, equality** (5 frames of 1300_worstyaw_drone, cap 1,146,880):
- Serial run A vs serial run B: frames 2-5 bit-identical. Frame 1 differs (max 4 DN, exposure 2.6e-6
  relative): pbrt's known rare run-to-run difference.
- A third render of that frame (the E0 run) equals run B.
- 3 concurrent workers vs serial B: **all 5 frames bit-identical** (sensor DN, MJPEG, radiance
  preview, exposure_s).

**E1, scaling.** Throughput is taken from the middle completions, once all workers are running:

| setting | s/frame | peak total VRAM | min commit free | min RAM avail |
|---|---|---|---|---|
| serial, 1 pass | 16.6 | 9.6 GiB | ~37 GiB | ~43 GiB |
| 3 workers, 1 pass (1,146,880) | 7.75 | 26.9 GiB | 16.8 GiB | 40.8 GiB |
| 4 workers, 2 passes (589,824) | 7.73 | 26.5 GiB | 14.4 GiB | 38.8 GiB |

- Under concurrency each pbrt takes 12-28 s instead of 9: the runs share the GPU.
- Each worker adds ~10 GiB of commit charge (MATLAB + pbrt host memory).
- **Chosen: 3 workers at 1 pass.** Same speed as 4, fewer processes, more memory headroom.

**Measured reservations** (pbrt peak alone, + 0.5 GiB; `work/gpu_ledger/measured/`):

| kind | cap | pbrt peak | lint est |
|---|---|---|---|
| payload_grass | 1,146,880 | 8.47 GiB | 7.67 |
| payload_grass | 589,824 | 6.24 GiB | 5.14 |
| white reference | — | 2.30 GiB | 1.61 |

**Bugs found while testing:**
- PowerShell variable names ignore case, so `$r` overwrote `$R` (the reservation) in the gate. The
  gate failed safe (FAIL, no launch).
- `(Import-Csv one-row).Count` is empty in PowerShell 5.1; fixed with `@()`.

**Next levers, not done:**
- One pbrt process per sequence, which removes the ~3.6 s set-up and ~2 s start/exit per frame. That
  is a renderer patch: the brief's item 4, which needs the user's go-ahead.
- A lint shortcut for the drone include (2.2 s CPU per frame).

## Independent review (2026-12-17 evening)

A separate review thread checked the code and the "is 2.1x the limit" question.

**Fixes, folded in before the first commit:**
- **The race:** renderLocal deletes ledger entries without the mutex. A gate that listed a file just
  before it was deleted failed, and stopped the job queue. Unreadable ledger, pending or measured
  files are now skipped or re-read.
- **Measured peaks are re-read on every waiting pass.** A worker that waited while another measured
  its kind no longer runs alone needlessly.
- **An unmeasured kind still gets the serial overflow check** (1.25 × estimate + in use ≤ card).
- **Waiting passes every 0.5 s** instead of 2 s.
- **New `run_sweep.ps1 -MaxPbrt M`** (default = `-Workers`): more MATLAB workers than pbrt slots.

**More workers than renders:** 60-frame runs, cap 1,146,880.

| setting | s/frame (whole run) | mean GPU util | min commit free |
|---|---|---|---|
| 3 workers, 3 pbrt | 9.46 | 43% | 15.4 GiB |
| 5 workers, max 3 pbrt | 7.84 | 52% | 12.9 GiB |

- In steady state that is ~6% faster. The rest of the gain is shorter start-up and tail.
- Windows time-slices the GPU between processes, and pbrt's GPU gaps aren't filled by the other
  processes' work.
- So the whole-frame path stays at ~2.1x. 3 workers remain the default.
- The remaining big lever is one pbrt process per sequence (a renderer patch).

## One pbrt process per sequence (renderer patch 0011, 2026-12-18)

The next lever above, done with the user's go-ahead. The user also approved rendering in world
coordinates (2026-12-18), which the patch needs.

**What it does.** `s2r.renderPayloadPoses` (new `'Sequence'`, default true) writes the scene once, with
every frame's drone as an object definition, and writes a frames file: per frame an output EXR, the
LookAt exactly as piWrite writes it, and the frame's drone object. `s2r.renderLocal(thisR, 'sequence',
framesFile, 'onFrame', fn)` runs the gates once and starts one pbrt process (patch 0011,
`PBRT_S2R_SEQUENCE`). pbrt parses the scene and builds its acceleration structures once. Per frame it
rebuilds only the top-level instance BVH with that frame's drone, the camera, the film's output and the
light bounds, then writes the EXR. MATLAB runs each frame's camera stage as soon as its EXR is written,
in frame order, while pbrt renders the next frames. pbrt stops between frames on `work/STOP_SWEEP`.
If MATLAB fails, it writes its own stop file and waits for pbrt to exit; pbrt is never killed.

**World space everywhere.** Native renders now pass `--render-coord-sys world`, per-frame renders too,
and the per-frame path now places the drone as an object instance as well. Per-frame and sequence
renders therefore give the same bits. The g-buffer depth (P.*), used by keyframe reprojection, stays in
camera coordinates. It changed by at most one fp16 step (0.0078 m at 10 m), and only on 0.5% of pixels.

**Accuracy** (1300 worst-yaw drone job, mean of 3 frames, sensor DN; sensor noise uses the same RNG
stream in every run, so differences come from the radiance):

| comparison | mean DN diff | RMS DN diff | exposure |
|---|---|---|---|
| sequence vs per-frame (both world) | 0 | 0 (all images identical) | identical |
| sequence vs old production (camera-world, flat drone) | +0.0001 | 0.67 | +5e-5 |
| sequence vs 61-wavelength reference (build_nir_s2r, world) | 0.0000 | 0.41 | -2e-6 |
| old production vs 61-wavelength reference | -0.0001 | 0.68 | -5e-5 |
| noise floor: K16 world, pbrt --seed 2 vs default | -0.0003 | 2.75 | +6e-5 |

At pbrt level, over 5 frames, every channel matched the per-frame render bit for bit. The new build
without sequence mode matched production bit for bit. Band means of world vs camera-world differ by
at most 5.5e-4, against a seed-noise floor of 8e-4. Over the full 61-frame job against the old
production sweep: mean diff -0.0002 DN, RMS 0.63 DN. Renderer check: CLOSE (0.041%).

**Speed** (full 61-frame jobs, cap 1,146,880, drone on; the whole run including scene writing, white
reference and lint):

| setting | s/frame | notes |
|---|---|---|
| per-frame, 3 workers (2026-12-17 sweep) | 7.7 | GPU 46% busy |
| sequence, 1 worker | 4.76 | about 4.3 in steady state; pbrt 3.2 s render + 1.2 s EXR write per frame |
| sequence, 2 workers, 3 jobs | 4.79 | includes 265 s with one job measured alone; steady state about 4.8, GPU 98% busy |

Sequences fill the GPU from one process. A second process time-slices the GPU and gains nothing, so
use `run_sweep.ps1 -Workers 1` with sequences. VRAM stays flat over a sequence (8.47 GiB, as one frame).

**Next lever, not done:** write each EXR on a background thread while pbrt renders the next frame
(about 1.2 s of the 4.4 s per frame).

## Several sequence renders at once (launch gate fixed, 2026-12-19)

Jobs of 61 frames (13:00, K16, 4 samples in flight, speed-next build P-025), same camera code throughout.
Whole-batch wall time, including MATLAB start-up and the tail when fewer jobs are left:

| setting | sun-only 64 spp, uncompressed EXR | 128 spp, ZIP EXR |
|---|---|---|
| 1 worker | 1.27 s/frame (3 jobs) | 1.67 s/frame (2 jobs) |
| 2 workers | 0.93 s/frame (6 jobs) | 1.59 s/frame (4 jobs) |
| 3 workers | 0.90, 0.85 and 0.83 s/frame (6 jobs each) | 1.43 s/frame (6 jobs) |

- The gate runs 2 sequence renders at once, whatever the worker count: each reserves 12.7 GiB of VRAM and the
  budget is 28.8 GiB. A third worker's camera stage and white reference overlap with them.
- Outputs of all 37 repeat jobs are identical to the first one-worker job (pixels, JPEG bytes, pose.json).
- The longest wait was 80 s, for a render to finish. Lowest during the runs: 36.6 GiB of RAM available, 10.1 GiB
  of commit free (limit 67.4 GiB). The 0.85 run is the one with the rounding fix below.
- `[math]::Max(0, x)` rounds x to a whole number in PowerShell, so reservations were off by up to 0.5 GiB per
  render in flight. Written as `0.0` now.
- Each pbrt's own VRAM is read before the card's total. A sequence allocates ~9 GiB within 1-2 s and the first
  reading takes ~1 s; in the old order such a jump was missed, and two at once could have admitted a third
  render. With the new order (the 0.83 run) the card peaked at 25.1 GiB, sampled every 250 ms.
- Commit charge is the tighter host limit, and MATLAB's own growth is not reserved: measure again before
  using more than 3 workers.
