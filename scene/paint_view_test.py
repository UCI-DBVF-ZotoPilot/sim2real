"""Small-scale CPU look test of the spray paint in a written field scene (no GPU risk): RGB views
from 5-30 ft at the rings and at the tall-tuft / mustard tiles nearest a painted line, so we see
whether weeds standing on a mark are painted rather than hiding it.

    .venv/Scripts/python.exe scene/paint_view_test.py SCENE_DIR [--spp 64] [--render]

The field world has no lights (render_field.m adds them via ISET3d), so this adds a sun at the
scene's elevation/azimuth plus a sky dome. RGB film: a look check, not the camera's NIR mono view.
"""
import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import write_field_scene as W                     # noqa: E402

PBRT = Path(r"%USERPROFILE%/projects/pbrt-v4-cu129/build_nir/pbrt.exe")
FT = W.FT


def mark_distance(x, y):
    """Distance (m) from (x, y) to the nearest nominal ring or zone line centre."""
    d = [abs(math.hypot(x - wx * FT, y - wy * FT) - dia * FT / 2) for wx, wy, dia in W.WAYPOINTS.values()]
    Y = W.ZONE_HALF_H_FT * FT
    for x0, x1 in W.ZONES.values():
        X0, X1 = x0 * FT, x1 * FT
        cx = min(max(x, X0), X1)
        d.append(math.hypot(x - cx, abs(y) - Y))                     # N/S sides
        cy = min(max(y, -Y), Y)
        d += [math.hypot(x - X0, y - cy), math.hypot(x - X1, y - cy)]  # W/E sides
    return min(d)


def nearest_tiles(world, kind, n=1):
    """Centres of the `kind` tiles whose centre is closest to a mark."""
    pat = re.compile(r'Translate (\S+) (\S+) 0 .*ObjectInstance "grass_' + kind)
    best = []
    for ln in world.splitlines():
        m = pat.search(ln)
        if m:
            x, y = float(m.group(1)) + W.TILE / 2, float(m.group(2)) + W.TILE / 2
            best.append((mark_distance(x, y), x, y))
    best.sort()
    return [(x, y) for _, x, y in best[:n]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene", type=Path)
    ap.add_argument("--spp", type=int, default=64)
    ap.add_argument("--res", type=int, nargs=2, default=[640, 400])
    ap.add_argument("--render", action="store_true")
    a = ap.parse_args()
    d = a.scene.resolve()
    meta = json.loads((d / "scene_meta.json").read_text())
    el, az = math.radians(meta["sun_elevation_deg"]), math.radians(meta["sun_azimuth_deg"])
    sun = (math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el))   # az from north, clockwise
    world = (d / "field_world.pbrt").read_text()
    bx, by = 0.0, 0.0                                  # ring B centre
    views = {  # name: (eye, target, fov)
        "B_oblique_5ft": ((bx, by - 2.5, 1.524), (bx, by + 0.3, 0.0), 50),
        "A_overhead_15ft": ((0.0, 10 * FT, 15 * FT), (0.0, 10 * FT, 0.0), 40),
        "C_overhead_30ft": ((0.0, -10 * FT, 30 * FT), (0.0, -10 * FT, 0.0), 40),
    }
    for kind in ("tall", "mustard"):
        for k, (x, y) in enumerate(nearest_tiles(world, kind)):
            views[f"{kind}{k}_on_mark_5ft"] = ((x - 1.2, y - 1.2, 1.524), (x, y, 0.1), 40)
            views[f"{kind}{k}_on_mark_overhead_10ft"] = ((x, y, 10 * FT), (x, y, 0.0), 30)
    lights = [f'LightSource "distant" "point3 from" [{sun[0]:.4f} {sun[1]:.4f} {sun[2]:.4f}] "point3 to" [0 0 0] '
              '"blackbody L" [5800] "float scale" [3]',
              'LightSource "infinite" "blackbody L" [8000] "float scale" [0.4]']
    (d / "look_world.pbrt").write_text("\n".join(lights + ['Include "field_world.pbrt"', ""]))
    for name, (eye, tgt, fov) in views.items():
        up = "0 1 0" if math.hypot(eye[0] - tgt[0], eye[1] - tgt[1]) < 0.01 else "0 0 1"   # overhead: north up
        (d / f"look_{name}.pbrt").write_text("\n".join([
            f'Film "rgb" "integer xresolution" [{a.res[0]}] "integer yresolution" [{a.res[1]}] '
            f'"string filename" "look_{name}.png"',
            f'Sampler "halton" "integer pixelsamples" [{a.spp}]', 'Integrator "path" "integer maxdepth" [5]',
            "Scale -1 1 1", f"LookAt {eye[0]:.4f} {eye[1]:.4f} {eye[2]:.4f}  {tgt[0]:.4f} {tgt[1]:.4f} {tgt[2]:.4f}  {up}",
            f'Camera "perspective" "float fov" [{fov}]', "WorldBegin", 'Include "look_world.pbrt"', ""]))
        print(f"{name}: eye {np.round(eye, 2).tolist()} -> {np.round(tgt, 2).tolist()}")
        if a.render:
            r = subprocess.run([str(PBRT), "--nthreads", "8", f"look_{name}.pbrt"], cwd=d, capture_output=True, text=True)
            print(f"  exit {r.returncode}", r.stderr.strip().splitlines()[-2:] if r.returncode else "")


if __name__ == "__main__":
    main()
