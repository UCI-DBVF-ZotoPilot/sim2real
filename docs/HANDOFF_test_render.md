# Handoff: helping a teammate do a first test render

This brief is for a Claude Code session (or a person) helping a DBVF teammate render with the twin on
their own machine. They use the same payload STEP and the same scene as the main setup, so **no
scene, camera or code changes are needed**: the work is setup, then choosing what to render.

Read [`../README.md`](../README.md) (quick start, safety rules) and [`../RESUME.md`](../RESUME.md)
(current state) first. Ask the teammate before anything that installs system software, changes
drivers, or uses a lot of disk.

## 1. Repos and layout

Three private repos in the UCI-DBVF-ZotoPilot org. Clone them **side by side, with these folder names**,
because scripts find each other by relative path (`../sim2real`, `../payload_vision`):

```powershell
mkdir dbvf_studies; cd dbvf_studies
git clone git@github.com:UCI-DBVF-ZotoPilot/sim2real.git sim2real
git clone git@github.com:UCI-DBVF-ZotoPilot/payload-vision.git payload_vision
git clone git@github.com:UCI-DBVF-ZotoPilot/tracking-tests.git tracking_tests
```

| repo | what it is |
|---|---|
| `sim2real` | the engine: scene writers, pbrt renderer patches, the camera model, scoring |
| `payload_vision` | the flight-side detector (rings, ID decode, tracker); only needed for scoring |
| `tracking_tests` | studies that use the renders: trajectories, sweep job lists, results |

Not in git, regenerated locally: `sim2real/work/` (scenes and renders), `tracking_tests/.../renders/`,
and the per-frame drone include folders (`renders/_drone_inc/...`, see option C).
Hard-coded `%USERPROFILE%\...` paths appear in some tracking_tests scripts, `jobs.csv` files and logs.
They are the author's machine: rewrite them to the teammate's paths when re-using a script. **Don't
edit the engine to fit them.**

## 2. Setup checklist

Do the steps in order. Each one ends in a check, so a problem shows up where it starts. Steps 1–2
are the core setup for a machine with no MATLAB yet.

1. **MATLAB R2026b** (the reference machine runs R2026b Update 3, 26.2.0.3476561).
   - **License and sign-in:** use the teammate's own MathWorks account, e.g. the UCI campus license. The
     person signs in themselves; Claude never handles the password.
   - **Installer:** the MathWorks installer for R2026b, from mathworks.com/downloads.
   - **Products to tick:**

     | product | why |
     |---|---|
     | MATLAB | required |
     | Image Processing Toolbox | required (ISETCam, sensor and warp stages) |
     | Signal Processing Toolbox | required (ISETCam) |
     | Statistics and Machine Learning Toolbox | required (ISETCam) |
     | Computer Vision Toolbox | required (distortion, calibration code) |
     | Navigation Toolbox, UAV Toolbox, ROS Toolbox | flagged by MATLAB's dependency scan of the render path (ISET3d), and installed on the reference machine. Not proven necessary, because the scan over-reports: it also flags Robotics System Toolbox, which the reference machine renders fine without. Tick them to match the reference unless disk or licence is an issue. |

     Nothing else is needed: no Simulink, Parallel Computing or Copilot.
   - **Check:** start MATLAB and run `ver`. The products above must be listed.
2. **ISETCam and ISET3d**, cloned from GitHub at the same commits as the reference machine. Use them
   unmodified: never edit these repos.
   ```powershell
   git clone https://github.com/ISET/isetcam.git;  git -C isetcam switch -c s2r 111564fa
   git clone https://github.com/ISET/iset3d.git;   git -C iset3d  switch -c s2r b26f005
   ```
   Put both on the MATLAB path at every start. Create `startup.m` in the folder that MATLAB's
   `userpath` prints (usually `Documents\MATLAB`), and adjust the two paths:
   ```matlab
   % startup.m - adds ISETCam and ISET3d to the path (skipping .git folders)
   for root = {'C:\path\to\isetcam', 'C:\path\to\iset3d'}
       p = strsplit(genpath(root{1}), pathsep);
       p = p(~contains(p, [filesep '.git']) & ~cellfun(@isempty, p));
       addpath(strjoin(p, pathsep));
   end
   clear p root
   ```
   - Docker is **not** needed: renders use the local `pbrt.exe` from step 4.
   - **Check:** restart MATLAB. `which ieInitSession` and `which piRead` must both resolve.
3. **Python 3.14** (the reference machine runs 3.14.7). MATLAB finds the venv inside `sim2real`.
   ```powershell
   py -m venv sim2real\.venv
   sim2real\.venv\Scripts\python -m pip install -e sim2real[mesh]
   sim2real\.venv\Scripts\python -m pip install -e payload_vision opencv-python==5.1.0.95   # scoring only
   ```
   - Get Python from python.org (64-bit), and tick "Add to PATH".
   - The second line is only needed to score renders (`eval_tod.py`, `s2r.eval.payload`). It pins OpenCV to
     the reference's version: OpenCV 5 changed a function's output shape that our code depends on.
4. **pbrt-v4, our NIR build.** The camera has no IR-cut filter, so the scene is 61 bands over 395–1005 nm.
   - **Follow [`../renderer/SETUP_WINDOWS_GPU.md`](../renderer/SETUP_WINDOWS_GPU.md) step by step.** It
     covers the NVIDIA driver and Windows GPU settings (leave TDR and scheduling at their defaults; put
     the monitor on the integrated GPU if possible), CUDA 12.9.0, OptiX SDK 8.0.0, the MSVC 14.44 toolset,
     GSL 2.8 through vcpkg, then cloning ISET's pbrt at db02147, `git am` of all **10** patches (the
     tree-hash check proves the source is identical; a fresh build was verified bit-identical to the
     reference renderer), then the 1-minute `tests/renderer_check` before any sweep, and `build_win_gpu_cu129_nir.cmd build_nir_k16 16`.
   - RTX 5090: same architecture (sm_120) as the reference RTX 5080, so the build flags are unchanged.
     Still check the driver against [`../renderer/COMPATIBILITY.md`](../renderer/COMPATIBILITY.md), and do
     a small render before any sweep.
   - No suitable NVIDIA GPU: renders still work on the CPU, either with the same build and
     `PBRT_DEVICE=cpu`, or through ISET's Docker path, but slowly. Use option A first, and keep spp low.
5. **Machine config:** copy `config/sim2real.local.example.json` to `config/sim2real.local.json` and
   point it at the built `pbrt.exe`, with `"bands": 61`.
6. **Environment for the K16 build:** these are what the main machine uses.
   ```powershell
   $env:PBRT_DEVICE = 'gpu'; $env:PBRT_MAX_SAMPLES = '327680'; $env:S2R_LINT_LAMBDA_PER_RAY = '16'
   ```
   For interactive renders, set these in a PowerShell window and start `matlab` from that same window, or
   use `setenv(...)` inside MATLAB before rendering. `run_sweep.ps1` sets them itself.
7. **Check the install:** in MATLAB, `cd sim2real; startup_sim2real`. It checks ISETCam, ISET3d, pbrt and
   Python, and prints `ok` for each. Optionally also run `.venv\Scripts\python tests\regression\run.py check`, about 2 min.

## 3. Safety rules (not optional)

GPU pbrt has wedged a driver before. `s2r.renderLocal` gates every launch on the scene lint, free host
RAM and commit charge, free VRAM, and no driver errors. If a gate refuses, read its `[host]`/`[lint]`
line and fix the cause (close apps, lower spp). **Never bypass a gate.**

- One render at a time. Don't run heavy work (big git operations, other GPU apps) beside a render: on
  2026-12-15 that alone made the host gate stop a sweep.
- **Never kill a running pbrt or its MATLAB parent.** To stop a sequence, create `sim2real\work\STOP_SWEEP`.
  It stops between frames.
- The GPU memory budget is the card's VRAM − 3 GiB. One grass frame at 128 spp uses about 3.5–3.9 GiB.

## 4. First renders: pick one

Times below are from the RTX 5080 laptop. Expect slower on smaller GPUs and much slower on the CPU.

**A. Smoke test: payload on grey ground** (seconds; fine on the CPU)
```powershell
cd sim2real; .venv\Scripts\python -m s2r.scene.payload_ground
```
```matlab
startup_sim2real
renderPayload('Preview', true)   % 640x400, 16 spp -> work/renders/payload_scene/preview/
```
Look at `1_scene_radiance.png` and `2_sensor_dn.png`. If these look right, the toolchain works.

**B. One frame on the course grass at a chosen time of day** (~20 s on GPU)

Make a one-row trajectory, e.g. `one.csv`:
```
frame,t_s,cam_dx_m,cam_dy_m,height_m,cam_yaw_deg
0,0,0,0,5,0
```
Get the sun for a competition hour. The venue is Harford Airport, MD, on the Fly-Off dates:
```powershell
.venv\Scripts\python -m s2r.scene.sun_schedule --times 13:00   # el 57.32, az 176.73, 103.6 klx (lux x1000; --out x.json gives illuminance_lux)
```
Run once with `'DryRun', true` to check the poses, then render:
```matlab
s2r.renderPayloadPoses('one.csv', fullfile(pwd,'work','renders','test_1300'), ...
    'Rings', '0.055:0.075,0.095:0.125,0.130:0.148@k7', 'Floor', '0.010:0.025', ...
    'Sun', [57.32 176.73 103569])
```
Output: `f0000/` holding `1_scene_radiance.png`, `2_sensor_dn.png`, `3_mjpeg.png` (what the B0332 sends),
and `pose.json`.

**C. Same frame with the drone's shadow** (placeholder X-quad; same speed)
```powershell
.venv\Scripts\python -m s2r.scene.drone check
.venv\Scripts\python -m s2r.scene.drone frames one.csv work\drone_inc\one
```
```matlab
s2r.renderPayloadPoses('one.csv', fullfile(pwd,'work','renders','test_1300_drone'), ...
    'Rings', '0.055:0.075,0.095:0.125,0.130:0.148@k7', 'Floor', '0.010:0.025', ...
    'Sun', [57.32 176.73 103569], 'Drone', fullfile(pwd,'work','drone_inc','one'))
```
Re-run `drone frames` whenever the trajectory changes. At straight-down poses, the drone's shadow
never falls on the payload in April. To see it on the payload, use option D.

**D. Reproduce the shadow-on-payload result** (5 frames, about 2 min)

The trajectory is `tracking_tests/frame_following/trajectories/time_of_day/shadow_on_payload/shadow_on_payload_1300.csv`:
hovers at 2/3/5/7/10 m, with the payload placed so the 13:00 shadow covers it.
1. Run `drone frames` on that CSV.
2. Render it twice with `'Sun', [57.323 176.728 103569]`, with and without `'Drone'`.
3. Compare the two. With the shadow, detection failed at 5 and 10 m.

**E. A short descent at one hour** (61 frames, about 20 min on GPU)

`tracking_tests/frame_following/trajectories/time_of_day/mounted_light_s1_every10.csv` is the realistic
mounted-camera descent, 10 m to 2 m, every 10th frame. Generate its drone includes, then render as in C.
The sun for every hour, 08:00–18:00, is in `trajectories/time_of_day/sun_2027-04-07_0800-1800.json`.
`tracking_tests/frame_following/time_of_day/run_sweep.ps1` + `jobs.csv` is the full 24-job sweep. Fix
its paths first.

## 5. What can be rendered (all without code changes)

| knob | how |
|---|---|
| **time of day** | `'Sun', [el az lux]` from `s2r.scene.sun_schedule` (any date/time at the venue) |
| **camera pose** | trajectory CSV: offset from the payload (`cam_dx_m`, `cam_dy_m`), `height_m`, heading `cam_yaw_deg`, optional `cam_roll_deg` / `cam_pitch_deg` (columns documented in `help s2r.renderPayloadPoses`) |
| **ready-made trajectories** | `tracking_tests/frame_following/trajectories/`: `descent.csv`, `hover.csv`, `descent_100fps.csv`, the noisy and mounted-camera descents and ascents (`*_light_s1`, `*_moderate_s1`), the time-of-day sets |
| **drone shadow** | `'Drone', <folder from s2r.scene.drone frames>`; a real airframe STEP via `assets/drone/README.md` and `'DroneModel'` |
| **payload rings / ID code** | `'Rings'` (the `@k5` / `@k7` / `@k9` ID codes), `'Floor'`, `'PayloadYaw'`, `'At'` |
| **quality** | `'Spp'` (128 default; 32 for quick looks), `'KeepExr', true` keeps the 61-band radiance (~150 MB/frame) |
| **other studies** | `experiments/`: `renderField` (course views), `payloadGrassSweep`, `nirAblation`, `payloadIdExtremes`. See `help <name>` |
| **scoring** | `python -m s2r.eval.payload <render folder>`; tracking_tests `time_of_day/eval_tod.py` for sequences (needs `payload_vision`) |

**Known limits:** the camera settings are placeholders until the B0332 bench calibration
(`docs/sensor/calibration_20261216/`). The sun spectrum and sky fraction are fixed at their midday values,
so early and late hours are approximate. The drone is a placeholder until the real CAD arrives.

## 6. Finishing the 2026-12-15 time-of-day sweep on this machine

After the sweep, the next task on this machine is CPU/GPU pipelining:
[`prompts/10-cpu-gpu-pipelining.md`](prompts/10-cpu-gpu-pipelining.md).

The laptop was stopped cleanly at 19:58 on 2026-12-15 with 752 of 1,120 frames done. Eight jobs are
left (368 frames): the worst-heading descents at 12:00-16:00 with the drone, and the no-drone comparisons
at 08:00, 13:00 and 18:00 (every 30th frame). The sweep script is portable. It resolves paths relative to
the repos and regenerates the drone include folders, which are byte-identical to the laptop's (checked).

1. Finish section 2 and do option A, then one frame of option C. This proves the build, the gates and
   the drone path on this GPU. Also run `tests\regression\run.py check --matlab` once.
2. Make sure `sim2real\work\STOP_SWEEP` does **not** exist.
3. Run it in the background, one sweep only:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File tracking_tests\frame_following\time_of_day\run_sweep.ps1 -Jobs tracking_tests\frame_following\time_of_day\jobs_remaining.csv
   ```
   - The first frame's log, in `frame_following\renders\tod\_logs\`, must show `--gpu` and `status 0`.
   - On the laptop's RTX 5080 a frame took about 20 s (14 s of it in pbrt). Expect it to be faster here.
   - To stop it: create `STOP_SWEEP`. Re-running the same command resumes where it stopped.
4. When it ends with `sweep loop ended`, send back the eight `frame_following\renders\tod\<job>` folders
   and `_logs` (zip). Their names are the `name` column of `jobs_remaining.csv`. Scoring and the report
   are done on the laptop, together with the 752 frames already there.

Same pbrt build, scene, seeds and camera model, so the frames are equivalent to the laptop's. Note in
the report that a different GPU rendered them: path-tracing noise differs run to run, with the same
statistics.
