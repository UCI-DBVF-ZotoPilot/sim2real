"""Contact sheet of payload_pose renders for one height (or all done): detection overlays + full frames.

    .venv/Scripts/python.exe scene/pose_sheet.py [HEIGHT_M]   -> work/renders/payload_pose/sheet_h<H>.png
Run evaluate_payload.py first (it writes overlay_payload.png + payload_eval.json per pose).
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

root = Path(__file__).resolve().parents[1] / "work" / "renders" / (sys.argv[2] if len(sys.argv) > 2 else "payload_pose")
hsel = float(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1] not in ("", "all") else None
tiles = []
for d in sorted(root.glob("h*")):
    ev = d / "payload_eval.json"
    if not ev.is_file():
        continue
    r = json.loads(ev.read_text())
    ps = r["pose"]
    if hsel is not None and abs(ps["height_m"] - hsel) > 0.01:
        continue
    ov = cv2.imread(str(d / "overlay_payload.png"))                              # 320 x 320, 30 cm half-window
    full = cv2.resize(cv2.imread(str(d / "3_mjpeg.png")), (320, 200), interpolation=cv2.INTER_AREA)
    tx, ty = (int(v / 4) for v in r["truth_px"])
    cv2.circle(full, (tx, ty), 9, (0, 0, 255), 1)
    lab = (f"{ps['height_m']:.1f} m, {ps.get('off_nadir_deg', 0):.0f} deg off nadir, yaw {ps.get('yaw_deg', 0):.0f}",
           ("FOUND " + f"{r['err_cm']:.1f} cm off") if r["found"] else "MISSED")
    idf = d / "id_decode2.json"
    if r["found"] and idf.is_file():
        idr = json.loads(idf.read_text())
        lab = (lab[0], lab[1] + f" | ID k={idr['k']} ({idr['score']:.1f})")
    t = np.vstack([ov, full])
    t = cv2.copyMakeBorder(t, 36, 4, 4, 4, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    cv2.putText(t, lab[0], (6, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 0, 0), 1)
    cv2.putText(t, lab[1], (6, 31), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 140, 0) if r["found"] else (0, 0, 220), 1)
    tiles.append(t)
if not tiles:
    sys.exit("no evaluated poses")
while len(tiles) % 3:
    tiles.append(np.full_like(tiles[0], 255))
rows = [np.hstack(tiles[i:i + 3]) for i in range(0, len(tiles), 3)]
out = root / (f"sheet_h{hsel:05.2f}.png" if hsel is not None else "sheet_all.png")
cv2.imwrite(str(out), np.vstack(rows))
print(out)
