"""The drone's airframe for shadows: one pbrt include per frame that places it on the camera's pose.

The drone flies with the camera (hard mount), so its body frame IS the camera frame: origin at the
optical centre, x right, y forward (= image up), z up (= minus the optical axis). The camera looks down
and every part of the model sits above z = 0, so the airframe is never in view; it only blocks sun and
sky, which is what casts the shadow (and slightly dims the payload from directly above at low height).

Models (--model, a JSON file):
  * "parametric_quad" (assets/drone/placeholder.json, the default): X-quad body box, arms, motors and
    frozen 2-blade props. All sizes are PLACEHOLDERS until the team's frame is known.
  * "step_mesh": a CAD model. Convert the STEP once with the payload's tool,
        python -m s2r.scene.step_mesh drone.step --out assets/drone/meshes --up <y|z>
    then write a model JSON (assets/drone/README.md):
        {"type": "step_mesh", "mesh_dir": "assets/drone/meshes",
         "camera_in_mesh_m": [x, y, z], "forward_in_mesh": [0, 1, 0], "material": "pl_black",
         "exclude_parts": ["camera..."]}
    camera_in_mesh_m is the camera's optical centre in the mesh frame (metres, Z up, origin at the
    assembly's bottom-face centre, as step_mesh writes it); forward_in_mesh the nose direction.

Usage:
  python -m s2r.scene.drone frames <trajectory.csv> <outdir> [--at 30.48 0] [--model placeholder.json]
      writes <outdir>/drone_fNNNN.pbrt for every trajectory row (+ drone_model.json); the camera pose
      uses exactly s2r.renderPayloadPoses' cameraPose convention (yaw-pitch-roll, its header).
  python -m s2r.scene.drone check [--model ...]
      prints the model's extent and its lowest point (must be > 0: above the camera).
Props spin at ~100 rev/s, so at 100 FPS each frame's blade angle is effectively random (seeded per frame).
"""
import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np
import trimesh
from s2r.paths import ASSETS, ROOT, rel

DRONE = ASSETS / "drone"
PLACEHOLDER = DRONE / "placeholder.json"


# ---- model -> list of (name, vertices (n,3) body frame, faces (m,3)) or (name, ply file, 4x4 body transform)
def parametric_quad(p, prop_phase):
    parts = []
    bx, by, bz = p["body_m"]
    z0 = p["body_bottom_above_camera_m"]
    body = trimesh.creation.box(extents=(bx, by, bz))
    body.apply_translation((0, 0, z0 + bz / 2))
    parts.append(("body", body))
    R = p["motor_diagonal_m"] / 2
    zc = z0 + bz / 2
    for i in range(4):
        ang = math.radians(45 + 90 * i)
        c, s = math.cos(ang), math.sin(ang)
        arm = trimesh.creation.box(extents=(R, p["arm_width_m"], p["arm_height_m"]))
        arm.apply_transform(trimesh.transformations.rotation_matrix(ang, (0, 0, 1)))
        arm.apply_translation((0.5 * R * c, 0.5 * R * s, zc))
        parts.append((f"arm{i}", arm))
        motor = trimesh.creation.cylinder(radius=p["motor_diameter_m"] / 2, height=p["motor_height_m"], sections=16)
        zm = zc + p["arm_height_m"] / 2 + p["motor_height_m"] / 2
        motor.apply_translation((R * c, R * s, zm))
        parts.append((f"motor{i}", motor))
        zp = zm + p["motor_height_m"] / 2 + 0.005
        for b in range(p["prop_blades"]):
            a = prop_phase[i] + math.pi * 2 * b / p["prop_blades"]
            L, w = p["prop_diameter_m"] / 2, p["prop_chord_m"] / 2
            # one blade: hub to tip along angle a, a flat quad (thin, so its shadow is its planform)
            ca, sa = math.cos(a), math.sin(a)
            pts = np.array([[0, -w], [L, -w], [L, w], [0, w]])
            xy = np.c_[pts[:, 0] * ca - pts[:, 1] * sa, pts[:, 0] * sa + pts[:, 1] * ca] + (R * c, R * s)
            v = np.c_[xy, np.full(4, zp)]
            parts.append((f"prop{i}_{b}", trimesh.Trimesh(v, [[0, 1, 2], [0, 2, 3]], process=False)))
    return [(n, m.vertices, m.faces) for n, m in parts]


def load_model(path):
    p = json.loads(Path(path).read_text())
    if p["type"] not in ("parametric_quad", "step_mesh"):
        raise SystemExit(f"unknown drone model type {p['type']!r} in {path}")
    return p


def step_parts(p):
    """CAD parts as (name, ply path, 4x4 mesh->body transform)."""
    mdir = (ROOT / p["mesh_dir"]) if not Path(p["mesh_dir"]).is_absolute() else Path(p["mesh_dir"])
    man = json.loads((mdir / "manifest.json").read_text())
    fwd = np.asarray(p.get("forward_in_mesh", [0, 1, 0]), float); fwd[2] = 0; fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, [0, 0, 1])
    Rm = np.vstack([right, fwd, [0, 0, 1]])               # rows: body axes in mesh coords -> mesh to body
    T = np.eye(4); T[:3, :3] = Rm; T[:3, 3] = -Rm @ np.asarray(p["camera_in_mesh_m"], float)
    skip = [s.lower() for s in p.get("exclude_parts", [])]
    return [(q["name"] if "name" in q else q["file"], mdir / q["file"], T) for q in man["parts"]
            if not any(s in q["file"].lower() for s in skip)]


# ---- camera pose: identical to s2r.renderPayloadPoses cameraPose
def body_to_world(row, at):
    psi, th, ph = (math.radians(float(row.get(k, 0) or 0)) for k in ("cam_yaw_deg", "cam_pitch_deg", "cam_roll_deg"))
    cam = np.array([at[0] + float(row["cam_dx_m"]), at[1] + float(row["cam_dy_m"]), float(row["height_m"])])
    f0 = np.array([math.sin(psi), math.cos(psi), 0.0]); r0 = np.array([math.cos(psi), -math.sin(psi), 0.0])
    d0 = np.array([0.0, 0.0, -1.0])
    up = f0 * math.cos(th) + d0 * (-math.sin(th))
    d = f0 * (math.sin(th) * math.cos(ph)) + r0 * (-math.sin(ph)) + d0 * (math.cos(th) * math.cos(ph))
    right = np.cross(d, up)                               # x right = d x forward (nadir, yaw 0: east)
    M = np.eye(4); M[:3, 0] = right; M[:3, 1] = up; M[:3, 2] = -d; M[:3, 3] = cam
    return M


def pbrt_matrix(M):
    return " ".join(f"{v:.9g}" for v in M.T.reshape(-1))   # pbrt matrices are column-major


def frame_include(model, M, frame, seed, ply_rel="geometry/drone"):
    mat = model.get("material", "pl_black")
    L = [f"# drone airframe, frame {frame} (s2r.scene.drone)", "AttributeBegin", f"\tConcatTransform [{pbrt_matrix(M)}]",
         f'\tNamedMaterial "{mat}"']
    if model["type"] == "parametric_quad":
        rng = np.random.default_rng([seed, int(frame)])
        for name, v, f in parametric_quad(model, rng.uniform(0, 2 * math.pi, 4)):
            P = " ".join(f"{x:.5f}" for x in np.asarray(v).reshape(-1))
            I = " ".join(str(int(i)) for i in np.asarray(f).reshape(-1))
            L.append(f'\tShape "trianglemesh" "point3 P" [{P}] "integer indices" [{I}]')
    else:
        for name, ply, T in step_parts(model):
            L += ["\tAttributeBegin", f"\t\tConcatTransform [{pbrt_matrix(T)}]",
                  f'\t\tShape "plymesh" "string filename" "{ply_rel}/{ply.name}"', "\tAttributeEnd"]
    L += ["AttributeEnd", ""]
    return "\n".join(L)


def lowest_point(model):
    if model["type"] == "parametric_quad":
        return min(np.asarray(v)[:, 2].min() for _, v, _ in parametric_quad(model, [0, 0, 0, 0]))
    zs = []
    for _, ply, T in step_parts(model):
        m = trimesh.load(ply, process=False)
        zs.append((m.vertices @ T[:3, :3].T + T[:3, 3])[:, 2].min())
    return min(zs)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("frames")
    f.add_argument("trajectory", type=Path)
    f.add_argument("outdir", type=Path)
    f.add_argument("--at", type=float, nargs=2, default=(30.48, 0.0), help="payload centre (as renderPayloadPoses At)")
    f.add_argument("--model", type=Path, default=PLACEHOLDER)
    f.add_argument("--seed", type=int, default=1, help="prop blade phases")
    c = sub.add_parser("check")
    c.add_argument("--model", type=Path, default=PLACEHOLDER)
    a = ap.parse_args()
    model = load_model(a.model)
    zmin = lowest_point(model)
    if zmin <= 0:
        raise SystemExit(f"drone model {a.model}: lowest point {zmin:.3f} m is not above the camera (z > 0)")
    if a.cmd == "check":
        print(f"{rel(a.model)}: type {model['type']}, lowest point {zmin * 100:.1f} cm above the camera")
        return
    a.outdir.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(a.trajectory.open()))
    for r in rows:
        M = body_to_world(r, a.at)
        (a.outdir / f"drone_f{int(r['frame']):04d}.pbrt").write_text(frame_include(model, M, r["frame"], a.seed))
    info = dict(model=rel(a.model), model_params=model, trajectory=rel(a.trajectory), at_m=list(a.at), seed=a.seed,
                frames=len(rows), lowest_point_above_camera_m=round(float(zmin), 4))
    if model["type"] == "step_mesh":
        info["ply"] = [rel(p) for _, p, _ in step_parts(model)]
    (a.outdir / "drone_model.json").write_text(json.dumps(info, indent=1))
    print(f"wrote {len(rows)} drone includes to {a.outdir} ({model['type']}, lowest point {zmin * 100:.1f} cm above the camera)")


if __name__ == "__main__":
    main()
