# Task prompt 3: payload inner rings and identity codes

To start: *"run sim2real/prompts/03-payload-inner-rings-and-identity.md"*. Read `RESUME.md`,
`DEVELOPMENT.md`, `sensor/VALIDATION.md` §4-5 and this file first. Nothing in sim2real is
committed; keep it that way unless asked. **Don't start until the user says so.**

## Where this stands (2026-12-07)

Stage 1 of DBVF payload localisation tests three methods independently, which later converge:
- CV detection of concentric rings and circular codes (this prompt);
- reflective tape with a floodlight;
- the LED beacon (`dbvf_beacon_detect`).

**Current design:**
- The payload is black plastic. Its top cone (`payload funnel_Part2`) spans plan-view radius
  4.5-13 cm, at ~24° slope, with a flat rim at 13-15 cm.
- Two concentric white bands are **painted** on the cone at 5.5-7.5 and 9.5-12.5 cm.
- Scene writers:
  - `scene/write_pbrt_scene.py --rings` for grey ground;
  - `scene/payload_into_field.py` for the grass field.
  - Both project the paint straight down through a binary planar map in the payload's own frame.

**Detector:** `scene/evaluate_payload.py`. It has no position prior, uses an adaptive threshold
(local contrast only, never absolute DN), fits ellipses, and groups ellipses that share a centre.

**Results so far:**
- **30 ft, grey ground:** found in 14/14 camera-tuning extremes (AE target 50-240, gain ×4-×30,
  GAMMA 72/500, linear model), centre error ≤ 0.4 cm. The ringless control gives 0/14.
- **Poses (`renders/payload_pose`):** heights 2-15 m, up to 32° off nadir, random yaw. So far
  found everywhere, error 0.0-1.0 cm.
- **Grass (`renders/payload_grass`):** see `RESUME.md` for that sweep's results.
- **Overexposure merges the two bands into one annulus.** At 30 ft the ring count is not robust
  as an ID.

## User decisions (2026-12-07)
- **Heights:** capped at 10 m sharp. A 10 m GPS error is out of frame at that height, so keep the
  severe poses at the frame's edges and corners instead.
- **Hole floor:** the casing top under the throat (a flat disk of radius 4.4 cm, 7.4 cm below the
  lip, from `scene/hole_visibility.py`) is solid and paintable.
- **IDs:** exactly 3 payloads. Optimise centre accuracy and robustness along the way.
- **Yaw:** not wanted, so no asymmetric start mark is needed; a k-fold sector pattern is fine.
- **Paint:** stencil or printed mask, about 1 mm accuracy.

## Tasks

### A. Inner rings inside the payload hole
**Question:** can a smaller set of rings inside the funnel's throat (plan radius < 4.5 cm)
localise the payload at close range, and improve offset accuracy?

At close range the outer rings overflow the frame (below ~1 m they span > 50% of the short axis).
More concentric edges may also lower the centre error.

1. **Find what the camera sees through the hole.** Use the geometry in `scene/payload/*.ply`:
   the top piece `Payload top piece_Part1`, which has a flat at z 0.317 for r 0.08-0.10 and a cone
   at r 0.04-0.06, plus whatever lies under the throat. Find which surfaces are visible straight
   down and at up to 32° off nadir. The throat is recessed several cm, so the funnel wall hides
   part of any inner ring off nadir and **biases** the centre estimate. Quantify that bias versus
   off-nadir angle and height.
2. **Design 1-3 inner bands** on the visible surface, sized from the pixel scale at 0.5-3 m. Ask
   the user whether that surface can be painted.
3. **Detect** outer and inner rings with one concentric detector, or two. Report:
   - the centre error from the outer rings alone, the inner alone, and combined;
   - how close the camera can get before each set leaves the frame or defocuses (the defocus
     model is in `optics/results/edge_sharpness`);
   - the parallax and occlusion bias.

### B. Identity codes
Try encoding identity, and keep the localisation rings strong. Candidates (the user sent sketches
of the first two on 2026-12-07):
1. **Segmented ring code:** white arcs on a black ring, like a 1-D circular barcode, with N
   angular cells. Bits are read along the ring. Like WhyCode (Manchester-coded ring), RUNE-Tag
   and CCTag: check their papers and code before inventing a decoder ("don't reinvent the
   wheel").
2. **Angular sinusoid:** the band's reflectance varies as sin(kθ), k = 3, 5, 7… cycles per turn.
   Decode by sampling along the fitted ellipse and taking an angular FFT: the dominant k is the
   ID, and the phase gives yaw for free.
3. **Ring count or radial widths:** a radial barcode. It is already known to fail when
   overexposed at 30 ft, so test it only as a baseline.

**For each candidate:**
- Render it on grass, at the 11:00 EDT `paint_base` lighting, with `payload_grass_sweep.m`.
  Generalise `payload_into_field.py` from `--rings` bands to an arbitrary plan-view pattern image
  or a pattern spec.
- Sweep heights 2-15 m and off-nadir up to 32°, plus the camera extremes from
  `scene/payload_sweep.m`: AE 50-240, gain ×10, GAMMA 500.
- Report the decode rate, the confusion matrix across IDs, the maximum height that decodes
  reliably, and what the code costs localisation (centre error and detection rate versus the
  plain-ring design).
- How many IDs are needed, whether yaw is wanted, and how precisely the paint can be applied
  (stencil vs freehand) are **the user's calls: ask before designing.**

### C. Show everything
Send renders to the user as each height or design finishes, as contact sheets
(`scene/pose_sheet.py`: detection close-up plus full frame). End with one comparison table and a
recommended design.

## Rules (from memory and earlier prompts)
- **Small scale first:** one pose and one design end to end before any sweep.
- **GPU safety:** vet crash logs since boot, `gpu_preflight.ps1`, lint, one render at a time, and
  never kill a running pbrt.
- **Camera model:** the measured tone curve and AE are the defaults. The electron scale is still a
  placeholder, so shot noise is uncertain: test the `sGain` extremes.
- **Materials:** the white paint spectrum and the black plastic's 5% flat NIR reflectance are
  APPROXIMATE. Dyed black plastics can be NIR-bright; flag this in every conclusion until it is
  measured.

## Done when
- Inner-ring and identity designs are rendered on grass and shown to the user.
- The decode, localisation and bias numbers are tabulated per design.
- A recommendation is given, with what still needs measuring outdoors.
- `RESUME.md` and `DEVELOPMENT.md` are updated.
