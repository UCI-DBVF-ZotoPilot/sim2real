"""Regression harness for the sim2real refactor: record golden outputs once, then check after every change.

    .venv/Scripts/python.exe tests/regression/run.py record [--matlab]
    .venv/Scripts/python.exe tests/regression/run.py check  [--matlab]

Cases (inputs frozen in tests/regression/data, goldens in tests/regression/golden):
  G1  s2r.eval.payload + s2r.eval.decode_id on 11 frozen frames (hits, misses, a misread, extremes):
      every number in payload_eval.json / id_decode2.json must match (deterministic CPU code).
  G3  s2r.scene.payload_field (layout A k9 + floor + drone) and s2r.scene.payload_ground, fixed arguments:
      the written .pbrt text and paint textures must be identical.
  G4  s2r.render.lint on the G3 scene: same report (paths stripped).
  G5  s2r.scene.field (with sward + paint), blades and flat: every written file identical.
  G6  s2r.eval.field on three frozen paint_base views: eval.json numbers and summary.md identical.
  G2  (--matlab) twinRender camera-only on a frozen radiance.exr with a fixed RNG: 2_sensor_dn.png and
      3_mjpeg.png byte-identical, exposure identical. Needs MATLAB + ISET3d; ~1-2 min.
  G7  (--matlab, end of twin_case.m) every .m file under matlab/ parses (pcode), and s2r.twinOptics' short
      path gives the same optical image struct and DN image as ISETCam's oiCompute (S2R_OPTICS=iset), for
      the multi-band and the mono path; a frame in two halves (twinRender 'aeAsync') equals the one call, and
      its first half draws nothing from the random stream. Its golden is the list of expected answers, not
      a recording.
Never touches the GPU. Temporary output goes to tests/regression/_out (deleted at the start of each run).
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PY = sys.executable
OUT, GOLD, DATA = HERE / "_out", HERE / "golden", HERE / "data"
REG_SCENE = ROOT / "work" / "scenes" / "_regression_scene"   # temporary; removed at the start and end of each run


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise SystemExit(f"FAILED: {' '.join(map(str, cmd))}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return r.stdout


def sha(p):
    """Content hash; for PNG/JPEG the decoded pixels (MATLAB's imwrite stamps a time into PNG metadata)."""
    p = Path(p)
    if p.suffix.lower() in (".png", ".jpg"):
        import numpy as np
        from PIL import Image
        a = np.asarray(Image.open(p))
        return hashlib.sha256(a.tobytes() + str(a.shape).encode()).hexdigest()
    return hashlib.sha256(p.read_bytes()).hexdigest()


def g1():
    frames = OUT / "frames"
    shutil.copytree(DATA / "frames", frames)
    run([PY, "-m", "s2r.eval.payload", frames, "--scene", DATA / "meta"])
    run([PY, "-m", "s2r.eval.decode_id", frames, "--ks", "5,7,9"])
    res = {}
    for d in sorted(frames.iterdir()):
        for f in ("payload_eval.json", "id_decode2.json"):
            if (d / f).is_file():
                res[f"{d.name}/{f}"] = json.loads((d / f).read_text())
    return res


def g3():
    res = {}
    # s2r.scene.payload_field takes a plain scene name under work/scenes (it names the main file after it)
    run([PY, "-m", "s2r.scene.payload_field", "--out", REG_SCENE.name, "--yaw-deg", "33", "--lift-m", "0.03",
         "--rings", "0.055:0.075,0.095:0.125,0.130:0.148@k9", "--floor", "0:0.005,0.010:0.025",
         "--drone", "30.0", "0.5", "10"])
    s = REG_SCENE
    for f in ("payload_world.pbrt", f"{REG_SCENE.name}.pbrt", "textures/payload_rings.png", "textures/payload_floor.png"):
        res[f"payload_into_field/{f}"] = sha(s / f)
    meta = json.loads((s / "scene_meta.json").read_text())
    res["payload_into_field/meta.payload"] = meta["payload"]
    run([PY, "-m", "s2r.scene.payload_ground", "--height-m", "9.144", "--offset-m", "0.5", "-0.3",
         "--yaw-deg", "20", "--spp", "64", "--out", OUT / "payload_scene"])
    for f in sorted((OUT / "payload_scene").rglob("*")):
        if f.is_file() and f.suffix in (".pbrt", ".png", ".json"):
            res[f"write_pbrt_scene/{f.relative_to(OUT / 'payload_scene').as_posix()}"] = sha(f)
    return res


def g4():
    # The golden is the default lint (K16 memory model off). Sweeps and the renderer check set
    # S2R_LINT_LAMBDA_PER_RAY=16, which only changes lint's GPU-memory estimate, never the render, so
    # pin it off here: the case then gives the same report in any shell.
    env = dict(os.environ, PBRT_MAX_SAMPLES="524288")
    env.pop("S2R_LINT_LAMBDA_PER_RAY", None)
    txt = run([PY, "-m", "s2r.render.lint", REG_SCENE / f"{REG_SCENE.name}.pbrt", "--vram-gb", "16"], env=env)
    return {"lint": [ln.replace(str(REG_SCENE), "<SCENE>") for ln in txt.splitlines()]}


def g5():
    """s2r.scene.field (and sward, paint through it): blades and flat, default seed."""
    res = {}
    for grass in ("blades", "flat"):
        d = OUT / "scenes" / f"regfield_{grass}"
        run([PY, "-m", "s2r.scene.field", "--grass", grass, "--out", d])
        for top in (d, d.with_name(d.name + "_whiteref")):
            for f in sorted(top.rglob("*")):
                if f.is_file():
                    res[f"{grass}/{f.relative_to(d.parent).as_posix()}"] = sha(f)
    return res


def g6():
    """s2r.eval.field on three frozen paint_base views."""
    fields = OUT / "field_renders"
    shutil.copytree(DATA / "field" / "renders", fields)
    run([PY, "-m", "s2r.eval.field", fields / "paint_base", "--scene-dir", DATA / "field" / "scenes"])
    res = {f"{v.name}/eval.json": json.loads((v / "eval.json").read_text())
           for v in sorted((fields / "paint_base").iterdir()) if v.is_dir()}
    res["summary.md"] = (fields / "paint_base" / "summary.md").read_text().splitlines()
    return res


def g2():
    o = OUT / "twin"
    o.mkdir(parents=True)
    env = dict(os.environ, S2R_REG_OUT=str(o))
    run(["matlab", "-batch", f"run('{HERE / 'twin_case.m'}')"], env=env)
    return {"twin/2_sensor_dn.png": sha(o / "2_sensor_dn.png"), "twin/3_mjpeg.png": sha(o / "3_mjpeg.png"),
            "twin/twin.json": json.loads((o / "twin.json").read_text())}


def g7():
    # written by twin_case.m after G2, in the same MATLAB session
    return json.loads((OUT / "twin" / "checks.json").read_text())


def diff(a, b, path=""):
    """List of differences between two JSON-like values (floats compared exactly: the code is deterministic)."""
    if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return [f"{path}: type {type(a).__name__} -> {type(b).__name__}"]
    if isinstance(a, dict):
        out = [f"{path}/{k}: missing in new" for k in a.keys() - b.keys()]
        out += [f"{path}/{k}: new key" for k in b.keys() - a.keys()]
        for k in a.keys() & b.keys():
            out += diff(a[k], b[k], f"{path}/{k}")
        return out
    if isinstance(a, list):
        if len(a) != len(b):
            return [f"{path}: length {len(a)} -> {len(b)}"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in diff(x, y, f"{path}[{i}]")]
    return [] if a == b else [f"{path}: {a!r} -> {b!r}"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("record", "check"))
    ap.add_argument("--matlab", action="store_true", help="also run G2 and G7 (camera model in MATLAB)")
    a = ap.parse_args()
    for p in (OUT, REG_SCENE):
        if p.exists():
            shutil.rmtree(p)
    OUT.mkdir()
    cases = {"G1": g1, "G3": g3, "G4": g4, "G5": g5, "G6": g6} | ({"G2": g2, "G7": g7} if a.matlab else {})
    GOLD.mkdir(exist_ok=True)
    bad = 0
    for name, fn in cases.items():
        new = fn()
        gp = GOLD / f"{name}.json"
        if a.mode == "record":
            gp.write_text(json.dumps(new, indent=1, sort_keys=True))
            print(f"{name}: recorded {len(new)} items")
            continue
        if not gp.is_file():
            print(f"{name}: no golden (run record)"); bad += 1; continue
        d = diff(json.loads(gp.read_text()), json.loads(json.dumps(new)))
        bad += bool(d)
        print(f"{name}: {'OK' if not d else f'{len(d)} DIFFERENCES'}")
        for line in d[:25]:
            print("   ", line)
    shutil.rmtree(REG_SCENE, ignore_errors=True)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
