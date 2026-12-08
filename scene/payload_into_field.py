"""Put the ringed payload into a grass field scene: <out>/ = a copy of the field folder plus the payload.

    .venv/Scripts/python.exe scene/payload_into_field.py [--field paint_base] [--out payload_grass]
                                                         [--at 30.48 0] [--yaw-deg 0] [--lift-m 0.03]

Same payload model as write_pbrt_scene.py (black plastic 5%, carbon plates 4%, matte TiO2-white rings
painted on the funnel cone through a top-down planar map in the payload's own frame), with names
prefixed "pl_" so they can't clash with the field's materials (the field has its own paint_white).
The payload sits --lift-m above the soil plane, resting on the mown sward (~6.4 cm tall blades,
compressed; APPROXIMATE). The field folder is copied once; later calls only rewrite
payload_world.pbrt (pose/yaw) and the main file. The main file is the field's own header
(camera/film/sampler) + Include field_world.pbrt + Include payload_world.pbrt; the camera pose is
set per view in MATLAB (payload_grass_sweep.m), like render_field.m.
"""
import argparse
import json
import math
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

here = Path(__file__).resolve().parent
MESHES = here.parent / "assets" / "payload" / "meshes"
SCENES = here.parent / "work" / "scenes"
if (here.parent / "work" / "STOP_SWEEP").exists():   # graceful stop between renders (never kill a running pbrt)
    raise SystemExit("STOP_SWEEP present: stopping the sweep before the next render")
ap = argparse.ArgumentParser()
ap.add_argument("--field", default="paint_base")
ap.add_argument("--out", default="payload_grass")
ap.add_argument("--at", type=float, nargs=2, default=(30.48, 0.0), help="payload centre, field metres (x east, y north)")
ap.add_argument("--yaw-deg", type=float, default=0.0)
ap.add_argument("--lift-m", type=float, default=0.03)
ap.add_argument("--rings", default="0.055:0.075,0.095:0.125",
                help='funnel paint: "r0:r1" white annuli (m), "r0:r1@kN" = N white sectors (50%% duty), or "none"')
ap.add_argument("--floor", default="none", help="hole-floor paint (casing top under the throat, r < 0.044), same syntax")
ap.add_argument("--drone", type=float, nargs=3, default=None, metavar=("X", "Y", "Z"),
                help="add the drone's silhouette 3 cm above this point (the camera), so it casts a shadow")
ap.add_argument("--drone-diag", type=float, default=0.70, help="motor-to-motor diagonal, m (PLACEHOLDER: real size unknown)")
ap.add_argument("--drone-prop", type=float, default=0.254, help="prop diameter, m (10 in, PLACEHOLDER)")

a = ap.parse_args()

src, out = SCENES / a.field, SCENES / a.out
if not out.is_dir():
    shutil.copytree(src, out, ignore=shutil.ignore_patterns(f"{a.field}.pbrt", f"{a.field}.exr"))
manifest = json.loads((MESHES / "manifest.json").read_text())
(out / "geometry" / "payload").mkdir(parents=True, exist_ok=True)
for p in manifest["parts"]:
    dst = out / "geometry" / "payload" / p["file"]
    if not dst.is_file():
        shutil.copy2(MESHES / p["file"], dst)

def parse(spec):
    out_ = []
    for b in ([] if spec == "none" else spec.split(",")):
        rad, _, k = b.partition("@k")
        r0, r1 = map(float, rad.split(":"))
        out_.append((r0, r1, int(k) if k else 0))
    return out_


def paint_map(bb, path):
    """Binary top-down paint map, 32 cm square centred on the payload axis. Sectors start at +x."""
    xs = (np.arange(NPX) + 0.5) / NPX * 2 * HALF - HALF
    X, Y = np.meshgrid(xs, xs)
    rr, th = np.hypot(X, Y), np.arctan2(Y, X)
    m = np.zeros_like(rr, bool)
    for r0, r1, k in bb:
        m |= (rr >= r0) & (rr < r1) & ((np.sin(k * th) >= 0) if k else True)
    Image.fromarray((m * 255).astype(np.uint8)).save(path)


HALF, NPX = 0.16, 1280
bands, floor = parse(a.rings), parse(a.floor)
if bands:
    paint_map(bands, out / "textures" / "payload_rings.png")
if floor:
    paint_map(floor, out / "textures" / "payload_floor.png")

yaw = math.radians(a.yaw_deg)
c, s = math.cos(yaw), math.sin(yaw)
x0, y0 = a.at
xf = f"{c} {s} 0 0  {-s} {c} 0 0  0 0 1 0  {x0} {y0} {a.lift_m} 1"     # column-major
L = ["# payload (payload_into_field.py)",
     'MakeNamedMaterial "pl_black" "string type" "coateddiffuse" "spectrum reflectance" [395 0.05 1005 0.05] "float roughness" [0.2]',
     'MakeNamedMaterial "pl_carbon" "string type" "coateddiffuse" "spectrum reflectance" [395 0.04 1005 0.04] "float roughness" [0.1]',
     'MakeNamedMaterial "pl_paint_white" "string type" "diffuse" "spectrum reflectance" [395 0.50 420 0.75 450 0.82 500 0.85 '
     '600 0.86 700 0.86 830 0.86 900 0.86 1005 0.85]',
     "AttributeBegin", f"\tTransform [{xf}]"]
if bands:
    L += [f'\tTexture "pl_ringmap" "float" "imagemap" "string filename" "textures/payload_rings.png" "string wrap" "clamp" '
          f'"string mapping" "planar" "vector3 v1" [{1 / (2 * HALF):.8g} 0 0] "vector3 v2" [0 {1 / (2 * HALF):.8g} 0] '
          '"float udelta" [0.5] "float vdelta" [0.5]',
          '\tMakeNamedMaterial "pl_funnel_rings" "string type" "mix" "string materials" ["pl_black" "pl_paint_white"] '
          '"texture amount" "pl_ringmap"']
if floor:
    L += [f'\tTexture "pl_floormap" "float" "imagemap" "string filename" "textures/payload_floor.png" "string wrap" "clamp" '
          f'"string mapping" "planar" "vector3 v1" [{1 / (2 * HALF):.8g} 0 0] "vector3 v2" [0 {1 / (2 * HALF):.8g} 0] '
          '"float udelta" [0.5] "float vdelta" [0.5]',
          '\tMakeNamedMaterial "pl_floor_rings" "string type" "mix" "string materials" ["pl_black" "pl_paint_white"] '
          '"texture amount" "pl_floormap"']
for p in manifest["parts"]:
    mat = ("pl_funnel_rings" if (p["name"] == "payload funnel_Part2" and bands)
           else "pl_floor_rings" if (p["name"] == "outer casing_Part1" and floor)
           else "pl_carbon" if "carbon" in p["name"].lower() else "pl_black")
    L += ["\tAttributeBegin", f'\t\tNamedMaterial "{mat}"',
          f'\t\tShape "plymesh" "string filename" ["geometry/payload/{p["file"]}"]', "\tAttributeEnd"]
L += ["AttributeEnd"]
if a.drone:
    # flat X-quad silhouette just above the camera: invisible to the down-looking camera, but it blocks sun
    # and sky like the real airframe. Body 0.20 m square, 3 cm arms, props as partly opaque disks (spinning
    # blades block ~blade solidity of the light). All sizes are PLACEHOLDERS until the user's frame is known.
    dx, dy, dz = a.drone
    dz += 0.03
    R = a.drone_diag / 2

    def quad(cx, cy, hx, hy, ang):
        ca, sa = math.cos(ang), math.sin(ang)
        pts = [(cx + ca * u - sa * v, cy + sa * u + ca * v) for u, v in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))]
        P = " ".join(f"{x:.4f} {y:.4f} {dz:.4f}" for x, y in pts)
        return f'\tShape "trianglemesh" "point3 P" [{P}] "integer indices" [0 1 2 0 2 3]'
    L += ["# drone silhouette (payload_into_field.py --drone)", "AttributeBegin", '\tNamedMaterial "pl_black"',
          quad(dx, dy, 0.10, 0.10, 0.0)]
    for i in range(4):
        ang = math.radians(45 + 90 * i)
        L.append(quad(dx + 0.5 * R * math.cos(ang), dy + 0.5 * R * math.sin(ang), 0.5 * R, 0.015, ang))
    # props: frozen 2-blade props (the camera's ~0.06 ms exposure is ~2 deg of rotation at 6000 rpm, so the
    # blades' shadows are sharp, not a blurred disk); blade chord 2.5 cm, random phase per motor
    rng = np.random.default_rng(int(abs(dx * 1000 + dy * 100)) % 2**32)
    for i in range(4):
        ang = math.radians(45 + 90 * i)
        L.append(quad(dx + R * math.cos(ang), dy + R * math.sin(ang), a.drone_prop / 2, 0.0125, rng.uniform(0, math.pi)))
    L += ["AttributeEnd"]
L += [""]
(out / "payload_world.pbrt").write_text("\n".join(L))

head = (src / f"{a.field}.pbrt").read_text().splitlines()
k = head.index('Include "field_world.pbrt"')
head[k + 1:k + 1] = ['Include "payload_world.pbrt"']
head = [ln.replace(f'"{a.field}.exr"', f'"{a.out}.exr"') for ln in head]
(out / f"{a.out}.pbrt").write_text("\n".join(head) + "\n")
meta = json.loads((src / "scene_meta.json").read_text())
meta["payload"] = dict(at_m=list(a.at), yaw_deg=a.yaw_deg, lift_m=a.lift_m, rings=a.rings, floor=a.floor,
                       drone=dict(at_m=a.drone, diag_m=a.drone_diag, prop_m=a.drone_prop)
                       if a.drone else None)
meta["ring_bands_m"] = [b[:2] for b in bands]
(out / "scene_meta.json").write_text(json.dumps(meta, indent=1))
print(f"wrote {out / (a.out + '.pbrt')}: payload at {a.at} m, yaw {a.yaw_deg:.0f}, lift {a.lift_m} m")
