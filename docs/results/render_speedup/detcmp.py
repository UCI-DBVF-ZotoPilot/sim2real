"""Detector on the camera-stage frames of each build (grass/dn_<tag>/3_mjpeg.png) vs truth for f0009."""
import os
import json
import math
import sys
from pathlib import Path

import cv2

sys.path.insert(0, os.path.expandvars(r"%USERPROFILE%/projects/dbvf_studies/tracking_tests/frame_following"))
from truth import from_pose_json  # noqa: E402
from payload_vision import decode_id, detect  # noqa: E402

k = Path(sys.argv[1])
pose = json.loads(Path(os.path.expandvars(r"%USERPROFILE%/projects/dbvf_studies/tracking_tests/frame_following/renders/descent_A7/f0009/pose.json")).read_text())
c_true, _ = from_pose_json(pose)
print(f"truth centre {c_true[0]:.2f}, {c_true[1]:.2f}")
for tag in sys.argv[2:]:
    img = cv2.imread(str(k / "grass" / f"dn_{tag}" / "3_mjpeg.png"), cv2.IMREAD_GRAYSCALE)
    d = detect(img)
    if d is None:
        print(f"{tag:6s} not found")
        continue
    idr = decode_id(img, d)
    print(f"{tag:6s} confident {d.confident}  strength {d.strength:.1f}  rings {len(d.ellipses)}  "
          f"err {math.dist(d.centre, c_true):.3f} px  ID {idr.k if idr.accepted else '-'} margin {idr.margin:.2f}")
