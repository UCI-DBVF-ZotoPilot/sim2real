"""Concentric-ring detector used to score the twin's payload frames (s2r.eval.payload, s2r.eval.decode_id).

It never uses an absolute DN threshold, because the camera's tone curve, AE and GAMMA move every level:
  1. adaptive threshold: each pixel against the mean of its 41x41 neighbourhood (+ a margin of 0.5 x that
     neighbourhood's std), both polarities, so only LOCAL contrast matters;
  2. contours -> ellipse fits; keep closed, ellipse-shaped ones (area within 25% of the fitted ellipse,
     axis ratio > 0.6, 3-150 px semi-major);
  3. group ellipses whose centres agree within 2 px + 15% of the larger radius; a group with >= 2 ellipses
     of different sizes is a concentric-ring candidate; the best group has the most ring sizes, then the
     largest total edge strength (gradient along the contours / the frame's median gradient), so weak
     noise blobs on flat ground lose to real ring edges;
  4. core(): the group's loose tolerance (needed for the sloped cone's parallax off nadir) can admit a
     payload+shadow blob, so the centre and the reference ellipse come from the members consistent with
     the group's median centre and axis ratio.
An ellipse is a dict: cx, cy (px), a >= b (semi-axes, px), pol (+1 bright / -1 dark), strength, ang
(major-axis angle, deg).
The OpenCV identification package (../payload_vision) is the flight detector; this one only scores renders.
"""
import cv2
import numpy as np


def ellipses(img):
    g = img.astype(np.float32)
    mu = cv2.blur(g, (41, 41))
    sd = np.sqrt(np.maximum(cv2.blur(g * g, (41, 41)) - mu * mu, 0))
    margin = 0.5 * sd
    grad = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    gscale = float(np.median(grad)) + 1e-3
    out = []
    for pol in (1, -1):
        bw = ((pol * (g - mu)) > margin).astype(np.uint8)
        cs, _ = cv2.findContours(bw, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        for c in cs:
            if len(c) < 10:
                continue
            (cx, cy), (A, B), ang = cv2.fitEllipse(c)
            a_, b_ = max(A, B) / 2, min(A, B) / 2
            if not (3 <= a_ <= 150) or b_ / a_ < 0.6:
                continue
            area = cv2.contourArea(c)
            if abs(area - np.pi * a_ * b_) > 0.25 * np.pi * a_ * b_:
                continue
            pts = c[:, 0, :]
            out.append(dict(cx=cx, cy=cy, a=a_, b=b_, pol=pol, strength=float(grad[pts[:, 1], pts[:, 0]].mean() / gscale),
                            ang=ang if A >= B else ang + 90.0))
    return out


def best_group(E):
    best = None
    for e in E:
        grp = [f for f in E if np.hypot(f["cx"] - e["cx"], f["cy"] - e["cy"]) < 2.0 + 0.15 * max(e["a"], f["a"])]
        sizes = sorted({round(f["a"]) for f in grp})
        if len(sizes) < 2:
            continue
        key = (len(sizes), sum(f["strength"] for f in grp))
        if best is None or key > best[0]:
            best = (key, grp)
    return best[1] if best else None


def core(G):
    """Members consistent with the group: centre within 2 px + 3% of a of the median centre, axis ratio
    within 5% of the median (seen at 2 m: a 120 x 87 px payload+shadow blob in the group). Falls back to G."""
    mcx, mcy = np.median([e["cx"] for e in G]), np.median([e["cy"] for e in G])
    mq = np.median([e["b"] / e["a"] for e in G])
    ok = [e for e in G if np.hypot(e["cx"] - mcx, e["cy"] - mcy) < 2 + 0.03 * e["a"] and e["b"] / e["a"] > 0.95 * mq]
    return ok or G


def centre(G):
    """Ring centre (px): the mean centre of the group's core."""
    C = core(G)
    return np.array([np.mean([e["cx"] for e in C]), np.mean([e["cy"] for e in C])])
