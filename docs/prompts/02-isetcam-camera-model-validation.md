# Task prompt 2: ISETCam camera-model validation pass

To start: *"run sim2real/prompts/02-isetcam-camera-model-validation.md"*. Read `RESUME.md`,
`DEVELOPMENT.md` and this file. Be as thorough as the field-realism pass (prompt 01). Answer every
open question, fix every issue found, and put every number on a measured or cited basis. Nothing
in sim2real is committed; keep it that way unless asked.


**First:** if `RESUME.md`'s *Render queue* hasn't finished (no `renders/field_rand4/nir_vs_vis.md`),
run `scene/run_pending_renders.ps1` (resumable) and report its results before starting this task.

## Why

The user suspects the B0332 camera model is off. The twin's value rests on it: a detector trained
on frames that are too clean, too sharp, wrongly exposed or spectrally wrong will fail on the real
camera. The chain is in `scene/twinRender.m`:
- pbrt spectral radiance, 61 bands, 395-1005 nm, absolute via a white reference;
- calibrated distortion warp;
- Gaussian defocus PSF;
- ISETCam OI;
- `sensor/ov9281Sensor.m`;
- auto-exposure assumption;
- `scene/mjpeg_stage.py`.

Evidence that silent errors are likely: this session found three ISET pitfalls that each
corrupted results without an error.
1. `sensorSet(sensor,'wave',...)` interpolates the monochrome sensor's colour and IR filters with
   **0 outside 400-700 nm**. The sensor was silently ignoring the NIR, which is 72% of the signal
   on grass. Frames came out at DN 55 instead of 140.
2. `piSceneCreate(...,'wavelength',w)` re-applies the wavelength **after** the photons are set and
   breaks for anything but 31 bands.
3. `piEXR2ISET` hard-codes 400:10:700.

Assume more exist. Audit for them.

## What's measured and what's mock today (ov9281Sensor.m, twinRender.m)

| item | status |
|---|---|
| resolution, 8-bit, global shutter, pixel 3 µm | datasheet / measured |
| black level 22 DN (+0.845 DN per gain step) | measured (dark frames) |
| read noise 1.0-2.7 DN | measured |
| dark current | measured negligible ≤62.5 ms |
| full well 10 000 e⁻, conversion gain | **MOCK** |
| analog gain law 1 + 1.8·g/100 | **MOCK** (one probe ratio) |
| QE 400-1000 nm | **APPROXIMATE** datasheet-shaped curve, borrowed from dbvf_beacon_detect |
| PRNU 0.5%, DSNU 0 | **MOCK** / TODO |
| f-number 2.8 | **MOCK** (aperture unknown) |
| PSF | Gaussian from an edge fit ≤0.8 m (`optics/edge_sharpness.py`), **extrapolated** to 9-15 m |
| vignetting / relative illumination | **skipped** (`optics offaxis method` = skip) |
| lens distortion | measured, RMS 0.086 px (`calibration/results/combined/intrinsics.json`) |
| auto-exposure | **ASSUMED**: median pixel at 60% of full well. The real camera's AE target, metering and limits are unknown. |
| exposure-time and gain quantisation, sensor tone curve, MJPEG | MJPEG tables measured (`camera_profile/b0332_probe.json`); the rest is unknown |
| lens spectral transmission (and any coating cutting NIR) | **unknown**, taken as flat |
| sun and sky spectra (`scene/sunSkySpectra.m`) | **APPROXIMATE**: tabulated solar shape; sky = sun × Rayleigh/aerosol falloff. Check against ASTM G173 / SMARTS for the venue, date and air mass. |
| motion blur during exposure (drone moving or vibrating) | not modelled |

## What to do

1. **Audit the code path.** Go through each ISETCam and ISET3d call in `twinRender.m`,
   `readRadianceEXR.m`, `ov9281Sensor.m`, `render_field.m` and `render_payload.m`. For each one,
   check:
   - **Units:** photons/s/sr/m²/nm, Energy2Quanta, the white-reference scaling, 'mean luminance'
     only covering 400-700 nm.
   - **Wavelength handling:** every interpolation's out-of-range behaviour.
   - **Field of view:** horizontal vs vertical; the overscan pad.
   - **OI compute:** with 'crop', pixel size vs the binning hack (`p = 3e-6*1280/W`), and the
     illuminance → irradiance conversion through f-number and focal length.
   - **Sensor compute:** noise flags (shot, read, PRNU, DSNU, analog gain and offset sign
     convention), quantisation, clipping at 255 vs the real camera's white level.

   Extend `sensor/test_nir_chain.m` (already checks NIR sensitivity and 31-vs-61-band agreement) with more unit tests with known answers. For example:
   - a uniform scene of known radiance → expected electrons by hand;
   - a monochromatic 850 nm scene → nonzero signal;
   - 31 vs 61 bands over 400-700 nm → identical results.
2. **Take measurements to replace the mocks.** The camera is the B0332 on this PC over USB/UVC.
   Tools exist: `sensor/ptc_capture.py dark|flat`, `capture/live_capture.py`,
   `capture/probe_camera.py`, `optics/edge_sharpness.py`, and calibkit.
   - **Photon transfer** from flat frames: conversion gain (e⁻/DN), full well, linearity and
     tone curve, the gain law across the 0-100 settings, PRNU and DSNU (FPN from dark-frame
     stacks), and the clipping level.
   - **Real AE behaviour:** what the camera's auto exposure converges to on grass-like and
     paint-like scenes, its exposure range and steps, and whether the team runs AE or a fixed
     exposure on the drone. Ask the user.
   - **Spectral QE / NIR:**
     - Confirm there is no IR-cut filter by imaging 850 and 940 nm LEDs. The team's beacon
       hardware may have some.
     - Check for an NIR-attenuating lens coating.
     - If feasible, do a relative QE check with narrow-band LEDs or filters against a reference.
       Ask what hardware is available.
   - **PSF at the working distance:** a slanted-edge or Siemens-star target at 3, 5 and 10 m
     outdoors. That replaces the extrapolation; also measure off-axis sharpness.
   - **Vignetting:** an integrating-sphere-like flat (diffuser plus uniform sky or display) at
     several positions.
   - **Absolute radiometry:** outdoors in sun, a grey card (and ideally white plus a known
     reflectance) with a lux-meter or phone-reading note. Predict DN with the twin at the
     recorded exposure and gain and compare. This is the key end-to-end check.
3. **End-to-end validation against real frames.**
   - Shoot real B0332 frames of the payload scene and of a grass patch with a painted or taped
     ring at 5-30 ft. Use a pole, a balcony, or the drone if the team agrees; ask the user.
   - Render the twin of the same setups: pose from calibration or ArUco, time of day and sun
     from the timestamp.
   - Compare on intensity histograms, the noise vs mean curve, the MTF and edge profile, NIR
     brightness of grass vs paint, and clipping behaviour.
   - Report each discrepancy with its cause and the fix.
4. **Fix everything found** in the sim2real code: sensor parameters, optics, AE model, and missing
   effects such as vignetting and motion blur. Keep the ISET repos unmodified; work around them in
   sim2real and document each workaround. Rerun `scene/render_payload.m` (regression) and a few
   field views, and report before/after.
5. **Document.**
   - Update `sensor/ov9281Sensor.m`'s MEASURED/MOCK header and RESUME/DEVELOPMENT.
   - Write `sensor/VALIDATION.md`: each check, its data path, the result, and the remaining
     uncertainty with a ± per parameter.

**Done when:** every row in the table above is measured or cited, or explicitly bounded with a
stated reason it can't be measured yet. The twin predicts the real camera's DN on a grey card in
sun within a stated tolerance, and the real-vs-twin comparisons are in `VALIDATION.md` with images.

## Practicalities

- The NIR renderer: about 2.3 min per field view on the GPU. `scene/nir_ablation.m` re-runs the
  sensor chain on a saved EXR without the GPU. Use that pattern to iterate on the camera model
  quickly, without re-rendering.
- Measurements need the user's hands: lens cap, paper and iPad flats, going outdoors, a lux
  reading, LED hardware. Give exact, plain physical instructions, one setup at a time, with
  what "good" looks like, and wait for them.
- **Log files:** write each run's log to a new file. A `tail -F` on a log can lock it on Windows.

## Constraints (standing, from the user)

- **GPU safety.**
  - Vet the System log (Kernel-Power 41/1001, WHEA, nvlddmkm, dxgkrnl) before GPU work. Keep CPU
    workers modest. Run one pbrt at a time.
  - **Never kill MATLAB while its pbrt is rendering on the GPU.** It orphaned a pbrt in the
    NVIDIA driver on 2026-12-06 and wedged the GPU until reboot. Stop pbrt first, confirm it has
    exited, then MATLAB.
- **Phone.** Show every adb command to the user; never read personal files off a phone; no phone
  screenshots.
- **Repos.**
  - Don't commit sim2real yet.
  - No pushes, remote repos or public posts without approval.
  - Keep the ISET repos unmodified and git-clean.
- **Working style.**
  - Don't reinvent the wheel arbitrarily: use ISETCam's own validation scripts and published
    OV9281 data where they exist.
  - Never handle credentials or sign-ins.
