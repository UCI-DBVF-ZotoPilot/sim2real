"""Compare scene/sunSkySpectra.m's sun and sky shapes with ASTM G173-03 (SMARTS 2.9.2, AM1.5).

    .venv/Scripts/python.exe scene/field/compare_sun_g173.py

G173 direct-normal = the sun; (global tilt - direct * cos 37 deg) approximates the diffuse sky on
the 37 deg tilted receiver (a shape check only). Both are box-averaged into the twin's 10 nm bands
(395-1005 nm), normalised at 550 nm. What matters for the B0332 (no IR-cut) is the QE-weighted
NIR / visible signal: integral(S QE) over 700-1000 nm / over 400-700 nm.
Data: assets/spectra/astm_g173/ASTMG173.csv (pvlib-python's copy of the ASTM table).
"""
import math
from pathlib import Path

import numpy as np

here = Path(__file__).resolve().parent
d = np.genfromtxt(here.parents[1] / "assets" / "spectra" / "astm_g173" / "ASTMG173.csv", delimiter=",", skip_header=2)
wl, glob, direct = d[:, 0], d[:, 2], d[:, 3]
diffuse = np.clip(glob - direct * math.cos(math.radians(37)), 0, None)

centres = np.arange(400, 1001, 10)


def bands(v):
    return np.array([v[(wl >= c - 5) & (wl < c + 5)].mean() for c in centres])


# sunSkySpectra.m, reproduced
w = np.arange(395, 1006, 5.0)
sw = [400, 450, 500, 550, 600, 650, 700, 750, 760, 770, 800, 850, 890, 900, 920, 940, 960, 980, 1000]
sv = [1.10, 1.45, 1.50, 1.50, 1.48, 1.42, 1.30, 1.18, 0.95, 1.15, 1.08, 0.98, 0.85, 0.70, 0.45, 0.35, 0.50, 0.65, 0.68]
sun = np.interp(w, sw, sv)
x = w / 550
sky = sun * (0.6 * x ** -4 + 0.4 * x ** -1.3)
twin_sun = np.interp(centres, w, sun)       # pbrt samples the piecewise-linear spectrum
twin_sky = np.interp(centres, w, sky)

# ov9281Sensor.m QE (APPROXIMATE)
qe = np.interp(centres, [400, 500, 600, 700, 800, 850, 900, 940, 1000],
               [0.35, 0.55, 0.58, 0.52, 0.42, 0.36, 0.27, 0.18, 0.08])
# a green-grass-like reflectance (write_field_scene SPECTRA grass_green, extended flat past 830)
grass = np.interp(centres, [400, 450, 500, 550, 600, 650, 670, 700, 720, 750, 800, 830, 1000],
                  [.040, .045, .060, .110, .075, .055, .045, .110, .280, .430, .480, .490, .49])


def norm(v):
    return v / v[centres == 550][0]


def nir_ratio(s, refl=1.0):
    sig = s * qe * refl
    return sig[centres > 700].sum() / sig[centres <= 700].sum()


g_sun, g_sky = norm(bands(direct)), norm(bands(diffuse))
t_sun, t_sky = norm(twin_sun), norm(twin_sky)
print("band  G173-sun  twin-sun  ratio | G173-sky  twin-sky  ratio")
for c in (400, 450, 500, 600, 700, 760, 800, 850, 900, 940, 970, 1000):
    i = np.where(centres == c)[0][0]
    print(f"{c:4d}  {g_sun[i]:8.3f}  {t_sun[i]:8.3f}  {t_sun[i] / g_sun[i]:5.2f} | "
          f"{g_sky[i]:8.3f}  {t_sky[i]:8.3f}  {t_sky[i] / g_sky[i]:5.2f}")
for name, refl in (("white (R=1)", 1.0), ("grass", grass)):
    print(f"QE-weighted NIR/visible signal, {name}: sun G173 {nir_ratio(g_sun, refl):.3f} vs twin "
          f"{nir_ratio(t_sun, refl):.3f} ({nir_ratio(t_sun, refl) / nir_ratio(g_sun, refl) - 1:+.1%}); "
          f"sky G173 {nir_ratio(g_sky, refl):.3f} vs twin {nir_ratio(t_sky, refl):.3f}")
rms = np.sqrt(np.mean((t_sun / g_sun - 1) ** 2))
print(f"sun shape RMS deviation over 400-1000 nm: {rms:.1%}")
