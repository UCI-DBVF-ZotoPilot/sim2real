# Shopping list for the B0332 measurement session (written 2026-12-15, for 2026-12-16)

Camera: Arducam B0332 (OV9281 mono, global shutter, **no IR-cut filter**, M12 lens). What the
twin assumes and what is still open is in `docs/sensor/PIPELINE_AUDIT.md`; the steps are in
`PROTOCOL.md` next to this file.

Prices are **rough US retail bands from general knowledge, not quotes**. Check them when buying.
Part numbers are given only as "e.g." where I'm confident the product line exists. **Buy by
spec, not by name.**

## Priority A: needed for tomorrow's core measurements

| # | item | closes | minimum spec | good enough | better | rough price |
|---|---|---|---|---|---|---|
| A1 | **Rigid flat backing** for the printed boards (×3: ChArUco, edge pair, reflectance card) | intrinsics (board flatness), PSF | flat to ≲0.2 mm over 280 mm, doesn't bow with humidity; matte | 5 mm foam board, with the print mounted using spray adhesive (foam board bows over days, so use it the same day) | 3 mm aluminium composite panel (ACM / "Dibond"-type), or a 3-4 mm float-glass picture-frame glass laid **behind** the print (never in front of it) | foam $5-15; ACM $15-40 |
| A2 | **Spray adhesive**, repositionable or permanent (photo-mount type) | same | thin, even layer; no water-based glue (paper cockles) | any photo-mount spray | — | $10-20 |
| A3 | **Steel ruler, 300 mm**, mm divisions | board scale check (7 squares = 210 mm; 50 mm scale bar) | steel, starts at 0 at the end | any steel rule | digital caliper too (for paint sample thickness, part sizes) | $5-25 |
| A4 | **Measuring tape ≥10 m, or a laser distance meter** | PSF distances 1-10 m; outdoor camera height | ±5 mm at 10 m | 10 m tape | laser distance meter (±2 mm) | tape $10-20; laser $25-60 |
| A5 | **Tripod** for the camera, plus a way to hold the M12 board on it | everything (no hand-held frames) | stable at 0.3-1.6 m height; pan/tilt or ball head | photo tripod + small ball head; if the B0332 has no 1/4"-20 hole, a phone clamp or a small spring clamp on a ball head | second stand (light stand / easel / clamp on a chair) to hold the **target** for the edge series | $25-60 each |
| A6 | **850 nm LED illuminator** | NIR focus shift (gap 2), NIR reflectance (gaps 4, 5) | peak 850 ± 10 nm; LED FWHM is usually 30-40 nm, and ≤ 50 nm is fine. No visible lamp in the same housing (some "850 nm" units glow faintly red, which is fine). DC or mains powered; a few watts | CCTV "850 nm IR illuminator" floodlight. Tape over its daylight photocell, or it switches off in a lit room | mounted LED with a datasheet spectrum (e.g. Thorlabs M850L-series) + constant-current driver: known spectrum, no flicker | $15-40 / $250-500 |
| A7 | **940 nm LED illuminator** | the same, plus how far the focus shift keeps growing (QE at 940 is ~half of 850) | peak 940 ± 10 nm, FWHM ≤ 60 nm. Needs more power than 850 for the same DN (twin QE ≈ 0.31 at 850 vs ≈ 0.14 at 940) | CCTV "940 nm no-glow" illuminator | Thorlabs M940L-series or similar | $15-40 / $250-500 |
| A8 | **White PTFE (Teflon) block, ≥10 mm thick**, ~50×50 mm or bigger | the **NIR-flat white reference** for gaps 4, 5 and the grey-card cross-check | virgin sintered PTFE, ≥10 mm thick (thin sheets let light through and read darker), matte (sand lightly with 240 grit) | plain PTFE block/sheet offcut | calibrated diffuse reflectance standard with a 400-1000 nm certificate (Spectralon-type) | $15-40 / $300+ |
| A9 | **Grey card set** (18% grey, and white/black if available) | gaps 1, 6 (AE level, electron scale); reflectance ratios | flat, matte; **reflectance known in 400-1000 nm is rare**: almost every photo grey card is specified only 400-700 nm, and many go lighter in the NIR. If it has no NIR spec, we calibrate it against the PTFE (A8) with the 850/940 LEDs tomorrow | photo 18% grey card or a white/grey/black card set | a target with published 400-1000 nm reflectance (some machine-vision / remote-sensing calibration panels publish it; check the datasheet for the NIR curve) | $10-25 / $100+ |
| A10 | **Lux meter** | gap 6 (absolute scale outdoors) and the AE sessions | must read **≥150 klx** (full sun is ~100-120 klx; many cheap meters stop at 20-50 klx); photopic (visible only, which is fine: the twin converts with the solar spectrum) | digital lux meter, 200 klx range | meter with a datasheet cosine correction and ±3-5% accuracy | $20-60 / $100+ |
| A11 | **Active USB 2.0 extension, 5 m** (repeater) | outdoor nadir AE capture: camera on a pole/balcony 3-5 m above grass with the laptop below; edge at 10 m with the laptop near the target | active (powered or with a repeater chip), USB 2.0 is enough for the B0332 | 5 m active extension | 10 m active (two 5 m in series also works if each is active) | $15-30 |
| A12 | **Matte black flocking / black velvet**, ~0.5 m² | dark-room baffles; a stray-light-free "black" background | very matte. **Its NIR reflectance is unknown** (dyed fabrics are often NIR-bright), so use it for baffling, not as a reflectance reference | black flocking paper or velvet | — | $10-25 |

## Priority B: makes the NIR and outdoor parts much stronger

| # | item | closes | minimum spec | good enough | better | rough price |
|---|---|---|---|---|---|---|
| B1 | **NIR longpass filter for the camera**, cut-on ~720 nm or ~850 nm | gap 2 **at distance, outdoors in sunlight** (the LEDs only light up a target at ≲2 m). The same slanted edge at 3/5/10 m, filter on and off | flat glass or film, ≥15 mm clear aperture, cut-on 720 or 850 nm, blocks visible to OD ≥2 | photo IR-pass filter (a "720 nm" or "R72"-type glass in a small screw-in size) held flat over the M12 lens with a rubber band or tape; IR-pass gel/acrylic sheet also works | an 850 nm longpass **and** a 720 nm one | $15-40 each |
| B2 | **Visible-only (IR-cut / "hot mirror") filter** for the camera | the visible half of the same comparison outdoors (sunlight is ~50% NIR) | cut-off ~650-700 nm, ≥15 mm aperture | a small IR-cut ("hot mirror") glass, e.g. an M12 IR-cut filter disc held in front of the lens | — | $5-20 |
| B3 | **Halogen / incandescent lamp** | broadband NIR source for indoor tests through B1 (no LEDs needed), and a stable source for the exposure-step check | a halogen work light, or a 40-100 W incandescent/halogen bulb in a clamp lamp. **DC-powered or a high-mass filament** (mains lamps flicker at 120 Hz: keep exposures ≥ 8.3 ms or average frames). They get hot: keep 0.5 m from paper | clamp lamp + halogen bulb | 12 V halogen on a DC bench supply (no flicker) | $15-40 |
| B4 | **Opal diffuser** (3 mm white acrylic / opal glass, ~10×10 cm) | gap 11 (vignetting, flat field), PRNU | uniform, no texture visible to the camera when held against the lens | opal acrylic offcut | opal glass diffuser | $5-20 |
| B5 | **Telescoping pole or a stable high mount** + clamp (or a balcony/2nd-floor window) | gaps 1 and 9: real nadir view of grass + payload/grey card at 3-5 m | holds ~200 g steady at 3-5 m; camera pointing straight down | painter's extension pole + spring clamp + cable ties | photo light stand (3-4 m) + boom arm | $20-80 |
| B6 | Painter's tape, black electrical tape, cable ties, a spirit level (or phone level) | general | — | — | — | $10 |

## Not needed (to save money)
- A colour checker: the camera is mono and the patches have no NIR spec.
- A Siemens star: the slanted edge gives the same MTF and the analysis tool is ready.
- An integrating sphere: B4 + overcast sky is enough for vignetting at our accuracy.

## Judgement calls for you
1. **LEDs: cheap CCTV vs datasheet LEDs (A6/A7).** For the focus-shift test, the CCTV units are
   enough (only the peak wavelength matters, ±10 nm). For an *absolute* NIR QE check, you'd want
   the datasheet ones. My suggestion: CCTV now.
2. **Filters B1/B2 are the highest-value extra.** They let us measure NIR vs visible sharpness at
   3-10 m outdoors, which is exactly where gaps 2 and 3 matter, and the LEDs can't do that.
3. **Grey card (A9) vs PTFE (A8).** PTFE is the cheaper and more trustworthy NIR reference. A
   grey card is still useful as the mid-tone the AE meters on.
