"""Small-scale look test for turf geometry: a 3 x 3 m patch of instanced tiles, rendered on the CPU
(no GPU risk) from overhead and oblique cameras, old blades vs the new sward model.

    .venv/Scripts/python.exe scene/grass_patch_test.py --out scene/renders/patch_test [--seed N] [--render]

RGB film (a look check of geometry, not the camera's NIR mono view).
"""
import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import sward as S                                 # noqa: E402
import write_field_scene as W                     # noqa: E402

PBRT = Path(r"%USERPROFILE%/projects/pbrt-v4-cu129/build_nir/pbrt.exe")
CAMS = {  # name: (eye, target, fov)
    "overhead_3m": ((1.5, 1.5, 3.0), (1.5, 1.5, 0.0), 40),
    "oblique_1p5m": ((1.5, -1.2, 1.5), (1.5, 1.8, 0.0), 45),
}


def write_patch(out, kind, seed, sw):
    rng = np.random.default_rng(seed)
    geo = out / "geometry"
    geo.mkdir(parents=True, exist_ok=True)
    L = ["WorldBegin",
         'LightSource "distant" "point3 from" [0.6 -0.8 1.2] "point3 to" [0 0 0] "blackbody L" [5800] "float scale" [3]',
         'LightSource "infinite" "blackbody L" [8000] "float scale" [0.4]',
         f'MakeNamedMaterial "thatch" "string type" "diffuse" "spectrum reflectance" '
         f'{W.spd([400, .04, 500, .06, 600, .09, 700, .12, 830, .16, 900, .19, 1005, .22])}']
    if kind == "new":
        for name, (r, t) in S.leaf_spectra(rng, sw).items():
            L.append(f'MakeNamedMaterial "{name}" "string type" "diffusetransmission" '
                     f'"spectrum reflectance" {W.spd(r)} "spectrum transmittance" {W.spd(t)}')
        for k in range(sw["n_green_variants"]):   # (the field scene mixes these with dry leaves by map)
            L.append(f'MakeNamedMaterial "blade{k}" "string type" "mix" "string materials" ["leaf_g{k}" "leaf_dry{k % 2}"] "float amount" [0.1]')
    else:
        for leaf, (r, t) in W.LEAF.items():
            L.append(f'MakeNamedMaterial "{leaf}" "string type" "diffusetransmission" '
                     f'"spectrum reflectance" {W.spd(r)} "spectrum transmittance" {W.spd(t)}')
        L.append('MakeNamedMaterial "blade" "string type" "mix" "string materials" ["leaf_green_a" "leaf_green_b"] "float amount" [0.5]')
    L += ["AttributeBegin", '  NamedMaterial "thatch"',
          '  Shape "bilinearmesh" "point3 P" [-1 -1 0.0005 4 -1 0.0005 -1 4 0.0005 4 4 0.0005]', "AttributeEnd"]
    names, tris = [], 0
    for lane in (1, -1):
        for v in range(4):
            nm = f"t_{'p' if lane > 0 else 'm'}{v}"
            g = S.sward_tile(rng, sw, lane=lane) if kind == "new" else W.blade_tile(rng, 1.0, lane)
            tris += S.tile_tris(g)
            L.append(f'ObjectBegin "{nm}"')
            for mat, (vv, ff) in g.items():
                fn = f"{nm}_{mat}.ply"
                W.write_ply(geo / fn, vv, np.zeros((len(vv), 2)), ff)
                L += [f'  NamedMaterial "{mat}"', f'  Shape "plymesh" "string filename" ["geometry/{fn}"]']
            L.append("ObjectEnd")
            names.append(nm)
    n = 0
    for x in np.arange(-1, 4, S.TILE):
        lane = 1 if math.floor(x / 1.0) % 2 == 0 else -1
        for y in np.arange(-1, 4, S.TILE):
            nm = f"t_{'p' if lane > 0 else 'm'}{rng.integers(4)}"
            L.append(f'AttributeBegin Translate {x:.3f} {y:.3f} 0 ObjectInstance "{nm}" AttributeEnd')
            n += 1
    (out / "world.pbrt").write_text("\n".join(L[1:]) + "\n")
    return tris, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--sward-json", type=Path)
    ap.add_argument("--spp", type=int, default=48)
    ap.add_argument("--render", action="store_true")
    a = ap.parse_args()
    sw = dict(S.SWARD)
    if a.sward_json:
        sw.update(json.loads(a.sward_json.read_text()))
    for kind in ("old", "new"):
        d = (a.out / kind).resolve()
        tris, n = write_patch(d, kind, a.seed, sw)
        for cam, (eye, tgt, fov) in CAMS.items():
            (d / f"{cam}.pbrt").write_text("\n".join([
                'Film "rgb" "integer xresolution" [480] "integer yresolution" [320] '
                f'"string filename" "{cam}.png" "float iso" [100]',
                f'Sampler "halton" "integer pixelsamples" [{a.spp}]', 'Integrator "path" "integer maxdepth" [5]',
                "Scale -1 1 1", f"LookAt {eye[0]} {eye[1]} {eye[2]}  {tgt[0]} {tgt[1]} {tgt[2]}  0 0 1"
                if cam != "overhead_3m" else f"LookAt {eye[0]} {eye[1]} {eye[2]}  {tgt[0]} {tgt[1]} {tgt[2]}  0 1 0",
                f'Camera "perspective" "float fov" [{fov}]', "WorldBegin", 'Include "world.pbrt"', ""]))
        print(f"{kind}: {tris} unique tris in 8 tiles, {n} instances -> {d}")
        if a.render:
            for cam in CAMS:
                r = subprocess.run([str(PBRT), "--nthreads", "8", f"{cam}.pbrt"], cwd=d, capture_output=True, text=True)
                print(f"  {cam}: exit {r.returncode}", r.stderr.strip().splitlines()[-1:] if r.returncode else "")


if __name__ == "__main__":
    main()
