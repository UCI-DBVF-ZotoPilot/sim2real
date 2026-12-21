# Our pbrt-v4 build: source of truth

The renderer is pbrt-v4 as forked by ISET (`scienstanford/pbrt-v4` @ db02147, Apache-2.0),
plus the commits in [`patches/`](patches/):
- 0001 is the upstream mmp/pbrt-v4 b3428aa MSVC fix, by its original author;
- 0002-0044 are our changes (0009: the build script takes machine paths from `S2R_*` variables;
  0010: null-terminate the embedded OptiX PTX, a latent upstream bug that broke a rebuild on 2026-12-15;
  0011: sequence mode, one pbrt process for many frames of one scene, `PBRT_S2R_SEQUENCE`;
  0012: sequence mode writes each frame's EXR on a host thread while the next frame renders;
  0013: MixMaterial picks by a stable id, not memory addresses, so repeat renders are bit-identical,
  `PBRT_S2R_STABLE_MIX=0` restores upstream;
  0014-0044, shipped 2026-12-21: the speed series P-001..P-027 (bit-identical to 0013 at the defaults;
  opt-ins `PBRT_S2R_SAMPLES_IN_FLIGHT`, `PBRT_S2R_NEE_SKIP_UNIFORM_SKY`, `PBRT_S2R_EXR_COMPRESSION=none`,
  8 wavelengths per ray as a separate build; 0014 holds guarded CUDA 13 API fixes, the build stays on 12.9).

Our code lives in its own files, under `src/pbrt/sim2real/`. The upstream files only call
into it, and each call is marked `sim2real:`. The patches add a README in that folder with
the full list of changes.

On this laptop the tree is `%USERPROFILE%\projects\pbrt-v4-cu129`, on its local branch
`sim2real`. Both git remotes there have their push URLs disabled.

## Rebuilding the tree elsewhere

```powershell
git clone https://github.com/scienstanford/pbrt-v4.git --recursive
cd pbrt-v4
git switch -c sim2real db02147
git am <path to sim2real>\renderer\pbrt-win\patches\*.patch
git rev-parse HEAD^{tree}     # must print 994e2fa06d17c514e4b6d2c3a9e5476b64d9410f
sim2real\build_win_gpu_cu129_nir.cmd build_nir_k16 16   # production: 61-band film, 16 wavelengths per ray
sim2real\build_win_gpu_cu129_nir.cmd                    # -> build_nir\pbrt.exe (61 per ray, the original)
```

Full setup on a new machine (driver, CUDA, OptiX, VS toolset, GSL through vcpkg, build, checks):
[`../SETUP_WINDOWS_GPU.md`](../SETUP_WINDOWS_GPU.md). The toolchain and its compatibility checks are in
[`../COMPATIBILITY.md`](../COMPATIBILITY.md).

`ARCHIVE_cuda13.4_black-image_attempt.patch` is the failed CUDA 13.4 attempt, kept for the record
(`docs/DEVELOPMENT.md`).

After changing the tree, re-export the series:
`git -C <tree> format-patch -o <sim2real>\renderer\pbrt-win\patches db02147..sim2real`.
