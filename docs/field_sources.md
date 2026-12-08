# Where the field scene's choices come from (2026-12-06)

Order of trust (user): 1. RFP v2, 2. past-competition photos, 3. the course map. The map is RFP v2's
Figure 2 (identical image), so it ranks with the RFP.

## RFP v2 (11/09/2026), confirmed
- Zones S, L, D are "marked with spray paint on the ground".
- Waypoints A, B, C, H are "circles … via spray paint", diameters A 7 ft, B 5 ft, C 3 ft, H 15 ft.
- A payload counts if it touches "inside of the drawn circle or on the line of the drawn circle".
  So the waypoints are painted rings, not filled discs.
- Figure 2 distances:
  - A-B-C: 10 ft centre to centre
  - B line to zone L: 150 ft
  - L to S: 50 ft
  - L and S: 50 ft wide
  - zones: ~75 ft tall
  - GZ: 65 ft north of B
  - H: somewhere inside S
- The figure is "not necessarily shown to scale", and positions may change before the event.
- Venue and dates: SURVICE ATO, Harford Airport, Churchville MD, April 6-9 2027.

## Past competitions (web search, 2026-12-06)
- **Venue:** every Fly-Off since 2023 was at SURVICE ATO / Harford Airport. Dates:
  - 2023: June 6-8
  - 2024: April 10-12
  - 2025: April 1-4
  - 2026: April 7-10
  Sources: eVTOL.news (https://www.evtol.news/news/texas-am-university-wins-evtol-drone-competition,
  https://www.evtol.news/news/design-build-vertical-flight-2025), the VFS 2026 press release, and
  SURVICE (https://www.survice.com/insights/the-2024-vertical-flight-society-design-build-vertical-flight-student-competition/).
- **Markings:** none of ~25 event photos shows a painted circle, letter or zone line, and no
  article describes them. Colour, line width and letters are therefore unknown.
- **Grass in April:**
  - 2024: bright green cool-season turf, about 3-4 in, with dandelions.
  - 2025: green with tan and bare patches; trees leafless.
  - 2026: green, uneven, some thatch, sunny with hard shadows.
  - 2024 and 2025 were windy (gusts >20-40 mph) with rain.
- **Paint products:** inverted turf marking paint makes a 2-4 in line and comes in white,
  fluorescent orange and other colours (McMaster ground-marking paint; Kimball Midwest).

## What the scene uses
| Item | Value | Basis |
|---|---|---|
| Waypoints | rings, 3 in line | RFP ("line of the drawn circle"), paint products |
| Zones | full perimeter lines, 3 in | RFP "marked with spray paint"; outline style inferred |
| Paint colour | white and fluorescent orange (both rendered) | unknown |
| Paint coverage | simulated spray deposition × canopy exposure (below) | `s2r.scene.paint` |
| Letters | none | unknown |
| D width | 84 ft | inferred from the figure's proportions |
| Grass | green turf with ~18% tan/thatch | April photos 2024-26 |
| Sun | NOAA position for the venue, 2027-04-07 | computed |

## Turf (sward model, `s2r.scene.sward`, 2026-12-06)
| Item | Range drawn per seed | Basis |
|---|---|---|
| Mowing height | 3.8-10 cm (1.5-4 in) | Univ. Kentucky AGR-209 (bluegrass and tall fescue 2-3.5 in, ryegrass 1.5-2.5 in); Purdue Turf 101 (tall fescue 3-4 in) |
| Growth since mowing | 0.3-1.0 cm/day, for 0-10 days | Purdue mowing table (~0.2 in/day); Nebraska via STMA (1.5 in/week, tall fescue) |
| Leaf width | bluegrass 2-4 mm, ryegrass 2-5 mm, tall fescue 4-8 mm | NC State TurfFiles (first two); Purdue calls tall fescue coarse, and 4-8 mm is our **assumption** |
| Species mix | Dirichlet draw over bluegrass/ryegrass/tall fescue | typical cool-season mixes |
| Density | 6-12k shoots/m², 2-3 leaves each | UMass seeding target 7-14 plants/in² (11-22k/m²); no direct mature-shoot count found |
| Clumping | 0-0.8 (bunch-type tall fescue) | Purdue: tall fescue is bunch-type and spreads only by tillering |
| Mower lanes | N-S / E-W / none; 0.5-2.5 m wide; lean spread 40-110° | push mower vs wide deck; **assumption** |
| Clippings | 0-1500 /m², decaying with e-folding time 2.5 days | Cornell: clippings left on the surface; **assumption** |
| Leaf optics | PROSPECT-D: chlorophyll 28-55 ±4-12 µg/cm², water 0.009-0.017 cm; dormant leaves have brown pigment and little water | Féret et al. 2017, via prosail 2.0.5 |

## Spray paint (`s2r.scene.paint`, 2026-12-06)
Paint lands on whatever stands on the mark. A surface at world point (x, y, z) is painted with
probability **A(x, y) · Q(z)**:
- **A** is the coverage map: each stroke is simulated along its wobbly centreline, then
  coverage = (1 − e^(−k·T))·(1 − fade), where T is the coat thickness in nominal coats.
- **Q** is the fraction of plant surface at height z that the spray reaches. It is found by
  ray-casting cone-shaped spray through that seed's actual tiles (Embree), one profile per tile
  kind.

| Item | Range drawn per seed | Basis |
|---|---|---|
| Applicator | inverted aerosol can (60%) or wheeled striper (40%) | Penn State field-painting guidance: string line + can or striper; both are common for temporary marks |
| Line width | nominal 3 in × 0.8-1.5 (can) / 0.9-1.2 (striper) | product 2-4 in stripe (McMaster, Kimball Midwest) |
| Stroke cross-section | can: Gaussian fan (FWHM ≈ nominal width) + 3-20% faint overspray halo 3-10 cm wide; striper: shielded flat-top, 3-10 mm soft edge | **assumption** from product photos; the shield is why striper lines are crisp |
| Hand wobble | can 0.5-3 cm, striper 0-0.8 cm, wavelength 0.6-3 m | **assumption** (walking along a string line) |
| Thickness variation | walking-speed CV 0.1-0.4 (can) / 0.05-0.15 (striper); sputter gaps 0-0.15 /m; drips 0-1 /m; extra coat at stroke ends and at a ring's closing overlap | **assumption** |
| Coats | 1 or 2 passes; one nominal coat covers ~78-97% (k = 1.5-3.5) | Rust-Oleum inverted marking paint: ~300-350 linear ft of 2-4 in line per can, i.e. one thin coat |
| Canopy exposure Q(z) | ray-cast, cone half-angle 10-25° (can) / 15-30° (striper) | geometry; measured on the default sward: ~3% reaches the soil, ~50% at 8 cm, ~1 above the canopy |
| Age | 0-4 days; fade 3%/day + 0-10% | turf-paint guidance (NC State TurfFiles, sports-turf managers): paint lasts about a week because growth and mowing remove the painted tips |
| New growth since painting | 8%/day of leaves are clean (max 60%), living material only | same emergence law as the sward model |
| Mowed after painting | 15% of seeds; living/dead leaves keep 10-35% of their paint, painted clippings lie on top | as above |
| Paint spectra | white: TiO2-rutile shape, low below 420 nm, flat ~0.86 to 1005 nm; fluorescent orange capped at 1 | LBNL pigment reflectance data (rutile 400-1700 nm); NIST note on orange-tile NIR fluorescence (pbrt has no fluorescence) |

**Approximations, stated:**
- Paint is a per-hit choice between the leaf and an opaque paint film. There is no partial film,
  no change of leaf transmission, and no gloss.
- Q(z) depends on height and tile kind, not on position. A tile's own shading is captured; a
  neighbouring tall tuft shading short turf is not.
- Clean new leaves are modelled as a lower per-hit paint probability. They are sub-pixel at
  5 ft and beyond, so this matches clean whole leaves on average.
- Pool noodles are not painted (assumed dropped after marking).
- The paint map is 1 cm/texel over the marked area (~117 × 24 m). Finer droplet speckle comes
  from the turf geometry itself.

**Open question:** ask FLY@vtol.org or a returning team for a photo of the painted course.
