"""The payload's look in PBRT: materials, painted rings and the plymesh block. One model, shared by
s2r.scene.payload_ground (payload on a grey plane) and s2r.scene.payload_field (payload in the grass field).

Materials: plastic parts are black plastic (user, 2026-12-06), coated diffuse with 5% reflectance;
carbon plates are dark and slightly glossy (4%). Explicit flat spectra over the NIR renderer's whole
range (395-1005 nm), not rgb: pbrt's RGB upsampling gives arbitrary values past 700 nm, and pbrt returns
0 outside a listed spectrum's range. Flat is right for carbon-black-pigmented plastic and carbon fibre
(black in the NIR too); dyed black plastics can be NIR-bright (APPROXIMATE until measured: see docs/prompts/02).

Paint (user, 2026-12-07): white bands PAINTED on the funnel cone (plan-view radius 4.5-13 cm, ~24 deg
slope; flat rim 13-15 cm) and optionally on the hole floor (casing top under the throat, r < 0.044).
A band spec is "r0:r1" (plan-view metres) or "r0:r1@kN" (N white sectors, 50% duty, starting at +x),
comma-separated, or "none". A binary map projected straight down (planar texture in the payload's own
frame) mixes the black plastic with matte white paint, so the rings stay circles in plan view whatever
the slope. White paint = the field model's TiO2 white (s2r.scene.field), APPROXIMATE.
All names carry a "pl_" prefix so they cannot clash with the field's own materials.
"""
import json
import math

import numpy as np
from PIL import Image
from s2r.paths import PAYLOAD_GEOMETRY

GEOMETRY = json.loads(PAYLOAD_GEOMETRY.read_text())   # top_z_m, ring_z_m, lift_on_grass_m

MATERIALS = {   # name: PBRT material block
    "pl_black": '"string type" "coateddiffuse" "spectrum reflectance" [395 0.05 1005 0.05] "float roughness" [0.2]',
    "pl_carbon": '"string type" "coateddiffuse" "spectrum reflectance" [395 0.04 1005 0.04] "float roughness" [0.1]',
    "pl_paint_white": '"string type" "diffuse" "spectrum reflectance" [395 0.50 420 0.75 450 0.82 500 0.85 '
                      '600 0.86 700 0.86 830 0.86 900 0.86 1005 0.85]',
}
PAINTED = {   # paint layer: (part it is painted on, map file under textures/)
    "rings": ("payload funnel_Part2", "payload_rings.png"),
    "floor": ("outer casing_Part1", "payload_floor.png"),
}
MAP_HALF_M, MAP_PX = 0.16, 1280      # paint map: 32 cm square centred on the payload axis, 0.25 mm/px


def parse_bands(spec):
    """'r0:r1[@kN],...' or 'none' -> [(r0, r1, k)], k = 0 for a full annulus."""
    bands = []
    for b in ([] if spec == "none" else spec.split(",")):
        rad, _, k = b.partition("@k")
        r0, r1 = map(float, rad.split(":"))
        bands.append((r0, r1, int(k) if k else 0))
    return bands


def paint_map(bands, path):
    """Write the binary top-down paint map (white = painted)."""
    xs = (np.arange(MAP_PX) + 0.5) / MAP_PX * 2 * MAP_HALF_M - MAP_HALF_M
    X, Y = np.meshgrid(xs, xs)
    rr, th = np.hypot(X, Y), np.arctan2(Y, X)
    m = np.zeros_like(rr, bool)
    for r0, r1, k in bands:
        m |= (rr >= r0) & (rr < r1) & ((np.sin(k * th) >= 0) if k else True)
    Image.fromarray((m * 255).astype(np.uint8)).save(path)


def transform(yaw_deg, x, y, z=0):
    """PBRT Transform matrix (column-major) for a yaw about the vertical, then a translation."""
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    return f"{c} {s} 0 0  {-s} {c} 0 0  0 0 1 0  {x} {y} {z} 1"


def part_material(part_name, paint):
    """Material name for a mesh part, given the paint layers present ({'rings': bands, 'floor': bands})."""
    for layer, (part, _) in PAINTED.items():
        if part_name == part and paint.get(layer):
            return f"pl_{layer}"
    return "pl_carbon" if "carbon" in part_name.lower() else "pl_black"


def write_textures(paint, texdir):
    """Write a paint map for each non-empty layer into texdir."""
    for layer, bands in paint.items():
        if bands:
            texdir.mkdir(parents=True, exist_ok=True)
            paint_map(bands, texdir / PAINTED[layer][1])


def material_lines():
    return [f'MakeNamedMaterial "{name}" {body}' for name, body in MATERIALS.items()]


def payload_block(parts, xform, paint, geometry_dir):
    """The payload's PBRT lines: one AttributeBegin with the transform, the paint mixes (declared after
    the Transform, so the planar maps are in the payload's own frame) and one plymesh per part."""
    v = f"{1 / (2 * MAP_HALF_M):.8g}"
    L = ["AttributeBegin", "#ObjName payload", f"\tTransform [{xform}]"]
    for layer, bands in paint.items():
        if bands:
            L += [f'\tTexture "pl_{layer}_map" "float" "imagemap" "string filename" "textures/{PAINTED[layer][1]}" '
                  f'"string wrap" "clamp" "string mapping" "planar" "vector3 v1" [{v} 0 0] "vector3 v2" [0 {v} 0] '
                  '"float udelta" [0.5] "float vdelta" [0.5]',
                  f'\tMakeNamedMaterial "pl_{layer}" "string type" "mix" "string materials" ["pl_black" "pl_paint_white"] '
                  f'"texture amount" "pl_{layer}_map"']
    for p in parts:
        L += ["\tAttributeBegin", f"\t#ObjName {p['file'][:-4]}", f'\t\tNamedMaterial "{part_material(p["name"], paint)}"',
              f'\t\tShape "plymesh" "string filename" ["{geometry_dir}/{p["file"]}"]', "\tAttributeEnd"]
    return L + ["AttributeEnd"]
