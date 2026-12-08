# Task prompt 1: field realism — randomised grass, then a physical spray-paint model

To start: *"run sim2real/prompts/01-field-realism-grass-and-spray-paint.md"*. Read `RESUME.md`
first (current state), `DEVELOPMENT.md` (how we got here) and `scene/field/SOURCES.md` (course
facts and their sources). Nothing in sim2real is committed; keep it that way unless asked.


**First:** if `RESUME.md`'s *Render queue* hasn't finished (no `renders/field_rand4/nir_vs_vis.md`),
run `scene/run_pending_renders.ps1` (resumable) and report its results before starting this task.

## Goal

The DBVF precision-landing detector will be trained on, and judged against, frames from the digital
twin (ISET3d + native pbrt-v4 GPU, 395-1005 nm, OV9281 sensor model). The course is rings and zone
lines spray-painted on an April field that the user's photos show is **unpredictable**: bright turf,
dense flowering wild-mustard patches, dandelions, tan dormant patches, taller unmown tufts, mower
lanes, junk (an orange pool noodle half-buried). **Err toward more nuisance and variety, not less:
it is better to train on more simulated noise than on less.**

Two parts, in order:

### Part A: grass that looks like grass, randomised per seed

User feedback on the current blades (`scene/write_field_scene.py`, `blade_tile`): *the noise looks
really good*, but blades are too short and uniform. It reads as "shaved, trimmed hair" and looks too
fuzzy.
- **Longer blades.** Today it's 5.5-10 cm, 4 segments, lean 5-50°. Move toward a mown-a-few-days-ago
  sward: roughly 8-15 cm, with more droop and curvature toward the tip (more segments where needed),
  some blades folded or lying over, and wider blades mixed in (tall fescue / ryegrass /
  bluegrass mix). Check against photos of mown turf from ~1-10 m. Don't take these numbers as
  given: find turfgrass references (mowing heights for sports and airfield turf, leaf blade widths).
- **Randomise everything that varies on the day.** Draw these per seed through `randomize_field`
  and record them in `scene_meta.json`:
  - mowing height and days since mowing (growth);
  - blade length and width distributions;
  - density;
  - clumping;
  - lean spread;
  - mower-lane width, direction and contrast (lanes can run N-S or E-W, or be missing);
  - species mix;
  - per-blade colour variation (more leaf-spectrum variants than today's 2; vary chlorophyll and
    water with a PROSPECT-like model, staying physically plausible out to 1005 nm);
  - dew or wetness (specular sheen; optional);
  - clippings left on top after mowing (dry, flat, lighter);
  - more tile variants so repetition can't be learned (today: 3 variants × 2 leans × 5 kinds).
- **Keep it physical.** Keep all spectra 395-1005 nm: pbrt returns 0 outside a spectrum's listed
  range, and the B0332 has no IR-cut filter. 72% of the sensor signal on this field is >700 nm
  (`renders/field_nir_base/nir_vs_vis.md`). In the NIR, tan and green turf are close (0.37 vs 0.49),
  so dry patches look flatter than they do to the eye. Don't "fix" that.
- **Show renders as they finish.** Render a few seeds, overhead and tilted, and put them next to
  the user's photos. Ask the user to confirm the look before moving on.

### Part B: a more accurate spray-paint model

**The paint goes over whatever is there** (user, 2026-12-06): tall tufts, mustard, dandelions,
clippings, a noodle. Today the paint is a flat alpha-masked strip at a fixed 6 cm canopy height,
so tall geometry hides it. As a stopgap, `FIELD["weeds_on_marks"]=False` mows a 1 m strip under
every mark. **Remove that stopgap** once paint lands on real geometry.

Research first, with sources, and write it down concisely in `scene/field/SOURCES.md`:
- **How DBVF-type courses get marked.** Inverted marking-paint cans by hand, or a wheeled striper
  (nozzle height, fan angle, walking speed, line width and its spread, overspray, edge
  sharpness). Real marks also have double passes at the start and end, gaps, wobble, drips, and
  re-strokes at ring closures.
- **What paint on grass looks like over time.** Coats only the exposed tops; green shows through
  gaps; turf grows ~0.5-1.5 cm/day, so green tips push up through the paint; mowing after painting
  cuts off the painted tips; rain and dew; fading.
- **Paint optics 395-1005 nm.** Look for measured reflectance of white TiO2 and fluorescent orange
  marking paints. Fluorescent pigments emit; pbrt has no fluorescence. Decide whether to
  approximate it (for example, extra effective reflectance in the emission band, or an
  emission-only layer) and state the error. Check the NIR reflectance of the binder and pigments.
  Also cover film thickness vs opacity: a thin coat is partly transparent over green.
- **Real images.** Find photos of paint on turf (field lining, marking-paint ads, construction
  locates on grass) to validate the look, and ask the user for any.

Then build it. A suggested direction, open to a better one:
- Inside each mark's footprint, replace instanced tiles with unique geometry (blades, weeds, any
  noodle).
- Compute paint deposition by casting rays from the simulated nozzle path (positions, spray-cone
  pattern, passes) onto that geometry. trimesh/embree in Python, or pbrt itself.
- Per face (or per vertex), turn the deposited thickness into paint coverage. Write the painted
  geometry with a paint/plant mix whose amount comes from that coverage. GPU limits apply: mix
  amounts must be image or constant textures, and spectrum `mix` textures crash this GPU build.
  Per-face material splits or baked textures avoid both.
- Then apply ageing: growth since painting (green tips above the paint), an optional mow after
  painting, and fading. Randomise all of it per seed. Keep paint colour as a course option: white
  and fluorescent orange are both plausible, and the RFP doesn't say.

**Done when:**
- Rings and lines look like real paint on grass at 5-30 ft, with tall weeds painted rather than
  hiding the mark.
- The stopgap is gone.
- `scene/evaluate_field.py` still works, and its results are reported against the previous ones
  (`renders/field_scene*/summary.md`, `renders/field_nir_base*/`).
- RESUME/DEVELOPMENT/SOURCES are updated.

## How to run things

1. Write a scene:
   `.venv/Scripts/python.exe scene/write_field_scene.py [--randomize --seed N] [--paint white|fluor_orange] --out scene/<name>`
2. Render:
   `matlab -batch "setenv('FIELD','<name>'); setenv('VIEWS','H_30ft,ABC_30ft'); run('%USERPROFILE%\projects\dbvf_studies\sim2real\scene\render_field.m')"`
   - SPP defaults to 256, which is GPU.
   - NIR build: `pbrt-v4-cu129/build_nir/pbrt.exe`, about 2.3 min per 1344x840 view on the blade
     field.
   - `OUTTAG` together with `PBRT_EXE=...\build\pbrt.exe` gives visible-only.
3. Score: `.venv/Scripts/python.exe scene/evaluate_field.py scene/renders/<name>`. NIR vs visible:
   `scene/nir_ablation.m` + `scene/compare_nir.py`.
4. **Log files:** write each run's log to a new file. A `tail -F` on a log can lock it on
   Windows. Watch for finished frames by polling file timestamps, not by tailing the log.

## Constraints (standing, from the user)

- **GPU safety.**
  - Vet the System log (Kernel-Power 41/1001, WHEA, nvlddmkm, dxgkrnl) before GPU work. Keep CPU
    workers modest (`-j 8`). Run one pbrt at a time.
  - **Never kill MATLAB while its pbrt is rendering on the GPU.** On 2026-12-06 this orphaned a
    pbrt in the NVIDIA driver: it couldn't be killed, `nvidia-smi` hung, and the GPU stayed wedged
    until reboot. **Never terminate a GPU pbrt either**: let it finish (the lint keeps frames
    short), then stop anything else.
- **Repos.**
  - Don't commit sim2real yet.
  - No pushes, remote repos or public posts without approval.
  - Keep the ISET repos (iset3d, isetcam) unmodified and git-clean. Work around them in sim2real.
- **Working style.**
  - Don't reinvent the wheel arbitrarily: prefer established models and data, and cite them.
  - Show renders to the user as they finish. Ask the user whenever a fact about the course or a
    judgement call is theirs.
  - Never handle credentials or sign-ins.
