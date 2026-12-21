# Setting up the GPU renderer on a new Windows machine

Everything needed to rebuild our pbrt-v4 NIR renderer and run it safely, from a bare Windows 11 machine
with an NVIDIA GPU. The reference is the DBVF laptop, captured on 2026-12-15. The source is fully in this
repo: [`pbrt-win/patches/`](pbrt-win/patches/) holds 44 patches on ISET's fork at db02147. Applied in order,
they give git tree `994e2fa` (`53877ce` before patches 0014-0044 on 2026-12-21; `9b82980` before patches 0012-0013 on 2026-12-18; `6a0d5da`, the laptop's pbrt source checked 2026-12-15, plus patch 0011, sequence
mode, which leaves normal renders bit-identical). Before 2026-12-15 the tree was
`30c879a`; the only difference is a user-folder default in two build scripts, now `%USERPROFILE%` (no compiled
source changed, so the verification below still holds).

**Verified 2026-12-15:** a fresh build from these patches rendered the test frame with 61-band radiance
bit-identical to the laptop's production `build_nir_k16` (all 68,866,560 values), and every camera image
pixel-identical. Patch 0010 fixes a latent upstream bug found in that test: the embedded OptiX code
wasn't null-terminated, so a rebuild could fail at startup with `Invalid PTX input` (OptiX 7200).

The rules that apply throughout ([`COMPATIBILITY.md`](COMPATIBILITY.md)):
- check every version pair against official sources first;
- do a small test before any sweep;
- **never kill a running GPU pbrt**.

## Reference machine (what is known to work)

| item | reference laptop (2026-12-15) | notes for another machine |
|---|---|---|
| GPU | RTX 5080 Laptop, Blackwell, sm_120, 16 GB | RTX 5090 is also Blackwell / sm_120: same build flags. Other generations: set `S2R_SM` (e.g. sm_89 for RTX 40) and re-check the matrix |
| NVIDIA driver | 621.47 (field-proven; 621.24 before) | any driver ≥ 576.02 supports CUDA 12.9. Note the installed version in your notes |
| Windows GPU settings | TDR at Windows defaults (no `Tdr*` registry overrides), hardware-accelerated GPU scheduling at the Windows default (no `HwSchMode` override), driver model WDDM, compute mode Default | **don't** change TDR or scheduling. Our renders are designed to fit the defaults |
| display | the NVIDIA GPU also drives the desktop | on a desktop, plug the monitor into the motherboard (integrated GPU) if possible, so pbrt has the dGPU to itself. On the laptop, desktop sharing contributed to the 2026-12-06 driver hang |
| CUDA toolkit | 12.9.0 (nvcc V12.9.41) at `C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v12.9` | newer CUDA (13.x) installed side by side is fine. The build pins 12.9. CUDA 13.4 gave black images (see `pbrt-win/ARCHIVE_*`) |
| OptiX SDK | 8.0.0 at `C:\ProgramData\NVIDIA Corporation\OptiX SDK 8.0.0` | headers only, at build time. Downloading it needs an NVIDIA developer account (the person signs in) |
| C++ compiler | MSVC v143 **14.44.35207**, installed in Visual Studio 18 (2026) Community, plus that VS's bundled CMake and Ninja | CUDA 12.9 supports the VS 2022 (v143) toolsets. The script calls `vcvars64.bat -vcvars_ver=14.44` |
| GSL | 2.8#2 from vcpkg commit `2b79905a`, triplet `x64-windows-static-md` | required: pbrt's CMakeLists links it |
| pbrt submodules | pinned by db02147, no local changes | `git clone --recursive` gets them |
| build | Release, Ninja, `-DPBRT_NIR_1000 -DPBRT_S2R_LAMBDA_PER_RAY=16`, `PBRT_GPU_SHADER_MODEL=sm_120`, `PBRT_CUDA_MAXRREGCOUNT=255`, `-j 8` | exactly what `build_win_gpu_cu129_nir.cmd build_nir_k16 16` does |

## Steps

1. **NVIDIA driver.**
   - Install the current Game Ready or Studio driver from nvidia.com.
   - **Check:** `nvidia-smi` lists the GPU, driver ≥ 576.02, `compute_cap` 12.0 for RTX 50-series.
2. **Visual Studio.**
   - Install Visual Studio 2022 Community, or Visual Studio 2026 (18) Community like the reference.
   - Tick these individual components:
     - "MSVC v143 – VS 2022 C++ x64/x86 build tools (**v14.44**)";
     - "C++ CMake tools for Windows" (provides the bundled CMake and Ninja the script uses);
     - a Windows 11 SDK.
   - **Check:** the folder `<VS root>\VC\Tools\MSVC\14.44.*` exists.
3. **CUDA 12.9.0.** From NVIDIA's CUDA toolkit archive, install the toolkit. Skip the bundled driver
   if a newer one is already installed.
   - **Check:** `"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v12.9\bin\nvcc.exe" --version` prints release 12.9.
4. **OptiX SDK 8.0.0.** From NVIDIA's OptiX legacy downloads page; it needs a developer login.
   - **Check:** `...\OptiX SDK 8.0.0\include\optix.h` exists.
5. **GSL through vcpkg**, at the reference commit:
   ```powershell
   git clone https://github.com/microsoft/vcpkg.git C:\vcpkg
   git -C C:\vcpkg checkout 2b79905a
   C:\vcpkg\bootstrap-vcpkg.bat -disableMetrics
   C:\vcpkg\vcpkg install gsl:x64-windows-static-md
   ```
   **Check:** `C:\vcpkg\installed\x64-windows-static-md\lib\gsl.lib` exists, and
   `vcpkg list` shows `gsl:x64-windows-static-md 2.8#2`.
6. **pbrt source:**
   ```powershell
   git clone --recursive https://github.com/scienstanford/pbrt-v4.git pbrt-v4-s2r
   cd pbrt-v4-s2r
   git switch -c sim2real db02147
   git submodule update --init --recursive
   git -c user.name="you" -c user.email="you@example.com" am <path>\sim2real\renderer\pbrt-win\patches\*.patch
   ```
   - **Check:** `git rev-parse HEAD^{tree}` prints `994e2fa06d17c514e4b6d2c3a9e5476b64d9410f`. That
     proves the source is identical to the reference.
   - Never push this tree anywhere: it's a fork of a third-party repo.
7. **Build** (about 3 min on the reference). Set only the paths that differ from the reference:
   ```bat
   set S2R_VS=C:\Program Files\Microsoft Visual Studio\2022\Community
   set S2R_GSL=C:\vcpkg\installed\x64-windows-static-md
   rem optional: S2R_CUDA, S2R_OPTIX, S2R_SM (default sm_120)
   sim2real\build_win_gpu_cu129_nir.cmd build_nir_k16 16
   ```
   **Check:** `build_nir_k16\pbrt.exe` exists. The script stops early, with a clear message, if CUDA,
   OptiX, GSL or VS is missing.
8. **Point sim2real at it:** in `config/sim2real.local.json`, list `build_nir_k16\pbrt.exe` first, with `"bands": 61`.
9. **GPU safety gates.** Nothing to install: `matlab/+s2r/private/gpu_preflight.ps1` and `host_preflight.ps1`
   run before every render. They refuse to start a render if:
   - another pbrt is running;
   - `nvidia-smi` doesn't answer within 15 s;
   - the driver, WHEA or Kernel-Power has logged errors since boot;
   - there isn't enough free VRAM or host memory.

   The VRAM budget is the card's VRAM − 3 GiB, read from `nvidia-smi`, so a 32 GB card gets 29 GiB
   automatically. Keep `PBRT_MAX_SAMPLES=327680` until a small test shows a bigger queue helps on that GPU.
10. **Renderer check** (about 1 min). In MATLAB, after `startup_sim2real`:
    `addpath('tests/renderer_check'); check_renderer`. It renders one fixed frame and compares it with the
    laptop's reference.
    - **IDENTICAL**: bit-exact.
    - **CLOSE**: same physics, different noise pattern. This is fine for sweeps; note it in reports.
    - **DIFFERENT**: stop.

    Even on the reference laptop, the same build sometimes draws a different noise pattern for the frame:
    about 1% per pixel, with brightness unchanged. Seen 2026-12-15, cause not yet known.
11. **First renders:** [`../docs/HANDOFF_test_render.md`](../docs/HANDOFF_test_render.md) section 4,
    option A, then one frame of option C. Read the `[render]` log line: `--gpu`, and `status 0`.
12. **What comes next:**
    - Finish the time-of-day sweep: [`../docs/HANDOFF_test_render.md`](../docs/HANDOFF_test_render.md) section 6.
    - Then the next task: [`../docs/prompts/10-cpu-gpu-pipelining.md`](../docs/prompts/10-cpu-gpu-pipelining.md)
      (CPU/GPU pipelining). Read it and its hard rules before starting.

## If something goes wrong

- **pbrt hangs or the screen freezes:** don't kill pbrt or MATLAB. Wait. On 2026-12-06 the driver
  recovered without a reboot in about 40 min. Then read the System event log (nvlddmkm, WHEA) before the
  next render.
- **Black or all-zero images:** wrong CUDA version (13.x) or a miscompile. Rebuild with CUDA 12.9 and
  MSVC 14.44 exactly.
- **The lint refuses a scene:** that's the safety layer working. Read its message; don't bypass it.
