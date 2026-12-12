"""B2/B1 CPU-only numeric test: band count and wavelength sampling for the mono OV9281 twin.

Usage: python band_test.py <sim2real_root>
Reads (read-only): assets/spectra/astm_g173/ASTMG173.csv,
work/scenes/payload_grass/field_world.pbrt and payload_world.pbrt.
Writes nothing; prints tables.

Model of the pipeline (see report for the code citations):
  pbrt: each camera sample carries NSpectrumSamples wavelengths, stratified with one random offset
        (SampledWavelengths::SampleUniform) and binned by GBufferFilm::LambdaToBucket into N equal
        buckets over 395-1005 nm. Expected bucket value = box average of E(l) R(l) over the bucket.
  ISET: readRadianceEXR -> Energy2Quanta at the band centre; sensorCompute sums QE(centre) * photons * dl.
  truth: integral of E R QE l dl on a 0.05 nm grid.
"""
import re
import sys
from pathlib import Path

import numpy as np

root = Path(sys.argv[1])
L0, L1 = 395.0, 1005.0
lf = np.arange(L0, L1 + 1e-9, 0.05)       # fine grid
dlf = 0.05

# ---- light: s2r.sunSkySpectra replicated (5 nm box average of G173 direct, piecewise linear) ----
d = np.genfromtxt(root / "assets/spectra/astm_g173/ASTMG173.csv", delimiter=",", skip_header=2)
wl, direct = d[:, 0], d[:, 3]
w5 = np.arange(395, 1006, 5.0)
sun5 = np.array([direct[(wl >= w - 2.5) & (wl < w + 2.5)].mean() for w in w5])
x5 = w5 / 550
sky5 = sun5 * (0.6 * x5 ** -4 + 0.4 * x5 ** -1.3)
sun = np.interp(lf, w5, sun5)
sky = np.interp(lf, w5, sky5)
# sky share ~18% at 550 nm (scene_meta sky_fraction 0.18)
a = 0.18 / 0.82 * np.interp(550, w5, sun5) / np.interp(550, w5, sky5)
illums = {"sun+sky": sun + a * sky, "sun only": sun}

# ---- QE (s2r.ov9281Sensor), piecewise linear; truth holds the end values flat to 395/1005 ----
qeW = np.array([400, 500, 600, 700, 800, 850, 900, 940, 1000.0])
qeV = np.array([0.35, 0.55, 0.58, 0.52, 0.42, 0.36, 0.27, 0.18, 0.08])
qe_f = np.interp(lf, qeW, qeV)                         # flat extension outside 400-1000
def qe_iset(w):                                         # interp1(...,'linear',0)
    q = np.interp(w, qeW, qeV)
    q[(w < 400) | (w > 1000)] = 0.0
    return q

# ---- materials from the payload_grass scene ----
txt = (root / "work/scenes/payload_grass/field_world.pbrt").read_text() + \
      (root / "work/scenes/payload_grass/payload_world.pbrt").read_text()
mats = {}
for m in re.finditer(r'MakeNamedMaterial "([a-z_0-9]+)" "string type" "(diffuse|diffusetransmission|coateddiffuse)"(.*)', txt):
    name, body = m.group(1), m.group(3)
    r = re.search(r'"spectrum reflectance" \[([^\]]*)\]', body)
    t = re.search(r'"spectrum transmittance" \[([^\]]*)\]', body)
    def pl(s):
        v = np.array(s.split(), float)
        return v[0::2], v[1::2]
    mats[name] = (pl(r.group(1)) if r else None, pl(t.group(1)) if t else None)

def spec(pair):
    w, v = pair
    out = np.interp(lf, w, v)
    out[(lf < w[0]) | (lf > w[-1])] = 0.0            # pbrt PiecewiseLinear: 0 outside its range
    return out

R = {k: spec(v[0]) for k, v in mats.items() if v[0] is not None}
T = {k: spec(v[1]) for k, v in mats.items() if v[1] is not None}
green = [k for k in R if re.fullmatch(r"leaf_g\d", k)]
targets = {
    "grass (mean leaf_g0..5, R)": np.mean([R[k] for k in green], 0),
    "grass 2-bounce proxy R*(R+T)": np.mean([R[k] * (R[k] + T[k]) for k in green], 0),
    "dry leaf (leaf_dry0)": R["leaf_dry0"],
    "white paint (pl_paint_white)": R["pl_paint_white"],
    "black plastic (pl_black)": R["pl_black"],
    "soil": R["soil"],
}

def truth(E, refl):
    return np.sum(E * refl * qe_f * lf) * dlf

def pipeline(E, refl, N, mode):
    edges = np.linspace(L0, L1, N + 1)
    c = 0.5 * (edges[:-1] + edges[1:])
    dl = edges[1] - edges[0]
    idx = np.clip(((lf - L0) / dl).astype(int), 0, N - 1)
    if mode == "point":                                  # fixed wavelengths at the centres
        Lb = np.interp(c, lf, E * refl)
    else:                                                # jittered + bucketed (our build): box average
        Lb = np.bincount(idx, E * refl, N) / np.bincount(idx, None, N)
    if mode == "bandQE":                                 # ISET weight = band average of QE*l
        wq = np.bincount(idx, qe_f * lf, N) / np.bincount(idx, None, N)
        return np.sum(Lb * wq) * dl
    return np.sum(qe_iset(c) * Lb * c) * dl

Ns = [61, 41, 31, 21, 16, 11, 8]
out = []
p = out.append
p("## B2: integrated mono signal error vs continuous truth (percent)")
for ename, E in illums.items():
    p(f"\n### illuminant: {ename}")
    for mode, label in [("box", "our build (jittered, bucketed), ISET QE at centre"),
                        ("bandQE", "same, ISET weight = band-averaged QE*lambda"),
                        ("point", "fixed wavelengths at band centres (not our build)")]:
        p(f"\n{label}\n")
        p("| material | " + " | ".join(f"N={n} ({610 / n:.1f} nm)" for n in Ns) + " |")
        p("|---|" + "---|" * len(Ns))
        tr = {k: truth(E, v) for k, v in targets.items()}
        res = {k: [pipeline(E, v, n, mode) for n in Ns] for k, v in targets.items()}
        for k in targets:
            p(f"| {k} | " + " | ".join(f"{100 * (res[k][j] / tr[k] - 1):+.2f}" for j in range(len(Ns))) + " |")
        g = "grass (mean leaf_g0..5, R)"
        for k in ["white paint (pl_paint_white)", "black plastic (pl_black)", "dry leaf (leaf_dry0)"]:
            p(f"| contrast {k.split(' (')[0]}/grass | " + " | ".join(
                f"{100 * ((res[k][j] / res[g][j]) / (tr[k] / tr[g]) - 1):+.2f}" for j in range(len(Ns))) + " |")

# ---- B1: spectral Monte Carlo noise per camera sample (one fixed path, spectrum only) ----
p("\n## B1: relative std of the per-sample spectral estimate of the mono signal (percent)")
p("One shared random offset u, N stratified wavelengths (pbrt SampleUniform), or N stratified samples of")
p("p(l) ~ E(l) QE(l) l (importance). Estimator: mean of f/p. 4000 values of u.\n")
E = illums["sun+sky"]
u = (np.arange(4000) + 0.5) / 4000
pdf_is = E * qe_f * lf
pdf_is = pdf_is / (pdf_is.sum() * dlf)
cdf = np.cumsum(pdf_is) * dlf
cdf /= cdf[-1]
pdf_u = np.full_like(lf, 1 / (L1 - L0))
Nn = [1, 2, 4, 8, 16, 31, 61]
p("| material | sampling | " + " | ".join(f"N={n}" for n in Nn) + " |")
p("|---|---|" + "---|" * len(Nn))
for k in ["grass (mean leaf_g0..5, R)", "grass 2-bounce proxy R*(R+T)", "white paint (pl_paint_white)", "black plastic (pl_black)"]:
    f = E * targets[k] * qe_f * lf
    tv = np.sum(f) * dlf
    for samp in ["uniform", "importance E*QE"]:
        row = []
        for n in Nn:
            uu = (u[:, None] + np.arange(n)[None, :]) / n            # stratified, shared offset
            if samp == "uniform":
                lam = L0 + uu * (L1 - L0)
                pv = 1 / (L1 - L0)
                fv = np.interp(lam, lf, f)
                est = np.mean(fv / pv, 1)
            else:
                lam = np.interp(uu, cdf, lf)
                fv = np.interp(lam, lf, f)
                pv = np.interp(lam, lf, pdf_is)
                est = np.mean(fv / pv, 1)
            row.append(100 * est.std() / tv)
        p(f"| {k} | {samp} | " + " | ".join(f"{x:.2f}" for x in row) + " |")

# ---- B3: wavelength-dependent Gaussian blur: single effective sigma vs per-band mixture ----
p("\n## B3: per-band Gaussian blur (twinRender diffraction term) vs one sigma, edge-spread error")
from math import erf
s0, G, zf = 0.4314652786910996, 0.3125979246945789, 0.6702253326894042   # summary.json
kD = 0.42 * 2.8 / 3.0
c61 = np.arange(400, 1001, 10.0)
for k in ["grass (mean leaf_g0..5, R)", "white paint (pl_paint_white)"]:
    idx = np.clip(((lf - L0) / 10).astype(int), 0, 60)
    Lb = np.bincount(idx, E * targets[k], 61) / np.bincount(idx, None, 61)
    wgt = qe_iset(c61) * Lb * c61
    wgt = wgt / wgt.sum()
    for z in [1.57, 5.0, 9.57]:
        sp = np.hypot(s0, G * abs(1 / z - 1 / zf))
        sb = np.sqrt(np.maximum(sp ** 2 + kD ** 2 * ((c61 / 1000) ** 2 - 0.55 ** 2), 0.01))
        seff = np.sqrt(np.sum(wgt * sb ** 2))
        x = np.linspace(-5, 5, 2001)
        Phi = np.vectorize(lambda t: 0.5 * (1 + erf(t / np.sqrt(2))))
        mix = sum(wgt[b] * Phi(x / sb[b]) for b in range(61))
        one = Phi(x / seff)
        p(f"- {k}, distance {z} m: sigma {sb.min():.3f}-{sb.max():.3f} px, effective {seff:.3f} px; "
          f"max edge-spread difference {100 * np.abs(mix - one).max():.3f}% of the step "
          f"({2.55 * np.abs(mix - one).max() * 100:.2f} DN on a 255 DN step)")

sys.stdout.reconfigure(encoding="utf-8")
print("\n".join(out))
