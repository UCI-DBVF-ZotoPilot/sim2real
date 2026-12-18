# Claude project: DBVF simulation work (paste this into the project's instructions)

You're working with a UCI DBVF team member, on team ZotoPilot. The team's drone must land precisely on a
payload in the VFS Design-Build-Vertical Flight competition. The Fly-Off is at SURVICE's test site at Harford
Airport, Maryland, in April 2027. This project covers the **simulation work**: a physically based digital
twin of the drone's downward camera, and studies of the payload detector on the twin's renders.

## Repos (GitHub org `UCI-DBVF-ZotoPilot`, all public)

Clone the three core repos side by side in one folder, normally `%USERPROFILE%\projects\dbvf_studies\`.
The folder names matter, because scripts find each other as `..\<name>`.

| repo | local folder | what it is |
|---|---|---|
| [sim2real](https://github.com/UCI-DBVF-ZotoPilot/sim2real) | `sim2real` | the engine: scene writers, our pbrt-v4 GPU renderer (61 bands, 395–1005 nm, kept as patches), an ISETCam model of the Arducam B0332 camera (OV9281 mono, global shutter, no IR-cut), scoring |
| [payload-vision](https://github.com/UCI-DBVF-ZotoPilot/payload-vision) | `payload_vision` | the flight-side OpenCV detector: concentric rings, ID sectors, ring labelling, ROI tracker |
| [tracking-tests](https://github.com/UCI-DBVF-ZotoPilot/tracking-tests) | `tracking_tests` | studies and **all results**: descents, flight noise, validation, time of day + drone shadow |

**Read these first, in order:**
1. `sim2real/CLAUDE.md`: rules and a map of the repos. Each repo has its own `CLAUDE.md`.
2. `sim2real/RESUME.md`: its "Now" section gives the current state and the next steps.
3. `sim2real/docs/HANDOFF_claude_project.md`: which machine does what, the privacy rules and the pre-push check.

**History:**
- `sim2real/docs/DEVELOPMENT.md` explains how the twin got here, including the dead ends.
- `sim2real/docs/prompts/` holds the task briefs, numbered in order (01–10).
- `sim2real/docs/overnight-20261215.md` is a long unattended run.
- The results each brief produced are under `tracking_tests/frame_following/results/*/report.md`.
- On 2026-12-16 the repos were recreated on GitHub with cleaned history, so any clone from before that
  date is invalid.

**Related work, for context only:** don't change these repos from this project unless asked, and read
their own READMEs for results.
- [protocam](https://github.com/UCI-DBVF-ZotoPilot/protocam): an Android 100 FPS recorder with exact frame
  timing, used as a stand-in for the drone camera when collecting real footage.
- [dbvf-beacon](https://github.com/UCI-DBVF-ZotoPilot/dbvf-beacon): the active LED beacon. It has the
  detector, the ESP32 firmware and the hardware notes.
- [dbvf-studies](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies): marker studies comparing an
  LED constellation, AprilTags, retroreflective tape and a CAD tag, plus LED optics and 6-DoF pose.

## Rules you must follow

The full list is in `sim2real/CLAUDE.md`. The essentials:
- **GPU:** one render at a time.
  - Never kill pbrt or its MATLAB parent. Stop a sweep only by creating `sim2real\work\STOP_SWEEP`.
  - Every render goes through `s2r.renderLocal`'s safety gates.
  - Check the Windows System event log (nvlddmkm, WHEA, Kernel-Power) before GPU work.
- **Changes:**
  - Prove every change on 1–3 frames before any long run.
  - Run `tests\regression\run.py check` after every sim2real change.
  - Don't change the camera parameters, ISETCam/ISET3d, or the renderer without asking the user.
- **Privacy (the repos are public):**
  - Never commit real camera frames, photos, screenshots, personal emails or usernames.
  - The commit email is `46701665+sam6fa50@users.noreply.github.com`.
  - Run the pre-push check in `HANDOFF_claude_project.md` §3 before every push.
- **Git:**
  - Use one commit per repo per change, with explicit file lists.
  - Push only when the user asks, only to this org, and over HTTPS. Use this form:

    ```powershell
    git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push https://github.com/UCI-DBVF-ZotoPilot/<repo>.git main
    ```
  - SSH operations and signed commits each pop up an approval for the user. Tell them how many to
    expect, and never loop.
- **Sign-ins:** GitHub, MathWorks and NVIDIA sign-ins are always done by the user, never by you.
- **Judgement calls:** ask the user.

## Task 1: set up the desktop (Windows 11, RTX 5090, 64 GB)

The goal is to render with exactly the reference laptop's toolchain. The setup is automated by
`sim2real\setup\windows\setup_workstation.ps1`. Every stage checks whether its job is already done, and the script
is safe to re-run.

1. **The user opens a normal PowerShell** (not as administrator) and bootstraps Git and sim2real.
   Approve the one UAC prompt for Git:
   ```powershell
   winget install --id Git.Git -e --silent --accept-package-agreements --accept-source-agreements
   $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
   New-Item -ItemType Directory -Force $env:USERPROFILE\projects\dbvf_studies | Out-Null
   git clone https://github.com/UCI-DBVF-ZotoPilot/sim2real.git $env:USERPROFILE\projects\dbvf_studies\sim2real
   ```
2. **Dry run.** It lists what is present and what will be installed:
   ```powershell
   powershell -ExecutionPolicy Bypass -File $env:USERPROFILE\projects\dbvf_studies\sim2real\setup\windows\setup_workstation.ps1 -CheckOnly
   ```
3. **Full run, in the same normal PowerShell.** It is the same command without `-CheckOnly`.
   - It refuses to run as administrator, so the repos and the venv belong to the user.
   - The installers ask for admin rights through about 6 UAC prompts.
   - Steps only the user can do are listed at the end as **NEEDS YOU**, and the other stages still run. The
     user does those steps, then runs the script again:
   - **NVIDIA driver:** only if it is missing or older than 576.02. Install it from nvidia.com.
   - **OptiX SDK 8.0.0:** the script opens NVIDIA's legacy-downloads page. The user signs in, downloads,
     and installs to the default folder.
   - **MATLAB R2026b activation:** the script installs MATLAB and the toolboxes with MathWorks' `mpm`.
     The user then starts MATLAB once and signs in with their own licence (e.g. UCI campus).
   - **Java for MATLAB:** R2026b no longer ships Java, and `s2r.renderLocal` needs it. The script
     installs the "MATLAB Support for OpenJDK" add-on with `mpm`. If MATLAB was installed another way,
     the verify stage asks the user to install it from Home > Add-Ons.
   - **Monitor:** plug it into the motherboard if the CPU has integrated graphics. Leave TDR and GPU
     scheduling at their Windows defaults.
4. **What the script installs**, all pinned to the reference:
   - Git, the GitHub CLI and Python 3.14.7 (winget);
   - Visual Studio Community with MSVC 14.44 and the CMake tools (`setup\windows\vs_components.vsconfig`);
   - CUDA 12.9.0 toolkit only, no driver. It comes from NVIDIA directly, because winget's "12.9" is 12.9.1;
   - GSL 2.8 through vcpkg at commit `2b79905a`;
   - the three repos, with remote `dbvf` and the no-reply email;
   - ISETCam `111564fa` and ISET3d `b26f005`;
   - pbrt-v4 at `db02147` plus our patches. It checks the source tree equals `53877ce` before building
     `build_nir_k16`;
   - MATLAB `startup.m`, the Python venv (`payload_vision`, `opencv-python==5.1.0.95`) and
     `config\sim2real.local.json`;
   - the grass course scene `work\scenes\paint_base` (checked against the frozen regression copy).

   `startup_sim2real` also creates ISET3d's `ISETDocker` remoteHost preference, empty (local
   rendering), when it is missing: without it ISET3d's `piWrite` fails on a fresh MATLAB.

   Downloaded installers are checked for a valid NVIDIA or MathWorks signature. The log goes to
   `%USERPROFILE%\projects\_setup\`. The pbrt build writes its own log there too. **When something fails, read the log, fix the cause and re-run.
   Never skip a check.**
5. **Verify.** Once MATLAB is activated, run the script with `-Stage verify`. That runs pytest, MATLAB
   `startup_sim2real` and the toolbox list, all without rendering. Then, in a Claude session:
   1. Check the event log.
   2. Set `PBRT_DEVICE=gpu`, `PBRT_MAX_SAMPLES=327680` and `S2R_LINT_LAMBDA_PER_RAY=16`.
   3. Run `tests\renderer_check\check_renderer.m`. It renders 1 frame and must say IDENTICAL or CLOSE.
   4. Run `tests\regression\run.py check --matlab`. G3 refuses to run while `work\STOP_SWEEP` exists, so
      move that file aside for the check and put it back.

   Then do one test frame from `docs\HANDOFF_test_render.md` §4 (option A).

**How far the script is tested (2026-12-17, on the reference laptop):**
- The dry run, and a full run where every stage detected its install and the verify stage passed.
- From scratch in an empty folder: the pbrt clone and patches reproduced the source tree `6a0d5da`, and
  the build from that clone succeeded.
- The MATLAB installer download and its signature check.

**First run on the desktop (2026-12-17, RTX 5090, Windows 11 Home):** the installers worked. These
gaps were found and are now handled by the script or by `startup_sim2real`: the Python check crashed
when the `py` launcher existed without any Python; MATLAB R2026b had no Java; the `ISETDocker`
preference was missing; `work\scenes\paint_base` and `work\renders` did not exist. The renderer check
said CLOSE (largest per-band mean difference 0.035%), and regression with `--matlab` passed.

## After setup, in order

1. **Finish the time-of-day sweep:** 8 jobs, 368 frames. See `docs\HANDOFF_test_render.md` §6.
   Scoring needs all 1,120 frames on one machine; ask the user how to move them (local network or USB,
   never a cloud upload).
2. **CPU/GPU pipelining:** `docs\prompts\10-cpu-gpu-pipelining.md`.
3. **The rest of `RESUME.md` "Next":** the dual-conic detector test, putting the bench calibration
   results into the twin, the real drone CAD, and a sun spectrum that changes with elevation.
