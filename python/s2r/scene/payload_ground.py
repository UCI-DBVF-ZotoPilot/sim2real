"""Write a PBRT-v4 scene: the payload on a ground plane, seen by the B0332 from straight above.

The layout follows ISET3d's own scene files (Film / Sampler / Integrator, `Scale -1 1 1`, LookAt,
Camera, then MakeNamedMaterial + plymesh shapes), so `piRead` can load it. Lights are added in
MATLAB with ISET3d (renderPayload), so the light spectra are handled by ISET3d.

Camera: a pinhole with the calibrated focal length (fx 914.7 px at 1280 x 800, so 47.25 deg across
the short axis; PBRT's "fov" refers to the short axis). The real principal point and lens
distortion are applied after rendering (twin_postprocess.py), because PBRT's pinhole is centred.

Payload materials and paint: s2r.scene.payload_model. The ground is mid-grey (like dry grass or
asphalt, reflectance 0.2). Default ring bands: 5.5-7.5 cm and 9.5-12.5 cm, sized for >= 2 px per band
at 30 ft (1.0 cm/px).

usage: python -m s2r.scene.payload_ground [--height-m 9.144] [--yaw-deg 0] [--offset-m 0 0] [--out payload_scene]
"""
import argparse
import json
import math
import shutil
from pathlib import Path

from s2r.paths import INTRINSICS, MESHES, SCENES, rel
from s2r.scene import payload_model as pm

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--payload", type=Path, default=MESHES, help="folder from s2r.scene.step_mesh")
ap.add_argument("--intrinsics", type=Path, default=INTRINSICS)
ap.add_argument("--height-m", type=float, default=9.144, help="camera height above the ground (30 ft = 9.144 m)")
ap.add_argument("--offset-m", type=float, nargs=2, default=(0.0, 0.0), help="payload offset on the ground (x, y)")
ap.add_argument("--yaw-deg", type=float, default=0.0, help="payload rotation about the vertical")
ap.add_argument("--spp", type=int, default=256, help="samples per pixel")
ap.add_argument("--out", type=Path, default=SCENES / "payload_scene")
ap.add_argument("--rings", default="0.055:0.075,0.095:0.125",
                help='funnel paint: "r0:r1" white annuli (m), "r0:r1@kN" = N white sectors, or "none"')
args = ap.parse_args()


cal = json.loads(args.intrinsics.read_text())
w, h = cal["image_size"]
fx, fy = cal["camera_matrix"][0][0], cal["camera_matrix"][1][1]
fov_short = math.degrees(2 * math.atan((min(w, h) / 2) / (fy if h < w else fx)))

GROUND = '"string type" "diffuse" "spectrum reflectance" [395 0.2 1005 0.2]'

paint = {"rings": pm.parse_bands(args.rings)}
manifest = json.loads((args.payload / "manifest.json").read_text())
args.out.mkdir(parents=True, exist_ok=True)
(args.out / "geometry").mkdir(exist_ok=True)
pm.write_textures(paint, args.out / "textures")
for p in manifest["parts"]:
    shutil.copy2(args.payload / p["file"], args.out / "geometry" / p["file"])

name = args.out.name
G = 30.0                                                               # ground half-size, m

lines = [
    f'# payload on the ground, camera {args.height_m:.3f} m above, looking straight down',
    f'Film "gbuffer" "integer xresolution" [{w}] "integer yresolution" [{h}] "string filename" "{name}.exr"',
    'PixelFilter "box" "float xradius" [0.5] "float yradius" [0.5]',
    'Sampler "halton" "integer pixelsamples" [%d]' % args.spp,
    'Integrator "path" "integer maxdepth" [5]',
    'Scale -1 1 1 #avoid the \'flipped image\' bug..',
    f'LookAt 0 0 {args.height_m}  0 0 0  0 1 0',
    f'Camera "perspective" "float fov" [{fov_short:.6f}]',
    'WorldBegin',
    '',
]
lines += pm.material_lines() + [f'MakeNamedMaterial "ground" {GROUND}']
lines += ['',
          'AttributeBegin',
          '#ObjName ground',
          '\tNamedMaterial "ground"',
          f'\tShape "bilinearmesh" "point3 P" [{-G} {-G} 0  {G} {-G} 0  {-G} {G} 0  {G} {G} 0] '
          f'"point2 uv" [0 0 1 0 0 1 1 1]',
          'AttributeEnd',
          '']
lines += pm.payload_block(manifest["parts"], pm.transform(args.yaw_deg, *args.offset_m), paint, "geometry") + ['']
# World block in an Included file, as s2r.scene.field does: ISET3d's 'Copy' exporter passes an
# Include through untouched but re-serialises inline statements (it mangles "string materials" [..]).
k = lines.index('WorldBegin') + 1
(args.out / f"{name}_world.pbrt").write_text("\n".join(lines[k:]))
(args.out / f"{name}.pbrt").write_text("\n".join(lines[:k] + [f'Include "{name}_world.pbrt"', '']))
(args.out / "scene_meta.json").write_text(json.dumps(dict(
    height_m=args.height_m, offset_m=list(args.offset_m), yaw_deg=args.yaw_deg, fov_short_deg=fov_short,
    resolution=[w, h], intrinsics=rel(args.intrinsics), materials={**pm.MATERIALS, "ground": GROUND},
    ring_bands_m=[b[:2] for b in paint["rings"]],
    part_materials={p["name"]: pm.part_material(p["name"], paint) for p in manifest["parts"]}), indent=2))
print(f"wrote {args.out / (name + '.pbrt')}: {len(manifest['parts'])} parts, fov {fov_short:.3f} deg, "
      f"camera {args.height_m} m, {w}x{h}")
