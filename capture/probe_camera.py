"""Probe the camera's controls and its MJPEG encoder, and save a profile for the digital twin.

What it records:
  * UVC controls through DirectShow: default value and the values the camera accepts
    (exposure, gain, sharpness, gamma, contrast, brightness, backlight compensation), plus the
    image mean for each exposure and gain step.
  * MJPEG: frame rate, frame size, and the quantization tables. It checks whether the tables
    stay the same from frame to frame, and estimates the equivalent IJG quality.

Note: the camera applies sharpening (SHARPNESS, default 3) and a gamma curve before we see the
image. The twin must either model them or switch them off for measurements.

usage: probe_camera.py [--index 1] [--name "Arducam OV9281 USB Camera"] [--out ..\\assets\\camera\\mjpeg\\b0332_probe.json]
"""
import argparse
import json
import time
from pathlib import Path

import av
import cv2
import numpy as np

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--index", type=int, default=1, help="OpenCV DirectShow index")
ap.add_argument("--name", default="Arducam OV9281 USB Camera", help="DirectShow device name (for MJPEG via FFmpeg)")
ap.add_argument("--frames", type=int, default=600, help="MJPEG frames to inspect")
ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "assets" / "camera" / "mjpeg" / "b0332_probe.json")
args = ap.parse_args()
profile = {"device": args.name, "opencv": cv2.__version__, "date": time.strftime("%Y-%m-%d %H:%M")}

# ---- UVC controls ------------------------------------------------------------------------------
cap = cv2.VideoCapture(args.index, cv2.CAP_DSHOW)
if not cap.isOpened():
    raise SystemExit(f"no camera at index {args.index} (is another program using it?)")
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 800)
cap.set(cv2.CAP_PROP_FPS, 10)
cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUY2"))     # FOURCC last (DirectShow)


def mean_now(n=6):
    for _ in range(n):
        ok, f = cap.read()
    return float(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).mean())


CANDIDATES = {  # values to try; the camera's accepted set is what reads back unchanged
    "EXPOSURE": list(range(-14, 1)), "GAIN": [0, 1, 16, 32, 50, 64, 100, 101, 128, 255],
    "SHARPNESS": list(range(0, 9)), "GAMMA": [1, 50, 71, 72, 100, 150, 200, 300, 500, 501],
    "CONTRAST": [0, 1, 16, 32, 64, 65, 100], "BRIGHTNESS": [-65, -64, -32, 0, 32, 64, 65],
    "BACKLIGHT": [0, 1, 2, 3],
}
controls = {}
for name, cands in CANDIDATES.items():
    pid = getattr(cv2, "CAP_PROP_" + name)
    default = cap.get(pid)
    accepted = [v for v in cands if cap.set(pid, v) and cap.get(pid) == v]
    controls[name] = {"default": default, "accepted": accepted}
    cap.set(pid, default)
# image mean vs exposure (DirectShow exposure = log2 seconds) and vs gain, at a fixed scene
cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)
controls["EXPOSURE"]["mean_by_value"] = {}
for e in controls["EXPOSURE"]["accepted"]:
    cap.set(cv2.CAP_PROP_EXPOSURE, e)
    controls["EXPOSURE"]["mean_by_value"][e] = round(mean_now(), 2)
cap.set(cv2.CAP_PROP_EXPOSURE, controls["EXPOSURE"]["default"])
controls["GAIN"]["mean_by_value"] = {}
for g in controls["GAIN"]["accepted"]:
    cap.set(cv2.CAP_PROP_GAIN, g)
    controls["GAIN"]["mean_by_value"][g] = round(mean_now(), 2)
cap.set(cv2.CAP_PROP_GAIN, controls["GAIN"]["default"])
cap.release()
profile["uvc_controls"] = controls
profile["notes"] = ["exposure value e means 2**e seconds (DirectShow convention)",
                    "image mean is not proportional to exposure: gamma/tone curve and black level; "
                    "measure with photon-transfer frames"]

# ---- MJPEG encoder -------------------------------------------------------------------------------
ZIGZAG = np.array([0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27,
                   20, 13, 6, 7, 14, 21, 28, 35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58,
                   59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63])
IJG_LUMA = np.array([16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69,
                     56, 14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81,
                     104, 113, 92, 49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99])


def jpeg_headers(buf):
    """Quantization tables (natural 8x8 order) and frame header (sampling factors) of one JPEG."""
    i, tables, sof = 2, {}, None
    while i < len(buf) - 4:
        if buf[i] != 0xFF:
            i += 1
            continue
        m = buf[i + 1]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        seg = buf[i + 4:i + 2 + (buf[i + 2] << 8 | buf[i + 3])]
        if m == 0xDB:
            j = 0
            while j < len(seg):
                pq, tq = seg[j] >> 4, seg[j] & 15
                q = np.frombuffer(seg[j + 1:j + 1 + 64 * (2 if pq else 1)], ">u2" if pq else "u1").astype(int)
                nat = np.zeros(64, int)
                nat[ZIGZAG] = q
                tables[tq] = nat.tolist()
                j += 1 + 64 * (2 if pq else 1)
        elif m in (0xC0, 0xC1):
            nc = seg[5]
            sof = [{"id": seg[6 + 3 * k], "h": seg[7 + 3 * k] >> 4, "v": seg[7 + 3 * k] & 15, "q": seg[8 + 3 * k]}
                   for k in range(nc)]
        elif m == 0xDA:
            break
        i += 2 + len(seg) + 2
    return tables, sof


c = av.open(f"video={args.name}", format="dshow",
            options={"vcodec": "mjpeg", "video_size": "1280x800", "framerate": "120", "rtbufsize": "64M"})
stream = c.streams.video[0]
sets, sizes, t0, n, sof = {}, [], time.time(), 0, None
for pkt in c.demux(stream):
    b = bytes(pkt)
    if not b:
        continue
    n += 1
    sizes.append(len(b))
    tables, sof = jpeg_headers(b)
    key = json.dumps(tables, sort_keys=True)
    sets[key] = sets.get(key, 0) + 1
    if n >= args.frames:
        break
dt = time.time() - t0
c.close()
tables = json.loads(max(sets, key=sets.get))
luma = np.array(tables["0"])
scale = float(np.median(luma * 100.0 / IJG_LUMA))
profile["mjpeg"] = {
    "fps_measured": round(n / dt, 1), "frames": n, "frame_kib_median": round(float(np.median(sizes)) / 1024, 1),
    "distinct_table_sets": len(sets), "components": sof, "quant_tables": tables,
    "ijg_quality_equiv_luma": round((200 - scale) / 2 if scale <= 100 else 5000 / scale),
}
args.out.parent.mkdir(parents=True, exist_ok=True)
args.out.write_text(json.dumps(profile, indent=2))
print(f"controls: " + "; ".join(f"{k} default {v['default']:g} accepts {v['accepted'][0]}..{v['accepted'][-1]}"
                                for k, v in controls.items() if v["accepted"]))
print(f"MJPEG: {profile['mjpeg']['fps_measured']} fps, {profile['mjpeg']['frame_kib_median']} KiB/frame, "
      f"{len(sets)} table set(s) over {n} frames, luma ~IJG quality {profile['mjpeg']['ijg_quality_equiv_luma']}, "
      f"components {sof}")
print(f"wrote {args.out}")
