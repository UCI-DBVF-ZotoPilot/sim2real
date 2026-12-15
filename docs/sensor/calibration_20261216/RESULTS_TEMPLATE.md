# B0332 measurements 2026-12-16: results (TEMPLATE; copy to `RESULTS_20261216.md` and fill in)

Each row: the measurement, the gap in `docs/sensor/PIPELINE_AUDIT.md`, the twin parameter it
would replace, the value the twin uses now, the measured value ± uncertainty, the data folder, and
the command that produced it. **Proposed values are not applied.** Switching the twin is the user's
call, with its own regression run (`tests/regression`). Another session renders with the current
defaults.

Rules: every number names its source script/log ([[failure-log]]: compute before quoting). Write
"not measured" rather than leaving a guess.

Session facts: date/time ______; weather (outdoor) ______; sun elevation from the time ______;
camera index ______; lens focus untouched since Dec 6: yes / no; printed ChArUco 7 squares =
______ mm; edge scale bar 50 mm = ______ mm.

## 1. Geometry (not an audit gap; validates the MEASURED row)

| quantity | twin now (`assets/camera/calibration/combined/intrinsics.json`, iPad) | paper board ± σ | difference | source |
|---|---|---|---|---|
| fx, fy (px) | 914.74 ± 0.11, 914.51 ± 0.11 | | | `calibkit solve` |
| cx, cy (px) | 654.95 ± 0.07, 408.22 ± 0.05 | | | |
| k1, k2, p1, p2, k3 | 0.0413, −0.0560, 0.00018, 0.00036, −0.0118 | | | |
| RMS / holdout RMS (px) | 0.086 / 0.086 | | | |
| max distortion-map difference vs the iPad calibration (px) | — | | | `calibkit check --against` |

**Decision rule:** if the difference map stays within calibkit's budget, keep the iPad calibration
(more views) and record the paper board as an independent confirmation. Otherwise propose the
paper result and find out why they differ (focus moved? iPad ppi?).

## 2. Exposure controls and the minimum exposure (gap 1)

| quantity | twin now | measured | source |
|---|---|---|---|
| DirectShow exposure values accepted | −13…−1 (Dec 6 probe) | | `bench_capture probe` |
| any setting below 2^−13 s that changes the image? (DSHOW/MSMF/fractional) | not tested | | probe `mean_dn_after_set` |
| driver dialog exposure slider min / step | unknown | | X2 (by eye) |
| exposure step ratios t(e+1)/t(e), e = −13…−9 | assumed 2.000 | | `bench_analyze steps` |
| effective shortest exposure (ms) | 0.122 (2^−13 assumed) | | from the ratios: 0.244 ms / ratio(−13→−12) |
| twin AE's chosen exposure, full sun (ms) | 0.04-0.06 (PLACEHOLDER electron scale) | | renders |
| real AE exposure, full sun over grass (ms) | unknown | | `bench_analyze ae` (X5) |
| AE runs below the manual minimum? | unknown | yes / no | `ae` "SHORTER" flag |
| clipped fraction at the shortest manual exposure, full sun | unknown | | `ae` |
| AE frame clipped fraction, full sun | unknown | | `ae` |

**Replaces:** the twin's unbounded AE exposure. The proposal adds `t_min` (the measured
effective minimum). If the real AE goes below it, model AE as-is and record the floor; if not,
clamp AE at `t_min` and let frames over-expose as the real camera does.

## 3. AE metering (gap 9)

| scene (outdoor X5 / indoor X4) | AE power mean p=2.5 (DN) | mean | centre-half mean | t_AE (ms) | notes |
|---|---|---|---|---|---|
| indoor_greycard | | | | | twin now: power mean 126 ± 5 |
| sun_card_centre | | | | | |
| sun_card_corner | | | | | |
| sun_grass_only | | | | | |
| sun_payload_centre / corner | | | | | |

**Replaces:** "whole-frame power mean p=2.5 held at 126 DN". If t_AE changes when the bright card
moves from the centre to a corner (same scene otherwise), metering is centre-weighted: fit
weights (centre-half vs full frame) to the 3-5 scenes. Hysteresis: `ae_before` vs `ae_after`.

## 4. Electron scale (gap 6)

| quantity | twin now | measured | source |
|---|---|---|---|
| grey card s-rate (s-units per s), sun, run 1 | — | | `bench_analyze ae --grey` |
| lux at the card, run 1 | — | | lux meter |
| s-rate per lux, run 1 / run 2 (check) | — | | |
| electrons per s-unit (`sClip=62` ↔ full well 10 000 e⁻) | PLACEHOLDER: `sPerE = 256/fwell/(256−black)·sClip` = 0.00678 s-units/e⁻ → 147.5 e⁻ per s-unit (fwell 10 000, black 21.92, sClip 62; twinRender.m) | | twin prediction vs measurement (below) |

**Method:** render (or compute with the twin's sensor chain, no GPU: `scene/nir_ablation.m`
pattern) a flat grey card of the measured broadband reflectance under the G173 sun at the
session's sun elevation, scaled to the measured lux. Compare the twin's predicted s-rate with the
measured one. The ratio is the correction factor to `sPerE` (`opts.sGain` already exists as the
knob). Run 2 at a different illuminance is the check: the factor must agree within the lux
meter's error.

## 5. Lens sharpness (gaps 2, 3)

Per edge (from `slanted_edge analyze`): distance, light, centre/corner, σ_total, σ_optics, MTF50,
MTF@Nyquist, overshoot.

| fit (`slanted_edge fit --max-r 0.25`) | s0 (px) | G (px·m) | 1/z_f (1/m) → z_f | resid rms | n |
|---|---|---|---|---|---|
| twin now (iPad, SHARPNESS 3, DN space, 0.22-0.8 m) | 0.43 | 0.31 | 1.49 → 0.67 m | | |
| visible, indoors, 0.3-3 m | | | | | |
| 850 nm, indoors | | | | | |
| 940 nm, indoors | | | | | |
| sun, IR-cut (visible), 1-10 m | | | | | |
| sun, IR-pass 720/850, 1-10 m | | | | | |
| sun, no filter, 1-10 m | | | | | |
| corner (r ≈ 0.6-0.7) vs centre at 1 m and 3 m | | | | | |
| E0 bridge: SHARPNESS 3 vs 0 at 0.5 m (σ, overshoot) | | | | | |

**NIR focus shift (gap 2)** = Δ(1/z_f) between visible and 850/940 (indoors) and between IR-cut
and IR-pass (outdoors); σ at 5 and 10 m in NIR vs visible.

**Replaces:** `assets/camera/optics/edge_sharpness/summary.json` (s0, G, focus), and adds a
wavelength dependence: z_f(λ) through 3-4 points (visible ≈ 550, 850, 940 nm, broadband
NIR > 720). `twinRender.m` would interpolate 1/z_f per band (its comment notes "NIR focus shift
NOT modelled").

**To verify before switching (found while preparing, 2026-12-15):** `twinRender.m:202` uses the
edge-fit σ as an optical-image Gaussian. That σ came from an erf fit to pixel values, so it
already includes the 1-px pixel aperture (≈ 0.29 px in quadrature) and the camera's sharpening.
The sensor stage (ISETCam pixel integration and/or pbrt's film filter) then blurs at pixel level
again. If both apply, the twin's in-focus blur is about √(0.43² + 1/12) ≈ 0.52 px instead of 0.43.
Check by rendering an edge through the twin and running `slanted_edge analyze` on its output. The
twin is matched when the twin edge's σ_total equals the camera's σ_total. `slanted_edge` reports
σ_optics = √(σ_total² − 1/12) as the candidate OI-stage value.

## 6. Reflectance (gaps 4, 5; also grass and the grey card)

Relative to PTFE (0.98 ± 0.02, literature; `bench_analyze refl`):

| sample | twin now | visible (room white LED) | 850 nm | 940 nm | sun broadband | sheen (850, near-axis vs 30-45°) |
|---|---|---|---|---|---|---|
| payload black plastic | 0.05 flat (gap 4) | | | | | |
| white paint | 0.50 @395, 0.85-0.86 ≥500 nm (gap 5) | | | | | |
| grey card | (reference) | | | | | — |
| white printer paper | — | | | | | — |
| printed black (ink check) | — | | | | | — |
| grass (lawn, X5) | literature spectra (prompt 01) | — | — | — | | — |

Uncertainty per entry = the PTFE ±2% ⊕ the spread across exposures ⊕ the ROI noise.
**Replaces:** the payload material spectra in `s2r.scene.payload_field` (black: flat 5% → a curve
through visible/850/940; paint: NIR plateau). Measure sheen ≠ 0 → add a specular (coated) term.

## 7. Vignetting (gap 11)

| quantity | twin now | measured (0° / 180°) | source |
|---|---|---|---|
| corners relative to centre (tl, tr, bl, br) | 1.0 (skipped) | | `bench_analyze flat` |
| radial fit a + b r² + c r⁴ | — | | |

**Replaces:** `optics offaxis method = skip` → a relative-illumination map from the fit.

## 8. Proposed parameter set (fill after the analysis)

| twin parameter (file) | now | proposed | gap | evidence |
|---|---|---|---|---|
| AE minimum exposure (new) | none | | 1 | §2 |
| AE metering (twinRender AE helper) | power mean p=2.5 @126 | | 9 | §3 |
| electrons per s-unit / `sGain` | 147.5 e⁻/s-unit (placeholder) | | 6 | §4 |
| blur s0, G, z_f (`edge_sharpness/summary.json`) | 0.43, 0.31, 0.67 m | | 3 | §5 |
| NIR focus 1/z_f(λ) (new) | none | | 2 | §5 |
| black plastic spectrum | 0.05 flat | | 4 | §6 |
| white paint NIR plateau | 0.85 | | 5 | §6 |
| relative illumination (new) | skipped | | 11 | §7 |
| intrinsics | iPad (Dec 6) | keep / replace | — | §1 |

The switch, if approved: one change at a time, each followed by the regression run, documented in
`VALIDATION.md`.
