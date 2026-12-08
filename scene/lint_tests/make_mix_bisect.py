"""Bisect a GPU-vs-CPU difference in pbrt mix materials (found by the paint-mix test, 2026-12-06).
Each scene: one horizontal leaf strip at z = 0.06 m, lit from above, material = mix(leaf_g, leaf_d)
with a different amount source. Expected: identical CPU and GPU means.
  t1 constant amount 0.5         t2 image amount (uv), 0.5     t3 image amount, planar xy, 0.5
  t4 image amount, planar z, 0.5 t5 constant 0.0 (all leaf_g)   t6 constant 1.0 (all leaf_d)
"""
from pathlib import Path

import numpy as np
from PIL import Image

d = Path(__file__).resolve().parent / "mix_bisect"
d.mkdir(exist_ok=True)
Image.fromarray(np.full((8, 8), 128, np.uint8)).save(d / "half.png")
leaf = '"spectrum reflectance" [395 .05 550 .14 680 .04 750 .45 1005 .45] "spectrum transmittance" [395 .01 550 .12 680 .02 750 .42 1005 .43]'
dry = '"spectrum reflectance" [395 .10 550 .22 700 .40 1005 .50] "spectrum transmittance" [395 .02 550 .12 700 .30 1005 .40]'
tex = {
    "t1": ('', '"float amount" [0.5]'),
    "t2": ('Texture "a" "float" "imagemap" "string filename" "half.png" "string encoding" "linear"', '"texture amount" "a"'),
    "t3": ('Texture "a" "float" "imagemap" "string filename" "half.png" "string encoding" "linear" "string mapping" "planar" '
           '"vector3 v1" [0.5 0 0] "vector3 v2" [0 0.5 0] "float udelta" [0.5] "float vdelta" [0.5]', '"texture amount" "a"'),
    "t4": ('Texture "a" "float" "imagemap" "string filename" "half.png" "string encoding" "linear" "string mapping" "planar" '
           '"vector3 v1" [0 0 5] "vector3 v2" [0 0 0] "float udelta" [0] "float vdelta" [0.5] "string wrap" "clamp"', '"texture amount" "a"'),
    "t5": ('', '"float amount" [0.0]'),
    "t6": ('', '"float amount" [1.0]'),
}
for name, (tdef, amt) in tex.items():
    (d / f"{name}.pbrt").write_text("\n".join([
        f'Film "gbuffer" "integer xresolution" [32] "integer yresolution" [32] "string filename" "{name}.exr"',
        'Sampler "halton" "integer pixelsamples" [256]', 'Integrator "path" "integer maxdepth" [5]',
        "Scale -1 1 1", "LookAt 0 0 3  0 0 0  0 1 0", 'Camera "perspective" "float fov" [20]', "WorldBegin",
        'LightSource "distant" "point3 from" [0 0 1] "point3 to" [0 0 0] "spectrum L" [395 1 1005 1] "float scale" [3]',
        tdef,
        f'MakeNamedMaterial "leaf_g" "string type" "diffusetransmission" {leaf}',
        f'MakeNamedMaterial "leaf_d" "string type" "diffusetransmission" {dry}',
        f'MakeNamedMaterial "m" "string type" "mix" "string materials" ["leaf_g" "leaf_d"] {amt}',
        "AttributeBegin", 'NamedMaterial "m"',
        'Shape "bilinearmesh" "point3 P" [-1 -1 0.06 1 -1 0.06 -1 1 0.06 1 1 0.06]', "AttributeEnd", ""]))
print("wrote", ", ".join(tex), "in", d)
