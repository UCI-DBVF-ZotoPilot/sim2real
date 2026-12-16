# sim2real optimisation pass: index, analysis, plan (2026-12-08)

The user consented to this pass on 2026-12-08: optimise everything custom, architecture first, then
accuracy and performance hot spots, one change at a time, each tested. Major architectural changes
are weighed with the user before they're made.

## Status (2026-12-08): done

The layout in section 3 is in place (local git repo, no remote; one commit per step, regression goldens
G1-G6 checked after each):

| commit | step |
|---|---|
| `9965cdc` S1 | machine settings in `config/` (`s2r.config`) |
| `32a3f5c` S2 | inputs in `assets/` (STEP copied in, meshes, camera measurements, spectra) |
| `f5043a9` S3 | generated scenes in `work/scenes`, renders in `work/renders` |
| `fabc156` S4 | Python code is the `s2r` package (`pip install -e .`) |
| `183976c` S5a | MATLAB library in the `+s2r` package |
| `1c26fc6` S5b | studies as name-value functions in `experiments/`; `startup_sim2real` |
| `c18a631` S6a | one payload model for both scene writers; payload dimensions in `assets/payload/geometry.json` |
| `9ff5d58` C4 (was aae7580 before the 2026-12-15 history cleanup) | ring centre from the group's consistent core (centre error at 2 m 2.63 -> 0.08 px) |
| `40c171a` | `vision/` (payload_vision, from the OpenCV session) |
| `9dc9ef8`, `9624a13` | render profiling, faster safety gates, GPU budget = VRAM - 3 GiB |
| (this commit) | team docs: README, `docs/`, camera-calibration and performance pages |

Still open: C1-C3 and C5 (measurement and scoring gaps) and the pbrt overhead options in
`docs/performance.md`. M5 (version control) is resolved: a local git repo. The sections below are the analysis as written before the
work; their file names are the old ones.

**Safety net:** a full snapshot of the code and generated scenes (no renders, no venv) is at
`%USERPROFILE%\projects\sim2real_backups\sim2real_pre_refactor_20261208.tar`. sim2real is
untracked inside the dbvf-studies repo, so that tar is the only rollback until git is decided (M5).

## 1. Index (custom code: ~60 files, ~7,500 lines; `calibkit/` is its own package and is excluded)

| area | files | role |
|---|---|---|
| calibration | `calibration/{calibrate,make_charuco_board,make_tablet_board,screen_charuco}.py` | ChArUco intrinsics and distortion (done, 0.086 px RMS) |
| capture | `capture/{live_capture,probe_camera}.py` | UVC preview and capture; MJPEG table probe |
| optics | `optics/edge_sharpness.py` | blur vs distance fit |
| sensor measurement | `sensor/{ae_probe,analyze_dark,analyze_flat,fit_response,fit_tone_curve,ptc_capture,tone_probe}.py` | camera characterisation |
| camera model | `sensor/ov9281Sensor.m`, `scene/twinRender.m`, `scene/mjpeg_stage.py`, `scene/distortion_map.py`, `scene/readRadianceEXR.m`, `sensor/test_nir_chain.m` | the B0332 twin |
| render infrastructure | `scene/piRenderLocalWin.m`, `scene/lint_pbrt_gpu.py`, `scene/{gpu,host}_preflight.ps1`, `scene/lint_tests/*` | safe native-Windows pbrt runs |
| scene generation | `scene/write_field_scene.py` (839 lines), `scene/{sward,paint}.py`, `scene/write_pbrt_scene.py`, `scene/payload_into_field.py`, `scene/step_to_mesh.py`, `scene/sunSkySpectra.m` | field, turf, paint, payload |
| experiments (MATLAB drivers) | `scene/{render_field,render_payload,payload_sweep,payload_pose_sweep,payload_grass_sweep,payload_id_extremes,nir_ablation,docs_chess_test}.m`, `scene/{height_sweep,rerun_camera_stage,run_pending_renders}.ps1` | one script per study |
| evaluation | `scene/{evaluate_field,evaluate_payload,decode_id,decode_id2,pose_sheet,compare_nir,hole_visibility}.py`, `scene/field/compare_sun_g173.py` | scoring and sheets |
| look tests | `scene/{grass_patch_test,paint_view_test}.py` | CPU previews |
| docs | `README.md`, `DEVELOPMENT.md`, `RESUME.md`, `sensor/{VALIDATION,SPEC_AUDIT,PIPELINE_AUDIT}.md`, `prompts/*`, `renderer/COMPATIBILITY.md`, `scene/field/SOURCES.md` | |
| assets (inputs) | `scene/payload/*.ply` + `manifest.json` (from `Downloads\FullAssembly.STEP`, **outside the project**), `scene/field/astm_g173`, `camera_profile/`, `calibration/results`, `sensor/results`, `optics/results`, `scene/distortion/` | |
| generated | `scene/<field or payload scene>/` (~1 GB, 15 scene folders), `scene/renders/` (10 GB) | mixed in with the code |

## 2. Findings

### Architecture (the first priority)
- **A1. One flat `scene/` folder holds five layers:** scene generation, render infrastructure, camera
  model, experiment drivers and evaluation (35 files), plus 11 GB of generated data. A new team member
  can't tell entry points from helpers, or inputs from outputs.
- **A2. Configuration through environment variables:** 19 env vars drive the MATLAB scripts (`SPP`,
  `POSES`, `RINGS`, `FLOOR`, `GRASS_OUT`, `SUN`, `DRONE`, `SHADOW_POSES`, `LINEAR_DN`, `REUSE_EXR`, ...).
  They're invisible in MATLAB, untyped and undocumented except in comments. Name-value arguments on
  functions are the MATLAB idiom.
- **A3. Machine-specific absolute paths:** the pbrt.exe path is hard-coded in `piRenderLocalWin.m`, the
  STEP file is in `Downloads`, and the ISET repo locations are implicit. A teammate's machine breaks
  on first run.
- **A4. Duplicated domain knowledge:**
  - Payload materials and ring paint are written twice (`write_pbrt_scene.py`, `payload_into_field.py`).
  - The payload top height 0.405 m and lift are repeated in 4 files.
  - The camera-variant list is repeated in 2 files.
  - Light setup and the white-reference scale are repeated in 3 sweeps.
  - Pose generation is repeated in 2 sweeps.
- **A5. Superseded code still present:** `decode_id.py` (v1), and `payload_pose_sweep.m` (grey ground,
  pre-cap) alongside the grass sweep.
- **A6. No Python package:** each script recomputes paths from `__file__` and nothing imports
  anything else, which is why A4 happened.
- **A7. Tests:** `sensor/test_nir_chain.m` and the lint tests exist, but there's no regression check of
  the end-to-end outputs, so a refactor can silently change results.

### Accuracy (ranked)
- **C1. Known measurement gaps:** see `sensor/PIPELINE_AUDIT.md`. These are fixed by measurements, not
  code.
- **C2. Off-nadir centre bias (~2 px at 37°):** the scorer uses one truth height
  (`evaluate_payload.truth`) for bands at different heights on the cone. Parked by the user (near
  nadir only).
- **C3. `cnr` metric invalid off nadir:** same truth-mask cause.
- **C4. Detector reference ellipse:** the group admits payload+shadow blobs (fixed in `decode_id2` only,
  not in `evaluate_payload`'s centre, which averages every group member).
  **Done (S6b):** `s2r.eval.rings.core()` feeds both; centre error 2.63 -> 0.08 px at 2 m, no outcome changed.
- **C5. The hole-floor ring is rendered but never scored.**

### Performance
- **P1. ~62 s per grass pose:** pbrt is ~34 s. The other ~28 s is mostly re-reading and re-writing
  the 1.4 M-triangle field recipe every pose (`piRead`/`piWrite` with the Copy exporter, ~53 MB scene
  folder), plus the twin. Read once and change only the camera plus `payload_world.pbrt`; to be
  profiled first.
  **Measured 2026-12-08 (CPU, no render):** payload writer 0.2 s, `piRead` 0.2 s, `piWrite` 0.7 s,
  camera stage 9.0 s (61 bands). So the read/write hypothesis is wrong; the remaining ~18 s is inside
  `s2r.renderLocal` (preflights, pbrt start-up and scene upload). Profiling that needs a GPU render.
  **GPU profile 2026-12-08** (pose 1, h 10 m, 128 spp, PBRT_MAX_SAMPLES 524288 = 3 passes; 89 s total;
  `S2R_PBRT_PROFILE=1` gives pbrt's verbose log + kernel stats, `[timing]` lines are always on):

  | stage | s | notes |
  |---|---|---|
  | pbrt: rendering (kernels) | 38.8 | DiffuseTransmission (grass blades) 44%, closest-hit 33% |
  | pbrt: create film | 6.2 | 1344x840 x 61-band gbuffer film, CUDA managed memory (Windows) |
  | pbrt: instance acceleration (IAS for 50 blade definitions) | 9.7 | rebuilt every frame |
  | pbrt: film to output ("final weighted pixel values") | 6.7 | CPU over managed memory; EXR write 0.7 |
  | pbrt: CUDA/OptiX init, parse, exit | ~5 | parse 0.6 |
  | gates: lint / host / GPU check / VRAM sampler | 2.4 / 1.7 / 3.7 / 0.5 | host + GPU check now 0.4 + 1.3 |
  | camera stage (`s2r.twinRender` after pbrt) | 9.1 | ISETCam `oiCompute` (OTF per band) 5.1, warps 1.3, EXR read 1.0 |
  | writer + piRead + piWrite | ~1 | |

  So ~25 s per frame is pbrt's fixed overhead (film allocation and read-back, IAS build), all inside
  pbrt; ~5 s is ISETCam's optics. Neither is changeable without modifying pbrt or replacing an ISETCam
  stage: open decision. Also: with the current default queue cap (1048576) the lint estimates 8.5 GiB
  for this scene and the host-RAM gate needs 12.5 GiB free, so grass sweeps need PBRT_MAX_SAMPLES=524288
  on this machine (6.0 GiB est., 7.2 GiB measured peak).
- **P2. `twinRender` distortion warp:** `interp2` once per band (61 x 1 M px). A single precomputed
  sparse/bilinear operator or `griddedInterpolant` reuse should be several times faster. To be profiled.
  **Measured, not worth it:** the interp2 loop is 0.62 s per frame; a cached sparse operator applies in
  0.14 s (identical to 4e-16). Saves ~0.5 s of ~60 s per pose: left as is.
- **P3. White-reference render repeated per sweep invocation:** cache it per lighting.
  **Measured, not worth it:** 64x40 px on the CPU, 2.2 s including gates, once per sweep run.

## 3. Proposed architecture

```
sim2real/
  README.md                 team entry: what it is, install, first run, where things live
  startup_sim2real.m        MATLAB entry: adds paths, checks ISETCam/ISET3d/pbrt, prints next steps
  config/sim2real.json      machine paths (pbrt exe, ISET repos, work dir) + GPU budget; one place
  assets/                   versioned INPUTS, never generated:
    payload/                FullAssembly.STEP (copied in), meshes/*.ply, manifest.json, designs/*.json
    spectra/                G173, paints, plastics; camera/ (tone curve, dark FPN, QE, MJPEG table,
                            intrinsics, distortion map, blur fit)
  matlab/+s2r/              MATLAB package: twinRender, renderLocalWin, readRadianceEXR,
                            ov9281Sensor, sunSky, lightsFromMeta, payloadSweep(...name-value...),
                            cameraVariants(...)
  python/s2r/               Python package (pip install -e): scene/ (field, sward, paint, payload,
                            pbrt writer), camera/ (mjpeg, distortion), render/ (lint), eval/
                            (payload, field, id, sheets), sensor/, capture/, calibration/
  experiments/              thin, dated scripts that reproduce each study by calling the packages
  vision/                   OpenCV identification package (built by a separate session)
  tests/                    pytest + MATLAB unit tests + regression goldens
  docs/                     DEVELOPMENT, VALIDATION, PIPELINE_AUDIT, prompts, results write-ups
  work/                     generated scenes + renders (not versioned; path set in config)
```

### Major changes (the user decides each)
- **M1:** directory restructure plus the Python package (A1, A6). Large, mechanical; every path
  reference moves.
- **M2:** a MATLAB `+s2r` package, with name-value arguments replacing env vars (A2). This changes how
  every sweep is launched.
- **M3:** generated data moves to `work/` (10 GB of renders; move or point config at the current
  location).
- **M4:** `config/sim2real.json` for machine paths (A3).
- **M5:** version control for sim2real (strongly recommended before M1). Options: a local git repo
  with no remote, or tracking it in dbvf-studies, which needs your push approval.

### Minor changes (done one at a time, each regression-tested)
- One payload model module shared by both scene writers (A4).
- One constants source for payload geometry and paint designs (A4).
- One camera-variant list (A4).
- Archive `decode_id.py` (A5).
- Fix C4 in `evaluate_payload`.
- Score the floor ring (C5).
- Profile then fix P1, P2, P3.

## 4. Regression harness (built before any change)
- **G1:** `evaluate_payload.py` + `decode_id2.py` over fixed render folders; the JSON outputs are
  stored and compared field by field.
- **G2:** `twinRender` camera-only on a saved `radiance.exr` with a fixed RNG; `2_sensor_dn.png` must
  stay byte-identical (and `3_mjpeg.png`).
- **G3:** `payload_into_field.py` and `write_pbrt_scene.py` with fixed arguments; the written `.pbrt`
  text and texture hashes stay identical.
- **G4:** `lint_pbrt_gpu.py` on a fixed scene; same report.
- **G5:** one GPU render before and after P1. Monte Carlo, so compare the mean and RMS difference, not
  bytes.
