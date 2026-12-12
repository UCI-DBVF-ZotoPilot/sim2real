# Research prompt 04: render speed-up for sequence studies

Written 2026-12-08. Goal: a ranked, evidence-backed plan for making rendered **sequences** (frame
following at the camera's real 100 FPS) affordable, without leaving pbrt-v4 + ISET3d + ISETCam unless the
evidence clearly says otherwise.

## Why

One frame of `s2r.renderPayloadPoses` costs ~62 s (pbrt ~40 s of it, see `docs/performance.md`). A 6 s
descent at 100 FPS is 600 frames, ~10 hours. The 40-frame descent we can afford is 6.5 Hz, so the
payload moves ~15x further per frame than in flight, which makes the tracker test unrepresentative.

## Context to read first (all local)

- `docs/performance.md`: measured stage times, the two pbrt patches already done, open options.
- `matlab/+s2r/twinRender.m`, `renderLocal.m`, `readRadianceEXR.m`, `renderPayloadPoses.m`,
  `ov9281Sensor.m`, `mjpegStage.m`: the per-frame chain (pbrt, EXR read, distortion warp, Gaussian
  defocus, OV9281 sensor + tone curve + AE, MJPEG).
- `renderer/pbrt-win/README.md` and `renderer/pbrt-win/patches/`: our pbrt changes.
- pbrt tree `%USERPROFILE%\projects\pbrt-v4-cu129` (branch `sim2real`): `src/pbrt/film.{h,cpp}`
  (GBufferFilm channels, and whether `SpectralFilm` exists), `src/pbrt/util/spectrum.h`,
  `src/pbrt/sim2real/spectral_range.h` (NSpectrumSamples = 61, 395-1005 nm), `src/pbrt/wavefront/`,
  `src/pbrt/cmd/imgtool.cpp` (`denoise-optix`).
- ISET3d / ISETCam sources (MATLAB path from `startup_sim2real.m` / `config/sim2real.local.json`):
  how ISET3d writes the film block and reads EXRs; whether it knows a `spectral` film.
- Assets with spectra: sun/sky (`s2r.sunSkySpectra`), grass and paint reflectances, OV9281 QE, lens
  transmission (search `assets/`, `camera/`, `docs/sensor/`).
- Trajectory and render output examples: `../tracking_tests/frame_following/` (pose.json format,
  `make_trajectory.py` motion numbers).

## Questions

### A. Keyframes + depth-based reprojection (first priority)

Render a full spectral keyframe every N frames; synthesise in-between frames by warping the keyframe
radiance to the in-between camera pose using per-pixel depth; run the full ISETCam chain on every frame.

1. What geometry channels does our pbrt film write (P, depth, normals, albedo)? Exact channel names, and
   whether they are averaged over pixel samples (edge pixels mixing payload and grass depth).
2. Scene physics: which surfaces are view-dependent (grass DiffuseTransmission, paint, any specular)?
   Sun and sky are fixed, so diffuse radiance is view-independent; quantify what breaks (specular,
   disocclusion around the 0.4 m payload, grass-blade parallax, Monte Carlo noise becoming correlated).
3. Known methods and existing implementations (do not reinvent): depth-image-based rendering, forward
   splatting vs backward warping, two-keyframe blending for disocclusions, render-time reprojection in
   real-time graphics. Name libraries already usable from our Python venv or MATLAB (OpenCV `remap`,
   PyTorch `grid_sample`, Kornia, ...), with versions.
4. Keyframe spacing for our trajectories: how much overscan margin a keyframe needs for the camera
   translation between keyframes, and how scale change during descent limits spacing (resampling blur).
   Derive N from the descent in `make_trajectory.py` for a stated error budget.
5. Motion blur at 100 FPS: exposure from pose.json `exposure_s`; can sub-frame warps model it?
6. Where in the chain to warp: the 61-band radiance before ISETCam (memory/time per frame), or later.
7. Validation design, small scale first: pbrt truth at in-between poses vs warped frames, compared
   against the run-to-run noise floor, plus tracker outcome equality. Expected speed-up with the
   arithmetic shown.

### B. Spectral band count / wavelength sampling (second priority)

1. Our build makes every ray carry 61 fixed wavelengths. Does the pbrt tree have upstream pbrt-v4's
   `SpectralFilm` (rays carry 4 stochastically sampled wavelengths, film bins N buckets)? Could the
   wavelength sampling be importance-sampled by sun x QE? Cost of noise per band vs per mono DN.
2. Alternatively a coarser fixed grid (31 / 21 / 16 bands over 395-1005 nm). How smooth are the inputs?
   Run a CPU-only numeric test if the spectra are available: integrate sun x reflectance x QE (x lens)
   on the 61-band grid vs coarser grids, report the DN error for grass, white paint, black paint.
3. Everything downstream that scales with band count (EXR size and read, `oiCompute` OTF per band,
   distortion warp 61 x `interp2`). For a mono sensor, can bands be collapsed before the blur and warp
   (is the defocus Gaussian wavelength-dependent in `twinRender.m`)?
4. Which changes need a pbrt rebuild vs only config; what ISET3d must learn.

### C. Everything else, ranked

At minimum: fixed per-frame cost (pbrt start-up, BVH builds 2.5 s, safety gates ~6.7 s, `piRead` per
frame in `renderPayloadPoses`), one pbrt process rendering many cameras (patch feasibility), fewer spp
+ OptiX denoiser (`imgtool denoise-optix`: inputs it needs, applicability to spectral or mono data),
adaptive sampling, lower film resolution where acceptable, the open options table in performance.md.

### D. Renderer alternatives, evidence only

Published benchmarks or credible reports comparing pbrt-v4 GPU with Mitsuba 3 (CUDA, spectral, multi-
band film) or other spectral GPU renderers. Is there evidence any is several times faster at equal
spectral fidelity in 395-1005 nm? RGB-only engines are out (grass red edge, no IR-cut filter) unless you
find evidence otherwise.

## Rules

- Research and CPU-only analysis. **No GPU jobs, no pbrt or MATLAB renders, no builds, no installs.** A
  GPU render may still be finishing on this machine.
- Do not modify any repo (sim2real, payload_vision, tracking_tests, pbrt tree, ISET). No git writes, no
  pushes. Scratch files only in the scratchpad directory given to you.
- Do not open `ae_probe` frames (they show a private room) or anything on the phone.
- Cite: local evidence as `path:line`; external evidence as URLs; mark anything unverified as such.

## Deliverable

A Markdown report: for each candidate, the mechanism, evidence, expected saving per frame and per
600-frame sequence (arithmetic from the measured numbers), fidelity risk, the smallest test that proves
it, effort, and dependencies. End with a phased plan, ordered by saving per unit of risk, starting with
A and B.
