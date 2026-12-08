"""Tiny GPU-vs-CPU test of the paint material chain before it goes into the field scene:
nested mix materials (3 deep, one material referenced at two levels) with image-texture amounts,
one mapped in world xy (planar) and one along world z (planar, a 256x1 image).

    .venv/Scripts/python.exe scene/lint_tests/make_paint_mix_test.py
then render paint_mix_test.pbrt with and without --gpu and compare (scene/lint_tests/README in the
docstring of compare step below).
"""
from pathlib import Path

import numpy as np
from PIL import Image

d = Path(__file__).resolve().parent / "paint_mix"
(d / "textures").mkdir(parents=True, exist_ok=True)
# A(x,y): a 2 x 2 m map, a painted band down the middle (x in 0.8..1.2 m)
n = 200
x = (np.arange(n) + 0.5) / n * 2
A = np.tile(np.clip(1 - np.abs(x - 1) / 0.2, 0, 1), (n, 1))
Image.fromarray((A * 255).astype(np.uint8)).save(d / "textures" / "paint_xy.png")
# Q(z): 0 below 2 cm, rising to 1 at 8 cm (z range 0..0.2 m over 256 px)
z = (np.arange(256) + 0.5) / 256 * 0.2
Q = np.clip((z - 0.02) / 0.06, 0, 1)
Image.fromarray((np.tile(Q, (2, 1)) * 255).astype(np.uint8)).save(d / "textures" / "paint_z.png")
Image.fromarray(np.full((8, 8), 128, np.uint8)).save(d / "textures" / "dry.png")
leaf = '"spectrum reflectance" [395 .05 550 .14 680 .04 750 .45 1005 .45] "spectrum transmittance" [395 .01 550 .12 680 .02 750 .42 1005 .43]'
dry = '"spectrum reflectance" [395 .10 550 .22 700 .40 1005 .50] "spectrum transmittance" [395 .02 550 .12 700 .30 1005 .40]'
quads = []
for i, h in enumerate([0.0, 0.03, 0.06, 0.12]):        # four horizontal leaf strips at increasing height
    y0, y1 = -0.9 + i * 0.45, -0.9 + i * 0.45 + 0.4
    quads.append(f'Shape "bilinearmesh" "point3 P" [-0.9 {y0} {h} 0.9 {y0} {h} -0.9 {y1} {h} 0.9 {y1} {h}]')
(d / "paint_mix_test.pbrt").write_text("\n".join([
    'Film "gbuffer" "integer xresolution" [96] "integer yresolution" [96] "string filename" "out.exr"',
    'Sampler "halton" "integer pixelsamples" [64]', 'Integrator "path" "integer maxdepth" [5]',
    "Scale -1 1 1", "LookAt 0 0 3  0 0 0  0 1 0", 'Camera "perspective" "float fov" [40]', "WorldBegin",
    'LightSource "distant" "point3 from" [0 0 1] "point3 to" [0 0 0] "spectrum L" [395 1 1005 1] "float scale" [3]',
    'Texture "dry" "float" "imagemap" "string filename" "textures/dry.png" "string encoding" "linear"',
    'Texture "paint_xy" "float" "imagemap" "string filename" "textures/paint_xy.png" "string encoding" "linear" '
    '"string mapping" "planar" "vector3 v1" [0.5 0 0] "vector3 v2" [0 0.5 0] "float udelta" [0.5] "float vdelta" [0.5]',
    'Texture "paint_z" "float" "imagemap" "string filename" "textures/paint_z.png" "string encoding" "linear" '
    '"string mapping" "planar" "vector3 v1" [0 0 5] "vector3 v2" [0 0 0] "float udelta" [0] "float vdelta" [0.5] "string wrap" "clamp"',
    f'MakeNamedMaterial "leaf_g" "string type" "diffusetransmission" {leaf}',
    f'MakeNamedMaterial "leaf_d" "string type" "diffusetransmission" {dry}',
    'MakeNamedMaterial "paint" "string type" "diffuse" "spectrum reflectance" [395 .1 420 .85 1005 .85]',
    'MakeNamedMaterial "blade" "string type" "mix" "string materials" ["leaf_g" "leaf_d"] "texture amount" "dry"',
    'MakeNamedMaterial "blade_pin" "string type" "mix" "string materials" ["blade" "paint"] "texture amount" "paint_xy"',
    'MakeNamedMaterial "blade_p" "string type" "mix" "string materials" ["blade" "blade_pin"] "texture amount" "paint_z"',
    "AttributeBegin", 'NamedMaterial "blade_p"', *quads, "AttributeEnd", ""]))
print("wrote", d / "paint_mix_test.pbrt")
