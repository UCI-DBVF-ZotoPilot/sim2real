"""Bench capture for the 2026-12-16 B0332 session: one tool for the edge, exposure, AE and
reflectance captures, all at FIXED processing (gain 0, SHARPNESS 0, GAMMA 100, CONTRAST 32,
BRIGHTNESS 0, BACKLIGHT 0: the settings assets/camera/sensor/tone_curve.json was fitted at), so
every frame can be linearised.

  probe                     which exposure values the driver accepts: DirectShow integers -16..0,
                            fractional values, and the MSMF backend. No special scene needed.
  bracket --label L         every accepted manual exposure, N frames each (reflectance, flats,
                            the inverse-square step test).
  ae --label L              the camera's own AE: settle, record, then a manual bracket of the same
                            scene (to find the exposure AE chose), then AE again (stability).
  edge --label L --distance-m D --light visible|850|940|sun|sun_ir720|sun_ircut
                            slanted-edge frames: picks the longest exposure that doesn't clip.

Common: --index (default 1 = the B0332 on this laptop), --frames, --no-preview, --fake (no camera:
a synthetic scene through the real tone curve, for dry runs). With a preview window: SPACE =
capture, Q = quit; clipped pixels show red.
Output: %TEMP%/sim2real/captures/20261216/<time>_<mode>_<label>/ with meta.json (outside the repo:
frames can show the room). Analysis: s2r.measure.bench_analyze and s2r.measure.slanted_edge.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from s2r.paths import CAMERA

FIXED = {"SHARPNESS": 0, "GAMMA": 100, "CONTRAST": 32, "BRIGHTNESS": 0, "BACKLIGHT": 0}
CLIP = 240           # the sensor's plateau is 243 at gain 0 (real clipping)
LIN_TOP = 190        # the measured tone curve ends at 202.8 DN: keep data to be linearised below this
DSHOW_AUTO, DSHOW_MANUAL = 0.75, 0.25
OUT_ROOT: Path | None = None     # --out-root


# ------------------------------------------------------------------------------- the cameras
class FakeCam:
    """Stands in for cv2.VideoCapture: exposure 2^e s for integer e in -13..-1, tone curve,
    shot + read noise, and an AE that holds the power mean (p = 2.5) at 126 DN."""
    def __init__(self, scene: np.ndarray | None = None):
        t = json.loads((CAMERA / "sensor" / "tone_curve.json").read_text())
        self.sn, self.zn = np.asarray(t["s_nodes"]), np.asarray(t["z_nodes"])
        self.props = {cv2.CAP_PROP_EXPOSURE: -7.0, cv2.CAP_PROP_GAIN: 0.0, cv2.CAP_PROP_AUTO_EXPOSURE: DSHOW_MANUAL}
        self.scene = scene if scene is not None else fake_scene()
        self.rng = np.random.default_rng(0)
        self.ae_t = None

    def isOpened(self):
        return True

    def set(self, pid, v):
        if pid == cv2.CAP_PROP_EXPOSURE:
            if float(v) != int(v) or not -13 <= v <= -1:
                return False
            self.props[pid] = float(v)
            return True
        self.props[pid] = float(v)
        return True

    def get(self, pid):
        return self.props.get(pid, 0.0)

    def _dn(self, t):
        s = self.scene * (t / 2 ** -13)
        s = s + self.rng.normal(0, np.sqrt(np.maximum(s, 0) / 50.0))   # 50 e- per s-unit (made up)
        return np.clip(np.interp(s, self.sn, self.zn) + self.rng.normal(0, 1.0, s.shape), 0, 255)

    def read(self):
        if self.props[cv2.CAP_PROP_AUTO_EXPOSURE] == DSHOW_AUTO:
            if self.ae_t is None:      # bisect t for power mean 126 DN (on noise-free frames)
                lo, hi = -20.0, 0.0
                for _ in range(40):
                    m = 0.5 * (lo + hi)
                    z = np.interp(self.scene * (2 ** m / 2 ** -13), self.sn, self.zn)
                    lo, hi = (m, hi) if np.mean(z ** 2.5) ** 0.4 < 126 else (lo, m)
                self.ae_t = 2 ** (0.5 * (lo + hi))
            t = self.ae_t
        else:
            t = 2 ** self.props[cv2.CAP_PROP_EXPOSURE]
        g = np.round(self._dn(t)).astype(np.uint8)
        return True, cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)

    def release(self):
        pass


def fake_scene(h=800, w=1280):
    """s-units at 2^-13 s: grass-like background, PTFE / grey / black patches, a 5 deg slanted edge."""
    sc = np.full((h, w), 1.5)
    sc[200:360, 200:360] = 3.0 * 0.98   # "ptfe"
    sc[200:360, 420:580] = 3.0 * 0.18   # "grey"
    sc[200:360, 640:800] = 3.0 * 0.05   # "black"
    yy, xx = np.mgrid[0:h, 0:w]
    edge = (xx - 1000 - (yy - 600) * math.tan(math.radians(5))) > 0
    reg = (yy > 450) & (yy < 750) & (xx > 880) & (xx < 1120)
    sc[reg] = np.where(edge[reg], 2.6, 0.12)
    return cv2.GaussianBlur(sc, (0, 0), 0.6)


def open_cam(a, backend=None):
    if a.fake:
        return FakeCam(fake_scene() * a.fake_light)
    be = backend if backend is not None else cv2.CAP_DSHOW
    cap = cv2.VideoCapture(a.index, be)
    if not cap.isOpened():
        raise SystemExit(f"no camera at index {a.index} (plugged in? another program using it? try --index 0/2)")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 800)
    cap.set(cv2.CAP_PROP_FPS, 10)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUY2"))     # FOURCC last (DirectShow)
    return cap


def fix_processing(cap, auto: bool, exposure: float | None = None):
    for k, v in FIXED.items():
        cap.set(getattr(cv2, "CAP_PROP_" + k), v)
    cap.set(cv2.CAP_PROP_GAIN, 0)
    cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, DSHOW_AUTO if auto else DSHOW_MANUAL)
    if exposure is not None and not auto:
        cap.set(cv2.CAP_PROP_EXPOSURE, exposure)


def grab(cap, n):
    out = []
    for _ in range(n):
        ok, f = cap.read()
        if not ok:
            raise SystemExit("frame grab failed")
        out.append(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) if f.ndim == 3 else f)
    return out


def readback(cap):
    return {k: cap.get(getattr(cv2, "CAP_PROP_" + k)) for k in ["EXPOSURE", "GAIN", "AUTO_EXPOSURE", *FIXED]}


def outdir(mode, label):
    root = OUT_ROOT or Path(os.environ.get("TEMP", ".")) / "sim2real" / "captures" / "20261216"
    d = (root / f"{datetime.now():%Y%m%d_%H%M%S}_{mode}_{label}").resolve()
    d.mkdir(parents=True, exist_ok=False)
    return d


def save_frames(d: Path, frames):
    d.mkdir(parents=True, exist_ok=True)
    for i, f in enumerate(frames):
        cv2.imwrite(str(d / f"frame_{i:02d}.png"), f)
    st = np.stack(frames).astype(np.float64)
    return dict(mean=float(st.mean()), p99=float(np.percentile(st.mean(0), 99)),
                clipped_pct=float((st.mean(0) >= CLIP).mean() * 100),
                temporal_dn=float(np.sqrt(np.var(st[0] - st[1]) / 2)) if len(frames) > 1 else None,
                frame_mean_sd=float(np.std(st.mean(axis=(1, 2)))))


def preview(cap, a, title, text_fn=None):
    """Live view until SPACE (returns True) or Q (False). Red = clipped."""
    if a.no_preview:
        return True
    win = "bench_capture - SPACE capture, Q quit"
    while True:
        g = grab(cap, 1)[0]
        v = cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
        v[g >= LIN_TOP] = (0, 160, 255)                 # orange: above the linearisable range
        v[g >= CLIP] = (0, 0, 255)                      # red: clipped
        lines = [title, f"mean {g.mean():.0f}  p99 {np.percentile(g, 99):.0f}  clipped {(g >= CLIP).mean() * 100:.1f}%"
                 f"  >{LIN_TOP} DN {(g >= LIN_TOP).mean() * 100:.1f}% (orange)"]
        if text_fn:
            lines += text_fn(g)
        for i, s in enumerate(lines):
            cv2.putText(v, s, (12, 28 + 26 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        cv2.imshow(win, cv2.resize(v, (960, 600)))
        k = cv2.waitKey(30) & 0xFF
        if k == ord(" "):
            cv2.destroyAllWindows()
            return True
        if k in (ord("q"), 27):
            cv2.destroyAllWindows()
            return False


def accepted_exposures(cap):
    acc = []
    for e in range(-16, 1):
        if cap.set(cv2.CAP_PROP_EXPOSURE, e) and cap.get(cv2.CAP_PROP_EXPOSURE) == e:
            acc.append(e)
    return acc


# ----------------------------------------------------------------------------------- commands
def cmd_probe(a):
    d = outdir("probe", a.label)
    res = {}
    backends = [("DSHOW", cv2.CAP_DSHOW)] + ([] if a.fake else [("MSMF", cv2.CAP_MSMF)])
    for name, be in backends:
        try:
            cap = open_cam(a, be)
        except SystemExit as e:
            res[name] = dict(error=str(e))
            continue
        fix_processing(cap, auto=False)
        r = dict(integers={}, fractional={}, auto_values={})
        for e in range(-16, 1):
            ok = cap.set(cv2.CAP_PROP_EXPOSURE, e)
            r["integers"][e] = dict(set_ok=bool(ok), readback=cap.get(cv2.CAP_PROP_EXPOSURE))
        for e in (-13.5, -13.25, -12.5, -14.0, -15.0):
            cap.set(cv2.CAP_PROP_EXPOSURE, -12)
            ok = cap.set(cv2.CAP_PROP_EXPOSURE, e)
            r["fractional"][str(e)] = dict(set_ok=bool(ok), readback=cap.get(cv2.CAP_PROP_EXPOSURE))
        # does the image actually change below -13? (a readback can lie)
        means = {}
        for e in (-12, -13, -14, -15):
            cap.set(cv2.CAP_PROP_EXPOSURE, e)
            grab(cap, 6)
            means[e] = float(np.mean(grab(cap, 4)))
        r["mean_dn_after_set"] = means
        for v in (0.25, 0.75, 1, 3):
            r["auto_values"][str(v)] = bool(cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, v))
        r["readback"] = readback(cap)
        cap.release()
        res[name] = r
        acc = [e for e, x in r["integers"].items() if x["set_ok"] and x["readback"] == e]
        print(f"{name}: integer exposures accepted {acc}; fractional accepted "
              f"{[k for k, x in r['fractional'].items() if x['set_ok'] and abs(x['readback'] - float(k)) < 1e-6]}; "
              f"mean DN at -12/-13/-14/-15: " + " / ".join(f"{means[e]:.1f}" for e in (-12, -13, -14, -15)))
    (d / "meta.json").write_text(json.dumps(dict(mode="probe", when=datetime.now().isoformat(), result=res), indent=1))
    print("Also press S in `python -m s2r.measure.live_capture --index 1` to open the driver dialog and read "
          "the exposure slider's minimum (note it in the results file).")
    print(f"-> {d}")


def do_bracket(cap, d: Path, frames: int, settle: int, exposures):
    rows = []
    for e in exposures:
        cap.set(cv2.CAP_PROP_EXPOSURE, e)
        grab(cap, settle)
        st = save_frames(d / f"e{e:+03d}", grab(cap, frames))
        st.update(exposure=e, t_s=2.0 ** e, readback=cap.get(cv2.CAP_PROP_EXPOSURE), t_wall=time.time())
        rows.append(st)
        print(f"  2^{e:+d} s = {2.0 ** e * 1e3:8.3f} ms  mean {st['mean']:6.1f}  p99 {st['p99']:6.1f}  "
              f"clipped {st['clipped_pct']:5.1f}%  frame-to-frame sd {st['frame_mean_sd']:.2f} DN", flush=True)
    return rows


def cmd_bracket(a):
    cap = open_cam(a)
    fix_processing(cap, auto=False, exposure=-10)
    exps = a.exposures or accepted_exposures(cap)
    if not preview(cap, a, f"bracket {a.label}: frame the scene, then SPACE"):
        return
    d = outdir("bracket", a.label)
    print(f"bracket '{a.label}': {len(exps)} exposures x {a.frames} frames. Keep the scene still until DONE.")
    rows = do_bracket(cap, d, a.frames, a.settle, exps)
    meta = dict(mode="bracket", label=a.label, note=a.note, fixed=FIXED, gain=0, frames=a.frames,
                when=datetime.now().isoformat(), distance_m=a.distance_m, light=a.light,
                readback=readback(cap), settings=rows, fake=a.fake)
    cap.release()
    (d / "meta.json").write_text(json.dumps(meta, indent=1))
    if max(r["frame_mean_sd"] for r in rows) > 0.5:
        print("CHECK: frame-to-frame brightness varies (> 0.5 DN): flickering light or moving clouds.")
    print(f"DONE -> {d}")


def ae_record(cap, seconds, settle_s):
    t0 = time.time()
    while time.time() - t0 < settle_s:
        grab(cap, 1)
    fr, t0 = [], time.time()
    while time.time() - t0 < seconds:
        fr += grab(cap, 1)
    return fr


def cmd_ae(a):
    cap = open_cam(a)
    fix_processing(cap, auto=True)
    if not preview(cap, a, f"AE {a.label}: frame the scene (AE running), then SPACE"):
        return
    d = outdir("ae", a.label)
    print(f"AE '{a.label}': settle {a.settle_s:g} s, record {a.seconds:g} s, manual bracket, AE again. Keep still.")
    st1 = save_frames(d / "ae_before", ae_record(cap, a.seconds, a.settle_s))
    st1["readback"] = readback(cap)
    fix_processing(cap, auto=False, exposure=-10)
    exps = a.exposures or accepted_exposures(cap)
    rows = do_bracket(cap, d, a.frames, a.settle, exps)
    fix_processing(cap, auto=True)
    st2 = save_frames(d / "ae_after", ae_record(cap, a.seconds, a.settle_s))
    meta = dict(mode="ae", label=a.label, note=a.note, fixed=FIXED, when=datetime.now().isoformat(),
                ae_before=st1, ae_after=st2, settings=rows, fake=a.fake, lux=a.lux,
                fake_true_t_ae_s=getattr(cap, "ae_t", None))
    cap.release()
    (d / "meta.json").write_text(json.dumps(meta, indent=1))
    drift = st2["mean"] - st1["mean"]
    print(f"AE mean before {st1['mean']:.1f}, after {st2['mean']:.1f} DN (drift {drift:+.1f}); clipped under AE "
          f"{st1['clipped_pct']:.2f}%")
    if abs(drift) > 4:
        print("CHECK: the scene or light changed during the capture (clouds?); repeat.")
    print(f"DONE -> {d}   analyse: python -m s2r.measure.bench_analyze ae {d}")


def cmd_edge(a):
    cap = open_cam(a)
    fix_processing(cap, auto=False, exposure=-10)
    exps = accepted_exposures(cap)
    if a.exposure is not None:
        e = a.exposure
    else:      # longest exposure whose p99.5 stays linearisable, so the white side is never on the plateau
        e = exps[0]
        for x in exps:
            cap.set(cv2.CAP_PROP_EXPOSURE, x)
            grab(cap, a.settle)
            if np.percentile(np.mean(grab(cap, 2), axis=0), 99.5) < LIN_TOP - 5:
                e = x
            else:
                break
    cap.set(cv2.CAP_PROP_EXPOSURE, e)
    title = f"edge z={a.distance_m} m light={a.light} exp 2^{e}"
    if not preview(cap, a, title, lambda g: ["put the edge where you want it (centre / corner)"]):
        return
    d = outdir("edge", f"{a.light}_{a.distance_m:g}m_{a.label}")
    grab(cap, a.settle)
    st = save_frames(d, grab(cap, a.frames))
    meta = dict(mode="edge", label=a.label, light=a.light, distance_m=a.distance_m, exposure=e, t_s=2.0 ** e,
                fixed=FIXED, gain=0, note=a.note, when=datetime.now().isoformat(), stats=st,
                readback=readback(cap), fake=a.fake)
    cap.release()
    (d / "meta.json").write_text(json.dumps(meta, indent=1))
    print(f"edge z={a.distance_m} m ({a.light}): exposure 2^{e} s, mean {st['mean']:.0f} DN, clipped {st['clipped_pct']:.2f}%")
    print(f"DONE -> {d}   analyse: python -m s2r.measure.slanted_edge analyze {d} --plot")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--index", type=int, default=1)
    ap.add_argument("--fake", action="store_true", help="synthetic camera (dry run, no hardware)")
    ap.add_argument("--fake-light", type=float, default=1.0, help="with --fake: scale the scene's light (0.5 = lamp at r*sqrt 2)")
    ap.add_argument("--no-preview", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, frames=8):
        p.add_argument("--label", required=True)
        p.add_argument("--frames", type=int, default=frames)
        p.add_argument("--settle", type=int, default=5, help="frames dropped after each change")
        p.add_argument("--note", default="", help="free text stored in meta.json (light, distance, weather...)")

    p = sub.add_parser("probe")
    p.add_argument("--label", default="controls")
    p.set_defaults(fn=cmd_probe)
    b = sub.add_parser("bracket")
    common(b)
    b.add_argument("--exposures", type=int, nargs="+", help="default: every accepted value")
    b.add_argument("--distance-m", type=float, help="lamp or target distance (inverse-square test)")
    b.add_argument("--light", default="")
    b.set_defaults(fn=cmd_bracket)
    e = sub.add_parser("ae")
    common(e, frames=4)
    e.add_argument("--exposures", type=int, nargs="+")
    e.add_argument("--seconds", type=float, default=5)
    e.add_argument("--settle-s", type=float, default=5)
    e.add_argument("--lux", type=float, help="lux meter reading at the grey card (outdoors)")
    e.set_defaults(fn=cmd_ae)
    g = sub.add_parser("edge")
    common(g, frames=16)
    g.add_argument("--distance-m", type=float, required=True, help="lens to target, metres")
    g.add_argument("--light", required=True, help="visible | 850 | 940 | sun | sun_ir720 | sun_ircut | halogen_ir720")
    g.add_argument("--exposure", type=int, help="force a DirectShow exposure value")
    g.set_defaults(fn=cmd_edge)
    ap.add_argument("--out-root", type=Path, help="parent folder for capture folders (default %%TEMP%%/sim2real/captures/20261216)")
    a = ap.parse_args(argv)
    global OUT_ROOT
    OUT_ROOT = a.out_root
    a.fn(a)


if __name__ == "__main__":
    main()
