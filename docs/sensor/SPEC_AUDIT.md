# B0332 camera model vs product listing and datasheets (2026-12-06)

Sources:
- the Arducam B0332 Amazon listing (pasted by the user);
- the OmniVision OV9281 product brief v1.4 (May 2024);
- the Arducam OV9281 module datasheet rev 1.0 (the MIPI module with the same lens, M27280M07S).

Measured values beat both.

| item | listing | datasheet | twin model | verdict |
|---|---|---|---|---|
| sensor | title: OV9281; spec table: "1/2.9" OV2311, 2MP 1600x1200" | OV9281, 1/4" | OV9281 | **The listing's spec table is wrong.** That line is copied from Arducam's OV2311 camera. The device enumerates as "Arducam OV9281 USB Camera", calibrates at 1280x800, and its listed modes top out at 1280x800. |
| resolution | 1280x800 max (frame-rate row) | 1280x800 (active 1296x816) | 1280x800 | OK |
| pixel | – | 3.0 µm | 3.0 µm | OK |
| shutter / colour | global, mono | global, mono | mono | OK |
| IR-cut filter | none | none | none; filters = 1 over 400-1000 nm | OK (the NIR change; `sensor/test_nir_chain.m`) |
| frame rate | MJPG 100 fps @1280x800 | sensor 120 fps | – | We measured 121 fps (`assets/camera/mjpeg/b0332_probe.json`). At either rate the exposure ceiling (8-10 ms) is far above the twin's AE exposures (0.1-0.9 ms). |
| HFOV | 75° | 75° (module datasheet) | 69.96° (calibrated) | **The 75° is inconsistent with the lens's own EFL.** 2·atan(1.92 mm / 2.8 mm) = 68.9°. The calibration gives fx 914.7 px, i.e. EFL 2.744 mm (2% short of nominal), and a 69.96° HFOV. RMS 0.086 px on 262 views. Keep the measurement. |
| f-number | – | f/2.8 | f/2.8 | was marked MOCK; now datasheet-backed |
| ADC | – | 10-bit | 8-bit | UVC delivers 8-bit (YUY2/MJPEG luma) |
| QE curve | "sensitive to IR" | **not published** ("best-in-class NIR QE") | 0.56 @550, 0.36 @850, 0.18 @940, 0.08 @1000 | **APPROXIMATE.** For scale: OmniVision states 12% @940 nm for the OV9284 (a driver-monitoring sibling), so our 0.18 @940 may be high. Measure with 850/940 nm LEDs during prompt 02's flat-frame capture. |

## Did NIR change the visible-band model? No (checked)
`sensor/test_nir_chain.m` (CPU, passes):
- A 61-band scene with everything above 700 nm zeroed gives the same electrons as the 31-band
  scene (529 = 529).
- 850 and 940 nm light reach the sensor.

The camera geometry, distortion, sharpness, black level and read noise don't depend on wavelength
in the code, so they are unchanged.

## NIR gap found
The blur sigma (0.43 px in focus) was measured on an iPad screen. An LCD emits no NIR, so this is
a visible-band PSF, and the twin applies it unchanged to all 61 bands.

Diffraction alone grows with λ: σ ≈ 0.42 λ N / pixel. Added in quadrature, the twin's in-focus
blur becomes 0.53 px at 950 nm. Chromatic focus shift of a visible-designed M12 lens could add
more, and only a measurement can say how much.

Plan:
1. **Done (2026-12-06).** `twinRender.m` replaces the 550 nm diffraction term per band. On
   H_30ft the mean DN is unchanged (140.8) and edge gradient energy drops 2%. All fields were
   re-run with `scene/rerun_camera_stage.ps1` (`REUSE_EXR=1`: camera model only, no pbrt).
2. Prompt 02: an edge shot under 850 nm and 940 nm LED light gives the NIR focus shift.
