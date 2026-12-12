"""A4/A5: keyframe spacing from the descent trajectory (tracking_tests make_trajectory.descent), 100 FPS.

Geometry only, no rendering. Camera looks straight down (renderPayloadPoses), f = 914.7 px.
For keyframe spacing N (frames) and two-keyframe bracketing, worst case over the descent of:
  - nearest-keyframe distance in frames (<= N/2), lateral baseline b and height change dh to it
  - payload-edge disocclusion strip  w = f * b * dz / (Z (Z - dz)),   dz = 0.435 m (ring top), Z = height
    (lateral only; pure descent toward the payload occludes rather than reveals when warping from the
     upper keyframe; from the lower keyframe it reveals a ring of width ~ r_img * dh/Z')
  - grass-blade parallax strip, dz = 0.08 m
  - scale change between keyframe and target (resampling): |Z_k / Z_t - 1|
  - overscan a keyframe needs to cover a target: lateral f*b/Z + zoom 640*|Z_k/Z_t-1| + yaw r*dtheta
  - motion during the exposure (55 us from pose.json): px
"""
import math
import numpy as np

f = 914.7
FPS = 100
t = np.arange(0, 6.0 + 1e-9, 1 / FPS)
h = 10.0 - 8.0 * t / 6.0
decay = np.exp(-t / 2.0)
dx = 1.2 * decay + 0.25 * np.sin(2 * math.pi * 0.6 * t)
dy = -0.8 * decay + 0.25 * np.cos(2 * math.pi * 0.6 * t + 0.7) - 0.25 * math.cos(0.7) * decay
yaw = np.radians(25.0 * t / 6.0)
n = len(t)
vlat = np.hypot(np.gradient(dx, t), np.gradient(dy, t))
print(f"frames {n}; lateral speed max {vlat.max():.2f} m/s, vertical 1.33 m/s; yaw rate {25/6:.2f} deg/s")
exp_s = 5.5e-5
blur = (vlat.max() * f / (h.min() - 0.435) + 1.333 * 640 / (h.min()) ) * exp_s
print(f"worst image motion during a 55 us exposure: {blur:.4f} px (lateral at Z=1.57 m + zoom at the edge)")
print(f"per-frame motion at 100 FPS: lateral {vlat.max() / FPS * 1000:.1f} mm, vertical 13.3 mm, yaw {25 / 6 / FPS:.3f} deg")

print("\n| N | frames to nearest key (max) | max baseline b mm | max dh mm | payload disocclusion px (lateral) | "
      "lower-key ring reveal px | grass parallax px | max scale change % | overscan px (each side) | keyframes per 601 |")
print("|---|---|---|---|---|---|---|---|---|---|")
for N in [1, 2, 3, 4, 5, 8, 10, 15, 20, 25, 50]:
    keys = np.arange(0, n, N)
    if keys[-1] != n - 1:
        keys = np.append(keys, n - 1)
    worst = dict(k=0, b=0, dh=0, wp=0, ring=0, wg=0, sc=0, ov=0)
    for i in range(n):
        j = np.searchsorted(keys, i)
        cand = [keys[max(j - 1, 0)], keys[min(j, len(keys) - 1)]]
        cand = [min(cand, key=lambda c: abs(c - i))]      # primary = nearest key; the other fills its holes
        for k in cand:
            b = math.hypot(dx[i] - dx[k], dy[i] - dy[k])
            dh = abs(h[i] - h[k])
            Z = min(h[i], h[k])
            wp = f * b * 0.435 / (Z * (Z - 0.435))
            wg = f * b * 0.08 / (Z * (Z - 0.08))
            # ring of ground revealed around the payload (radius 0.2 m) when warping from the lower key upward
            ring = f * 0.2 * dh / ((Z - 0.435) * Z) if h[k] < h[i] else 0.0
            sc = abs((h[k] - 0.0) / h[i] - 1)
            ov = f * b / h[i] + 640 * max(h[k] / h[i] - 1, h[i] / h[k] - 1) + 755 * abs(yaw[i] - yaw[k])
            worst["k"] = max(worst["k"], abs(i - k) if k == min(cand, key=lambda c: abs(c - i)) else 0)
            for key, v in (("b", b), ("dh", dh), ("wp", wp), ("ring", ring), ("wg", wg), ("sc", sc), ("ov", ov)):
                worst[key] = max(worst[key], v)
    print(f"| {N} | {worst['k']} | {1000 * worst['b']:.0f} | {1000 * worst['dh']:.0f} | {worst['wp']:.1f} | "
          f"{worst['ring']:.1f} | {worst['wg']:.1f} | {100 * worst['sc']:.1f} | {worst['ov']:.0f} | {len(keys)} |")
