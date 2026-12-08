# B0332 / OV9281 camera model: validation (prompt 02, started 2026-12-07)

Status per parameter. **MEASURED** means a measurement on this camera; **CITED** means a
datasheet or standard; **BOUNDED** means it can't be measured yet, with the reason and a ±;
**MOCK** means still open. Data paths are relative to `sim2real/`.

## 1. Code-path audit (no hardware)

Every ISETCam / ISET3d call in `scene/twinRender.m`, `scene/readRadianceEXR.m`,
`sensor/ov9281Sensor.m`, `scene/render_field.m` and `scene/render_payload.m` was checked.
The known-answer tests are in `sensor/test_nir_chain.m`, run with
`matlab -batch "run('sensor/test_nir_chain.m')"`. All of them PASS as of 2026-12-07.

| # | check | finding | action |
|---|---|---|---|
| A1 | EXR channel order (`sort` of `Radiance.Cnn`) | names are zero-padded (C01..C61), so the lexical sort is numeric | none |
| A2 | band centres | pbrt fork: 61 bins over 395-1005 nm (`util/spectrum.h`), so the centres are 400:10:1000, matching `s2r.readRadianceEXR` | none |
| A3 | `Energy2Quanta` on a 3-D cube | handles (r, c, w) correctly (`isetcam/color/Energy2Quanta.m`) | none |
| A4 | absolute scale | a white plane (reflectance 1) under the same lights is set to luminance E/π. Luminance uses 400-700 nm only, but NIR keeps its spectral ratio to the visible because pbrt normalises each light photometrically. | none; E itself is a clear-sky model: see §2 |
| A5 | field of view | pbrt `fov` is the short axis; ISETCam's is horizontal. `s2r.readRadianceEXR` briefly sets the short-axis value, and `s2r.twinRender` overwrites it with the horizontal fov after the warp. Sensor fov (1280 × 3 µm at f = 2.744 mm) = 69.9° = scene fov. | none |
| A6 | `siSynthetic` spread units | microns (its header), so `sigma_px * 3` µm is right for 3 µm pixels | none |
| A7 | OI irradiance | ISETCam uses the paraxial E = πL/(m² + 4N²(1+\|m\|)²) (`oiCalculateIrradiance.m`). The exact aplanatic form, πL/(1+4N²), is 3.2% lower at f/2.8. Test 6 matches ISETCam's formula to 0.1%. | documented: inside the f-number uncertainty |
| **A8** | **pixel fill factor** | **BUG.** ISETCam's default pixel has a 2.6 µm photodiode in a 3 µm pixel (fill factor 0.75). Our QE curve is an effective pixel QE, so the 0.75 counted twice. Frames sat at a median of 137 DN instead of the AE target 175. | **fixed:** photodiode = pixel (fill factor 1); the AE helper includes the fill factor |
| **A9** | **quantizer scale** | **BUG (small).** ISETCam's step is swing/2^8 (`analog2digital.m`), but the model assumed 255 DN per swing (0.4%), and the top code 256 was clipped silently by `uint8`. | **fixed:** 256 DN/swing, explicit clip to 255 |
| A10 | gain / offset sign | ISETCam: v_out = (v + ao)/ag. With ag = 1/G and ao = black/G, v_out = G·v + black. Test 8: black 107.0 DN at gain 100 (measured 106.5). | none |
| A11 | 31 vs 61 bands | identical electrons over 400-700 nm (test 2) | none |
| A12 | out-of-band filters | `sensorSet('wave')` zeroes the colour and IR filters outside 400-700 nm (the 2026-12-06 pitfall). Both are reset to 1 (test 1). | none (fixed earlier) |
| A13 | clipping vs full well | ISETCam clips at the voltage swing after the black offset is added, so the usable signal is 233 DN ≈ 9100 e⁻ at gain 0, not 10 000 e⁻. The real camera's clip point is unmeasured. | photon-transfer capture (§2) |
| A14 | ISETCam's solar file (`data/lights/solar`) | a blackbody-like curve its own comment says came from ChatGPT; not a ground-level reference | not used; validate against ASTM G173 / SMARTS (§2) |

**Before/after (camera stage only, from the saved EXRs, `renders/paint_base`):**
- **Median DN:** 137 → 176-178. That's the AE target; exposure times are unchanged.
- **White paint now clips in 12-45% of its pixels** (it was 0-7%).
- **Rings found:** 8/8 → 8/8.
- **Centre errors:** H_30ft 20.6 → 3.8 cm; ABC 2.8-10 → 1.6-2.4 cm.

So the frames were 25% darker than the model intended. How much paint clips now depends almost
entirely on the AE assumption, which is the next thing to measure.

Files: `renders/paint_base/summary_before_audit.md` vs `summary.md`.

## 2. Parameters: status

| item | status | basis / next step |
|---|---|---|
| resolution, 8-bit, global shutter, 3 µm pixel | CITED | OmniVision OV9281 brief; Arducam datasheet |
| black level 22 DN + 0.845/gain step | MEASURED | dark frames |
| read noise 1.0-2.7 DN | MEASURED | dark frames |
| dark current | MEASURED negligible ≤ 62.5 ms | dark frames |
| fill factor | CITED/derived: 1 (QE quoted as effective) | A8 |
| quantizer | CITED: ISETCam step swing/256 | A9 |
| full well, conversion gain | **OPEN, not measurable from DN directly** | no raw format; noise through the fitted curve is not a clean shot-noise line (§4). Fold into one absolute scale from the outdoor grey card |
| gain law | **APPROXIMATE**: ×2.3 / 3.9 / ~6 / ~10.5 at gain 25/50/75/100 (±20%) | signal through the gain-0 curve, mid-range exposures (§4); the toe disagrees |
| QE 400-1000 nm | APPROXIMATE | relative check with 850/940 nm LEDs; no published curve |
| DSNU / dark fixed pattern | **MEASURED** (see §3): 2.11 DN rms at gain 0 (column 1.87, row 0.80, pixel ~0.6) → 5.5 DN at gain 100; the twin adds this unit's measured map | `s2r.measure.analyze_dark` on the 2026-12-06 dark sweep → `assets/camera/sensor/dark.json`, `dark_fpn.mat` |
| PRNU | MOCK 0.5% | flats |
| f-number 2.8 | CITED (Arducam datasheet), ±? | open |
| PSF at 9-15 m | extrapolated from ≤ 0.8 m | slanted edge outdoors at 3/5/10 m |
| vignetting | skipped | flats |
| auto-exposure | **MEASURED (indoor, 4 scenes)**: holds the power mean (mean z^2.5)^(1/2.5) of output DN at 126 ± 5; gain stays 0 | §5; `s2r.measure.ae_probe` → `results/ae_scenes.json`. Outdoors and the minimum exposure still to check |
| sensor tone curve | **MEASURED (empirical)** at GAMMA 100 / CONTRAST 32, gain 0: toe, ~6-10 DN per unit, shoulder; clip 243 at gain 0, 255 at gain ≥ 25; residual 2.6 DN | `s2r.measure.fit_tone_curve` → `results/tone_curve.json` (§4). Exposure steps assumed exactly 2× (unverified) |
| lens NIR transmission | unknown, flat | LED test |
| sun spectrum | **CITED**: ASTM G173-03 direct-normal (AM1.5) | the old hand curve was within ±10% over 450-1000 nm but 44% high at 400 nm; QE-weighted NIR/visible −3% (white and grass). `scene/field/s2r.eval.sun_g173` |
| sky spectrum | **BOUNDED**: sun × Rayleigh/aerosol falloff | G173 has no clean diffuse spectrum; its global − direct (with ground reflection) caps sky NIR at ~2.4× → ≤ +8% on grass's total NIR signal |
| clear-sky illuminance model | APPROXIMATE | grey card + lux reading |
| motion blur | not modelled | add once the exposure range is known |

## 3. Dark frames (2026-12-06 sweep, re-analysed 2026-12-07)
Data: `%TEMP%\sim2real\captures\20261206_042122_ptc_dark`. The sweep covers gains 0/25/50/75/100
and exposures 0.12-62.5 ms, with 8 frames per setting, lens cap on, processing fixed (sharpness 0,
default gamma/contrast).

| gain | black DN | temporal DN | DSNU DN | column FPN | row FPN | black rise 0.12→62.5 ms |
|---|---|---|---|---|---|---|
| 0 | 21.9 | 1.01 | 2.11 | 1.87 | 0.80 | +0.3 |
| 25 | 42.2 | 1.36 | 2.70 | 2.36 | 0.97 | +0.3 |
| 50 | 63.6 | 1.80 | 3.51 | 3.01 | 1.31 | +0.4 |
| 75 | 84.9 | 2.27 | 4.57 | 3.91 | 1.71 | +0.5 |
| 100 | 106.6 | 2.71 | 5.45 | 4.61 | 2.00 | +0.6 |

- **Pattern noise is the larger dark noise.** The fixed pattern is twice the temporal noise and
  is mostly vertical stripes. The model had DSNU = 0.
- **Twin:** it now adds this camera's measured gain-0 map. It's unit-specific; another B0332
  will have a different pattern with similar statistics.
- **Dark signal:** confirmed negligible (≤ 0.6 DN over 62.5 ms).

## 4. Tone curve (2026-12-07 flat sweep)
Data: `%TEMP%\sim2real\captures\20261207_175325_ptc_flat` (gains 0-100 × 2^-13..2^-4 s, 8 frames,
paper on a white screen). `s2r.measure.tone_probe` → `results/tone_probe.json`.

- **No linear output exists.** The camera only delivers YUY2 or MJPG. GREY/Y800/Y8/Y16 are
  accepted but still deliver YUY2; Y10/RAW8/BA81 are refused. Signal above black does not double
  with exposure (3.9 → 12.9 → 36.5 → 71.6 → 110 → 171 DN).
- **GAMMA (72-500) and CONTRAST (0-64) only reshape the curve.** No setting is linear. GAMMA acts
  roughly as out = 255·(out₁₀₀/255)^(100/GAMMA).
- **Debevec-Malik failed** (non-monotone curve): the sensor pedestal breaks its log model, and
  there were only six exposures. `s2r.measure.fit_response` is kept for the record; its output is invalid.
- **Linear-space fit** (`s2r.measure.fit_tone_curve`): z = f(a_b·t), with f monotone and f(0) = 21.9, and
  a per-block illumination a_b (0.86-1.31). Residual 2.6 DN rms over 3841 block-points.

| s (centre @ 0.12 ms = 1) | 0 | 1 | 2 | 4 | 8 | 16 | 24 | 32 | 40 |
|---|---|---|---|---|---|---|---|---|---|
| output DN | 21.9 | 28 | 36 | 59 | 93 | 134 | 162 | 194 | 202 |

- **Photon transfer through f does not work.** var_s = var_z / f′² is not a straight line in s,
  because f′ from six 2× steps is too uncertain. So conversion gain and full well stay open.
- **Gain structure:** treating the black offset as part of the curve input (z = f(G·s)) gives a
  nearly constant G at 0.24-1.95 ms. Adding it after the curve gives a G that drifts. Gain law
  ≈ ×2.3 / 3.9 / 6 / 10.5; the 0.12 ms toe points disagree.
- **In the twin since 2026-12-07** (`twinRender.m`, `toneCurve` option, default on): linear signal →
  s → f(s), f extended linearly from s = 40 to the 243 DN plateau at s = 62, dark FPN added after
  the curve, output clipped at 243. Scale PLACEHOLDER: full well ↔ s = 62. On `paint_base` H_30ft
  (same EXR) the median went 176 → 203 DN and the 1-99% range 115-255 → 166-243, because the AE
  (median at 60% of full well) now lands on the shoulder. The real AE target in output DN is
  unmeasured, so absolute brightness and contrast stay open until the AE and grey-card sessions.
- **Planned use:** replace the linear volts → DN step with f, at gain 0, the default
  GAMMA/CONTRAST and fixed exposure. That needs one absolute factor (electrons per s-unit),
  which folds conversion gain, QE and f-number into one number. The outdoor grey card in sun
  calibrates it, and the second grey-card reading is the check.
- **Open:** whether the exposure steps really are 2×. A finer sweep, or the same scene at
  t and 2t with a known ND, would test it.

### Before/after on `paint_base` (2026-12-07; re-rendered with the G173 sun)
Folders: `renders/paint_base_pre_g173` (old sun, linear), `renders/paint_base_lin` (G173 sun,
linear, `LINEAR_DN=1`), `renders/paint_base` (G173 sun + tone curve).

| | old sun, linear | G173, linear | G173 + tone curve |
|---|---|---|---|
| AE exposure H_30ft | 0.157 ms | 0.155 ms | 0.155 ms |
| grass / white-paint DN (ABC) | 172-180 / 245-253 | 171-179 / 242-252 | 200-204 / 236-241 |
| paint clipped | 24-45% | 21-42% | 0% |
| CNR (ring A/B/C, ABC) | 3.5 / 4.8 / 4.3 | 3.4 / 4.9 / 4.2 | 3.8 / 5.4 / 5.1 |
| rings found by the stand-in Hough | 8/8 | 8/8 | **1/8** |

- **Sun change: negligible.** Exposure −1%, DN within 3, same detections. The ABC centre errors
  moved (1.6-2.4 → 8.6-10.8 cm), which shows how noisy the stand-in Hough's centre is.
- **Tone curve: large.** With the AE at 60% of full well, grass sits on the shoulder. Paint-grass
  contrast halves (~70 → ~37 DN), but noise is compressed too, so CNR is unchanged or better and
  paint no longer clips. The stand-in Hough (fixed Canny thresholds in DN) misses rings it found
  before.
- **Neither result is final.** The real AE target (in output DN) sets where grass lands on f, and
  it is unmeasured. A detector with absolute DN thresholds is fragile against it either way.

## 5. The camera's auto-exposure (2026-12-07, indoors, evening)
`s2r.measure.ae_probe` turns the camera's AE on at the tone-curve defaults, waits 4 s, and records
6 s. The driver's exposure and gain readbacks do not update under AE, so only the output frame
is informative.

| scene | mean | median | p95 | power mean p = 2.5 |
|---|---|---|---|---|
| room (lamps out of view) | 93.7 | 86 | 176 | 116.4 |
| other view | 119.3 | 133 | 178 | 129.1 |
| same view, camera upside down | 115.9 | 132 | 181 | 128.6 |
| iPad (white, max brightness) in upper centre | 83.0 | 34 | 232 | 129.2 |

- **Caveat (from the user):** the camera was never pointed at a complete scene; a nearby wall
  probably filled part of the view in some runs. The scenes are still valid AE tests (each is
  just an image), but they are close-range, low-dynamic-range indoor views, not representative
  of a sunlit field. Re-run outdoors.
- **Hysteresis:** on one view the AE settles at 125 DN starting from a dark exposure and 119 DN
  starting from a bright one.
- **No vertical weighting:** turning the camera upside down changed the result by 3%.
- **Not a mean, a median or a fixed percentile.** Of 12 statistics tried, the power mean of the
  output DN with p ≈ 2.5 is the most constant: CV 4.3%, about the hysteresis. That is roughly
  "mean of linear light" for a gamma-like curve. With 4 scenes and that many candidates the fit
  is suggestive, not proven.
- **Twin (`twinRender.m`, `aeTarget` 126, `aePower` 2.5):** solves t so the noise-free output
  frame has this power mean. Frame DN no longer depends on the placeholder electron scale, but
  exposure time and shot noise still do.

**paint_base with the measured AE** (`renders/paint_base`; tone curve with the old AE in
`renders/paint_base_tone_oldAE`):
- **Exposure:** 0.155 → 0.055 ms.
- **Brightness:** grass ~124 DN, white paint 134-153 DN. Paint-grass contrast is now only 10-30
  DN, because in NIR grass is nearly as bright as white paint.
- **Detection:** CNR 0.9-3.9, and the stand-in Hough finds **0/8** rings.
- **Not final.** Shot noise (and so CNR) depends on the electron scale, which is a placeholder
  until the grey card. Outdoors the camera may hit its minimum exposure (the shortest setting
  probed was 0.12 ms) and stop following the AE target. The real ring-on-grass session is now
  the deciding test.

### Detector made contrast-normalised (2026-12-07)
`s2r.eval.field` now stretches a 1.5-radius window around each expected ring to its 1-99%
percentiles before Hough, and counts clipping at ≥ 241 DN (the camera's plateau) instead of 254.
The stand-in Hough now finds **8/8 rings in all three `paint_base` variants**: old linear model,
tone curve with the old AE, and tone curve with the measured AE. So the 1/8 and 0/8 results were
detector artefacts of fixed DN thresholds, not lost signal.
- **Centre errors are noisy** (4-61 cm), and the worst cases are the large rings. The search knows
  the expected position and radius, so treat "found" as optimistic and the centre error as the
  real metric. The centre errors and CNR, not the found count, should drive conclusions.

### Camera-tuning extremes (2026-12-07)
`twinRender.m` options for tolerance tests:
- **`sGain`:** multiplies the electrons → s scale. That stands for analog gain (gain 100 ≈ ×10.5)
  or an error in the placeholder conversion gain. AE then shortens t, so shot noise rises. Read
  noise scales too, which is pessimistic: the measured dark noise at gain 100 is 2.7 DN, not ×10.
- **`gamma`:** UVC GAMMA as z' = 255(z/255)^(100/GAMMA). AE meters the GAMMA-100 output, because
  at GAMMA 500 the black alone is ~156 DN, above the AE target.
- **Results:** the payload ring sweep using these options is in `RESUME.md` and
  `work/renders/payload_sweep/summary.md`.

**Literature (searched 2026-12-07):** no published photon-transfer, EMVA 1288 or QE data for the
OV9281 turned up. OmniVision's product brief gives only qualitative "best-in-class NIR QE", and
the 60%/850 nm figures in press releases belong to other (Nyxel) sensors. Arducam's forum says
its UVC bridge firmware applies gamma and format conversion with no raw output, consistent with
§4. Measuring on this unit stays the only route.
