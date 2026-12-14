# Render speed-up: evidence (2026-12-11)

Supporting files for `docs/speedup-plan.md`. The paths inside are this laptop's; the scripts are kept as a record.

| file | what |
|---|---|
| `band_test.py`, `band_test_out.md` | CPU: spectral bias and noise vs wavelengths per ray (G173 sun + sky, QE, scene reflectances) |
| `keyframe_test.py`, `keyframe_out.md` | CPU: keyframe spacing vs disocclusion, parallax, scale change and overscan on the descent trajectory |
| `gpu_grass.ps1` | gated GPU renders of one frozen grass pose with each pbrt build |
| `kcmp.m` | EXR comparison: sensor-weighted bias, per-band bias, noise vs the reference noise floor |
| `dncmp.m` | camera-stage comparison: the same exposure and sensor-noise seed for every build; DN difference vs the floor |
| `detcmp.py` | payload_vision on each build's camera frame vs the projected truth |
| `monocmp.m`, `monoae.m` | mono camera stage vs the 61-band path (fixed exposure, then auto-exposure) |
| `keycmp.m`, `keydet.py` | keyframe reprojection: warped frame vs two full renders of the same pose (signal by region, DN, detector) |
| `keyacc.m`, `keyacc.py` | accuracy run over many poses (triplets with two full renders each) and the A/B pass rules |
