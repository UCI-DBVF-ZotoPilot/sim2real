"""Analysis for s2r.measure.bench_capture folders (B0332 session 2026-12-16).

  steps R1_DIR R2_DIR --r1 M --r2 M     inverse-square null test of the exposure steps. A small
        lamp lights white paper from r1, then from r2 = r1*sqrt(2) (half the irradiance); a bracket
        at each. Exposure e at r1 and e+1 at r2 give the SAME DN if t(e+1) = 2 t(e), so the step
        ratio comes out almost independent of the tone curve (which was itself fitted assuming 2x
        steps). A minimum-exposure clamp shows up as a ratio != 2 at the bottom.
  ae AE_DIR [--roi X Y W H] [--grey X Y W H]
        the exposure the camera's AE chose, by matching the AE frame to the manual bracket in linear
        signal; flags AE below the shortest manual exposure (gap 1); AE metering stats (gap 9);
        s-rate per lux at the grey card when --lux was recorded (gap 6 electron scale).
  refl BRACKET_DIR --ref NAME --ref-reflectance R [--ref-sd S] (--roi NAME X Y W H ... | --pick)
        reflectance of each ROI relative to the reference (gaps 4, 5), over every exposure where both
        are in the valid DN range; spread across exposures = tone-curve consistency.
  flat BRACKET_DIR                      relative illumination (vignetting, gap 11) from a diffuser flat.

All signals are linearised with assets/camera/sensor/tone_curve.json (gain 0, GAMMA 100, CONTRAST 32);
Patches whose mean is outside VALID = (30, 190) DN are not used: the toe below 30 DN disagreed between
fits, and the measured curve ends at 202.8 DN (pixels >= 198 DN cannot be linearised). "Clipped"
(>= 240 DN) is the sensor's real plateau (243 at gain 0).
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import cv2
import numpy as np

from s2r.measure.slanted_edge import linearizer

VALID = (30.0, 190.0)  # tone_curve.json ends at 202.8 DN (s = 40) and is ~1 DN per s-unit above 190
LIN_TOP = 198.0        # pixels at or above this are not linearisable (plateau of the measured curve)
POWER_P = 2.5          # the AE power mean measured indoors (VALIDATION.md section 5)


def mean_frame(folder: Path) -> np.ndarray:
    fs = sorted(Path(folder).glob("frame_*.png"))
    if not fs:
        raise SystemExit(f"no frames in {folder}")
    return np.mean([cv2.imread(str(f), cv2.IMREAD_GRAYSCALE).astype(np.float64) for f in fs], axis=0)


def roi_of(img, roi):
    if roi is None:
        h, w = img.shape
        return img[h // 2 - 100:h // 2 + 100, w // 2 - 100:w // 2 + 100]
    x, y, w, h = roi
    return img[y:y + h, x:x + w]


def bracket_rows(folder: Path):
    meta = json.loads((Path(folder) / "meta.json").read_text())
    return meta, sorted(meta["settings"], key=lambda r: r["exposure"])


def s_rate(lin, dn_patch):
    """Linear signal of a patch: mean of per-pixel linearised DN (pixel-wise, so the curve's
    non-linearity doesn't bias the mean). Returns s, valid flag."""
    m = float(np.mean(dn_patch))
    ok = VALID[0] <= m <= VALID[1] and (dn_patch >= LIN_TOP).mean() < 0.001
    return float(np.mean(lin(dn_patch))), ok, m


# ------------------------------------------------------------------------------------- steps
def cmd_steps(a):
    lin, _, _ = linearizer()
    m1, rows1 = bracket_rows(a.r1_dir)
    m2, rows2 = bracket_rows(a.r2_dir)
    k = (a.r2 / a.r1) ** 2
    print(f"irradiance ratio r1->r2: 1/{k:.4f} (r2/r1 = {a.r2 / a.r1:.4f}; sqrt 2 = 1.4142)")
    by2 = {r["exposure"]: r for r in rows2}
    out = []
    print("  e -> e+1 | DN(r1,e)  DN(r2,e+1) | step ratio t(e+1)/t(e)  [2 = exact]")
    for r in rows1:
        e = r["exposure"]
        if e + 1 not in by2:
            continue
        s1, ok1, d1 = s_rate(lin, roi_of(mean_frame(Path(a.r1_dir) / f"e{e:+03d}"), a.roi))
        s2, ok2, d2 = s_rate(lin, roi_of(mean_frame(Path(a.r2_dir) / f"e{e + 1:+03d}"), a.roi))
        if not (ok1 and ok2):
            continue
        ratio = s2 / s1 * k
        out.append(dict(e=e, dn1=d1, dn2=d2, ratio=ratio))
        print(f"  {e:+3d} -> {e + 1:+3d} |  {d1:6.1f}    {d2:6.1f}   | {ratio:6.3f}"
              + ("   <-- not 2x" if abs(ratio - 2) > 0.1 else ""))
    if not out:
        raise SystemExit("no exposure pair has both frames in the valid DN range: move the lamp (closer = brighter)")
    print("Uncertainty: +-2% per 1% error in r2/r1 (inverse square); measure both distances to the paper with the tape.")
    Path(a.r2_dir, "steps.json").write_text(json.dumps(dict(r1=a.r1, r2=a.r2, pairs=out), indent=1))


# ---------------------------------------------------------------------------------------- ae
def cmd_ae(a):
    lin, _, _ = linearizer()
    meta = json.loads((a.ae_dir / "meta.json").read_text())
    ae = mean_frame(a.ae_dir / "ae_before")
    ae2 = mean_frame(a.ae_dir / "ae_after")
    pm = lambda img: float(np.mean(img ** POWER_P) ** (1 / POWER_P))
    h, w = ae.shape
    c2 = ae[h // 4:3 * h // 4, w // 4:3 * w // 4]
    print(f"AE frame: mean {ae.mean():.1f}, median {np.median(ae):.1f}, power mean(p=2.5) {pm(ae):.1f} "
          f"(indoor AE held 126 +- 5), centre-half mean {c2.mean():.1f}, clipped {(ae >= 240).mean() * 100:.2f}%; "
          f"after the bracket: mean {ae2.mean():.1f}")
    res = dict(ae_mean=float(ae.mean()), ae_power_mean=pm(ae), ae_median=float(np.median(ae)),
               ae_centre_half=float(c2.mean()), ae_clipped_pct=float((ae >= 240).mean() * 100),
               ae_after_mean=float(ae2.mean()))
    est = []
    s_ae, ok_ae, dn_ae = s_rate(lin, roi_of(ae, a.roi))
    rows = sorted(meta["settings"], key=lambda r: r["exposure"])
    for r in rows:
        s_m, ok_m, dn_m = s_rate(lin, roi_of(mean_frame(a.ae_dir / f"e{r['exposure']:+03d}"), a.roi))
        if ok_m and ok_ae:
            est.append(r["t_s"] * s_ae / s_m)
            print(f"  match vs 2^{r['exposure']:+d} s (ROI {dn_m:.0f} DN vs AE {dn_ae:.0f} DN): t_AE = {est[-1] * 1e3:.4f} ms")
    if est:
        t_ae = float(np.median(est))
        spread = float(np.std(np.log2(est))) if len(est) > 1 else float("nan")
        print(f"AE exposure ~ {t_ae * 1e3:.4f} ms (median of {len(est)}; log2 spread {spread:.3f} = tone-curve/step consistency)")
        res.update(t_ae_s=t_ae, t_ae_estimates_s=est, log2_spread=spread)
        tmin = rows[0]["t_s"]
        if t_ae < 0.9 * tmin:
            print(f"!! AE runs SHORTER than the shortest manual exposure ({tmin * 1e3:.3f} ms): the firmware AE can go "
                  f"below what UVC exposes. Record this for gap 1.")
    else:
        print("no exposure in the valid range for the ROI: pick a mid-grey ROI (--roi) or check for clipping")
    shortest = mean_frame(a.ae_dir / f"e{rows[0]['exposure']:+03d}")
    clip_min = float((shortest >= 240).mean() * 100)
    print(f"at the shortest manual exposure 2^{rows[0]['exposure']} s: mean {shortest.mean():.1f} DN, clipped {clip_min:.2f}%"
          + ("  <-- the scene clips even at the minimum exposure (gap 1)" if clip_min > 0.5 else ""))
    res["clipped_pct_at_min_exposure"] = clip_min
    if a.grey is not None:
        lux = meta.get("lux")
        for r in rows:
            s_g, ok_g, dn_g = s_rate(lin, roi_of(mean_frame(a.ae_dir / f"e{r['exposure']:+03d}"), a.grey))
            if ok_g:
                rate = s_g / r["t_s"]
                res.setdefault("grey_s_per_s", []).append(dict(exposure=r["exposure"], dn=dn_g, s_per_s=rate))
                print(f"  grey card at 2^{r['exposure']:+d}: {dn_g:.0f} DN, s-rate {rate:.4g} s-units/s"
                      + (f", {rate / lux:.4g} per lux" if lux else ""))
        if lux:
            res["lux"] = lux
    (a.ae_dir / "ae_analysis.json").write_text(json.dumps(res, indent=1))
    print(f"wrote {(a.ae_dir / 'ae_analysis.json').resolve()}")


# -------------------------------------------------------------------------------------- refl
def pick_rois(img):
    v = cv2.normalize(img, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    print("Drag a box per surface, ENTER after each, ESC when done. Then name them here in order.")
    boxes = cv2.selectROIs("draw ROIs (ENTER each, ESC done)", v, showCrosshair=False)
    cv2.destroyAllWindows()
    rois = []
    for b in boxes:
        name = input(f"name for box {tuple(int(x) for x in b)}: ").strip()
        rois.append((name, tuple(int(x) for x in b)))
    return rois


def cmd_refl(a):
    lin, _, _ = linearizer()
    meta, rows = bracket_rows(a.bracket_dir)
    if a.pick:
        mid = rows[len(rows) // 2]["exposure"]
        rois = pick_rois(mean_frame(a.bracket_dir / f"e{mid:+03d}"))
    else:
        rois = [(r[0], tuple(int(x) for x in r[1:])) for r in a.roi]
    names = [n for n, _ in rois]
    if a.ref not in names:
        raise SystemExit(f"--ref {a.ref} is not one of the ROIs {names}")
    rates = {n: [] for n in names}           # (exposure, s/t) where the ROI is valid
    for r in rows:
        img = mean_frame(a.bracket_dir / f"e{r['exposure']:+03d}")
        for n, roi in rois:
            s, ok, dn = s_rate(lin, roi_of(img, roi))
            if ok:
                rates[n].append((r["exposure"], s / r["t_s"], dn))
    ref = {e: v for e, v, _ in rates[a.ref]}
    if not ref:
        raise SystemExit("the reference is never in the valid DN range")
    ref_rate = float(np.median(list(ref.values())))
    out = {}
    print(f"reference '{a.ref}' (R = {a.ref_reflectance} +- {a.ref_sd}); valid at {sorted(ref)}")
    for n in names:
        if not rates[n]:
            print(f"  {n:12s}: never in the valid DN range ({VALID[0]:.0f}-{VALID[1]:.0f}); widen the bracket")
            continue
        same = [v / ref[e] for e, v, _ in rates[n] if e in ref]      # same-exposure ratios (tone curve only)
        cross = [v / ref_rate for _, v, _ in rates[n]]               # any exposure (tone curve + steps)
        ratios = same if same else cross
        ratio = float(np.median(ratios))
        spread = float(np.std(ratios) / max(ratio, 1e-9)) if len(ratios) > 1 else float("nan")
        R = ratio * a.ref_reflectance
        rel_sd = math.sqrt((a.ref_sd / a.ref_reflectance) ** 2 + (0 if spread != spread else spread) ** 2)
        out[n] = dict(ratio_to_ref=ratio, reflectance=R, reflectance_sd=R * rel_sd, n=len(ratios),
                      same_exposure=bool(same), spread_rel=spread, exposures=[e for e, _, _ in rates[n]])
        print(f"  {n:12s}: ratio {ratio:.4f}  ->  R = {R:.4f} +- {R * rel_sd:.4f}   ({len(ratios)} "
              f"{'same-exposure' if same else 'cross-exposure'} ratios, spread {100 * spread:.1f}%)")
    res = dict(bracket=str(Path(a.bracket_dir).resolve()), light=meta.get("light"), note=meta.get("note"),
               ref=a.ref, ref_reflectance=a.ref_reflectance, ref_sd=a.ref_sd,
               rois={n: list(r) for n, r in rois}, result=out)
    p = Path(a.bracket_dir) / "reflectance.json"
    p.write_text(json.dumps(res, indent=1))
    print(f"wrote {p.resolve()}")


# -------------------------------------------------------------------------------------- flat
def cmd_flat(a):
    lin, _, _ = linearizer()
    meta, rows = bracket_rows(a.bracket_dir)
    best = None
    for r in rows:                                     # the longest exposure with nothing clipped
        img = mean_frame(a.bracket_dir / f"e{r['exposure']:+03d}")
        if np.percentile(img, 99.9) < VALID[1] and np.percentile(img, 1) > VALID[0]:
            best = (r, img)
    if best is None:
        raise SystemExit("no exposure has the whole flat inside the valid DN range")
    r, img = best
    s = cv2.blur(lin(img), (31, 31))
    h, w = s.shape
    c = float(np.mean(s[h // 2 - 20:h // 2 + 20, w // 2 - 20:w // 2 + 20]))
    rel = s / c
    corners = {k: float(np.mean(rel[y0:y0 + 40, x0:x0 + 40])) for k, (x0, y0) in
               dict(tl=(20, 20), tr=(w - 60, 20), bl=(20, h - 60), br=(w - 60, h - 60)).items()}
    yy, xx = np.mgrid[0:h, 0:w]
    rr = np.hypot((xx - w / 2) / 914.7, (yy - h / 2) / 914.5)
    sel = (yy % 8 == 0) & (xx % 8 == 0)
    A = np.c_[np.ones(sel.sum()), rr[sel] ** 2, rr[sel] ** 4]
    coef = np.linalg.lstsq(A, rel[sel], rcond=None)[0]
    print(f"flat at 2^{r['exposure']} s: corners relative to centre {corners}")
    print(f"radial fit rel = {coef[0]:.4f} + {coef[1]:.4f} r^2 + {coef[2]:.4f} r^4  (r = image radius / focal length; "
          f"cos^4 law would be 1 - 2 r^2 + 3 r^4 to 4th order)")
    print("NOTE: diffuser + light non-uniformity is included; repeat with the camera rotated 180 deg about its axis: "
          "lens falloff rotates with it, the light's gradient does not.")
    res = dict(exposure=r["exposure"], corners=corners, radial_coef=coef.tolist())
    (Path(a.bracket_dir) / "flat.json").write_text(json.dumps(res, indent=1))
    cv2.imwrite(str(Path(a.bracket_dir) / "relative_illumination.png"),
                np.clip(rel * 200, 0, 255).astype(np.uint8))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("steps")
    s.add_argument("r1_dir", type=Path)
    s.add_argument("r2_dir", type=Path)
    s.add_argument("--r1", type=float, required=True, help="lamp-to-paper distance for r1_dir, m")
    s.add_argument("--r2", type=float, required=True)
    s.add_argument("--roi", type=int, nargs=4)
    s.set_defaults(fn=cmd_steps)
    e = sub.add_parser("ae")
    e.add_argument("ae_dir", type=Path)
    e.add_argument("--roi", type=int, nargs=4, help="region used to match AE to the bracket (default: centre 200x200)")
    e.add_argument("--grey", type=int, nargs=4, help="grey card region, for the s-rate per lux")
    e.set_defaults(fn=cmd_ae)
    r = sub.add_parser("refl")
    r.add_argument("bracket_dir", type=Path)
    r.add_argument("--roi", nargs=5, action="append", default=[], metavar=("NAME", "X", "Y", "W", "H"))
    r.add_argument("--pick", action="store_true", help="draw the ROIs on the frame instead")
    r.add_argument("--ref", required=True)
    r.add_argument("--ref-reflectance", type=float, required=True)
    r.add_argument("--ref-sd", type=float, default=0.0)
    r.set_defaults(fn=cmd_refl)
    f = sub.add_parser("flat")
    f.add_argument("bracket_dir", type=Path)
    f.set_defaults(fn=cmd_flat)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
