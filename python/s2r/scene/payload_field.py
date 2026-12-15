"""Put the ringed payload into a grass field scene: <out>/ = a copy of the field folder plus the payload.

    .venv/Scripts/python.exe -m s2r.scene.payload_field [--field paint_base] [--out payload_grass]
                                                         [--at 30.48 0] [--yaw-deg 0] [--lift-m 0.03]

Same payload model as s2r.scene.payload_ground (s2r.scene.payload_model: materials, painted rings).
The payload sits --lift-m above the soil plane, resting on the mown sward (~6.4 cm tall blades,
compressed; APPROXIMATE). The field folder is copied once; later calls only rewrite
payload_world.pbrt (pose/yaw) and the main file. The main file is the field's own header
(camera/film/sampler) + Include field_world.pbrt + Include payload_world.pbrt; the camera pose is
set per view in MATLAB (payloadGrassSweep), like renderField.
"""
import argparse
import json
import math
import shutil

import numpy as np
from s2r.paths import MESHES, SCENES, STOP_FILE
from s2r.scene import payload_model as pm

if STOP_FILE.exists():   # graceful stop between renders (never kill a running pbrt)
    raise SystemExit("STOP_SWEEP present: stopping the sweep before the next render")
ap = argparse.ArgumentParser()
ap.add_argument("--field", default="paint_base")
ap.add_argument("--out", default="payload_grass")
ap.add_argument("--at", type=float, nargs=2, default=(30.48, 0.0), help="payload centre, field metres (x east, y north)")
ap.add_argument("--yaw-deg", type=float, default=0.0)
ap.add_argument("--lift-m", type=float, default=pm.GEOMETRY["lift_on_grass_m"])
ap.add_argument("--rings", default="0.055:0.075,0.095:0.125",
                help='funnel paint: "r0:r1" white annuli (m), "r0:r1@kN" = N white sectors (50%% duty), or "none"')
ap.add_argument("--floor", default="none", help="hole-floor paint (casing top under the throat, r < 0.044), same syntax")
ap.add_argument("--drone", type=float, nargs=3, default=None, metavar=("X", "Y", "Z"),
                help="add the drone's silhouette 3 cm above this point (the camera), so it casts a shadow")
ap.add_argument("--drone-diag", type=float, default=0.70, help="motor-to-motor diagonal, m (PLACEHOLDER: real size unknown)")
ap.add_argument("--drone-prop", type=float, default=0.254, help="prop diameter, m (10 in, PLACEHOLDER)")
ap.add_argument("--drone-dynamic", action="store_true",
                help="Include drone_pose.pbrt (rewritten per frame by s2r.renderPayloadPoses from s2r.scene.drone)")
ap.add_argument("--drone-model", default=None,
                help="s2r.scene.drone model JSON; a step_mesh model's PLY parts are copied to geometry/drone")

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

paint = {"rings": pm.parse_bands(a.rings), "floor": pm.parse_bands(a.floor)}
pm.write_textures(paint, out / "textures")
L = ["# payload (s2r.scene.payload_field)", *pm.material_lines(),
     *pm.payload_block(manifest["parts"], pm.transform(a.yaw_deg, *a.at, a.lift_m), paint, "geometry/payload")]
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
    L += ["# drone silhouette (s2r.scene.payload_field --drone)", "AttributeBegin", '\tNamedMaterial "pl_black"',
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
if a.drone_dynamic:
    # the airframe moves with the camera: renderPayloadPoses copies each frame's include over drone_pose.pbrt
    L += ['Include "drone_pose.pbrt"']
    (out / "drone_pose.pbrt").write_text("# no drone yet (s2r.renderPayloadPoses writes it per frame)\n")
    if a.drone_model:
        from s2r.scene import drone as dr
        dm = dr.load_model(a.drone_model)
        if dm["type"] == "step_mesh":
            (out / "geometry" / "drone").mkdir(parents=True, exist_ok=True)
            for _, ply, _ in dr.step_parts(dm):
                shutil.copy2(ply, out / "geometry" / "drone" / ply.name)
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
if a.drone_dynamic:
    meta["payload"]["drone_dynamic"] = dict(model=a.drone_model or "assets/drone/placeholder.json")
meta["ring_bands_m"] = [b[:2] for b in paint["rings"]]
(out / "scene_meta.json").write_text(json.dumps(meta, indent=1))
print(f"wrote {out / (a.out + '.pbrt')}: payload at {a.at} m, yaw {a.yaw_deg:.0f}, lift {a.lift_m} m")
