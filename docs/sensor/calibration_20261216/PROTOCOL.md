# B0332 bench protocol, 2026-12-16

One physical step at a time. Each step says **what to do**, the **command** (if any), and what
**good** looks like. Kit: `SHOPPING.md`. Results go into a copy of `RESULTS_TEMPLATE.md`.
What each measurement closes: `docs/sensor/PIPELINE_AUDIT.md` (gap numbers below).

**Rules for the day**
- **Don't touch the lens focus ring.** We measure the focus the drone flies with. If it's loose,
  put a strip of tape across ring and barrel *before* step I1, and leave it.
- One program uses the camera at a time: close the Camera app, Teams, OBS and the like.
- Frames go to `%TEMP%\sim2real\captures\20261216\` (outside the repo: they can show the room).
- The tools fix the camera processing (gain 0, SHARPNESS 0, GAMMA 100, CONTRAST 32), the state the
  tone curve was measured in, so every frame can be linearised. calibkit and `live_capture` do not
  fix it, which is fine for geometry.
- **Usable signal is 30-190 DN.** The measured tone curve ends at 203 DN. The preview paints
  pixels above 190 orange and clipped pixels (≥240) red.

Every command runs in PowerShell **from `%TEMP%`, not from `sim2real\`**. From `sim2real\`,
`-m calibkit` picks up the outer `calibkit\` folder and fails. Start each session with:

```powershell
$py = "$env:USERPROFILE\projects\dbvf_studies\sim2real\.venv\Scripts\python.exe"; $T = "$env:USERPROFILE\projects\dbvf_studies\sim2real\assets\targets"; cd $env:TEMP
```

Suggested order: P (print) → X1 → I (intrinsics) → E1/E2 (edges, indoors) → X3/X4 → R1/R2
(reflectance, indoors) → **midday:** X5 + E3 outdoors → F (flats) whenever the sky is even.

---

## P. Printing and mounting (30-45 min)

**P1. Print settings.** Open `assets\targets\charuco_8x6_30mm_letter.pdf` (1 page, landscape) and
`assets\targets\slanted_edge_5deg_letter.pdf` (2 pages, portrait). In the print dialog:
**Actual size / 100%** (never "Fit"), plain white paper, best quality, and **greyscale / black ink
only** if the HP driver offers it. Carbon-black pigment ink absorbs NIR; a CMY composite black
can look white at 850-940 nm (step E2 checks this).
- Good: the board has sharp corners, with no streaks or banding across the black squares.

**P2. Check the scale.** With the steel ruler:
- ChArUco: measure across **7 squares** along the long side: **210.0 mm**.
- Edge target page 2: the **50 mm scale bar** with 10 mm ticks.
- Good: within ±0.5 mm (ChArUco) and ±0.3 mm (scale bar). If the ChArUco is off, write down the
  measured value. Then copy `charuco_8x6_30mm_letter.json` next to the capture and scale
  `square_mm` and `marker_mm` by measured/210. Never edit the tracked JSON.

**P3. Mount flat.** Spray the adhesive onto the **backing board**, not the paper. Lay the print
from one edge and roll or smooth it out from the centre. Mount the two edge pages end to end on
one panel (page 1 above page 2, black on the left), so the slanted line continues across the
join. A small white gap at the join is fine.
- Good: lay the steel ruler's edge across the print in several directions. No gap anywhere
  that a sheet of paper could slide into (≲0.1-0.2 mm), no bubbles, corners stuck down.

**P4. Reflectance card** (for R1/R2/X5). On a piece of black flocking, side by side, all in one
plane:
- the PTFE block (sanded face up);
- the grey card;
- a strip of plain white printer paper;
- a printed black patch (from the edge target);
- later, the payload coupons: black filament and the white paint.
- Good: every sample is ≥ 3 × 3 cm and flat, and there are gaps of flocking between them.

---

## X1. Exposure controls probe (5 min, any scene)

```powershell
& $py -m s2r.measure.bench_capture probe
```
- It tests DirectShow integer exposures −16…0, fractional values (−13.5…), and the MSMF backend,
  and checks whether the image actually changes below −13.
- Good: one line per backend. Dec 6 found −13…−1 accepted. **Any value below −13 that changes the
  image is important for gap 1.** Note it.
- **X2.** Open the driver dialog and read the exposure slider's limits:
  `& $py -m s2r.measure.live_capture --index 1`, then press **S**. Note the minimum and the step,
  and whether the dialog shows a time unit. Q to quit.
- If `no camera at index 1`: try `--index 0` and `--index 2` (the probe's first line tells you
  which one is the B0332).

---

## I. Intrinsics and distortion (gap: geometry check; ~30 min)

**I1. Set up.** Camera on the tripod, level, looking at open space. Bright, even, diffuse light
(room lights plus a desk lamp bounced off the ceiling), with **no glare** on the board: tilt it
and check that the black squares never turn grey. You move the board; the camera stays still.

**I2. Guided capture.**
```powershell
& $py -m calibkit capture --board "$T\charuco_8x6_30mm_letter.json" --profile b0332_windows --out "$env:TEMP\sim2real\captures\20261216\calib_paper"
```
Follow the screen. It asks for positions and tilts, saves frames by itself when the board is
still, and solves at the end.
- Good: green coverage over the **whole** frame, corners included; tilts of ~25-40° both
  ways; distances ~0.25-0.6 m; ≥ 40 saved views. Hold still at each beep.
- If frames come out blurred (low light, long exposure): add light, don't speed up.

**I3. Solve** (capture already does this; rerun to compare models):
```powershell
& $py -m calibkit solve "$env:TEMP\sim2real\captures\20261216\calib_paper"
```
- Good: RMS ≲ 0.15 px (paper on a flat board; the iPad gave 0.086 px). Holdout RMS within 20%
  of RMS. σ(fx) ≲ 0.3 px. The verdict says the budget is met.

**I4. Cross-check against the Dec 6 iPad calibration** (independent target):
```powershell
& $py -m calibkit check "$env:TEMP\sim2real\captures\20261216\calib_paper\calibration\intrinsics.json" --against "$env:USERPROFILE\projects\dbvf_studies\sim2real\assets\camera\calibration\combined\intrinsics.json"
& $py -m calibkit check "$env:USERPROFILE\projects\dbvf_studies\sim2real\assets\camera\calibration\combined\intrinsics.json" --frames "$env:TEMP\sim2real\captures\20261216\calib_paper"
```
- Good: fx and fy within ~1 px of 914.7 / 914.5, and cx, cy within ~2 px of (654.9, 408.2). The
  difference map stays under the budget. Bigger differences mean either the focus moved since
  Dec 6 (focus changes f) or the iPad's ppi scale was off. Then the paper result wins, because
  it was checked with a ruler.

---

## E. Lens sharpness: slanted edge (gaps 2, 3; ~90 min indoors + 45 min outdoors)

The target is the mounted edge panel, on a stand, **square to the camera** (the panel faces the
lens). Measure the distance from the front of the lens to the paper with the tape or laser.

**E0. Bridge to the old fit** (one shot): the old 0.22-0.8 m fit used SHARPNESS 3 (camera
default). At **0.5 m**, edge in the image centre:
```powershell
& $py -m s2r.measure.live_capture --index 1 --out "$env:TEMP\sim2real\captures\20261216\edge_bridge_sharp3_0.5m"
```
Press SPACE three times, then Q. This one is analysed with `--no-linear` (default processing).

**E1. Visible, indoors.** Room lights on (white LEDs emit almost no NIR), NIR illuminators off.
For each distance **0.3, 0.5, 0.8, 1, 2, 3 m** (as far as the room allows):
```powershell
& $py -m s2r.measure.bench_capture edge --label c --distance-m 0.5 --light visible
```
(change `--distance-m`; `--label c` = centre). The preview shows the frame. Put the edge in the
**image centre**, then press SPACE. It picks the longest exposure that keeps the white side
below 185 DN.
- Good: the white side is not orange, the edge is ≥ 40 px long (one page is ~80 px at 3 m), and
  the analysis line has no `!!` flags.
- **Corner** at 1 m and 3 m: move the stand so the edge sits about 3/4 of the way to a frame
  corner, then use `--label corner`.
- **Horizontal** edge at 0.5 m and 3 m: turn the panel 90° (`--label c_h`).

**E2. NIR, same positions, dark room.** Do this *at the same distance right after the visible
shot*, without moving the camera or the target. That gives direct visible/NIR pairs.
1. Room lights off, curtains closed; tape over the illuminator's daylight sensor. Put the **850
   nm** illuminator 0.5-1 m from the target, 30-45° off the camera axis (no glare).
2. **Ink check, first time only.** Run
   `& $py -m s2r.measure.bench_capture bracket --label ink850 --light 850`, then
   `& $py -m s2r.measure.bench_analyze refl <that folder> --pick --ref paper --ref-reflectance 1`.
   Draw one box on the white paper ("paper") and one on the black ("black").
   - Good: black/paper < 0.10. If it reads > 0.2, the ink is NIR-transparent. Then make the edge
     from black flocking or black electrical tape cut with a fresh blade, after checking that
     material the same way.
3. `& $py -m s2r.measure.bench_capture edge --label c --distance-m 0.5 --light 850`
4. Swap to the **940 nm** illuminator: `... --light 940`. It needs a longer exposure; the tool
   picks it.
- Good: the edge's white side is 80-185 DN. If the LED can't light the target at 2-3 m, stop at
   the distance where it still can; E3 covers far distances.

**E3. Outdoors, far distances, sun** (best near midday, the target in full sun, the camera in
shade if possible). Use the two-page panel. Distances **1, 3, 5, 10 m**, edge in the centre; at 3
m also a corner shot. At each distance, without moving anything:
- no filter: `--light sun`;
- the IR-pass filter (720 or 850 nm) held flat against the lens: `--light sun_ir720` or
  `sun_ir850`;
- the IR-cut filter: `--light sun_ircut`.

For example:
```powershell
& $py -m s2r.measure.bench_capture edge --label c --distance-m 5 --light sun_ir720
```
- Good: edge ≥ 40 px long (two pages at 10 m ≈ 47 px), a clean filter with no fingerprints, and
  the filter square to the lens (a tilted filter adds astigmatism).
- The laptop needs the **5 m active USB extension** for the 10 m shots if you want to stand by the target.

**E4. Analysis** (can run later; mine to do):
```powershell
& $py -m s2r.measure.slanted_edge analyze (Get-ChildItem "$env:TEMP\sim2real\captures\20261216\*_edge_*" -Directory).FullName --plot --out "$env:TEMP\sim2real\captures\20261216\edges.json"
& $py -m s2r.measure.slanted_edge fit "$env:TEMP\sim2real\captures\20261216\edges.json" --light visible --max-r 0.25
& $py -m s2r.measure.slanted_edge fit "$env:TEMP\sim2real\captures\20261216\edges.json" --light 850 --max-r 0.25
```
The NIR focus shift is the change in `1/z_f` (and s0) between `--light visible` and `850`/`940`
(indoors), and between `sun_ircut` and `sun_ir720` (outdoors).

---

## X. Exposure, minimum exposure, AE, electron scale (gaps 1, 6, 9)

**X3. Are the exposure steps exactly 2×? Inverse-square null test** (dark room, 20 min). This
is independent of the tone curve, which itself assumed 2× steps. It also shows whether 2^−13 s is
really 122 µs: Windows' UVC driver works in 100 µs units, so it may be 100 µs.
1. Tape a sheet of white paper flat on a wall. Camera on the tripod, 0.5 m away, square to it.
2. Light source: a **small** steady lamp, such as the phone's torch or a single LED (not a big
   panel, and not a mains lamp: they flicker). Hold it on a stand pointing at the paper centre,
   close to the camera's axis.
3. Lamp-to-paper distance **r1 = 0.50 m**, measured with the tape. Room otherwise dark.
   ```powershell
   & $py -m s2r.measure.bench_capture bracket --label lamp_r1 --distance-m 0.50 --light torch
   ```
4. Move the lamp straight back to **r2 = 0.707 m** (r1 × √2) and repeat with `--label lamp_r2
   --distance-m 0.707`.
5. `& $py -m s2r.measure.bench_analyze steps <lamp_r1 folder> <lamp_r2 folder> --r1 0.50 --r2 0.707`
- Good: ratios 2.00 ± 0.05 at every pair. A ratio ≠ 2 only at −13 → −12 means the bottom step
  isn't a true 2^−13 s. Record it: it moves the minimum exposure, which is gap 1.
- If no pair is "valid": the lamp is too weak, so move both distances closer (keeping r2 = r1×√2)
  so the −13 frame is ≥ 30 DN at r1.
- "CHECK: flicker" → use a different lamp.

**X4. AE indoors** (10 min). It repeats the Dec 7 result with the new AE-matching method.
```powershell
& $py -m s2r.measure.bench_capture ae --label indoor_greycard
```
Grey card filling the centre third, room lights on. It runs AE 5 s, then a manual bracket, then
AE again. Keep everything still about 30 s.
`& $py -m s2r.measure.bench_analyze ae <folder>` gives the exposure AE chose.
- Good: power mean ≈ 126 DN (as on Dec 7) and the AE exposure estimates agree (log2 spread <
  0.05).

**X5. Outdoors in full sun: the main gap-1 test** (clear sky, ±2 h of solar noon; ~45 min).
Write down the time; the sun position comes from it.
1. **Mount** the camera 3-5 m above the lawn on the pole or a balcony, **pointing straight down**
   (check with the phone level on the camera back), cable strain-relieved, laptop on the
   **active USB extension**. Never point the camera at the sun.
2. Lay the **reflectance card** (P4) on the grass in the view centre. Hold the lux meter at the
   card, sensor facing up, and read it. Write it down. ±10% is fine for a single reading.
3. AE with the card in the centre (the card shows the AE metering, gap 9):
   ```powershell
   & $py -m s2r.measure.bench_capture ae --label sun_card_centre --lux 105000 --note "13:05 clear, card centre, 4 m"
   ```
4. The same with the card moved to a **corner** of the view (`--label sun_card_corner`), then
   with **only grass** (`--label sun_grass_only`). If the payload is printed, add it in the centre
   and in a corner (`sun_payload_centre`, `sun_payload_corner`).
5. A full bracket of the card scene: `bench_capture bracket --label sun_card --light sun`.
6. Analysis (later):
   `bench_analyze ae <folder> --grey X Y W H` (the grey card's box) and
   `bench_analyze refl <bracket> --pick --ref ptfe --ref-reflectance 0.98 --ref-sd 0.02`.
- Good, and what it tells us:
  - **"AE runs SHORTER than the shortest manual exposure"** → the firmware AE goes below
    UVC's minimum. Gap 1 is then answered: the camera copes in full sun.
  - **"the scene clips even at the minimum exposure"** → frames over-expose in full sun under
    manual exposure. This is the failure mode the audit warns about.
  - The grey card's s-rate per lux at two different light levels (a second run 1-2 h later, or
    in thin cloud) gives the electron scale (gap 6) and its check.
  - Grass vs PTFE/grey from the sun bracket is the broadband, camera-weighted reflectance the twin
    must reproduce.

---

## R. Reflectance of payload black and white paint (gaps 4, 5; indoors, 30 min)

**R1. NIR.** Dark room. The reflectance card (P4) flat on a table. Camera 0.5 m above it,
pointing down (or the card on a stand facing the camera). The **850 nm** illuminator ~1 m away at
**30-45°** to the card: the camera must not see a specular glint off the plastic or the paint.
```powershell
& $py -m s2r.measure.bench_capture bracket --label refl_850 --light 850
& $py -m s2r.measure.bench_analyze refl <folder> --pick --ref ptfe --ref-reflectance 0.98 --ref-sd 0.02
```
Draw one box per sample, inside it with a margin and not on an edge. Name them ptfe, grey,
paper, ink_black, payload_black, paint_white. Repeat with **940 nm** (`refl_940`).
- Good: each sample is valid at ≥ 2 exposures, with a spread under 3%. PTFE is the reference
  (sintered PTFE ≥ 10 mm thick ≈ 0.97-0.99 and flat over 400-1000 nm. **This is a literature value,
  not a certificate**, hence ±0.02).
- Sheen check (the audit saw off-nadir sheen on the black): repeat one 850 bracket with the
  illuminator **close to the camera axis** (≲10°). If payload_black jumps, the black is
  glossy in NIR, so the twin needs a specular term, not a flat 5%.

**R2. Visible.** The same set-up and boxes, NIR off, room white-LED light on: `refl_visible`.
That gives the visible-band check of the paint and black spectra.

**R3.** The outdoor sun bracket (X5.5) gives the broadband version.

When the aero team confirms the filament and paint: print a **50 × 50 mm, ≥ 3 mm thick** coupon
in the payload filament, and paint a second coupon (same primer, coats and paint) as on the part.

---

## F. Flat field / vignetting (gap 11; 10 min, any time with an even sky)

Hold the opal diffuser flat against the lens, camera pointing at an even overcast sky or an evenly
lit white wall.
```powershell
& $py -m s2r.measure.bench_capture bracket --label flat_0deg --light sky
```
Rotate the camera 180° about its own axis and repeat (`flat_180deg`). Then
`bench_analyze flat <folder>` for each.
- Good: both give the same corner falloff to within ~2%. The lens falloff rotates with the
  camera; a gradient in the light does not.

---

## Done for the day

1. All capture folders are in `%TEMP%\sim2real\captures\20261216\`. **Don't delete them**:
   copy them to a backup drive if you like. Calibration frames are large and stay out of the repo.
2. Tell me "captures done". I'll run the analyses and fill in `RESULTS_20261216.md` from
   `RESULTS_TEMPLATE.md`, with a proposed parameter set. Switching the twin over is your
   decision, and it gets its own regression run.
