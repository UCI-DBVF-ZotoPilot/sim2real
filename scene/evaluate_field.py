"""Score the mock B0332 frames from render_field.m against the known course geometry.

For each view folder (work/renders/<field>/<view>/): projects the true waypoint rings and zone
lines into the image through the calibrated camera (pose from view.json, K + distortion from the
intrinsics), then measures on the decoded MJPEG frame (what the Jetson sees):
  - ring/line contrast: median DN on the painted stripe vs the grass beside it, CNR against the
    grass's spread, and the fraction of stripe pixels at the camera's gain-0 plateau (>= 241 DN:
    243 measured, MJPEG +-2; sensor/VALIDATION.md §4);
  - ring detection: contrast-normalised, so it doesn't depend on absolute DN (the camera's tone
    curve and AE move every level): a square window around the expected ring (1.5 radii) is
    stretched so its 1st..99th percentiles span 0..255, then OpenCV HoughCircles searches within
    +-30% of the expected radius. Scored by centre error (px and cm on the ground) and radius error.
Writes eval.json and overlay.png per view, and <field>/summary.md + contact_sheet.png.

The overlay doubles as a check of the whole chain (pose, distortion warp): the drawn rings must
sit on the painted ones.

usage: evaluate_field.py work/renders/field_scene [more fields] [--scene-dir work/scenes]
"""
import argparse
import re
import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SCENES = ROOT / "work" / "scenes"                          # generated scene folders
FT = 0.3048


def camera_pose(frm, to, up):
    """World->camera rotation for PBRT LookAt + 'Scale -1 1 1' (unmirrored): x right, y down, z forward."""
    frm, to, up = (np.asarray(v, float) for v in (frm, to, up))
    z = to - frm
    z /= np.linalg.norm(z)
    y = -(up - np.dot(up, z) * z)
    y /= np.linalg.norm(y)
    x = np.cross(y, z)
    R = np.stack([x, y, z])
    return R, -R @ frm


def project(pts_w, R, t, K, dist, size=(1280, 800), margin=40):
    """Project world points; ok = in front of the camera and inside the image by the PINHOLE model
    (the distortion polynomial folds far off-image points back into the frame)."""
    pts_w = np.asarray(pts_w, float)
    pc = pts_w @ R.T + t
    z = np.maximum(pc[:, 2], 1e-9)
    u0 = K[0, 0] * pc[:, 0] / z + K[0, 2]
    v0 = K[1, 1] * pc[:, 1] / z + K[1, 2]
    ok = (pc[:, 2] > 0.05) & (u0 > -margin) & (u0 < size[0] + margin) & (v0 > -margin) & (v0 < size[1] + margin)
    uv, _ = cv2.projectPoints(pts_w, cv2.Rodrigues(R)[0], t, K, dist)
    return uv.reshape(-1, 2), ok


CLIP_DN = 241


def normalised_window(img, c_uv, r_px):
    """Window of 1.5 radii around c_uv, percentile-stretched to 0..255; returns (window, x0, y0)."""
    h, w = img.shape
    R = int(1.5 * r_px) + 2
    x0, y0 = max(0, int(c_uv[0]) - R), max(0, int(c_uv[1]) - R)
    x1, y1 = min(w, int(c_uv[0]) + R), min(h, int(c_uv[1]) + R)
    win = img[y0:y1, x0:x1].astype(np.float32)
    lo, hi = np.percentile(win, [1, 99])
    win = np.clip((win - lo) / max(hi - lo, 1.0) * 255, 0, 255).astype(np.uint8)
    return win, x0, y0


def stripe_stats(img, centre_uv, normals_uv, half_w_px):
    """Sample paint (|offset| < half_w/2) and grass (1.5..3.5 half widths out) along a stripe."""
    h, w = img.shape
    paint, grass = [], []
    for c, n in zip(centre_uv, normals_uv):
        for o in np.linspace(-0.5, 0.5, 5) * half_w_px:
            p = c + n * o
            if 0 <= p[0] < w - 1 and 0 <= p[1] < h - 1:
                paint.append(img[int(round(p[1])), int(round(p[0]))])
        for s in (-1, 1):
            for o in np.linspace(2.0, 4.0, 4) * half_w_px:
                p = c + s * n * o
                if 0 <= p[0] < w - 1 and 0 <= p[1] < h - 1:
                    grass.append(img[int(round(p[1])), int(round(p[0]))])
    if len(paint) < 20 or len(grass) < 20:
        return None
    paint, grass = np.array(paint, float), np.array(grass, float)
    g_sd = max(grass.std(), 1e-6)
    return dict(paint_dn=float(np.median(paint)), grass_dn=float(np.median(grass)),
                contrast_dn=float(np.median(paint) - np.median(grass)),
                cnr=float((np.median(paint) - np.median(grass)) / g_sd),
                paint_clipped=float(np.mean(paint >= CLIP_DN)), n=int(len(paint)))


def polyline_normals(uv):
    d = np.gradient(uv, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-12
    return np.stack([-d[:, 1], d[:, 0]], 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("fields", nargs="+", type=Path, help="render folders, one per field scene")
    ap.add_argument("--scene-dir", type=Path, default=SCENES, help="where the field scene folders live")
    a = ap.parse_args()
    cal = json.loads((ROOT / "assets/camera/calibration/combined/intrinsics.json").read_text())
    K = np.array(cal["camera_matrix"], float)
    dist = np.array(cal["dist_coeffs"], float).ravel()
    font = ImageFont.load_default()
    for field in a.fields:
        scene_name = re.sub(r"_(vis|lin|smoke|tone_oldAE)$", "", field.name)   # OUTTAG / comparison suffixes
        meta = json.loads((a.scene_dir / scene_name / "scene_meta.json").read_text())
        line_w = meta["course"]["ring_line_width_in"] * 0.0254
        zone_w = meta["course"]["line_width_in"] * 0.0254
        rows, thumbs = [], []
        for vdir in sorted(p for p in field.iterdir() if (p / "view.json").is_file()):
            view = json.loads((vdir / "view.json").read_text())
            img = np.array(Image.open(vdir / "3_mjpeg.png").convert("L"))
            h, w = img.shape
            R, t = camera_pose(view["from"], view["to"], view["up"])
            dist_m = float(np.linalg.norm(np.subtract(view["from"], view["to"])))
            cm_px = dist_m / K[0, 0] * 100
            ov = Image.fromarray(img).convert("RGB")
            dr = ImageDraw.Draw(ov)
            res = dict(view=view["name"], distance_m=dist_m, cm_per_px=cm_px, rings={}, zone_lines={})
            # --- rings ---
            for name, (xf, yf, dia) in meta["waypoints_ft"].items():
                cx, cy, r = xf * FT, yf * FT, dia * FT / 2
                th = np.linspace(0, 2 * math.pi, 360, endpoint=False)
                ring = np.stack([cx + r * np.cos(th), cy + r * np.sin(th), np.zeros_like(th)], 1)
                uv, ok = project(ring, R, t, K, dist)
                inside = ok & (uv[:, 0] >= 0) & (uv[:, 0] < w) & (uv[:, 1] >= 0) & (uv[:, 1] < h)
                if inside.mean() < 0.9:
                    continue
                c_uv, _ = project([[cx, cy, 0]], R, t, K, dist)
                c_uv = c_uv[0]
                r_px = float(np.median(np.linalg.norm(uv - c_uv, axis=1)))
                half_w_px = line_w / 2 / (dist_m / K[0, 0])
                st = stripe_stats(img, uv, polyline_normals(uv), 2 * half_w_px) or {}
                # Detection (generic, not tuned to the twin): contrast-normalised window, light blur, Hough.
                win, x0, y0 = normalised_window(img, c_uv, r_px)
                g = cv2.GaussianBlur(win, (0, 0), max(1.0, half_w_px / 2))
                circ = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT, dp=1, minDist=max(10, r_px),
                                        param1=80, param2=30, minRadius=int(r_px * 0.7), maxRadius=int(r_px * 1.3) + 1)
                if circ is not None:
                    circ[0][:, 0] += x0
                    circ[0][:, 1] += y0
                det = None
                if circ is not None:
                    c = min(circ[0], key=lambda c: np.hypot(c[0] - c_uv[0], c[1] - c_uv[1]))
                    e = float(np.hypot(c[0] - c_uv[0], c[1] - c_uv[1]))
                    det = dict(found=e < r_px * 0.5, centre_err_px=e, centre_err_cm=e * cm_px,
                               radius_err_px=float(c[2] - r_px))
                    if det["found"]:
                        dr.ellipse([c[0] - c[2], c[1] - c[2], c[0] + c[2], c[1] + c[2]], outline=(0, 255, 0), width=1)
                res["rings"][name] = dict(expected_radius_px=r_px, line_width_px=2 * half_w_px, **st,
                                          detection=det or dict(found=False))
                dr.line([tuple(p) for p in uv] + [tuple(uv[0])], fill=(255, 0, 0), width=1)
                dr.text((c_uv[0] + 4, c_uv[1] + 4), name, fill=(255, 0, 0), font=font)
            # --- zone lines ---
            Y = meta["zone_half_height_ft"] * FT
            for z, (x0f, x1f) in meta["zones_ft"].items():
                X0, X1 = x0f * FT, x1f * FT
                for side, (a, b) in dict(S=((X0, -Y), (X1, -Y)), N=((X0, Y), (X1, Y)),
                                         W=((X0, -Y), (X0, Y)), E=((X1, -Y), (X1, Y))).items():
                    s = np.linspace(0, 1, 400)[:, None]
                    pts = np.hstack([np.array(a) + (np.array(b) - np.array(a)) * s, np.zeros((400, 1))])
                    uv, ok = project(pts, R, t, K, dist)
                    m = ok & (uv[:, 0] >= 0) & (uv[:, 0] < w) & (uv[:, 1] >= 0) & (uv[:, 1] < h)
                    if m.sum() < 30:
                        continue
                    uvm = uv[m]
                    half_w_px = zone_w / 2 / (dist_m / K[0, 0])
                    st = stripe_stats(img, uvm, polyline_normals(uvm), 2 * half_w_px)
                    if st:
                        res["zone_lines"][f"{z}_{side}"] = dict(line_width_px=2 * half_w_px, **st)
                    dr.line([tuple(p) for p in uvm], fill=(0, 160, 255), width=1)
            dr.text((6, 6), f"{view['name']}  {dist_m:.1f} m  {cm_px:.2f} cm/px", fill=(255, 255, 0), font=font)
            ov.save(vdir / "overlay.png")
            (vdir / "eval.json").write_text(json.dumps(res, indent=2))
            thumbs.append(ov.resize((w // 2, h // 2)))
            for n, rr in res["rings"].items():
                d = rr["detection"]
                rows.append(f"| {view['name']} | ring {n} | {rr['expected_radius_px']:.0f} | {rr['line_width_px']:.1f} | "
                            f"{rr.get('paint_dn', float('nan')):.0f} / {rr.get('grass_dn', float('nan')):.0f} | "
                            f"{rr.get('cnr', float('nan')):.1f} | {100 * rr.get('paint_clipped', 0):.0f}% | "
                            + (f"yes, {d['centre_err_px']:.1f} px = {d['centre_err_cm']:.1f} cm |" if d.get("found") else "no |"))
            for n, rr in res["zone_lines"].items():
                rows.append(f"| {view['name']} | line {n} | - | {rr['line_width_px']:.1f} | {rr['paint_dn']:.0f} / "
                            f"{rr['grass_dn']:.0f} | {rr['cnr']:.1f} | {100 * rr['paint_clipped']:.0f}% | - |")
        md = [f"# {field.name}: mock-frame evaluation", "",
              f"Paint: rings {meta['course']['paint_ring']}, zones {meta['course']['paint_zone']}; "
              f"sun el {meta['sun_elevation_deg']:.1f} deg, {meta['illuminance_lux'] / 1000:.0f} klx.", "",
              *([f"Field state: {json.dumps(meta['field'])}", "",
                 f"Grass tiles: {json.dumps(meta.get('tile_kinds', {}))}; pool noodles: {len(meta.get('noodles', []))}", ""]
                if "field" in meta else []),
              "| view | mark | radius px | line px | paint / grass DN | CNR | paint clipped | Hough detection |",
              "|---|---|---|---|---|---|---|---|", *rows, ""]
        (field / "summary.md").write_text("\n".join(md))
        if thumbs:
            cols = 3
            tw, th = thumbs[0].size
            sheet = Image.new("RGB", (cols * tw, math.ceil(len(thumbs) / cols) * th))
            for i, im in enumerate(thumbs):
                sheet.paste(im, ((i % cols) * tw, (i // cols) * th))
            sheet.save(field / "contact_sheet.png")
        print(f"{field}: {len(thumbs)} views -> summary.md, contact_sheet.png")


if __name__ == "__main__":
    main()
