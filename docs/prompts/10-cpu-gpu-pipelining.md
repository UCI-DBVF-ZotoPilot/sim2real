# Prompt 10: overlap the CPU work of one frame with the GPU render of the next (CPU/GPU pipelining)

Written 2026-12-15. **Run it on the desktop (RTX 5090, 64 GB) after** `renderer/SETUP_WINDOWS_GPU.md` is
complete, the renderer check says IDENTICAL or CLOSE, and the remaining time-of-day sweep
(`docs/HANDOFF_test_render.md` section 6) has finished. Don't start it while a sweep is running.

The user asked for this explicitly. Speed work is welcome, but it must not change what a frame looks
like. Ask the user before any judgement call that changes outputs, the renderer, or the safety gates.

## Hard rules

- Read `CLAUDE.md` in all three repos first (sim2real, payload_vision, tracking_tests).
- **Never kill pbrt or its MATLAB parent.** Stop only with `sim2real/work/STOP_SWEEP`.
- **One pbrt at a time, always.** Pipelining overlaps CPU stages with the GPU render. It must never run
  two pbrt processes at once. `gpu_preflight.ps1` refuses a second pbrt; don't weaken that.
- **Every render still goes through every gate:** lint, host preflight and GPU preflight. Gates may move in
  time (e.g. lint frame N+1 while frame N renders) but never be skipped. The host gate must account for
  memory that is in flight: two frames' buffers plus MATLAB workers.
- **Outputs must not change.** For a fixed trajectory, pipelined output must equal sequential output:
  bit-identical `2_sensor_dn.png` / `3_mjpeg.png` wherever the sequential run is itself reproducible.
  pbrt has a known, rare run-to-run sampling difference (`renderer/COMPATIBILITY.md`, 2026-12-15). Compare
  pipelined against sequential on the same machine, and run the sequential reference twice to know the floor.
- **Regression:** run `tests/regression/run.py check --matlab` (G1-G6) before and after every sim2real change.
- **Commits:** sim2real code and docs only, one logical change per commit, explicit file lists, `git push
  dbvf main` only when the user asks. Never push the pbrt tree.
- **Small scale first:** prove each step on 3-5 frames before any long run.
- Keep it an opt-in name-value option (e.g. `'Pipeline', true` on `s2r.renderPayloadPoses`), default off,
  until the user agrees to make it the default.

## Where the time goes now (reference laptop, RTX 5080, one grass frame, K16, 128 spp)

About 20 s wall per frame, all sequential, in `s2r.renderPayloadPoses` → `s2r.twinRender` → `s2r.renderLocal`:

| stage | s/frame | where | notes |
|---|---|---|---|
| scene update (piWrite, Copy exporter; drone include copy) | ~0.5 | CPU, MATLAB | |
| lint | 0–3.5 | CPU, Python | cached by scene file sizes. **With `'Drone'` the per-frame `drone_pose.pbrt` changes size, so lint re-runs every frame (~3.5 s)** |
| host + GPU preflight | ~2.1 | CPU, PowerShell | `host_preflight.ps1` 0.5–0.6 s, `gpu_preflight.ps1` 1.0–1.6 s (nvidia-smi, event log) |
| pbrt | 13–14.6 | **~7.3 s fixed CPU-side setup** (scene parse, 50 grass BVHs, textures, GPU set-up), then ~0.055 s/spp of GPU | one process per frame |
| sampler stop | ~0.6 | | |
| EXR read, camera stage (mono), MJPEG, pose write | ~3 | CPU, MATLAB + Python | camera stage 0.6, MJPEG 0.37, the rest untimed |

Sources: `tracking_tests/frame_following/results/validation_07/report.md` ("Where the time went"),
`docs/performance.md`, `docs/speedup-plan.md`, and any `[timing]` line in a render log. **Measure all
of this again on the desktop first.** The 5090 shortens the GPU part, so the CPU share grows.

## What to investigate (in this order; measure each, keep what pays)

1. **Baseline on the desktop:**
   - Render 10 frames of `tracking_tests/frame_following/trajectories/time_of_day/mounted_light_s1_every10.csv`,
     with and without `'Drone'`, and log every stage with timestamps.
   - Add timing where it's missing (EXR read, the MATLAB loop). Logging only, no behaviour change.
2. **Cheap sequential wins first.** These aren't pipelining, but they may beat it:
   - **The lint with the drone:** lint the base scene once. Per frame, lint only the changed include, or
     prove the drone include is safe by construction: same shape types, materials and vertex budget every
     frame. The lint protects the GPU, so any shortcut needs the same guarantees. Write down why it's safe.
   - **The GPU preflight's event-log query:** cache "no driver errors since boot" across frames, but
     re-check nvidia-smi responsiveness every frame.
3. **Pipeline** (the main task):
   - While pbrt renders frame N, do frame N−1's post-processing (EXR read, camera stage, MJPEG, writes)
     and frame N+1's preparation (scene update, drone include, lint, host check).
   - Options, in increasing complexity:
     - MATLAB `backgroundPool` / `parfeval` (thread-based needs no toolbox; process-based needs the
       Parallel Computing Toolbox: ask before installing it);
     - Python worker processes for the camera stage and MJPEG;
     - start pbrt asynchronously from MATLAB and poll its exit.
   - Constraints:
     - frame N+1's scene must not overwrite files pbrt is reading for frame N: use two scene folders
       (A/B), or render from a copy;
     - `renderLocal`'s GPU gate must still run right before each pbrt launch.
4. **Only with the user's go-ahead:** pbrt's ~7.3 s fixed setup per frame. One pbrt process rendering
   many cameras from one scene load would remove most of it. That's a pbrt patch: new code in
   `src/pbrt/sim2real/`, a new patch in `renderer/pbrt-win/patches/`, and a renderer re-check. Write it up
   as a proposal with expected savings, and don't implement it unprompted.

## Done means

- A short report, `docs/pipelining.md`:
  - desktop baseline timings;
  - what was tried;
  - speed-up per frame and for a 61-frame sequence, with and without the drone;
  - memory and VRAM peaks;
  - the output-equality evidence;
  - what was rejected and why.
- The opt-in option, with a `help` text, a regression run, and a 3-5 frame equality test kept in `tests/`.
- `RESUME.md` and `docs/speedup-plan.md` updated. A one-paragraph summary for the user, in plain words.
