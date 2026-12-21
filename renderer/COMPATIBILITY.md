# Renderer toolchain: compatibility matrix (checked 2026-12-06; driver updated 2026-12-15)

Setting up another machine: [`SETUP_WINDOWS_GPU.md`](SETUP_WINDOWS_GPU.md).

Rule: check every pair against official sources before relying on the stack; field-test on this
machine; re-check after any driver, toolkit or OS update.

| component | version |
|---|---|
| GPU | RTX 5080 Laptop GPU, Blackwell, compute capability 12.0 (sm_120), 16 GB (16303 MiB) |
| display | Windows WDDM; the NVIDIA GPU is shared with the desktop; TDR at Windows defaults (2 s) |
| driver | 621.47 installed by 2026-12-15 (install date not recorded), field-proven by that day's sweeps; 621.24 (Windows 32.0.16.2124, dated 2026-11-06) when this matrix was checked |
| CUDA toolkit | 12.9 |
| OptiX SDK | 8.0.0 |
| host compiler | MSVC 14.44.35207 (VS 2022 v143 toolset, installed under VS 18) |
| pbrt | ISET fork db02147, plus upstream b3428aa (MSVC device-miscompile fix), plus our patches (branch `sim2real`, exported to `pbrt-win/patches/`; our code in `src/pbrt/sim2real/`): any band count / `PBRT_NIR_1000` (61 bands), `PBRT_MAX_SAMPLES` (queue cap), g-buffer film in device memory, `PBRT_CUDA_MAXRREGCOUNT` (255 in the NIR build) |
| OS | Windows 11 Pro 10.0.26300 |

| pair | status | source |
|---|---|---|
| CUDA 12.9 ↔ driver 621.24 | **documented OK**: CUDA 12.9 GA needs Windows driver ≥ 576.02 | CUDA 12.9 release notes, Table 3 (docs.nvidia.com/cuda/archive/12.9.0) |
| CUDA 12.9 ↔ sm_120 | **documented OK**: sm_120 needs CUDA ≥ 12.8 (PTX 8.7) | CUDA release notes; arnon.dk sm/gencode table |
| CUDA 12.9 ↔ MSVC 14.44 | **documented (family)**: VS 2022 17.x (MSVC 193x) supported; 17.14 not named individually | CUDA Windows installation guide, compiler table |
| OptiX SDK 8.0 ↔ driver 621.24 | **documented OK**: OptiX 8.0 needs R535+; drivers keep older OptiX ABIs (9.1 dropped only OptiX 6) | OptiX legacy downloads page; OptiX 9.1 notes (R590 drops OptiX 6) |
| OptiX SDK 8.0 ↔ Blackwell | **UNDOCUMENTED**: OptiX 9.0 (R570) is the first release that advertises Blackwell features; no statement that 8.0 apps fail or work | OptiX 9.0 release forum thread |
| pbrt-v4 GPU ↔ Windows | upstream supports it; the MSVC miscompile needed b3428aa; no Blackwell reports | mmp/pbrt-v4 issues #100, #124 |
| pbrt spectrum `mix` texture ↔ this build (GPU) | **KNOWN-BAD**: illegal memory access (Xid 13), 2026-12-06 | our bisect (lint_pbrt_gpu.py KNOWN_CRASH) |
| pbrt cylinder/disk shapes ↔ this build (GPU) | **untested**: not allowed until proven in a small scene | lint allowlist |
| pbrt image textures `"encoding"` ↔ GPU | **KNOWN-DIFFERENT (silent)**: the GPU always sRGB-decodes 8-bit and 16-bit image maps and ignores `"encoding"`; the CPU honours it. A `"linear"` map reading 0.502 on the CPU reads 0.217 (= 0.502^2.2) on the GPU, so all earlier GPU mix amounts (dry/soil/speckle maps, old paint alpha) were biased low. **Fix:** store maps sRGB-encoded and use the default encoding (`save_map` in write_field_scene.py), which reads back identically on both devices (t9: 0.1716 CPU and GPU, reference 0.1712). The lint now rejects any non-sRGB imagemap encoding. | pbrt `textures.cpp`: `GPUFloatImageTexture` / `GPUSpectrumImageTexture` set `texDesc.sRGB = 1`; our bisect `scene/lint_tests/mix_bisect` t1-t9 (2026-12-06) |

**Field evidence on this machine:**
- Dozens of GPU renders completed correctly on 2026-12-06: payload, flat and blade field, and the
  61-band NIR field (137 s, about 8.9 GB in use).
- The failures were all ours:
  - eight known-bad spectrum-mix runs (Xid 13/153 bursts, 18:43-19:02);
  - then pbrt was terminated mid-render, which left an unkillable process and a hung
    `nvidia-smi` for about 40 min; the driver recovered without a reboot.

- 2026-12-08: `build_nir_s2r` (all patches; clean build of branch `sim2real`) matched the original
  `build_nir` within the run-to-run noise on the payload scene (GPU and CPU) and on a grass pose,
  with no faults (`docs/performance.md`).

- 2026-12-15: a fresh K16 build from the exported patches crashed at startup (`Invalid PTX input`, OptiX
  7200, pbrt exited cleanly, no driver event). Cause: the embedded PTX wasn't null-terminated and was read with
  `strlen`. Fixed by patch 0010 (`bin2c --padd 0`). The fixed build matched the production renderer bit for bit.
  The production `build_nir_k16` still lacks 0010 and works only because a zero byte happens to follow the
  array; rebuild it before relying on it after any toolchain change.

- 2026-12-18: patch 0011 (sequence mode), built on the desktop RTX 5090 (driver 621.47). Without
  `PBRT_S2R_SEQUENCE` it matched the production `build_nir_k16` bit for bit. In sequence mode each frame
  matched its one-frame render bit for bit. Renderer check: CLOSE (0.041%). No driver events.
  `build_nir_k16` was then rebuilt from this tree (so it now has 0010 and 0011). It gave the same
  bits as the tested build in sequence and per-frame renders, and the same renderer check.

- 2026-12-18: patches 0012 (sequence mode writes each EXR on a host thread from a pinned copy of the film)
  and 0013 (MixMaterial picks by a creation-order id instead of memory addresses, on by default,
  `PBRT_S2R_STABLE_MIX=0` restores upstream), same toolchain (CUDA 12.9, OptiX 8.0, driver 621.47, RTX 5090).
  Sequence frame time 4.54 -> 3.40 s. Before 0013, two renders of a scene with mix materials differed run to
  run (allocation addresses); with it, repeat renders are bit-identical, CPU and GPU. Checks against a
  control build (production source + 0013 only): per-frame, sequence, keyframe and CPU white-reference
  renders 0.0000 DN; vs the 61-band reference DN RMS 0.414, mean 0.0000, same as before. A failed EXR write
  makes pbrt exit 1 with an error after the finished frames; MATLAB then errors cleanly. Renderer check:
  CLOSE (0.037%; the previous exe 0.041% on the same run). `build_nir_k16\pbrt.exe` was replaced by this
  build; the previous exe is `build_nir_k16_p0011\pbrt.exe`, listed second in `config/sim2real.local.json`.
  Tested on its own and not shipped: CUDA 13.5 + OptiX 9.1 (bit-different beyond rounding, ~2.6% faster,
  within noise) and OptiX 9.1 on CUDA 12.9 (bit-identical, same speed).
- **2026-12-21: patches 0014-0044 (speed series P-001..P-027), tree `994e2fa`, same toolchain (CUDA 12.9 +
  OptiX 8.0, VS 14.44, sm_120, rr 255).** Built Release with `PBRT_S2R_LAMBDA_PER_RAY=16` (`build_nir_k16`) and
  `=8` (`build_nir_k8`, opt-in). Checks on the RTX 5090, driver 621.47: 9-frame sequence, all channels,
  bit-identical to the reviewed lander builds (`nx_P027_k16`, and `nx_P025_k8` for K8); 61-wavelength oracle
  (`build_nir_s2r`, ref61, 3-frame e2e through the merged MATLAB code) DN RMS 0.4141, mean +0.0001, the same
  at 1 and 4 samples in flight; renderer check CLOSE 0.0372%. pbrt alone: 1.19 s/frame (K16, 4 in flight,
  128 spp) against 3.3 s for 0013. VRAM peak 13.9 GiB (K16) / 12.3 GiB (K8) at 4 in flight. The previous exe
  is `build_nir_k16_p0013\pbrt.exe`, listed second in `config/sim2real.local.json`. Opt-ins (environment):
  `PBRT_S2R_SAMPLES_IN_FLIGHT`, `PBRT_S2R_NEE_SKIP_UNIFORM_SKY=1` (sun-only light sampling),
  `PBRT_S2R_EXR_COMPRESSION=none`; the production sweep entry point sets them (tracking_tests
  `time_of_day/run_sweep_session.ps1`). Patch 0014 carries guarded CUDA 13 API fixes; CUDA 13.5 stays deferred.

**Open risk and decision:** OptiX 8.0 on Blackwell is undocumented but field-proven for our feature
set. Moving to OptiX 9.x would make every pair documented, but needs pbrt-side changes
(`optixTrace` restrictions in callables) and its own small-first validation. Revisit this if any
GPU fault occurs that our own lint and preflight can't explain.

**Safety layers in the code:**
- `scene/lint_pbrt_gpu.py`: allowlist of proven features, known crashers, spectral range, and a
  memory/time budget calibrated from the source and one measured peak.
- `scene/gpu_preflight.ps1`: refuses to launch when another pbrt is running, when `nvidia-smi`
  doesn't answer within 15 s, or when the driver, WHEA or Kernel-Power has logged errors since
  boot.
- `scene/piRenderLocalWin.m`: runs both of the above, sets `PBRT_MAX_SAMPLES=524288`, logs peak
  VRAM to `renders/vram_log.csv`, and has no timeout and no kill path.
