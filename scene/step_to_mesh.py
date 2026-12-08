"""Convert the payload STEP assembly into one triangle mesh per part, for rendering (PBRT reads PLY).

gmsh (OpenCASCADE kernel) reads the STEP and meshes each part's surface. The mesh follows the
curvature (--per-circle elements around a full circle), so round parts stay round at any distance.

The output is put in the scene's frame: metres, Z up, origin at the centre of the assembly's
bottom face. The STEP is in mm with Y up (checked: the thin carbon plates are 3 mm in Y).

Outputs (default ./payload next to this script):
  <part>.ply        one mesh per part (name from the STEP)
  manifest.json     per-part bounding box, triangle count, area; the source file and transform
usage: step_to_mesh.py [assembly.step (default assets/payload/FullAssembly.STEP)] [--per-circle 36] [--min-size-mm 1] [--max-size-mm 10]
"""
import argparse
import json
import re
from pathlib import Path

import gmsh
import numpy as np
import trimesh

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ROOT = Path(__file__).resolve().parents[1]
ap.add_argument("step", type=Path, nargs="?", default=ROOT / "assets" / "payload" / "FullAssembly.STEP")
ap.add_argument("--per-circle", type=int, default=36, help="mesh elements per full circle of curvature")
ap.add_argument("--max-size-mm", type=float, default=10.0, help="largest triangle edge on flat areas")
ap.add_argument("--min-size-mm", type=float, default=1.0,
                help="smallest triangle edge (1 mm is finer than a pixel at >= 1 m: 9.144 m / 914.7 px = 10 mm/px)")
ap.add_argument("--up", choices=["x", "y", "z"], default="y", help="the STEP's up axis")
ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "assets" / "payload" / "meshes")
args = ap.parse_args()

gmsh.initialize()
gmsh.option.setNumber("General.Terminal", 0)
gmsh.model.occ.importShapes(str(args.step))
gmsh.model.occ.synchronize()
gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", args.per_circle)
gmsh.option.setNumber("Mesh.MeshSizeMax", args.max_size_mm)
gmsh.option.setNumber("Mesh.MeshSizeMin", args.min_size_mm)
gmsh.model.mesh.generate(2)

# STEP (mm, chosen up axis) -> scene (m, Z up), keeping a right-handed frame
R = {"y": np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]]),
     "x": np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]]),
     "z": np.eye(3)}[args.up]
node_tags, coords, _ = gmsh.model.mesh.getNodes()
xyz = coords.reshape(-1, 3)
parts = []
for dim, tag in gmsh.model.getEntities(3):
    name = gmsh.model.getEntityName(dim, tag).split("/")[-1] or f"part{tag}"
    tris = []
    for _, stag in gmsh.model.getBoundary([(dim, tag)], oriented=False, recursive=False):
        etypes, _, enodes = gmsh.model.mesh.getElements(2, abs(stag))
        for et, en in zip(etypes, enodes):
            if et == 2:                                   # 3-node triangles
                tris.append(np.asarray(en, dtype=np.int64).reshape(-1, 3))
    tris = np.vstack(tris)
    order = np.argsort(node_tags)
    used = np.unique(tris)
    v = xyz[order[np.searchsorted(node_tags, used, sorter=order)]] @ R.T / 1000.0
    f = np.searchsorted(used, tris)
    m = trimesh.Trimesh(v, f, process=True)
    m.fix_normals()                                       # consistent outward-facing triangles
    parts.append((name, m))
gmsh.finalize()

allv = np.vstack([m.vertices for _, m in parts])
origin = np.array([(allv[:, 0].min() + allv[:, 0].max()) / 2, (allv[:, 1].min() + allv[:, 1].max()) / 2, allv[:, 2].min()])
args.out.mkdir(parents=True, exist_ok=True)
step = args.step.resolve()
manifest = dict(source=step.relative_to(ROOT).as_posix() if step.is_relative_to(ROOT) else str(step), units="m", up="+z", origin="centre of the bottom face",
                step_up_axis=args.up, step_to_scene_rotation=R.tolist(), step_offset_mm=(origin * 1000).tolist(), parts=[])
for name, m in parts:
    m.apply_translation(-origin)
    fname = re.sub(r"[^A-Za-z0-9_]+", "_", name).strip("_").lower() + ".ply"
    m.export(args.out / fname)
    lo, hi = m.bounds
    manifest["parts"].append(dict(name=name, file=fname, triangles=int(len(m.faces)), watertight=bool(m.is_watertight),
                                  bbox_min_m=lo.round(4).tolist(), bbox_max_m=hi.round(4).tolist(),
                                  area_m2=round(float(m.area), 5)))
    print(f"{fname:32s} {len(m.faces):7d} tris  size {np.round((hi - lo) * 1000, 1)} mm  "
          f"z {lo[2] * 1000:6.1f}..{hi[2] * 1000:6.1f} mm  watertight {m.is_watertight}")
(args.out / "manifest.json").write_text(json.dumps(manifest, indent=2))
print(f"wrote {len(parts)} parts to {args.out}")
