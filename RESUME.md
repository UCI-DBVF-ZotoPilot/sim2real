# sim2real: current state (2026-12-15)

**To resume:** read `CLAUDE.md` (rules, map of the three repos), then this section. Older sections further
down are history from 2026-12-06..08: paths there predate the refactor (read `renders/...` as `work/renders/...`).

## Production state (2026-12-21)

- **Renderer:** patches 0001-0044 (tree `994e2fa`), `build_nir_k16` (previous exe `build_nir_k16_p0013`), opt-in
  `build_nir_k8`. Bit-identical to 0013 at the defaults; vs the 61-band reference DN RMS 0.4141 (unchanged).
- **Camera stage:** the matlab-speed pass (background steps, one MATLAB session for several jobs:
  `s2r.renderJobs`), the launch gate that reserves measured host memory, 8-wavelength opt-in.
- **Field:** `work/scenes/paint_base` regenerated with `--blade-slabs 3 5` (exact blade cut, G-1a; same
  surface, -4% job time). Its 61-wavelength oracle differs from the kept `ref61` by 0.37-0.46 DN rms per frame.
- **Accuracy check (oracle), standard since 2026-12-21 (Samyak):** the cut-field 61-wavelength references
  `ref61_g1a_1300`, `_0800`, `_1800` (traj3, 3 frames, 128 spp, `build_nir_s2r`, scene `payload_grass_g1a_sq`;
  desktop folder `_seq/e2e`, not versioned). Production K16, 4 in flight: 0.4141 / 0.5053 / 0.4731 DN rms, means
  within 0.001 DN (re-run 2026-12-21: 0.4141 at 13:00). The old `ref61` (uncut field) is kept for comparison.
- **Detector:** payload_vision's opt-in `partial_arcs` finds the payload at low sun (tracking_tests
  time_of_day report: low sun 4-10 m 4 -> 157 of 196 frames, 0 wrong IDs).
- **Sweeps:** `tracking_tests/frame_following/time_of_day/run_sweep_session.ps1` (3 workers, sun-only light
  sampling at 64 spp, uncompressed EXRs, 16 wavelengths, 4 samples in flight; `-Mode classic`, `-K 8`).
  Details: `renderer/COMPATIBILITY.md`, `docs/performance.md`.

## Now (2026-12-15)

**Repos.** Three sibling repos under `dbvf_studies/`:
- `sim2real` is the engine;
- `payload_vision` is the flight detector;
- `tracking_tests` holds studies and results.

All three are private in the UCI-DBVF-ZotoPilot GitHub org (remote `dbvf`). History was cleaned on
2026-12-15: no-reply author email, and the 2026-12-06 calibration captures were removed. The pbrt tree
stays local; its source is `renderer/pbrt-win/patches/`.

**Renderer.** `build_nir_k16/pbrt.exe`: ISET pbrt-v4 db02147 + 10 patches (tree 6a0d5da).
- **Spectral sampling:** 61 film bands at 395–1005 nm; each ray carries 16 wavelengths (patch 0008).
- **Verified 2026-12-15:** a fresh build from the patches is bit-identical to the production build. The
  production build was rebuilt with patch 0010, the null-terminated OptiX PTX fix.
- **Per frame** (RTX 5080 Laptop, grass, 128 spp): about 20 s wall, of which pbrt is 13–14.6 s; 3.5 GiB VRAM.
- **New machine:** `renderer/SETUP_WINDOWS_GPU.md`, then `tests/renderer_check/check_renderer.m`.
- **Open:** a rare run-to-run sampling difference, about 1% per pixel, mean unchanged
  (`renderer/COMPATIBILITY.md`).

**Speed-ups since 2026-12-08** (`docs/speedup-plan.md`, `docs/performance.md`; accuracy checked in
`tracking_tests/.../validation_07/report.md`: as accurate as the original, 2.5× faster):
- 16 wavelengths per ray;
- lint reused within sequences;
- mono camera stage;
- keyframes + depth reprojection (`'KeyEvery'`; not with `'Drone'`);
- 2× supersampled keyframes.
- concurrent renders, 2026-12-17: `run_sweep.ps1 -Workers 3` renders whole jobs side by side through a VRAM-total launch gate. 2.1× on the drone sweep, outputs bit-identical to serial (`docs/pipelining.md`).
- one pbrt process per sequence, 2026-12-18 (renderer patch 0011, world-space rendering): 4.8 s/frame with 1 worker, vs 7.7. Every frame equals its per-frame render bit for bit, and the radiance stays within noise of the 61-wavelength reference (`docs/pipelining.md`).
- EXR written on a host thread and reproducible mix materials, 2026-12-18 (renderer patches 0012-0013): 3.40 s/frame with 1 worker, vs 4.54. Repeat renders are now bit-identical; accuracy vs the 61-wavelength reference unchanged (`renderer/COMPATIBILITY.md`).

The optics stage no longer magnifies the image by 0.3% (fixed 2026-12-14).

**Sequences.** `s2r.renderPayloadPoses(trajectory.csv, outDir, ...)`:
- camera roll and pitch columns, `'DryRun'`, `'Sun', [el az lux]`, `'Drone', folder`;
- one frame at a time through every gate; resumable; stop with `work/STOP_SWEEP`.

**Time of day + drone shadow (2026-12-15):**
- `python -m s2r.scene.sun_schedule` gives the venue's sun for any local time (Fly-Off 2027-04-06..09).
- `python -m s2r.scene.drone frames` writes per-frame airframe includes: the placeholder X-quad
  (`assets/drone/placeholder.json`) or a real CAD airframe (STEP workflow in `assets/drone/README.md`).
- **Finding:** in April the drone's shadow can't reach the payload in a nadir descent (sun ≤ 57.3°). When
  it does reach the payload (payload ≥ 33° off-centre), detection fails at 5–10 m.
- **Sweep, 08:00–18:00 hourly:** 752 of 1,120 frames rendered on the laptop. The other 8 jobs
  (`tracking_tests/frame_following/time_of_day/jobs_remaining.csv`) run on the desktop
  (`docs/HANDOFF_test_render.md` section 6). Scoring and the report come after
  (`tracking_tests/.../time_of_day/eval_tod.py`).

**Camera.** Settings are still placeholders.
- The B0332 bench session (2026-12-16): `docs/sensor/calibration_20261216/` (shopping list, protocol,
  results template) and tools in `python/s2r/measure/`.
- **Flagged:** the shortest exposure may be 0.10–0.12 ms, not the twin's ~0.05 ms in full sun; the twin may
  count the pixel's blur twice (0.52 vs 0.43 px).

**Next, in order:**
1. Desktop setup, then finish the time-of-day sweep.
2. Score the sweep and write `tracking_tests/.../results/time_of_day/report.md`.
3. **CPU/GPU pipelining:** `docs/prompts/10-cpu-gpu-pipelining.md`, on the desktop.
4. Dual-conic test (the user's next detector idea).
5. Put the calibration results into the twin.
6. The real drone CAD; mitigate the shadow-on-payload miss.
7. Make the sun spectrum and sky fraction vary with elevation (fixed at midday values now).

## History (2026-12-06..08)


**Layout since the 2026-12-08 refactor** (plan in `docs/REFACTOR_PLAN.md`):
inputs in `assets/` (see `assets/README.md`), machine paths in `config/`, generated scenes in
`work/scenes/`, renders in `work/renders/`, graceful sweep stop file `work/STOP_SWEEP`. Older notes
below say `renders/...` and `scene/<scene>`: read those as `work/renders/...` and `work/scenes/<scene>`.
Old script names map to: `scene/render_field.m` → `renderField`, `render_payload.m` → `renderPayload`,
`payload_*_sweep.m` → `payload*Sweep`, `payload_id_extremes.m` → `payloadIdExtremes`, `nir_ablation.m` →
`nirAblation` (all in `experiments/`, name-value arguments); `twinRender.m` → `s2r.twinRender`,
`piRenderLocalWin.m` → `s2r.renderLocal`; `scene/*.py` → `python -m s2r.<area>.<module>` (README.md).
Start MATLAB with `startup_sim2real`. Render speed and overhead: `docs/performance.md`. GPU memory budget:
card VRAM − 3 GiB (2026-12-08).

## What works
- **Camera measurements:**
  - Lens: `assets/camera/calibration/combined/intrinsics.json`, RMS 0.086 px.
  - Sharpness: `assets/camera/optics/edge_sharpness/`, σ 0.43 px in focus.
  - MJPEG tables: `assets/camera/mjpeg/b0332_probe.json`.
  - Dark frames: `%TEMP%\sim2real\captures\20261206_042122_ptc_dark`.
- **Renderer:** native Windows pbrt-v4 (ISET fork + MSVC fix), GPU and CPU:
  - exe: `%USERPROFILE%\projects\pbrt-v4-cu129\build\pbrt.exe`
  - patch and build script: `renderer/pbrt-win/`
  - `scene/piRenderLocalWin.m` picks the GPU at >= 80 spp, else the CPU.
  - Known GPU limits of this build: pbrt's spectrum `mix` *texture* crashes (illegal memory access),
    and mix-material amounts must be image/constant textures. Use mix materials with image maps.
- **Twin chain:** `scene/twinRender.m`: overscan render → calibrated distortion → defocus blur at
  the subject distance → OV9281 sensor (median at 60% of full well). Then `s2r.camera.mjpeg`.
- **Payload scene:** `s2r.scene.payload_ground` + `scene/render_payload.m` (30 ft, black payload).
  Sweep: `scene/height_sweep.ps1`.
- **DBVF course scene (new):**
  - `s2r.scene.field [--paint white|fluor_orange]` writes the RFP v2 course: grass with
    spectral turf mixes, painted rings and zone outlines, and the sun for April 7 2027 at the venue.
  - `scene/render_field.m` (ISET3d Copy exporter, absolute illuminance from a white reference)
    renders 9 mission views.
  - `s2r.eval.field` projects the true geometry and scores contrast and ring detection.
  - Sources and assumptions: `scene/field/SOURCES.md`.

## Open items
- **Course facts:** paint colour and line style are unknown (no past photo shows them). Ask
  FLY@vtol.org or a returning team. D's width is inferred.
- **Captures:** flat frames (`python -m s2r.measure.ptc_capture flat`: full well, QE, falloff) and a
  far-edge shot at 5-10 m (PSF at 30 ft). Covered in full by prompt 02.
- **Grass:** the default is blade geometry. About 12k blades/m² of diffuse-transmission leaves
  are instanced as 0.25 m tiles over the course (sward model: `s2r.scene.sward`). Dryness comes
  from a world-space map and mower lanes from blade lean. `--grass flat` gives the old textured
  plane.
- **Spray paint (`s2r.scene.paint`).** Paint coats whatever stands on the mark, with probability
  A(x, y)·Q(z):
  - A is a simulated can or striper deposition map at 1 cm.
  - Q is the spray exposure, ray-cast through each tile kind.
  - Ageing, regrowth and mowing after painting are modelled.
  - Paint state is randomised with `--randomize` (`FIELD["paint"]`).
  - The CPU look test is `s2r.scene.preview_paint SCENE --render`.
  - Basis and approximations: `scene/field/SOURCES.md`.
  - The `weeds_on_marks` stopgap is removed.
- **GPU image maps:** always write them with `save_map` (sRGB-encoded, default encoding). The
  GPU ignores `"encoding"`, and the lint rejects it. Renders from before 2026-12-06 evening have
  biased dry/soil/speckle amounts, so re-render before trusting them.
- **Unpredictable field (from the user's April venue photos):** the tile types are full, sparse,
  tall (unmown, 12-35 cm), mustard (flowering wild-mustard stems 25-50 cm with yellow racemes) and
  dandelion. Each tile type is drawn from patch-probability maps, and orange pool noodles can be
  added as distractors. Defaults are in `FIELD`. `--randomize --seed N` draws the field state
  (dry, mustard, tall and dandelion amounts and scales, noodles). `--field-json` overrides it. The
  state goes into `scene_meta.json` and the evaluator's summary.
- **First results** (`renders/field_scene*/summary.md`):
  - All rings were detected, white and orange alike. Error was 0.4-6.5 cm from overhead.
  - The 20° tilt view gave 8-24 cm: Hough fits circles to ellipses.
  - Paint clips at camera AE (50-70% of stripe pixels at 255).
  - Tan patches are the hard case: H at 50 ft over a dry patch had CNR 0.9.
- **Realism next:** overcast/windy lighting variant, optional letters or cones.
- **Hardware:** the B0332's F/S/G pins: F = frame sync in, S = strobe out (likely), G = ground.
  Check the logic voltage before wiring the ESP32.

## NIR (395-1005 nm): done 2026-12-06
The B0332 has no IR-cut filter and grass is NIR-bright, so the whole chain runs to 1005 nm.
- **Renderer:** the fork is built with `PBRT_NIR_1000`
  (`pbrt-v4-cu129/build_win_gpu_cu129_nir.cmd` → `build_nir/pbrt.exe`, which `s2r.renderLocal`
  prefers; `PBRT_EXE=...\build\pbrt.exe` gives visible-only). Since 2026-12-08 the config lists
  `build_nir_s2r/pbrt.exe` first: a clean build of the tree's local branch `sim2real` (device-memory film
  + register cap 255; patch series in `renderer/pbrt-win/patches/`, how to rebuild in
  `renderer/pbrt-win/README.md`). pbrt is 65 s → 40 s per grass pose, matching within noise; details in
  `docs/performance.md`. The changes are in `spectrum.h`
  (range and count, 61 bands) and `film.h`/`film.cpp` (gbuffer bands no longer fixed at 31). CPU
  mode never initialises CUDA, so CPU renders work even if the GPU is unavailable.
- **ISET workarounds** (the ISET repos are untouched):
  - `scene/readRadianceEXR.m` reads 31 or 61 bands. `piEXR2ISET` hard-codes 400:10:700, and
    `piSceneCreate` re-interpolates the wavelength after the photons are set.
  - `sensor/ov9281Sensor.m` sets the colour and IR filters to 1. `sensorSet('wave')` zeroed them
    above 700 nm, so the sensor silently ignored the NIR. QE runs to 1000 nm and the default range
    is 400:10:1000.
- **Spectra:**
  - Every field material reaches 1005 nm: grass, leaves, thatch, soil, gravel, paints, petals,
    noodle, and the white reference. `spd()` holds each curve flat down to 395.
  - Payload materials are flat spectra, no longer rgb.
  - Sun and sky come from `scene/sunSkySpectra.m`, shared by both scenes: the sun has the
    760/940 nm absorption bands; the sky is the sun times a Rayleigh/aerosol falloff (the old
    9000 K blackbody sky had ~3.4x too much NIR).
- **Checks:**
  - `sensor/test_nir_chain.m` passes (CPU only): 850/940 nm light is seen; 31 vs 61 bands agree
    over 400-700 nm; sky/sun ratios; ISET3d writes the spectral materials and lights unchanged.
  - Payload regression on the NIR build (CPU, 32 spp): AE DN 137, exposure 0.121 ms (0.163 ms
    visible-only).
- **Verdict: NIR is needed for accuracy.** `scene/nir_ablation.m` cuts each 61-band render to
  400-700 nm, which is identical to a visible-only render of the same light paths. On H_30ft
  (old sky):
  - 72% of the signal is above 700 nm, and the AE exposure is 3.8x shorter (0.225 vs 0.848 ms).
  - Paint/grass DN is 184/147 with NIR and 241/178 visible-only.
  - Tan patches flatten against green turf.

## Render queue: DONE 2026-12-06 21:55 (5 fields x 4 views, NIR, new sky)
- **GPU memory:** every full render peaked at 6.32 GiB against the lint's 5.79 GiB estimate
  (1.09x). Zero driver errors.
- **Results:** `renders/<field>/nir_vs_vis.md`. Every ring was found with NIR. NIR is 64-79% of
  the signal, and the AE exposure is 3-5x shorter. Ring CNR is mostly higher with NIR. The thin
  zone lines at 50 ft are the exception: lower with NIR, because grass is NIR-bright.
- **Camera-model changes** never need a re-render: `scene/rerun_camera_stage.ps1` (REUSE_EXR).
- **Camera vs listing/datasheets:** `docs/sensor/SPEC_AUDIT.md`. The listing's OV2311 line and its
  75° HFOV are wrong; our calibration says 69.96°. The QE curve is unpublished, so ours is still
  approximate. The blur is now diffraction-scaled per band.

## Render queue (resumable): how to re-run it
```
powershell -ExecutionPolicy Bypass -File %USERPROFILE%\projects\dbvf_studies\sim2real\scene\run_pending_renders.ps1
```
- **Fields:** `field_nir_base` and `field_rand1..4`. The scenes are already written; `rand2` and
  `rand4` use fluorescent orange paint.
- **Views:** H_30ft, ABC_30ft, S_overview_50ft and D_approach_tilt20, all NIR, about 2.3 GPU-min
  per view.
- **Steps per field:** the visible-only ablation, then `s2r.eval.field`, then
  `s2r.eval.compare_nir` → `renders/<field>/nir_vs_vis.md`.
- **Resuming:** the script vets the System log and `nvidia-smi` first. Finished views are skipped
  (`SKIPDONE`), and each view keeps its `radiance.exr`, so the camera model can be re-run without
  re-rendering.
- **After the queue:** run the prompts below.
- **Smoke test first:** the runner renders one GPU view at 16 spp and checks the measured VRAM
  against the lint estimate before any full-size render.

## GPU safety (read before any GPU work)
- **The toolchain matrix** is in `renderer/COMPATIBILITY.md`. Every pair is documented except
  OptiX 8.0 on Blackwell, which is field-proven for our features.
- **Every render goes through `piRenderLocalWin.m`:**
  1. `s2r.render.lint` checks the exact written scene: only features proven on this build;
     known crashers such as the spectrum `mix` texture; spectra covering 395-1005 nm; a memory and
     time budget.
  1b. `host_preflight.ps1` (CPU and GPU) refuses unless physical RAM and commit charge both
     cover the lint estimate + 4 GiB (added after host RAM hit 99% on 2026-12-06).
  2. `gpu_preflight.ps1` checks that no other pbrt is running, that `nvidia-smi` answers within
     15 s, and that no driver, WHEA or Kernel-Power errors have been logged since boot.
  3. `PBRT_MAX_SAMPLES=524288` caps the queues; our pbrt patch prints the passes and slots.
  4. Peak VRAM is logged to `renders/vram_log.csv`.
- **Memory:** pbrt's wavefront queues take ~225 B per spectral band per slot (calibrated). At
  61 bands and pbrt's default 1M slots that is ~14 GB, so the cap is mandatory.
- **Never terminate a GPU pbrt.** There is no timeout or kill path; frames are kept short by the
  lint time budget. On 2026-12-06 a kill, after eight Xid 13 faults from re-running a known
  crasher, left an unkillable pbrt and a hung `nvidia-smi` for about 40 min.
- **A new feature** (shape, material, texture, light) must render correctly in a tiny scene
  first. Then add it to `VERIFIED` in the lint, with the evidence.

## Painted fields: results (2026-12-07, NIR, 4 views each, `renders/paint_*/summary.md`)
| field | paint | rings found (of 8) | ring CNR | paint clipped | before (same seed) |
|---|---|---|---|---|---|
| paint_base (seed 7) | white can | 8 | 1.6-5.8 | 1-7% | field_nir_base: 8/8, CNR 3.6-7.9, 30-45% clipped |
| paint_s12 | white can | 4 | 2.3-6.7 | 0-2% | sward_s12: 4/4 (2 views only) |
| paint_s15 | white striper, 8 days regrowth, mustard | 6 | 0.1-3.2 | 0-9% | sward_s15: 0/4, CNR 0 (paint buried) |
| paint_s21 | white can | 7 | 2.1-4.9 | 0-5% | sward_s21: 0/4, CNR ~0.2 (paint buried) |
| paint_rand2o (seed 2) | orange striper | 8 | 0.9-3.2 | 0-3% | field_rand2: 8/8, CNR 2.5-9.1 |

Reading:
- **Buried paint fixed.** The old sheet vanished under taller growth (s15, s21). Paint now coats
  the tufts, and those marks show again.
- **Opaque sheet was too easy.** Paint is no longer a solid, AE-clipping band: grass shows
  through the spray, so contrast is lower. Earlier detection numbers were optimistic.
- **New hard cases.** These should become test cases:
  - flowering mustard is as bright as paint in NIR (s15, ring C);
  - tall tufts break a ring into fragments (s12 rings A, C and H are plainly visible, but the
    stand-in Hough in `s2r.eval.field`, so far only exercised on saturated paint, misses them);
  - fluorescent orange is close to grass in NIR mono (rand2o CNR ~1-3).
- **Not a paint-only comparison.** The old fields also carried the GPU texture-encoding bias in
  the dry, soil and speckle maps, and the tile layout differs. Compare in distribution, not
  pixel by pixel.

## Next tasks (in order, after the render queue)
1. `docs/prompts/01-field-realism-grass-and-spray-paint.md`: DONE. Sward (Part A) and spray paint
   (Part B). Painted fields: `scene/paint_base`, `paint_s12/s15/s21` and `paint_rand2o`; results
   in `renders/paint_*`.
2. `docs/prompts/02-isetcam-camera-model-validation.md`: audit and measure every mock in the camera
   model, and validate against real frames.
   IN PROGRESS (2026-12-07); status per parameter in `docs/sensor/VALIDATION.md`.
   - Done: code audit (fill-factor and quantizer bugs fixed), dark FPN in the twin, ASTM G173 sun,
     tone curve + approximate gain law (§4).
   - Tone curve is in `twinRender.m` (`toneCurve`, default on; `LINEAR_DN=1` in render_field for
     the old linear output). paint_base re-rendered with the G173 sun: sun change negligible, tone
     curve drops stand-in Hough to 1/8 (VALIDATION §4). Other painted fields NOT re-rendered yet.
   - Camera AE MEASURED indoors (VALIDATION §5): power mean (p 2.5) of output DN ≈ 126; now the
     twin's default AE. paint_base with it: grass ~124, paint 134-153 DN, stand-in Hough 0/8.
   - PAYLOAD RINGS (user 2026-12-07: stage-1 localisation = concentric white rings PAINTED on the
     black payload's top cone; field rings are secondary). `s2r.scene.payload_ground --rings` (default
     white bands 5.5-7.5 and 9.5-12.5 cm plan-view radius; world block now Included so ISET3d's
     Copy exporter keeps it), `render_payload.m` (Copy exporter, PAYLOAD_SCENE env),
     `payload_sweep.m` (camera-only sweep: AE 50-240, gain x4-x30, GAMMA 72/500, linear),
     `s2r.eval.payload` (prior-free adaptive-threshold concentric-ellipse detector).
     30 ft nadir: rings found in 14/14 variants, centre error 0.02-0.42 px (<= 0.4 cm); the
     ringless control gives 0/14 (locks onto payload+shadow, ~9 cm off). Over-exposure merges the
     two bands into one annulus (ring count would not survive as an ID at 30 ft).
     Results: renders/payload_sweep(_norings)/summary.md, sheet.png.
   - POSES ON GRASS (2026-12-07, `payload_grass_sweep.m`, 11:00 EDT paint_base sun, 64 spp GPU):
     heights capped at 10 m (user): 10, 9.1, 7, 5, 3, 2 m x 11 payload positions incl. 5 at the
     frame edge/corner (up to 37 deg off nadir). Plain rings: 66/66 found; centre error 0.1 cm at
     nadir rising to ~2 px at 37 deg (2.1 cm at 10 m, 0.4 cm at 2 m): looks systematic (oblique
     perspective / parallax), likely correctable, not yet checked. Sheets
     renders/payload_grass/sheet_h*.png. The `cnr` column goes ~0 or negative off nadir; the renders
     show clear rings, so it's probably the band-sampling truth mask misplacing off nadir (unchecked).
     Grey-ground poses (renders/payload_pose, 34 done) predate the cap.
   - HOLE (`s2r.eval.hole_visibility`, ray-cast of the STEP meshes): the throat shows the casing top,
     a flat disk r 4.4 cm, 7.4 cm below the lip (user: solid, paintable). A floor ring of radius r
     stays fully visible while 7.4 cm x tan(off-nadir) < 4.4 cm - r (r 2.5 cm: to ~15 deg).
   - IDENTITY (prompt 03; user: 3 payloads, no yaw, stencil). `s2r.scene.payload_field --rings
     "r0:r1@kN"` paints N white sectors, `--floor` paints the hole floor; sweep env RINGS / FLOOR /
     GRASS_OUT. `decode_id.py` = angular FFT around the detected centre, score = power fraction x
     peak sharpness. Null set (66 plain-ring renders): max score 0.12, nearly always reads "k=3"
     (shadow/grass leak into low harmonics) -> k=3 is a risky ID. k=7 at 10 m: layout A (code on
     the flat rim 13-14.8 cm) 0.94 nadir / 0.02 corner (unreadable); layout B (code on the outer
     band 9.5-12.5, solid rim ring) 0.87 / 0.63, localisation unchanged (0.4 / 2.2 cm).
     renders/payload_id_A7, payload_id_B7, id_k7_compare.png. Floor rings rendered but not yet
     evaluated (close range).
   - User 2026-12-07: accuracy only matters near straight down (RTK gets the drone overhead).
   - `s2r.eval.decode_id` (v2: unwrap on the detected ellipse incl. orientation, now saved by
     s2r.eval.payload as `ang`; per-row normalisation; coherent sum across radius + peak test).
     Null max per k: k=3 1.79, k=5 0.78, k=7 0.15. k=7 codes: A 9.6 / 8.6 (corner now readable),
     B 9.9 / 3.1. Radius ratios of detected ring edges repeat to +-0.001-0.013 near nadir (but which
     edges are found changes with height), so a ring-radius-ratio ID is a viable alternative.
   - ID SWEEP DONE (2026-12-07; user picked k = 5/7/9, layout A = code on the rim 13-14.8 cm, both
     localisation bands solid, floor ring 1-2.5 cm + dot 0.5 cm): 18 near-nadir poses each (heights
     10/9.1/7/5/3/2 m x offsets 0, 11-18 deg): 55/55 found and decoded, confusion matrix diagonal.
     s2r.eval.decode_id fixes on the way: centre refinement (a 2 px off unwrap centre halved the score at
     3 m) and a consistent reference ellipse (a payload+shadow blob caused one misread at 2 m).
     Null ceilings (66 plain-ring renders): k5 0.80, k7 1.07, k9 0.63; worst true score >= 5x the
     ceiling (2-3 m), 8-13x at 7-10 m. Centre error <= 0.5 cm at 2-5 m, <= 1.3 cm at 10 m (18 deg).
     The hole floor sits in the wall's shadow at the 11:00 sun (dark in every render); floor rings
     not yet evaluated. Sheets: renders/payload_id_A{5,7,9}/sheet_all.png.
   - User asks next (after this prompt): other localisation on the STEP's architecture, e.g. an
     AprilTag stencilled in the hole (a ~5.4 cm square incl. quiet zone fits near nadir; 16h5
     readable to ~2.8 m, 36h11 ~2.3 m; shadow in the well is the main risk). Classical CV only so
     far, no learned model. The user wants to do the localisation work themselves; a draft I/O
     contract was given in chat (frame + intrinsics + attitude -> centre px, ID+score, range, NED
     offset + covariance, marker source).
   - CAMERA EXTREMES ON THE ID DESIGNS (2026-12-07, `payload_id_extremes.m`: camera-only re-runs on
     renders/payload_idx_A{5,7,9}/h{10,2}m nadir radiance.exr; 14 variants x 6 = 84;
     renders/payload_idx_extremes/decode.md, sheet_10m.png). Decoded correctly in 77/84. Failures
     are all OVER-exposure or heavy noise: AE 240 misses all at 10 m and misreads 2 of 3 at 2 m;
     AE 220 at 10 m misreads k7 and leaves k9 at 3x; gain x10 + AE 50 misses k5 at 10 m. AE 50-180,
     gain x4-x30, GAMMA 72/500 and the linear model all pass, with centre error <= 1.0 cm. Unlike grey
     ground (rings survived AE 240), NIR-bright grass clips together with the white paint, so
     exposure control matters (fix exposure or meter on the payload ROI, and keep the AE target <= ~180).
   - DRONE SHADOW MODELLED (2026-12-08): `s2r.scene.payload_field --drone X Y Z` (PLACEHOLDER X-quad
     0.70 m diagonal, 20 cm body, frozen 10 in props), sweep env DRONE=1, SUN="el az lux",
     SHADOW_POSES=1. Midsummer noon (2027-06-21 13:00 EDT: el 73.81, az 174.4, 121850 lx), k9:
     drone overhead 5/5 found + decoded; shadow ON the payload: found 2-5 m, MISSED 7 and 10 m.
     renders/payload_shadow_A9/sheet_all.png. Full audit: docs/sensor/PIPELINE_AUDIT.md (ranked gaps;
     the GAMMA-plateau suspicion was checked and is not a bug).
   - (older note) Drone shadow geometry: At 39.6 N the sun peaks ~74 deg, so the shadow
     only covers the payload when it is seen (90 - el) off nadir (>= 16 deg): never when the drone is
     right overhead, but in summer the shadow sits in the frame 0.3 h away. Model: an opaque
     drone-sized shape just above the camera + a summer-noon sun. User leans toward an underside LED
     (helps the hole floor at 1-2 m; at 10 m only with retroreflectors or on/off frame differencing)., sweep layout B for all 3 IDs over
     the 66 poses + camera extremes -> confusion matrix; close-range floor-ring test; centre-bias
     correction; black-PLA NIR reflectance check (dyed blacks can be NIR-bright).
   - Next: outdoor ring-on-grass + grey card (decides CNR, electron scale, min exposure); a
     detector that isn't tied to absolute DN; then re-render paint_s12/s15/s21/rand2o.
   - Needs the user: grey card in sun (absolute scale + check), real AE behaviour, ring on grass,
     slanted-edge PSF at 3/5/10 m. QE/lens NIR stay bounded (no LEDs).
