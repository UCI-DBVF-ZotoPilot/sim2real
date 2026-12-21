# CLAUDE.md: sim2real (DBVF digital twin engine)

Read this first, then `RESUME.md` ("Now" section) for the current state and next steps.

## The three repos (siblings under one folder, e.g. `dbvf_studies/`)

| repo | role | entry points |
|---|---|---|
| `sim2real` (this) | **engine**: scene writers, our pbrt-v4 NIR renderer (as patches), ISETCam camera model of the Arducam B0332 (OV9281 mono, global shutter, **no IR-cut**), scoring | `README.md`, `RESUME.md`, MATLAB `startup_sim2real`, `s2r.renderPayloadPoses`, `python -m s2r.<area>.<module> --help` |
| `payload_vision` | flight-side detector: concentric-ring payload detection, k5/k7/k9 ID decoding, ring labelling, ROI tracker | its `README.md`, `pytest` |
| `tracking_tests` | studies and **all results**: trajectories, sweeps, reports | its `README.md`, `frame_following/results/*/report.md` |

Folder names matter: scripts find each other as `../sim2real`, `../payload_vision`, `../tracking_tests`.
Remotes: private repos in the UCI-DBVF-ZotoPilot GitHub org (remote name `dbvf`).

## Rules (non-negotiable; the user set these)

- **Pushing:** only to the UCI-DBVF-ZotoPilot org, and only when the user asks. Never push the pbrt tree, and
  never push to ISET, mmp/pbrt-v4 or any third party.
- **GPU safety** (a GPU render wedged the driver on 2026-12-06):
  - **Never kill a running pbrt or its MATLAB parent.** Stop sequences only by creating `work/STOP_SWEEP`
    (they stop between frames).
  - **One GPU job at a time.** Don't run heavy work (big git operations, builds, other GPU apps) beside a
    render: the host-memory gate will refuse frames.
  - **Every render goes through `s2r.renderLocal`'s gates** (lint, host preflight, GPU preflight). Never
    bypass or weaken one. If a gate refuses, fix the cause.
  - **Before GPU work,** check the System event log for nvlddmkm, WHEA and Kernel-Power 41 events.
  - **Check the first `[render]` line** of a run shows `--gpu`.
- **Small scale first:** prove every new flag, feature or path on 1-3 frames before any long run. Check
  version pairs against official docs before changing the toolchain (`renderer/COMPATIBILITY.md`). Search
  for existing solutions before writing new ones.
- **Camera parameters stay unchanged** unless the user decides otherwise. Speed work must not change
  outputs beyond the documented noise.
- **ISETCam and ISET3d stay unmodified.** Work around them in `matlab/+s2r`.
- **Regression after every change:** run `.venv\Scripts\python tests\regression\run.py check` (add `--matlab`
  if MATLAB code changed). Re-record goldens only for an intended, verified change, and say why in the commit.
- **Editing:** many files have CRLF endings. Use the Edit tool or byte-safe scripts (read_bytes/write_bytes).
  **Never `sed -i`.** Check `git diff --stat` before committing.
- **Commits:** one logical change each, with explicit file lists (no `git add -A`). Use the GitHub no-reply
  email as the author address.
- **Results never go in sim2real.** Studies and results live in `tracking_tests`.
- **Ask the user** about judgement calls: anything that changes outputs, the renderer, the camera model or
  the safety gates.

## Renderer (pbrt-v4, our build)

- **Source:** ISET's fork at db02147 + `renderer/pbrt-win/patches/` (44 patches; applied, they give tree
  `994e2fa`). Our code is in `src/pbrt/sim2real/` of that tree; upstream files only carry `sim2real:` hooks.
- **Production build:** `build_nir_k16` (61 film bands, 16 wavelengths per ray), listed first in
  `config/sim2real.local.json`. Environment: `PBRT_DEVICE=gpu`, `PBRT_MAX_SAMPLES=327680` (1146880 on the 32 GB desktop),
  `S2R_LINT_LAMBDA_PER_RAY=16`.
- **New machine:** `renderer/SETUP_WINDOWS_GPU.md`, then `tests/renderer_check/check_renderer.m` (IDENTICAL
  or CLOSE before any sweep).
- **Changing pbrt:** commit on the local tree's `sim2real` branch, re-export with `format-patch`
  (byte-safe, author email = no-reply), re-run the renderer check, and update `COMPATIBILITY.md`.

## Where things are

- How to render, the studies, the layout: `README.md`.
- State, results, open items: `RESUME.md`.
- Task briefs: `docs/prompts/NN-*.md`. **After setting up a new machine, the next one is
  `docs/prompts/10-cpu-gpu-pipelining.md`.**
- Working from the Claude project (cloud vs desktop vs bench laptop, privacy rules, desktop auto-setup):
  `docs/HANDOFF_claude_project.md`.
- Setting up a new Windows GPU machine (automated): `setup/windows/setup_workstation.ps1`, run as `docs/CLAUDE_PROJECT.md` "Task 1" says.
  That file is also the Claude project's instructions.
- First renders on another machine: `docs/HANDOFF_test_render.md`.
- Speed and memory: `docs/performance.md`, `docs/speedup-plan.md`.
- Camera model: `docs/sensor/VALIDATION.md`, `docs/sensor/PIPELINE_AUDIT.md`; bench calibration
  `docs/sensor/calibration_20261216/`.
- Generated scenes and renders are in `work/` (not versioned). `config/*.local.json` is per machine.
