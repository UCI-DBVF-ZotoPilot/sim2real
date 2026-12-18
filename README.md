# sim2real: a digital twin of the DBVF landing camera

sim2real renders what the drone's downward camera (Arducam B0332: OV9281 mono global shutter,
**no IR-cut filter**) would see over the DBVF course and the payload, and scores it. The scene is
rendered spectrally over 395–1005 nm with pbrt-v4. The image then goes through a camera model built
from measurements of the real camera: lens distortion, blur, sensor noise and tone, and MJPEG.
Results are frames you can treat as if the real camera took them, for testing detection and
landing algorithms before flying.

Status, latest results and open items: [`RESUME.md`](RESUME.md).

## Quick start (Windows)

Prerequisites: MATLAB R2026b with [ISETCam](https://github.com/ISET/isetcam) and
[ISET3d](https://github.com/ISET/iset3d) on the path (their own install steps), Python 3.14, and a
pbrt-v4 build (ours: [`renderer/`](renderer/COMPATIBILITY.md); Docker works for CPU renders).

1. **Python environment** (from the folder above `sim2real`):
   ```powershell
   py -m venv sim2real\.venv
   sim2real\.venv\Scripts\python -m pip install -e sim2real[mesh]
   ```
2. **Machine settings:** copy `config/sim2real.local.example.json` to `config/sim2real.local.json` and list
   your pbrt executables (the NIR build first). This file is not versioned.
3. **Write a scene** (the payload on grey ground, camera 30 ft up; into `work/scenes/payload_scene/`):
   ```powershell
   cd sim2real
   .venv\Scripts\python -m s2r.scene.payload_ground
   ```
4. **Render it in MATLAB:**
   ```matlab
   cd <path>\sim2real
   startup_sim2real            % adds the paths, checks ISETCam, ISET3d, pbrt and Python
   renderPayload('Preview', true)   % quick look: 640x400, 16 spp, CPU -> work/renders/payload_scene/preview/
   renderPayload()                  % full frame: 1280x800, 32 spp     -> work/renders/payload_scene/
   ```
   Each render writes `1_scene_radiance.png` (the scene) and `2_sensor_dn.png` (the sensor output).
5. **Camera compression** (what the B0332 would send over USB):
   ```powershell
   .venv\Scripts\python -m s2r.camera.mjpeg work\renders\payload_scene\2_sensor_dn.png
   ```
   The sweeps do this for you; their `help` text gives the scoring commands
   (`python -m s2r.eval.payload work\renders\<study>`).

`help <function>` in MATLAB and `python -m s2r.<area>.<module> --help` document each piece.

## How it works

```
assets/ (STEP, camera measurements, spectra)
   │
   ▼  python -m s2r.scene.*          field (course, sward, paint), payload_ground, payload_field
work/scenes/<scene>/  (pbrt scene files)
   │
   ▼  MATLAB: ISET3d piRead → lights (s2r.sunSkyLights) → piWrite
   ▼          s2r.renderLocal        safety lint + RAM/GPU checks, then pbrt (GPU or CPU)
radiance.exr (61 bands)
   │
   ▼  s2r.twinRender                 distortion warp, lens blur, OV9281 sensor (ISETCam), then s2r.camera.mjpeg
work/renders/<study>/<view>/  1_scene_radiance.png, 2_sensor_dn.png, 3_mjpeg.png
   │
   ▼  python -m s2r.eval.*           field geometry, payload rings, ID decode, NIR ablation
summary.md, *_eval.json, overlays
```

The flight-side detector is its own repo, `../payload_vision`: ring detection, k5/k7/k9 ID
decoding and an ROI tracker. Studies that use these renders, with their results, live in
`../tracking_tests`, so results stay out of the engine repo. That includes the detector
evaluation and the frame-following tests.

## Studies (`experiments/`)

Each study is a MATLAB function with name-value arguments; `help <name>` lists them.

| function | what it does |
|---|---|
| `renderField` | course frames from mission viewpoints (`Field`, `Views`, `Spp`, `ReuseExr` to redo only the camera) |
| `nirAblation` | the same frames with 700–1000 nm removed: how much the NIR matters (camera only) |
| `renderPayload` | payload on grey ground at 30 ft |
| `payloadGrassSweep` | payload on the course grass, camera at 2–10 m and across the frame; ring/ID designs, sun, drone shadow |
| `payloadIdExtremes` | camera-setting extremes (AE, gain, gamma) on ID-coded renders (camera only) |
| `payloadSweep` | camera-setting tolerance on grey ground (camera only) |
| `payloadPoseSweep` | grey-ground pose sweep (superseded by `payloadGrassSweep`) |

For camera *sequences* (a descent, a hover), the engine function `s2r.renderPayloadPoses(trajectory.csv, outDir, ...)`
renders the payload on grass along a trajectory, one frame at a time through the safety gates; the studies
that use it live in `../tracking_tests`.

Long runs: `experiments/run_pending_renders.ps1` (render queue with a GPU smoke test first),
`rerun_camera_stage.ps1` (camera model only, after a camera-model change), `height_sweep.ps1`.
Create `work/STOP_SWEEP` to stop a sweep cleanly between renders.

## Layout

| folder | contents |
|---|---|
| `assets/` | versioned inputs: payload STEP and meshes, camera measurements, spectra, targets ([index](assets/README.md)) |
| `config/` | `sim2real.json` (shared) + `sim2real.local.json` (your machine: pbrt paths) |
| `matlab/+s2r/` | MATLAB package: `twinRender`, `renderLocal`, `ov9281Sensor`, `readRadianceEXR`, `sunSkyLights`, `whiteReferenceScale`, `paths`, `config`, ... |
| `experiments/` | one function per study, plus the PowerShell queues |
| `python/s2r/` | Python package: `scene/`, `render/` (lint), `camera/` (MJPEG, distortion), `eval/`, `measure/` (camera measurement tools) |
| `calibkit/` | camera calibration utility |
| `renderer/` | our pbrt-v4 Windows build: patches, build script, toolchain compatibility |
| `setup/` | machine setup: `windows/setup_workstation.ps1` installs and checks the whole pinned toolchain (how: [`docs/CLAUDE_PROJECT.md`](docs/CLAUDE_PROJECT.md)) |
| `tests/` | `regression/` (goldens), `lint/` (GPU-safety cases), `matlab/` |
| `docs/` | write-ups (see below) |
| `work/` | generated scenes and renders (not versioned, ~10 GB) |

## Safety rules for renders

GPU renders on this laptop have wedged the driver before (2026-12-06), so `s2r.renderLocal` refuses to
start unless every check passes:
- a lint of the exact scene file (allowlisted pbrt features only, known crashers, memory and time budgets);
- free host RAM;
- no other pbrt, nvidia-smi answering, no driver errors since boot, enough free VRAM.

The GPU memory budget is the card's VRAM − 3 GiB. There is deliberately no timeout and no kill:
never terminate a running GPU pbrt. Renders run one at a time. Details: [`docs/performance.md`](docs/performance.md)
(memory limits) and [`renderer/COMPATIBILITY.md`](renderer/COMPATIBILITY.md).

## Tests

```powershell
.venv\Scripts\python tests\regression\run.py check            # G1, G3-G6, ~2 min
.venv\Scripts\python tests\regression\run.py check --matlab   # + G2: the camera model in MATLAB
```

The goldens freeze the scene writers' output, the lint, the field and payload scoring, and the camera
model on fixed inputs. Rerun them after any change. Re-record (`record`) only when a change of output is
intended and has been checked.

## Docs

| file | about |
|---|---|
| [`RESUME.md`](RESUME.md) | current state, results so far, next steps |
| [`docs/CLAUDE_PROJECT.md`](docs/CLAUDE_PROJECT.md) | instructions for the Claude project; Task 1 sets up a Windows GPU machine with `setup/` |
| [`docs/HANDOFF_test_render.md`](docs/HANDOFF_test_render.md) | setting up on another machine and first test renders (options, what can be rendered) |
| [`docs/camera-calibration.md`](docs/camera-calibration.md) | measuring the real camera (lens, sharpness, noise, MJPEG) |
| [`docs/sensor/VALIDATION.md`](docs/sensor/VALIDATION.md) | the camera model, parameter by parameter: measured vs assumed |
| [`docs/sensor/PIPELINE_AUDIT.md`](docs/sensor/PIPELINE_AUDIT.md) | known gaps in the full pipeline, ranked |
| [`docs/performance.md`](docs/performance.md) | render time breakdown, overhead causes, memory limits |
| [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) | how the twin got here, including dead ends (pre-refactor names) |
| [`docs/REFACTOR_PLAN.md`](docs/REFACTOR_PLAN.md) | the 2026-12-08 restructuring: findings and what was done |
| [`docs/field_sources.md`](docs/field_sources.md) | sources for the course layout and paint |
| [`docs/prompts/`](docs/prompts/) | the task briefs behind each study |
