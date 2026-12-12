## B2: integrated mono signal error vs continuous truth (percent)

### illuminant: sun+sky

our build (jittered, bucketed), ISET QE at centre

| material | N=61 (10.0 nm) | N=41 (14.9 nm) | N=31 (19.7 nm) | N=21 (29.0 nm) | N=16 (38.1 nm) | N=11 (55.5 nm) | N=8 (76.2 nm) |
|---|---|---|---|---|---|---|---|
| grass (mean leaf_g0..5, R) | -0.01 | -0.01 | +0.00 | -0.02 | +0.05 | -0.00 | +0.39 |
| grass 2-bounce proxy R*(R+T) | -0.02 | -0.01 | -0.00 | -0.02 | +0.08 | -0.00 | +0.55 |
| dry leaf (leaf_dry0) | -0.01 | -0.01 | +0.00 | -0.02 | +0.03 | -0.00 | +0.33 |
| white paint (pl_paint_white) | +0.00 | -0.02 | +0.01 | -0.02 | +0.00 | -0.05 | +0.23 |
| black plastic (pl_black) | +0.00 | -0.02 | +0.01 | -0.01 | +0.04 | +0.02 | +0.35 |
| soil | -0.00 | -0.01 | +0.01 | -0.01 | +0.04 | +0.02 | +0.38 |
| contrast white paint/grass | +0.01 | -0.01 | +0.00 | -0.00 | -0.04 | -0.05 | -0.16 |
| contrast black plastic/grass | +0.01 | -0.01 | +0.01 | +0.01 | -0.01 | +0.02 | -0.04 |
| contrast dry leaf/grass | +0.00 | -0.00 | +0.00 | +0.00 | -0.01 | -0.00 | -0.05 |

same, ISET weight = band-averaged QE*lambda

| material | N=61 (10.0 nm) | N=41 (14.9 nm) | N=31 (19.7 nm) | N=21 (29.0 nm) | N=16 (38.1 nm) | N=11 (55.5 nm) | N=8 (76.2 nm) |
|---|---|---|---|---|---|---|---|
| grass (mean leaf_g0..5, R) | -0.01 | -0.01 | -0.02 | -0.09 | -0.02 | -0.20 | -0.13 |
| grass 2-bounce proxy R*(R+T) | -0.01 | -0.01 | -0.02 | -0.09 | +0.02 | -0.21 | +0.05 |
| dry leaf (leaf_dry0) | -0.01 | -0.02 | -0.02 | -0.09 | -0.04 | -0.21 | -0.13 |
| white paint (pl_paint_white) | -0.01 | -0.02 | -0.03 | -0.10 | -0.07 | -0.20 | -0.27 |
| black plastic (pl_black) | -0.01 | -0.02 | -0.02 | -0.08 | -0.04 | -0.13 | -0.13 |
| soil | -0.01 | -0.02 | -0.02 | -0.09 | -0.03 | -0.18 | -0.09 |
| contrast white paint/grass | +0.00 | -0.01 | -0.00 | -0.00 | -0.05 | -0.00 | -0.14 |
| contrast black plastic/grass | +0.00 | -0.00 | +0.00 | +0.02 | -0.01 | +0.07 | -0.00 |
| contrast dry leaf/grass | -0.00 | -0.00 | -0.00 | +0.00 | -0.02 | -0.01 | -0.00 |

fixed wavelengths at band centres (not our build)

| material | N=61 (10.0 nm) | N=41 (14.9 nm) | N=31 (19.7 nm) | N=21 (29.0 nm) | N=16 (38.1 nm) | N=11 (55.5 nm) | N=8 (76.2 nm) |
|---|---|---|---|---|---|---|---|
| grass (mean leaf_g0..5, R) | -0.03 | -0.18 | -2.02 | -2.37 | -1.49 | +4.67 | +1.06 |
| grass 2-bounce proxy R*(R+T) | +0.23 | -0.29 | -2.58 | -3.57 | -1.70 | +3.94 | +4.21 |
| dry leaf (leaf_dry0) | -0.02 | -0.11 | -1.40 | -1.51 | -1.36 | +4.01 | +1.52 |
| white paint (pl_paint_white) | -0.04 | -0.07 | -0.73 | -0.67 | +0.05 | +2.57 | +1.59 |
| black plastic (pl_black) | -0.05 | -0.05 | -0.68 | -0.60 | +0.06 | +2.38 | +1.28 |
| soil | -0.01 | -0.10 | -1.16 | -1.20 | -0.65 | +3.22 | +2.06 |
| contrast white paint/grass | -0.02 | +0.11 | +1.31 | +1.74 | +1.57 | -2.01 | +0.52 |
| contrast black plastic/grass | -0.02 | +0.13 | +1.37 | +1.82 | +1.58 | -2.19 | +0.22 |
| contrast dry leaf/grass | +0.01 | +0.07 | +0.63 | +0.89 | +0.14 | -0.64 | +0.45 |

### illuminant: sun only

our build (jittered, bucketed), ISET QE at centre

| material | N=61 (10.0 nm) | N=41 (14.9 nm) | N=31 (19.7 nm) | N=21 (29.0 nm) | N=16 (38.1 nm) | N=11 (55.5 nm) | N=8 (76.2 nm) |
|---|---|---|---|---|---|---|---|
| grass (mean leaf_g0..5, R) | -0.01 | -0.01 | +0.00 | -0.02 | +0.05 | -0.00 | +0.41 |
| grass 2-bounce proxy R*(R+T) | -0.02 | -0.01 | -0.00 | -0.02 | +0.09 | +0.01 | +0.59 |
| dry leaf (leaf_dry0) | -0.01 | -0.01 | +0.00 | -0.02 | +0.04 | +0.00 | +0.35 |
| white paint (pl_paint_white) | +0.00 | -0.02 | +0.00 | -0.03 | -0.00 | -0.07 | +0.20 |
| black plastic (pl_black) | +0.00 | -0.02 | +0.01 | -0.01 | +0.02 | -0.02 | +0.29 |
| soil | -0.01 | -0.01 | +0.01 | -0.01 | +0.05 | +0.02 | +0.39 |
| contrast white paint/grass | +0.01 | -0.01 | +0.00 | -0.01 | -0.05 | -0.06 | -0.21 |
| contrast black plastic/grass | +0.01 | -0.01 | +0.01 | +0.00 | -0.03 | -0.01 | -0.12 |
| contrast dry leaf/grass | +0.00 | -0.00 | +0.00 | +0.00 | -0.01 | +0.00 | -0.06 |

same, ISET weight = band-averaged QE*lambda

| material | N=61 (10.0 nm) | N=41 (14.9 nm) | N=31 (19.7 nm) | N=21 (29.0 nm) | N=16 (38.1 nm) | N=11 (55.5 nm) | N=8 (76.2 nm) |
|---|---|---|---|---|---|---|---|
| grass (mean leaf_g0..5, R) | -0.01 | -0.01 | -0.02 | -0.09 | -0.02 | -0.20 | -0.10 |
| grass 2-bounce proxy R*(R+T) | -0.01 | -0.01 | -0.02 | -0.09 | +0.02 | -0.20 | +0.09 |
| dry leaf (leaf_dry0) | -0.01 | -0.02 | -0.02 | -0.09 | -0.04 | -0.22 | -0.11 |
| white paint (pl_paint_white) | -0.01 | -0.02 | -0.03 | -0.10 | -0.08 | -0.23 | -0.29 |
| black plastic (pl_black) | -0.01 | -0.02 | -0.02 | -0.09 | -0.05 | -0.17 | -0.20 |
| soil | -0.01 | -0.02 | -0.02 | -0.09 | -0.03 | -0.19 | -0.07 |
| contrast white paint/grass | -0.00 | -0.01 | -0.01 | -0.01 | -0.06 | -0.03 | -0.19 |
| contrast black plastic/grass | +0.00 | -0.01 | -0.00 | +0.01 | -0.03 | +0.03 | -0.09 |
| contrast dry leaf/grass | -0.00 | -0.00 | -0.00 | +0.00 | -0.02 | -0.01 | -0.01 |

fixed wavelengths at band centres (not our build)

| material | N=61 (10.0 nm) | N=41 (14.9 nm) | N=31 (19.7 nm) | N=21 (29.0 nm) | N=16 (38.1 nm) | N=11 (55.5 nm) | N=8 (76.2 nm) |
|---|---|---|---|---|---|---|---|
| grass (mean leaf_g0..5, R) | -0.02 | -0.18 | -2.09 | -2.48 | -1.61 | +4.71 | +1.40 |
| grass 2-bounce proxy R*(R+T) | +0.24 | -0.28 | -2.61 | -3.61 | -1.76 | +3.94 | +4.49 |
| dry leaf (leaf_dry0) | -0.01 | -0.11 | -1.48 | -1.61 | -1.44 | +4.14 | +1.64 |
| white paint (pl_paint_white) | -0.04 | -0.09 | -0.83 | -0.79 | -0.15 | +2.63 | +1.72 |
| black plastic (pl_black) | -0.05 | -0.08 | -0.79 | -0.73 | -0.13 | +2.50 | +1.49 |
| soil | -0.00 | -0.10 | -1.25 | -1.31 | -0.76 | +3.36 | +2.17 |
| contrast white paint/grass | -0.03 | +0.09 | +1.29 | +1.73 | +1.49 | -1.99 | +0.31 |
| contrast black plastic/grass | -0.03 | +0.11 | +1.33 | +1.79 | +1.51 | -2.11 | +0.09 |
| contrast dry leaf/grass | +0.01 | +0.07 | +0.62 | +0.89 | +0.18 | -0.55 | +0.24 |

## B1: relative std of the per-sample spectral estimate of the mono signal (percent)
One shared random offset u, N stratified wavelengths (pbrt SampleUniform), or N stratified samples of
p(l) ~ E(l) QE(l) l (importance). Estimator: mean of f/p. 4000 values of u.

| material | sampling | N=1 | N=2 | N=4 | N=8 | N=16 | N=31 | N=61 |
|---|---|---|---|---|---|---|---|---|
| grass (mean leaf_g0..5, R) | uniform | 72.52 | 40.02 | 14.16 | 3.84 | 2.88 | 1.39 | 0.13 |
| grass (mean leaf_g0..5, R) | importance E*QE | 77.57 | 49.62 | 19.78 | 6.61 | 3.26 | 1.73 | 0.90 |
| grass 2-bounce proxy R*(R+T) | uniform | 106.12 | 50.73 | 14.60 | 4.64 | 3.39 | 1.84 | 0.23 |
| grass 2-bounce proxy R*(R+T) | importance E*QE | 118.57 | 66.28 | 25.34 | 10.70 | 4.80 | 2.49 | 1.31 |
| white paint (pl_paint_white) | uniform | 46.15 | 14.48 | 2.90 | 1.79 | 1.32 | 0.67 | 0.03 |
| white paint (pl_paint_white) | importance E*QE | 4.44 | 2.98 | 1.96 | 1.21 | 0.70 | 0.40 | 0.19 |
| black plastic (pl_black) | uniform | 44.86 | 14.06 | 3.31 | 2.05 | 1.48 | 0.75 | 0.07 |
| black plastic (pl_black) | importance E*QE | 0.00 | 0.00 | 0.00 | 0.00 | 0.04 | 0.04 | 0.03 |

## B3: per-band Gaussian blur (twinRender diffraction term) vs one sigma, edge-spread error
- grass (mean leaf_g0..5, R), distance 1.57 m: sigma 0.486-0.604 px, effective 0.546 px; max edge-spread difference 0.065% of the step (0.17 DN on a 255 DN step)
- grass (mean leaf_g0..5, R), distance 5.0 m: sigma 0.572-0.676 px, effective 0.625 px; max edge-spread difference 0.038% of the step (0.10 DN on a 255 DN step)
- grass (mean leaf_g0..5, R), distance 9.57 m: sigma 0.594-0.694 px, effective 0.644 px; max edge-spread difference 0.034% of the step (0.09 DN on a 255 DN step)
- white paint (pl_paint_white), distance 1.57 m: sigma 0.486-0.604 px, effective 0.529 px; max edge-spread difference 0.071% of the step (0.18 DN on a 255 DN step)
- white paint (pl_paint_white), distance 5.0 m: sigma 0.572-0.676 px, effective 0.610 px; max edge-spread difference 0.041% of the step (0.10 DN on a 255 DN step)
- white paint (pl_paint_white), distance 9.57 m: sigma 0.594-0.694 px, effective 0.630 px; max edge-spread difference 0.036% of the step (0.09 DN on a 255 DN step)
