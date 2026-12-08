"""Write a PBRT-v4 scene: the payload on a ground plane, seen by the B0332 from straight above.

The layout follows ISET3d's own scene files (Film / Sampler / Integrator, `Scale -1 1 1`, LookAt,
Camera, then MakeNamedMaterial + plymesh shapes), so `piRead` can load it. Lights are added in
MATLAB with ISET3d (render_payload.m), so the light spectra are handled by ISET3d.

Camera: a pinhole with the calibrated focal length (fx 914.7 px at 1280 x 800, so 47.25 deg across
the short axis; PBRT's "fov" refers to the short axis). The real principal point and lens
distortion are applied after rendering (twin_postprocess.py), because PBRT's pinhole is centred.

Materials: plastic parts are black plastic (user, 2026-12-06), modelled as coated diffuse with
5% reflectance; carbon plates are dark and slightly glossy, the ground is mid-grey (like dry
grass or asphalt, reflectance 0.2).

Localisation rings (user, 2026-12-07): concentric white rings PAINTED on the payload funnel's cone
(plan-view radius 4.5-13 cm, ~24 deg slope; flat rim 13-15 cm). --rings gives the white bands as
plan-view radii in metres; a binary map projected straight down (planar texture in the payload's own
frame) mixes the funnel's black plastic with matte white paint, so the rings stay circles in plan view
whatever the slope. White paint = the field model's TiO2 white (write_field_scene.py), APPROXIMATE.
Default bands: 5.5-7.5 cm and 9.5-12.5 cm, sized for >= 2 px per band at 30 ft (1.0 cm/px).

usage: write_pbrt_scene.py [--height-m 9.144] [--yaw-deg 0] [--offset-m 0 0] [--out payload_scene]
"""
import argparse
import json
import math
import shutil
from pathlib import Path

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
here = Path(__file__).resolve().parent
ap.add_argument("--payload", type=Path, default=here.parent / "assets" / "payload" / "meshes", help="folder from step_to_mesh.py")
ap.add_argument("--intrinsics", type=Path, default=here.parent / "assets" / "camera" / "calibration" / "combined" / "intrinsics.json")
ap.add_argument("--height-m", type=float, default=9.144, help="camera height above the ground (30 ft = 9.144 m)")
ap.add_argument("--offset-m", type=float, nargs=2, default=(0.0, 0.0), help="payload offset on the ground (x, y)")
ap.add_argument("--yaw-deg", type=float, default=0.0, help="payload rotation about the vertical")
ap.add_argument("--spp", type=int, default=256, help="samples per pixel")
ap.add_argument("--out", type=Path, default=here.parent / "work" / "scenes" / "payload_scene")
ap.add_argument("--rings", default="0.055:0.075,0.095:0.125",
                help="white bands r0:r1 (plan-view metres), comma-separated; 'none' = plain black funnel")
args = ap.parse_args()


def rel(p):
    """Path relative to the sim2real folder when inside it (no machine paths in written metadata)."""
    p = Path(p).resolve()
    return p.relative_to(here.parent).as_posix() if p.is_relative_to(here.parent) else str(p)


cal = json.loads(args.intrinsics.read_text())
w, h = cal["image_size"]
fx, fy = cal["camera_matrix"][0][0], cal["camera_matrix"][1][1]
fov_short = math.degrees(2 * math.atan((min(w, h) / 2) / (fy if h < w else fx)))

# Explicit flat spectra over the NIR renderer's whole range (395-1005 nm), not rgb: pbrt's RGB
# upsampling gives arbitrary values past 700 nm, and pbrt returns 0 outside a listed spectrum's range.
# Flat is right for carbon-black-pigmented plastic and carbon fibre (black in the NIR too); dyed
# black plastics can be NIR-bright (APPROXIMATE until measured: see prompts/02).
MATERIALS = {   # name: PBRT material block
    "plastic_black": '"string type" "coateddiffuse" "spectrum reflectance" [395 0.05 1005 0.05] "float roughness" [0.2]',
    "carbon": '"string type" "coateddiffuse" "spectrum reflectance" [395 0.04 1005 0.04] "float roughness" [0.1]',
    "ground": '"string type" "diffuse" "spectrum reflectance" [395 0.2 1005 0.2]',
    "paint_white": '"string type" "diffuse" "spectrum reflectance" [395 0.50 420 0.75 450 0.82 500 0.85 '
                   '600 0.86 700 0.86 830 0.86 900 0.86 1005 0.85]',
}
RING_PART = "payload funnel_Part2"
MAP_HALF_M, MAP_PX = 0.16, 1280                      # ring map: 32 cm square, 0.25 mm/px


def material_for(part_name):
    if part_name == RING_PART and bands:
        return "funnel_rings"
    return "carbon" if "carbon" in part_name.lower() else "plastic_black"


bands = [] if args.rings == "none" else [tuple(map(float, b.split(":"))) for b in args.rings.split(",")]
manifest = json.loads((args.payload / "manifest.json").read_text())
args.out.mkdir(parents=True, exist_ok=True)
(args.out / "geometry").mkdir(exist_ok=True)
if bands:
    import numpy as np
    from PIL import Image
    (args.out / "textures").mkdir(exist_ok=True)
    xs = (np.arange(MAP_PX) + 0.5) / MAP_PX * 2 * MAP_HALF_M - MAP_HALF_M
    rr = np.hypot(*np.meshgrid(xs, xs))
    ring = np.zeros_like(rr, bool)
    for r0, r1 in bands:
        ring |= (rr >= r0) & (rr < r1)
    Image.fromarray((ring * 255).astype(np.uint8)).save(args.out / "textures" / "rings.png")
for p in manifest["parts"]:
    shutil.copy2(args.payload / p["file"], args.out / "geometry" / p["file"])

name = args.out.name
yaw = math.radians(args.yaw_deg)
c, s = math.cos(yaw), math.sin(yaw)
ox, oy = args.offset_m
payload_xform = f"{c} {s} 0 0  {-s} {c} 0 0  0 0 1 0  {ox} {oy} 0 1"   # PBRT Transform is column-major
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
for mname, body in MATERIALS.items():
    lines.append(f'MakeNamedMaterial "{mname}" {body}')
lines += ['',
          'AttributeBegin',
          '#ObjName ground',
          '\tNamedMaterial "ground"',
          f'\tShape "bilinearmesh" "point3 P" [{-G} {-G} 0  {G} {-G} 0  {-G} {G} 0  {G} {G} 0] '
          f'"point2 uv" [0 0 1 0 0 1 1 1]',
          'AttributeEnd',
          '',
          'AttributeBegin',
          '#ObjName payload',
          f'\tTransform [{payload_xform}]']
if bands:   # declared after the payload Transform, so the planar map is in the payload's own frame
    lines += [f'\tTexture "ringmap" "float" "imagemap" "string filename" "textures/rings.png" "string wrap" "clamp" '
              f'"string mapping" "planar" "vector3 v1" [{1 / (2 * MAP_HALF_M):.8g} 0 0] '
              f'"vector3 v2" [0 {1 / (2 * MAP_HALF_M):.8g} 0] "float udelta" [0.5] "float vdelta" [0.5]',
              '\tMakeNamedMaterial "funnel_rings" "string type" "mix" "string materials" ["plastic_black" "paint_white"] '
              '"texture amount" "ringmap"']
for p in manifest["parts"]:
    lines += ['\tAttributeBegin',
              f'\t#ObjName {p["file"][:-4]}',
              f'\t\tNamedMaterial "{material_for(p["name"])}"',
              f'\t\tShape "plymesh" "string filename" ["geometry/{p["file"]}"]',
              '\tAttributeEnd']
lines += ['AttributeEnd', '']
# World block in an Included file, as write_field_scene.py does: ISET3d's 'Copy' exporter passes an
# Include through untouched but re-serialises inline statements (it mangles "string materials" [..]).
k = lines.index('WorldBegin') + 1
(args.out / f"{name}_world.pbrt").write_text("\n".join(lines[k:]))
(args.out / f"{name}.pbrt").write_text("\n".join(lines[:k] + [f'Include "{name}_world.pbrt"', '']))
(args.out / "scene_meta.json").write_text(json.dumps(dict(
    height_m=args.height_m, offset_m=list(args.offset_m), yaw_deg=args.yaw_deg, fov_short_deg=fov_short,
    resolution=[w, h], intrinsics=rel(args.intrinsics), materials=MATERIALS, ring_bands_m=bands,
    part_materials={p["name"]: material_for(p["name"]) for p in manifest["parts"]}), indent=2))
print(f"wrote {args.out / (name + '.pbrt')}: {len(manifest['parts'])} parts, fov {fov_short:.3f} deg, "
      f"camera {args.height_m} m, {w}x{h}")
