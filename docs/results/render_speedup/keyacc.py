"""Score keyacc.m's poses: detector check (A) and pixel check (B) for each warped frame.

    python keyacc.py <list csv> <render root> <out root> [--out report.md]

A (detector-equivalent): the warped frame is found, with the same ID and ring count as BOTH full
  renders, and its centre is within max(0.1 px, 2 x |ref1 - ref2|) of the renders' mean centre;
  DN rms vs ref1 <= 1.5 x ref2's.
B (pixels within noise): after the camera's 0.6 px blur, warp-vs-ref1 rms <= 1.25 x ref2-vs-ref1
  in the whole frame, the payload disc and the payload's silhouette band.
"""
from __future__ import annotations
import os

import argparse
import csv
import json
import math
import sys
from pathlib import Path

import cv2

sys.path.insert(0, os.path.expandvars(r"%USERPROFILE%/projects/dbvf_studies/tracking_tests/frame_following"))
from truth import from_pose_json  # noqa: E402
from payload_vision import decode_id, detect  # noqa: E402

B_MAX = 1.25
DN_MAX = 1.5
CENTRE_MIN = 0.1


def det(path: Path):
    img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    d = detect(img)
    if d is None:
        return None
    idr = decode_id(img, d)
    return {"centre": d.centre, "rings": len(d.ellipses), "id": idr.k if idr.accepted else None,
            "confident": bool(d.confident)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("list"); ap.add_argument("renders"); ap.add_argument("out")
    ap.add_argument("--report", default=None)
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.list)))
    lines = ["| pose | kind | height m | A | centre off / limit px (truth err warp, refs) | rings | ID | DN x | "
             "B | blur x: frame / payload / silhouette (px) |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    nA = nB = n = 0
    for r in rows:
        o = Path(a.out) / r["name"]
        mf = o / "metrics.json"
        if not mf.exists():
            lines.append(f"| {r['name']} | {r['kind']} | | not run | | | | | | |")
            continue
        n += 1
        M = json.loads(mf.read_text())
        mid = sorted(p for p in (Path(a.renders) / r["name"]).glob("f*") if p.is_dir())[1]
        truth, _ = from_pose_json(json.loads((mid / "pose.json").read_text()))
        D = {t: det(o / f"dn_{t}" / "3_mjpeg.png") for t in ("warp", "ref1", "ref2")}
        if any(v is None for v in D.values()):
            okA = False
            cen = "not found: " + ",".join(t for t, v in D.items() if v is None)
            rings = ids = "-"
        else:
            refc = [(D["ref1"]["centre"][i] + D["ref2"]["centre"][i]) / 2 for i in (0, 1)]
            off = math.dist(D["warp"]["centre"], refc)
            lim = max(CENTRE_MIN, 2 * math.dist(D["ref1"]["centre"], D["ref2"]["centre"]))
            same = (D["warp"]["rings"] == D["ref1"]["rings"] == D["ref2"]["rings"]
                    and D["warp"]["id"] == D["ref1"]["id"] == D["ref2"]["id"] == 7)
            okA = same and off <= lim and M["dn"]["ratio"] <= DN_MAX
            errs = [math.dist(D[t]["centre"], truth) for t in ("warp", "ref1", "ref2")]
            cen = f"{off:.3f} / {lim:.3f} ({errs[0]:.2f}; {errs[1]:.2f}, {errs[2]:.2f})"
            rings = "/".join(str(D[t]["rings"]) for t in ("warp", "ref1", "ref2"))
            ids = "/".join(str(D[t]["id"]) for t in ("warp", "ref1", "ref2"))
        regs = [k for k in ("frame", "payload", "silhouette") if k in M]
        ratios = {k: M[k]["blur_ratio"] for k in regs}
        okB = all(v <= B_MAX for v in ratios.values())
        nA += okA; nB += okB
        rs = " / ".join(f"{ratios[k]:.2f}" + (f" ({M[k]['px']})" if k == "silhouette" else "") for k in regs)
        lines.append(f"| {r['name']} | {r['kind']} | {float(r['height_m']):.2f} | {'PASS' if okA else 'FAIL'} | "
                     f"{cen} | {rings} | {ids} | {M['dn']['ratio']:.2f} | {'PASS' if okB else 'FAIL'} | {rs} |")
    lines.append("")
    lines.append(f"A (detector-equivalent): {nA}/{n} pass. B (pixels within {B_MAX} x noise): {nB}/{n} pass.")
    text = "\n".join(lines)
    print(text)
    if a.report:
        Path(a.report).write_text(text + "\n")


if __name__ == "__main__":
    main()
