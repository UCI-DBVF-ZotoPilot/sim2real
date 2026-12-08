# Vision pipeline audit (2026-12-07)

This audit covers every stage from the sun to the detector output, as used by the payload ring and ID
tests (`scene/payload_grass_sweep.m` → `twinRender.m` → `mjpeg_stage.py` → `evaluate_payload.py` /
`decode_id2.py`). The camera-model rows extend `sensor/VALIDATION.md` §2; that file keeps the
measurements. Status is MEASURED, CITED, APPROXIMATE, PLACEHOLDER or MISSING.

**Impact** is my estimate of how much the item could change the payload detection or ID results,
judged on the 2–10 m, near-nadir use case.

## Ranked gaps (what could change our conclusions)

| # | item | status | why it matters | how to close it |
|---|---|---|---|---|
| 1 | **Minimum exposure vs outdoor AE** | MISSING | The twin's AE picks 0.04-0.06 ms in full sun, and that number depends on the PLACEHOLDER electron scale. If the real camera needs a shorter exposure than its minimum (OV9281: a few line times, ~10-20 µs; unverified for the B0332), frames over-expose. Over-exposure is the one camera condition that breaks the ID codes (AE 220-240: 7/84 failures, `renders/payload_idx_extremes`). | Outdoor capture: read the exposure the camera settles at in full sun over grass, plus a grey card. This also fixes the electron scale (row 6). |
| 2 | **NIR focus shift of the lens** | MISSING | No IR-cut filter, and roughly 75% of the grass signal is NIR. The blur model was measured on an iPad (visible only). NIR focuses further back on an uncorrected lens, so NIR detail could be blurrier than modelled. That would lower the code score at 10 m (sectors are ~4-5 px). | Slanted edge under an 850/940 nm LED vs visible (prompt 02). |
| 3 | **PSF beyond 0.8 m** | extrapolated | The blur fit (s0 0.43 px, focus 0.67 m) comes from edges at 0.22-0.8 m. At 10 m it predicts 0.61 px, and it is an upper bound (gamma-encoded, sharpened target). | Slanted edge outdoors at 3/5/10 m. |
| 4 | **Black payload NIR reflectance** | APPROXIMATE (flat 5%) | Dyed black plastics are often NIR-bright, and the 5% black is half of the ring contrast. Off nadir its sheen already reached the white paint's DN in the renders. | Photograph the printed part beside a grey card with this camera, or use an 850 nm LED. |
| 5 | **White paint spectrum** | APPROXIMATE (TiO2-like, 0.85 flat in NIR) | Sets the other half of the contrast. Grass is NIR-bright, so paint vs grass under over-exposure decides failure (row 1). | Same capture as row 4. |
| 6 | **Electron scale (full well / conversion gain)** | PLACEHOLDER | Frame DN doesn't depend on it under AE. Exposure time (row 1) and shot noise do. Covered by the sGain ×4-×30 extremes, which pass. | Grey card outdoors (row 1). |
| 7 | **Sky angular distribution** | APPROXIMATE (uniform `infinite` light, 18% of direct, spectrum bounded) | It sets how dark shadows are: the hole floor (in the wall's shadow in every render), the payload's own shadow, and the drone's shadow. A real clear sky is brightest near the sun and the horizon. | Use pbrt's `imageinfinite` with a Hosek-Wilkie / Preetham sky map, or measure shadow-to-sun DN ratio outdoors. |
| 8 | **Camera attitude** | not modelled (always nadir) | A tilted drone (wind, manoeuvres ±5-15°) is geometrically close to the off-centre poses already tested, but the shadow and sun geometry differ. | Add a roll/pitch option to the sweep. |
| 9 | **AE metering region and dynamics** | APPROXIMATE (whole-frame power mean, static, solved per frame) | A centre-weighted or ROI meter changes exposure when the payload or a shadow fills the centre. Hysteresis (~5%) and convergence over frames aren't modelled. | Outdoor AE capture with the payload in and out of the centre. |
| 10 | **Render noise at 64 spp** | not measured | Monte Carlo noise adds grain on top of the sensor model. It should make results pessimistic, not optimistic, but its size is unknown. | Render one pose at 64 and 512 spp and compare the DN residual in flat areas. |
| 11 | **Lens NIR transmission / vignetting** | flat / skipped | Corner falloff lowers corner SNR. Under AE it's mostly a relative effect. | Flat frames (visible + LED). |
| 12 | **Motion blur** | not modelled | It's negligible at these exposures: 5 m/s × 0.05 ms = 0.25 mm. It becomes relevant only if row 1 forces long exposures. | Re-check once row 1 is measured. |
| 13 | **Drone silhouette** | PLACEHOLDER (0.70 m X-quad, 20 cm body, 10 in 2-blade props, frozen) | It sets the shadow size and shape. At midsummer noon (sun 73.8°) with the drone straight overhead, the shadow sits ~0.3 h away in frame and caused no false detections (5/5). With the shadow on the payload (payload 16° off nadir), the payload was found at 2-5 m but **missed at 7 and 10 m**: the body's shadow covers the rings and the detector locks elsewhere (`renders/payload_shadow_A9`). | Real frame dimensions from the team. Mitigations: approach from straight overhead (the shadow can't reach the payload then), tracking across frames, an underside LED. |

## Bugs and quirks found in this pass

- **Tone curve with GAMMA ≠ 100: checked, not a bug.** Clipped pixels are set to 243 before GAMMA,
  but the final clamp at 243 also caps the GAMMA-mapped values, so the output stays monotonic. Whether
  the real camera's 243 plateau sits before or after its GAMMA stage is unmeasured (it matters only for
  GAMMA ≠ 100).
- **`evaluate_payload.py` band contrast off nadir:** the truth mask samples bands at one height
  (z 0.405 + lift) through a straight-down projection. Off nadir the `cnr` column goes to ~0 or negative
  while the rings are plainly visible. Treat `cnr` as valid near nadir only.
- **Centre-error bias off nadir:** ~2 px at 37°, the same in pixels at every height, so it looks
  geometric. Two candidates: the funnel cone (bands at different heights) and perspective (an ellipse's
  centre is not the projected circle centre). The user only needs near nadir, so this is parked.
- **`payload_id_extremes.m` folder names** drop the trailing `.00` (MATLAB `fileparts` treats it as an
  extension). This is cosmetic; the names are still unique.

## Stage-by-stage parameters

| stage | parameter | value | status | source |
|---|---|---|---|---|
| site / time | lat, lon; date | 39.567 N, 76.25 W; 2027-04-07 11:00 EDT (sun el 46.6°, az 130.4°) | CITED (NOAA algorithm) | `write_field_scene.py` |
| sun | spectrum; illuminance | ASTM G173 direct-normal; clear-sky Kasten air mass: 86 klx (April 11:00), 122 klx (June 21 13:00) | CITED / APPROXIMATE | VALIDATION §2 |
| sky | spectrum; level | sun × Rayleigh/aerosol falloff; 18% of direct, uniform | BOUNDED / APPROXIMATE | gap 7 |
| ground | grass sward, thatch, soil, NIR to 1005 nm | prompt 01 | APPROXIMATE (literature spectra) | `write_field_scene.py` |
| payload | geometry | the user's STEP (`payload/*.ply`), lifted 3 cm on the sward | MEASURED (CAD) / APPROXIMATE (lift) | `payload/manifest.json` |
| payload | black plastic, carbon plates | coated diffuse 5% / 4% flat | APPROXIMATE | gap 4 |
| payload | white paint | 0.50 at 395 nm, 0.85-0.86 from 500 nm on | APPROXIMATE | gap 5 |
| payload | paint layout | layout A: solid bands 5.5-7.5 and 9.5-12.5 cm; code on the rim 13-14.8 cm (k sectors); floor ring 1-2.5 cm + 0.5 cm dot | design | `payload_into_field.py --rings/--floor` |
| render | pbrt-v4 GPU NIR build, 61 bands 395-1005 nm, 64 spp | | CITED (build) | gap 10 |
| geometry | intrinsics, distortion | f = 914.7 px, principal point (+15, +9) px off centre; distortion map | MEASURED (calibration) | `assets/camera/calibration/combined` |
| optics | f-number; blur | f/2.8; σ² = s0² + (G·\|1/z − 1/z_f\|)², s0 0.43 px, G 0.31, z_f 0.67 m; diffraction swapped per band | CITED / MEASURED ≤0.8 m | gaps 2, 3 |
| optics | vignetting | skipped | MISSING | gap 11 |
| sensor | resolution, pixel, shutter | 1280×800, 3 µm, global shutter | CITED | |
| sensor | QE | 0.35/0.55/0.58/0.52/0.42/0.36/0.27/0.18/0.08 at 400…1000 nm | APPROXIMATE (datasheet-shaped) | VALIDATION §2 |
| sensor | black, read noise, dark FPN | 22 DN, 1.0 DN, measured 2.1 DN map | MEASURED | |
| sensor | full well / conversion gain | 10 000 e⁻ | PLACEHOLDER | gap 6 |
| sensor | PRNU | 0.5% | PLACEHOLDER | flats |
| output | tone curve | YUY2/MJPG only, f(s) measured to s=40, linear to the 243 DN plateau | MEASURED | VALIDATION §4 |
| output | AE | whole-frame power mean p=2.5 held at 126 DN | MEASURED indoors | gaps 1, 9 |
| output | MJPEG | measured luma quantisation table (~IJG 64) | MEASURED | `assets/camera/mjpeg/b0332_probe.json` |
| detector | threshold; contours; grouping | 41×41 local mean ± 0.5 local sd, both polarities; ellipse fit 3-150 px, b/a > 0.6, area within 25%; centres within 2 px + 15% a; key = (distinct sizes, edge strength) | design | `evaluate_payload.py` |
| ID decoder | unwrap; score | ellipse-rectified polar unwrap ρ 0.3-1.6 × the reference ellipse; centre refined ±2 steps; coherent sum across radius × peak vs k±1 | design | `decode_id2.py` |
| ID decoder | acceptance | no-code ceiling over 66 plain-ring renders: k5 0.80, k7 1.07, k9 0.63 | measured in sim | |
