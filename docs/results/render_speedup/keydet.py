"""Detector on keycmp.m's frames (<out>/dn_{warp,ref1,ref2}/3_mjpeg.png) vs the projected truth.

    python keydet.py <test render dir> <keycmp out dir>
"""
import os
import json
import math
import sys
from pathlib import Path

import cv2

sys.path.insert(0, os.path.expandvars(r"%USERPROFILE%/projects/dbvf_studies/tracking_tests/frame_following"))
from truth import from_pose_json  # noqa: E402
from payload_vision import decode_id, detect  # noqa: E402

test, out = Path(sys.argv[1]), Path(sys.argv[2])
mid = sorted(p for p in test.glob("f*") if p.is_dir())[1]
c_true, _ = from_pose_json(json.loads((mid / "pose.json").read_text()))
print(f"{mid.name}: truth centre {c_true[0]:.2f}, {c_true[1]:.2f}")
for tag in ("warp", "ref1", "ref2"):
    img = cv2.imread(str(out / f"dn_{tag}" / "3_mjpeg.png"), cv2.IMREAD_GRAYSCALE)
    d = detect(img)
    if d is None:
        print(f"{tag:5s} not found")
        continue
    idr = decode_id(img, d)
    print(f"{tag:5s} confident {d.confident}  strength {d.strength:.1f}  rings {len(d.ellipses)}  "
          f"err {math.dist(d.centre, c_true):.3f} px  centre {d.centre[0]:.2f}, {d.centre[1]:.2f}  "
          f"ID {idr.k if idr.accepted else '-'} margin {idr.margin:.2f}")
