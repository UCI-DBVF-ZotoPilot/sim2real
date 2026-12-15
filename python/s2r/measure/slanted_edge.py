"""Slanted-edge sharpness (ISO 12233 style) on arbitrary frames of the printed edge target.

    python -m s2r.measure.slanted_edge analyze CAPTURE_DIR_OR_PNG [...] [--roi x y w h] [--distance-m D]
    python -m s2r.measure.slanted_edge fit RESULT.json [...]          # defocus fit across distances
    python -m s2r.measure.slanted_edge selftest                       # synthetic edges, known sigma

analyze, per input (a bench_capture folder -> the mean of its frames, or one PNG):
  1. find the strongest straight edge tilted 1.5-25 deg from the pixel grid (Canny + Hough; restrict
     with --roi to pick centre or corner);
  2. refine it row by row (derivative centroid), fit a line (a quadratic if longer than 250 px, which
     absorbs lens-distortion bow);
  3. linearise DN through the measured tone curve (assets/camera/sensor/tone_curve.json, valid for
     gain 0, GAMMA 100, CONTRAST 32, which bench_capture sets), unless --no-linear;
  4. project pixels onto the edge normal -> ESF in 1/4-px bins -> LSF (Hamming) -> MTF, corrected
     for the finite-difference and bin width;
  5. report MTF50, MTF at Nyquist, and the erf sigma (the same edge model as
     s2r.measure.edge_sharpness, so numbers are comparable with its 0.22-0.8 m fit).

sigma_total includes the 1-px pixel aperture; sigma_optics = sqrt(sigma_total^2 - 1/12) removes it
(Gaussian approximation of the box). Which one the twin's blur parameter s0 should match depends on
whether the twin integrates over the pixel area after the blur (ISETCam does). See the results template.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.special import erf

from s2r.paths import CAMERA

TONE = CAMERA / "sensor" / "tone_curve.json"
OLD_FIT = CAMERA / "optics" / "edge_sharpness" / "summary.json"
BIN = 0.25           # ESF bin width, px (4x oversampling)


# ---------------------------------------------------------------------------------------- io
def load_input(p: Path) -> tuple[np.ndarray, dict]:
    """A folder of frame_*.png (mean of them, float) or a single image."""
    p = Path(p)
    if p.is_dir():
        fs = sorted(p.glob("frame_*.png"))
        if not fs:
            raise SystemExit(f"no frame_*.png in {p}")
        img = np.mean([cv2.imread(str(f), cv2.IMREAD_GRAYSCALE).astype(np.float64) for f in fs], axis=0)
        meta = json.loads((p / "meta.json").read_text()) if (p / "meta.json").exists() else {}
        meta["n_frames"] = len(fs)
        return img, meta
    g = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
    if g is None:
        raise SystemExit(f"cannot read {p}")
    return g.astype(np.float64), {"n_frames": 1}


def linearizer(tone_path: Path = TONE):
    """DN -> linear signal s (tone-curve units, black removed). Flat parts of the curve are collapsed."""
    t = json.loads(Path(tone_path).read_text())
    z, s = np.asarray(t["z_nodes"], float), np.asarray(t["s_nodes"], float)
    zu, idx = np.unique(z, return_index=True)          # keep the first s of each plateau
    su = s[idx]
    zmax = float(zu.max())
    return (lambda dn: np.interp(dn, zu, su)), zmax, float(t["black"])


# ------------------------------------------------------------------------------- edge finding
def find_edge(img: np.ndarray, roi=None):
    """Longest high-contrast straight segment tilted 1.5-25 deg from an axis. Returns (p0, p1) in px."""
    x0, y0 = 0, 0
    sub = img
    if roi is not None:
        x0, y0, w, h = roi
        sub = img[y0:y0 + h, x0:x0 + w]
    u8 = cv2.normalize(cv2.GaussianBlur(sub, (0, 0), 1.2), None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    med = float(np.median(u8))
    edges = cv2.Canny(u8, max(10, 0.4 * med), max(30, 1.0 * med + 30))
    segs = cv2.HoughLinesP(edges, 1, np.pi / 720, threshold=30, minLineLength=25, maxLineGap=4)
    if segs is None:
        return None
    best, best_score = None, 0.0
    for xa, ya, xb, yb in np.asarray(segs).reshape(-1, 4):          # OpenCV 5: (N, 4); 4.x: (N, 1, 4)
        dx, dy = xb - xa, yb - ya
        L = math.hypot(dx, dy)
        ang = math.degrees(math.atan2(abs(dy), abs(dx)))
        off = min(ang, 90 - ang)
        if not (1.5 <= off <= 25):
            continue
        n = np.array([-dy, dx]) / L
        mid = np.array([(xa + xb) / 2, (ya + yb) / 2])
        a = _sample(sub, mid + 6 * n)
        b = _sample(sub, mid - 6 * n)
        score = L * abs(a - b)
        if score > best_score:
            best, best_score = (np.array([xa + x0, ya + y0], float), np.array([xb + x0, yb + y0], float)), score
    return best


def _sample(img, p):
    x, y = int(round(p[0])), int(round(p[1]))
    if 0 <= x < img.shape[1] and 0 <= y < img.shape[0]:
        return float(img[y, x])
    return 0.0


# ------------------------------------------------------------------------------- the analysis
def fit_erf(d, v):
    """Same edge model as s2r.measure.edge_sharpness.fit_edge: returns sigma, step, overshoot, rms."""
    lo, hi = np.percentile(v, 5), np.percentile(v, 95)
    f = lambda p: p[0] + p[1] * 0.5 * (1 + erf((d - p[2]) / (np.sqrt(2) * abs(p[3]))))
    r = least_squares(lambda p: f(p) - v, [lo, hi - lo, 0.0, 1.0], loss="soft_l1", f_scale=0.03 * (hi - lo) + 1e-9)
    p = r.x
    res = v - f(p)
    zone = (np.abs(d - p[2]) > abs(p[3])) & (np.abs(d - p[2]) < 4 * abs(p[3]) + 1) & ((d - p[2]) * np.sign(p[1]) > 0)
    over = float(np.mean(res[zone]) / abs(p[1])) if zone.sum() > 10 else float("nan")
    return abs(p[3]), float(p[1]), over, float(np.sqrt(np.mean(res ** 2)))


def analyze_edge(img: np.ndarray, seg, half_width: float = 14.0, lin=None, clip_dn: float = 198.0):
    """ESF/LSF/MTF along a detected segment. img in DN (lin maps DN -> linear) or already linear.
    clip_dn: pixels at or above it can't be linearised (the measured tone curve ends at 202.8 DN)."""
    p0, p1 = seg
    vertical = abs(p1[1] - p0[1]) > abs(p1[0] - p0[0])
    raw = img if vertical else img.T                   # work with a near-vertical edge
    if not vertical:
        p0, p1 = p0[::-1].copy(), p1[::-1].copy()
    if p0[1] > p1[1]:
        p0, p1 = p1, p0
    H, W = raw.shape
    L = p1[1] - p0[1]
    ya, yb = int(math.ceil(p0[1] + 0.1 * L)), int(math.floor(p1[1] - 0.1 * L))
    slope = (p1[0] - p0[0]) / (p1[1] - p0[1])
    hw = int(math.ceil(half_width))
    rows, xc = [], []
    for y in range(max(ya, 0), min(yb, H - 1) + 1):
        xg = p0[0] + (y - p0[1]) * slope
        xs = np.arange(int(round(xg)) - hw, int(round(xg)) + hw + 1)
        if xs[0] < 1 or xs[-1] >= W - 1:
            continue
        prof = raw[y, xs]
        der = np.abs(np.diff(prof)) * np.hanning(len(prof) - 1)
        if der.sum() <= 0:
            continue
        rows.append(y)
        xc.append(float(np.sum((xs[:-1] + 0.5) * der) / der.sum()))
    if len(rows) < 12:
        return None
    rows, xc = np.array(rows, float), np.array(xc, float)
    deg = 2 if (rows[-1] - rows[0]) > 250 else 1
    coef = np.polyfit(rows, xc, deg)
    for _ in range(2):                                  # drop centroid outliers (dust, print defects)
        r = xc - np.polyval(coef, rows)
        keep = np.abs(r) < max(3 * np.std(r), 0.3)
        coef = np.polyfit(rows[keep], xc[keep], deg)
    resid_px = float(np.std(xc - np.polyval(coef, rows)))
    dcoef = np.polyder(coef)

    # every pixel in the band: perpendicular distance to the fitted curve
    ys = np.arange(int(rows[0]), int(rows[-1]) + 1)
    D, V = [], []
    for y in ys:
        xe = np.polyval(coef, y)
        cosang = 1 / math.sqrt(1 + np.polyval(dcoef, y) ** 2)
        xs = np.arange(int(math.floor(xe - hw)), int(math.ceil(xe + hw)) + 1)
        xs = xs[(xs >= 0) & (xs < W)]
        D.append((xs - xe) * cosang)
        V.append(raw[y, xs])
    d, v_dn = np.concatenate(D), np.concatenate(V)
    clipped = float((v_dn >= clip_dn).mean()) if lin is not None else 0.0
    v = lin(v_dn) if lin is not None else v_dn
    if np.mean(v[d > 3]) < np.mean(v[d < -3]):
        d = -d                                           # positive distance = bright side

    # ESF: 1/4-px bins
    nb = int(round(2 * hw / BIN))
    edges = -hw + BIN * np.arange(nb + 1)
    idx = np.digitize(d, edges) - 1
    ok = (idx >= 0) & (idx < nb)
    cnt = np.bincount(idx[ok], minlength=nb)
    esf = np.bincount(idx[ok], weights=v[ok], minlength=nb) / np.maximum(cnt, 1)
    centres = edges[:-1] + BIN / 2
    good = cnt > 0
    esf = np.interp(centres, centres[good], esf[good])
    lsf = np.gradient(esf)
    k0 = int(np.argmax(np.abs(lsf)))
    n = len(lsf)
    win = 0.54 + 0.46 * np.cos(2 * np.pi * (np.arange(n) - k0) / (n - 1))   # Hamming centred on the peak
    lsf_w = lsf * win
    mtf = np.abs(np.fft.rfft(lsf_w))
    f = np.fft.rfftfreq(n, d=BIN)                         # cycles / px
    mtf = mtf / mtf[0]
    corr = np.sinc(2 * BIN * f) * np.sinc(BIN * f)        # central difference over 2 bins, bin averaging
    mtf = np.where(corr > 0.2, mtf / np.maximum(corr, 1e-9), np.nan)
    sel = f <= 1.0
    f, mtf = f[sel], mtf[sel]
    below = np.nonzero(mtf < 0.5)[0]
    mtf50 = float("nan")
    if below.size and below[0] > 0:
        i = below[0]
        mtf50 = float(f[i - 1] + (0.5 - mtf[i - 1]) * (f[i] - f[i - 1]) / (mtf[i] - mtf[i - 1]))
    mtf_nyq = float(np.interp(0.5, f, mtf))

    sigma, step, over, rms = fit_erf(d, v)
    if 8 * sigma + 4 > half_width and half_width < 60:      # LSF wider than the window: widen and redo
        return analyze_edge(img, seg, min(8 * sigma + 6, 60), lin, clip_dn)
    angle = math.degrees(math.atan(abs(coef[-2])))
    mid_y = (rows[0] + rows[-1]) / 2
    mid = (float(np.polyval(coef, mid_y)), float(mid_y))
    if not vertical:
        mid = mid[::-1]
    return dict(sigma_total_px=sigma, sigma_optics_px=math.sqrt(max(sigma ** 2 - 1 / 12, 0.0)),
                mtf50_cy_px=mtf50, sigma_from_mtf50_px=(0.1874 / mtf50 if mtf50 == mtf50 else float("nan")),
                mtf_nyquist=mtf_nyq, overshoot=over, erf_rms=rms, step=step,
                clipped_frac=clipped, line_resid_px=resid_px, poly_deg=deg,
                edge_len_px=float(rows[-1] - rows[0]), angle_deg=angle, orientation="vertical" if vertical else "horizontal",
                x=mid[0], y=mid[1], mtf_f=f.tolist(), mtf=[None if not np.isfinite(m) else float(m) for m in mtf])


def r_norm(x, y, K=(914.7, 914.5, 654.9, 408.2)):
    fx, fy, cx, cy = K
    return float(math.hypot((x - cx) / fx, (y - cy) / fy))


# ----------------------------------------------------------------------------------- commands
def cmd_analyze(a):
    lin, zmax, _ = (None, None, None) if a.no_linear else linearizer()
    allres = []
    for p in a.inputs:
        img, meta = load_input(p)
        rois = [tuple(a.roi)] if a.roi else [None]
        for roi in rois:
            seg = find_edge(img, roi)
            if seg is None:
                print(f"{p}: no slanted edge found (try --roi x y w h around it)")
                continue
            r = analyze_edge(img, seg, a.half_width, lin)
            if r is None:
                print(f"{p}: edge too short for analysis")
                continue
            dist = a.distance_m if a.distance_m is not None else meta.get("distance_m")
            r.update(input=str(Path(p).resolve()), distance_m=dist, label=meta.get("label"),
                     light=meta.get("light"), n_frames=meta.get("n_frames"), linear=lin is not None,
                     r_norm=r_norm(r["x"], r["y"]), roi=roi)
            flag = []
            if r["clipped_frac"] > 0.01:
                flag.append(f"CLIPPED {100 * r['clipped_frac']:.1f}%: lower the exposure")
            if r["edge_len_px"] < 40:
                flag.append("short edge (<40 px): MTF is noisy")
            if r["line_resid_px"] > 0.5:
                flag.append("edge not straight (target not flat?)")
            print(f"{Path(p).name}: z={dist} m  {r['orientation']} edge {r['edge_len_px']:.0f} px at "
                  f"({r['x']:.0f},{r['y']:.0f}) r={r['r_norm']:.2f}  angle {r['angle_deg']:.1f} deg | "
                  f"sigma_total {r['sigma_total_px']:.3f} px (optics {r['sigma_optics_px']:.3f})  "
                  f"MTF50 {r['mtf50_cy_px']:.3f} cy/px  MTF@Nyq {r['mtf_nyquist']:.3f}  overshoot "
                  f"{r['overshoot']:+.3f}" + ("  !! " + "; ".join(flag) if flag else ""))
            allres.append(r)
            if a.plot:
                _plot(r, Path(p) if Path(p).is_dir() else Path(p).parent, Path(p).stem)
    out = a.out or (Path(a.inputs[0]) if Path(a.inputs[0]).is_dir() else Path(a.inputs[0]).parent) / "slanted_edge.json"
    out.write_text(json.dumps(allres, indent=1))
    print(f"wrote {out.resolve()}")


def _plot(r, folder: Path, stem: str):
    W, H = 640, 360
    im = np.full((H, W, 3), 255, np.uint8)
    f, m = np.array(r["mtf_f"]), np.array([np.nan if v is None else v for v in r["mtf"]])
    pts = [(int(60 + fi / 1.0 * (W - 90)), int(H - 40 - mi * (H - 80))) for fi, mi in zip(f, m) if np.isfinite(mi)]
    cv2.polylines(im, [np.array(pts, np.int32)], False, (200, 60, 0), 2)
    for g in (0, 0.5, 1.0):
        y = int(H - 40 - g * (H - 80))
        cv2.line(im, (60, y), (W - 30, y), (220, 220, 220), 1)
    xn = int(60 + 0.5 * (W - 90))
    cv2.line(im, (xn, 40), (xn, H - 40), (180, 180, 255), 1)
    cv2.putText(im, f"MTF  (Nyquist line)  MTF50 {r['mtf50_cy_px']:.3f} cy/px  z={r['distance_m']} m",
                (60, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
    cv2.imwrite(str(folder / f"{stem}_mtf.png"), im)


def model(p, z):
    s0, G, inv_zf = p
    return np.sqrt(s0 ** 2 + (G * np.abs(1 / z - inv_zf)) ** 2)


def cmd_fit(a):
    rows = []
    for p in a.results:
        rows += [r for r in json.loads(Path(p).read_text()) if r.get("distance_m")]
    if a.light:
        rows = [r for r in rows if r.get("light") == a.light]
    if a.max_r is not None:
        rows = [r for r in rows if r["r_norm"] <= a.max_r]
    rows = [r for r in rows if r["clipped_frac"] <= 0.01]
    if len(rows) < 3:
        raise SystemExit(f"need >= 3 unclipped edges with distances, have {len(rows)}")
    z = np.array([float(r["distance_m"]) for r in rows])
    s = np.array([r[a.key] for r in rows])
    fit = least_squares(lambda p: model(p, z) - s, [0.5, 0.3, 1.0], loss="soft_l1", f_scale=0.1,
                        bounds=([0, 0, 0], [5, 50, 1 / 0.2]))
    J = fit.jac
    dof = max(len(z) - 3, 1)
    cov = np.linalg.pinv(J.T @ J) * (np.sum(fit.fun ** 2) / dof)
    sd = np.sqrt(np.diag(cov))
    s0, G, inv = fit.x
    print(f"{len(z)} edges ({a.key}{', light=' + a.light if a.light else ''}): s0 = {s0:.3f} +- {sd[0]:.3f} px, "
          f"G = {G:.3f} +- {sd[1]:.3f} px*m, focus 1/z_f = {inv:.3f} +- {sd[2]:.3f} 1/m "
          f"({'inf' if inv < 1e-3 else f'{1 / inv:.2f}'} m)")
    old = json.loads(OLD_FIT.read_text()) if OLD_FIT.exists() else None
    for zz in sorted(set([0.3, 1.0, 3.0, 5.0, 10.0] + list(np.round(z, 2)))):
        line = f"  z {zz:5.2f} m: fit {model(fit.x, zz):.3f} px"
        m = np.abs(z - zz) < 0.05
        if m.any():
            line += f" | measured median {np.median(s[m]):.3f} (n={m.sum()})"
        if old:
            line += f" | old fit {model([old['s0_px'], old['G_px_m'], 1 / old['focus_m']], zz):.3f}"
        print(line)
    out = Path(a.out or Path(a.results[0]).with_name(f"defocus_fit_{a.light or 'all'}.json"))
    out.write_text(json.dumps(dict(n=len(z), key=a.key, light=a.light, s0_px=s0, G_px_m=G, inv_focus_1_m=inv,
                                   sd=dict(s0=sd[0], G=sd[1], inv_focus=sd[2]), resid_rms=float(np.sqrt(np.mean(fit.fun ** 2))),
                                   z=z.tolist(), sigma=s.tolist()), indent=1))
    print(f"wrote {out.resolve()}")


# ----------------------------------------------------------------------------------- selftest
def synth_edge(sigma_optics, angle_deg=5.0, size=(160, 200), lo=40.0, hi=200.0, noise=0.0, os=8, seed=0):
    """Edge blurred by a Gaussian PSF, then integrated over square pixels (box), plus Gaussian noise."""
    h, w = size
    yy, xx = np.mgrid[0:h * os, 0:w * os]
    t = math.tan(math.radians(angle_deg))
    x_edge = w * os / 2 + (yy - h * os / 2) * t
    dperp = (xx + 0.5 - x_edge) / math.sqrt(1 + t * t)          # in fine pixels
    # analytic Gaussian-blurred step on the fine grid (exact for a straight edge)
    fine = lo + (hi - lo) * 0.5 * (1 + erf(dperp / (math.sqrt(2) * sigma_optics * os)))
    img = fine.reshape(h, os, w, os).mean(axis=(1, 3))            # pixel box integration
    rng = np.random.default_rng(seed)
    return img + rng.normal(0, noise, img.shape) if noise else img


def true_mtf50(sigma):
    """Gaussian x pixel sinc: first f with exp(-2 pi^2 s^2 f^2) |sinc f| = 0.5."""
    from scipy.optimize import brentq
    g = lambda f: math.exp(-2 * math.pi ** 2 * sigma ** 2 * f ** 2) * abs(np.sinc(f)) - 0.5
    return brentq(g, 1e-4, 0.99)


def cmd_selftest(a):
    print("synthetic edges (Gaussian PSF sigma_optics, box pixels, 160x200, 5 deg):")
    print(" sigma_opt angle noise |  sigma_optics est (err)  | MTF50 est / true (err %)")
    worst_s, worst_m = 0.0, 0.0
    for sig in (0.3, 0.45, 0.6, 1.0, 2.0):
        for ang, noise, hz in ((5.0, 0.0, False), (5.0, 1.0, False), (12.0, 1.0, True)):
            img = synth_edge(sig, ang, noise=noise)
            if hz:
                img = img.T.copy()
            seg = find_edge(img)
            r = analyze_edge(img, seg, lin=None)
            mt = true_mtf50(sig)
            es, em = r["sigma_optics_px"] - sig, 100 * (r["mtf50_cy_px"] - mt) / mt
            worst_s, worst_m = max(worst_s, abs(es)), max(worst_m, abs(em))
            print(f"   {sig:4.2f}  {ang:4.1f}{'H' if hz else 'V'} {noise:4.1f} |  {r['sigma_optics_px']:.3f} ({es:+.3f})"
                  f"        | {r['mtf50_cy_px']:.3f} / {mt:.3f} ({em:+.1f}%)")
    # through the real tone curve and back
    lin, _, black = linearizer()
    t = json.loads(TONE.read_text())
    zf = lambda s: np.interp(s, np.asarray(t["s_nodes"]), np.asarray(t["z_nodes"]))
    s_img = synth_edge(0.6, 5.0, lo=0.3, hi=6.0)
    dn = np.clip(np.round(zf(s_img) + np.random.default_rng(1).normal(0, 1.0, s_img.shape)), 0, 255)
    r_lin = analyze_edge(dn, find_edge(dn), lin=lin)
    r_raw = analyze_edge(dn, find_edge(dn), lin=None)
    print(f"through the tone curve (sigma 0.60, signal 0.3-6 s-units, 1 DN noise): linearised "
          f"sigma_optics {r_lin['sigma_optics_px']:.3f}, raw DN {r_raw['sigma_optics_px']:.3f}")
    print(f"worst |sigma error| {worst_s:.3f} px, worst |MTF50 error| {worst_m:.1f}%")
    ok = worst_s < 0.05 and worst_m < 5 and abs(r_lin["sigma_optics_px"] - 0.6) < 0.05
    print("SELFTEST", "PASS" if ok else "FAIL")
    if not ok:
        raise SystemExit(1)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("analyze")
    s.add_argument("inputs", type=Path, nargs="+")
    s.add_argument("--roi", type=int, nargs=4, metavar=("X", "Y", "W", "H"))
    s.add_argument("--distance-m", type=float)
    s.add_argument("--half-width", type=float, default=14.0, help="band half-width across the edge, px")
    s.add_argument("--no-linear", action="store_true", help="skip the tone-curve linearisation")
    s.add_argument("--plot", action="store_true")
    s.add_argument("--out", type=Path)
    s.set_defaults(fn=cmd_analyze)
    f = sub.add_parser("fit")
    f.add_argument("results", type=Path, nargs="+")
    f.add_argument("--key", default="sigma_total_px", choices=["sigma_total_px", "sigma_optics_px", "sigma_from_mtf50_px"])
    f.add_argument("--light", help="only edges captured under this light label (visible, 850, 940, sun_ir720 ...)")
    f.add_argument("--max-r", type=float, help="only edges within this normalised image radius (centre: 0.2)")
    f.add_argument("--out", type=Path)
    f.set_defaults(fn=cmd_fit)
    t = sub.add_parser("selftest")
    t.set_defaults(fn=cmd_selftest)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
