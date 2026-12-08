"""What the camera sees down the payload's funnel hole: ray-cast the STEP-derived meshes (assets/payload/meshes/*.ply).

    .venv/Scripts/python.exe scene/hole_visibility.py [--offnadir 0,10,20,30,37] [--res 0.001]

For each off-nadir angle, parallel rays (camera far away vs the 30 cm payload) are cast down at that tilt
over a plan-view grid. Each first hit is recorded as (part, x, y, z). Outputs go to docs/results/hole_visibility/:
  hitmap_<deg>.png  top-down image of the first-hit part (colour) shaded by height, 32 cm window
  profile.json      at nadir, the radial profile of visible surfaces (part and z per radius bin); for each
                    angle, which plan radii of each inner surface remain visible all the way around
"""
import argparse
import json
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

here = Path(__file__).resolve().parent
MESHES = here.parent / "assets" / "payload" / "meshes"
ap = argparse.ArgumentParser()
ap.add_argument("--offnadir", default="0,10,20,30,37")
ap.add_argument("--res", type=float, default=0.001, help="grid step, m")
a = ap.parse_args()

man = json.loads((MESHES / "manifest.json").read_text())
meshes, names = [], []
for p in man["parts"]:
    meshes.append(trimesh.load(MESHES / p["file"], force="mesh"))
    names.append(p["name"])
allm = trimesh.util.concatenate(meshes)
owner = np.concatenate([np.full(len(m.faces), i) for i, m in enumerate(meshes)])
print("ray engine:", type(allm.ray).__name__)

out = here.parent / "docs" / "results" / "hole_visibility"
out.mkdir(exist_ok=True)
HALF = 0.16
xs = np.arange(-HALF, HALF, a.res) + a.res / 2
X, Y = np.meshgrid(xs, xs)
cols = np.array([[90, 90, 90], [60, 60, 200], [40, 40, 40], [200, 120, 40], [40, 180, 80], [200, 60, 60]], float)
prof = {"parts": names, "angles": {}}
for deg in [float(v) for v in a.offnadir.split(",")]:
    t = np.radians(deg)
    d = np.array([np.sin(t), 0.0, -np.cos(t)])           # tilt toward +x; the part is axisymmetric-ish
    # start each ray above the top (z 0.6), placed so it would cross z = 0.40 at the grid point
    z0 = 0.6
    org = np.column_stack([X.ravel() - d[0] * (z0 - 0.40) / -d[2], Y.ravel(), np.full(X.size, z0)])
    loc, ri, ti = allm.ray.intersects_location(org, np.tile(d, (len(org), 1)), multiple_hits=False)
    part = np.full(X.size, -1); hz = np.full(X.size, np.nan); hx = np.full(X.size, np.nan); hy = np.full(X.size, np.nan)
    part[ri] = owner[ti]; hz[ri] = loc[:, 2]; hx[ri] = loc[:, 0]; hy[ri] = loc[:, 1]
    img = np.full((X.size, 3), 255.0)
    k = part >= 0
    shade = 0.35 + 0.65 * np.clip((hz[k] - 0.0) / 0.43, 0, 1)
    img[k] = cols[part[k]] * shade[:, None] + 255 * (1 - shade[:, None]) * 0.0
    Image.fromarray(img.reshape(X.shape + (3,))[::-1].astype(np.uint8)).resize((640, 640), Image.NEAREST) \
        .save(out / f"hitmap_{deg:04.1f}.png")
    # per surface (part), plan radius of the HIT point, binned 2 mm; fraction of azimuth visible per bin
    r_hit = np.hypot(hx, hy); az = np.degrees(np.arctan2(hy, hx)) % 360
    rec = {}
    for i, n in enumerate(names):
        m = part == i
        if not m.any():
            continue
        bins = {}
        for rb in np.unique(np.floor(r_hit[m] / 0.002).astype(int)):
            mm = m & (np.floor(r_hit / 0.002) == rb)
            cover = len(np.unique((az[mm] // 10).astype(int))) / 36
            bins[f"{rb * 2}-{rb * 2 + 2}mm"] = dict(z_m=round(float(np.nanmedian(hz[mm])), 4), azimuth_cover=round(cover, 2))
        rec[n] = bins
    prof["angles"][f"{deg:g}"] = rec
    print(f"{deg:4.0f} deg: " + ", ".join(f"{n}: r {np.nanmin(r_hit[part == i]) * 100:.1f}-{np.nanmax(r_hit[part == i]) * 100:.1f} cm"
                                       for i, n in enumerate(names) if (part == i).any()))
(out / "profile.json").write_text(json.dumps(prof, indent=1))
print("wrote", out)
