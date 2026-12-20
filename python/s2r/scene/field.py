"""Write the DBVF 2026-27 Fly-Off course as a PBRT-v4 scene: a grass field with spray-painted
zones and waypoint rings, lit by the sun at the event's place and date.

Source priority (user, 2026-12-06):
  1. RFP v2 (11/09/2026) text, and its Figure 2, which is the same image as the v1 map:
     - zones S, L, D "marked with spray paint on the ground";
     - waypoints A, B, C, H "marked as circles with varying diameters via spray paint",
       A=7 ft, B=5 ft, C=3 ft, H=15 ft;
     - a payload counts if it touches "inside of the drawn circle or on the line of the drawn
       circle", so the waypoints are painted RINGS (a line), not filled discs;
     - A-B-C 10 ft centre to centre; B to zone L 150 ft; L to S 50 ft; L and S 50 ft wide;
       zones ~75 ft tall; GZ 65 ft north of B; H somewhere inside S.
     - "not necessarily shown to scale"; the layout may change before the Fly-Off.
     - Venue: SURVICE ATO, Harford Airport, Churchville MD; April 6-9 2027.
  2. Photos of past competitions: line colour, width and style (COURSE below; see
     field/SOURCES.md).
  3. Inferred where neither says: D's width (from the figure's proportions), the gravel track
     by the flight line, grass state.

Frame: metres, x east, y north, z up, origin at the centre of waypoint B (the figure has north up).

Physics:
  - Ground: spectral reflectances of green turf and dormant/dry grass (vegetation curves: green
    peak ~550 nm, chlorophyll dip at 670 nm, red edge from 700 nm), mixed by multi-scale noise
    (metre-scale patches + cm-scale blade speckle), plus a bump map for blade-scale shading.
  - Paint: simulated spray deposition (s2r.scene.paint). Each stroke (can or wheeled striper)
    deposits paint along its wobbly centreline -> coverage map A(x, y); the fraction of plant
    surface the spray reaches at height z, Q(z), is ray-cast through this seed's turf tiles. Every
    plant/ground material is painted with probability A*Q, so paint coats whatever stands there
    (tall tufts, weeds, flowers) and lower leaves are shadowed by the canopy.
  - Sun position: NOAA solar equations for the venue and the chosen local time.

usage: python -m s2r.scene.field [--local-time "2027-04-07 11:00"] [--spp 256] [--out field_scene]
"""
import argparse
import json
import math
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from PIL import Image

from s2r.paths import INTRINSICS, SCENES
from s2r.scene.paint import PAINT, exposure_profile, q_maps, randomize_paint   # spray paint
from s2r.scene.paint import coverage as paint_coverage, deposit as paint_deposit
from s2r.scene.sward import SWARD, leaf_spectra, randomize_sward, sward_tile   # turf model
from s2r.scene.tilecut import cutter                                           # shorter triangles (render speed)

FT = 0.3048

# ---------------------------------------------------------------------------------------------
# Course (RFP v2 Fig. 2 + text). Zone x-ranges in ft along the course axis, y = +-37.5 ft.
# ---------------------------------------------------------------------------------------------
ZONE_HALF_H_FT = 75 / 2                      # "~75 ft"
D_WIDTH_FT = 84                              # INFERRED: figure draws D 1.68x as wide as L (50 ft)
ZONES = {                                    # name: (x_min_ft, x_max_ft)
    "D": (5 - D_WIDTH_FT, 5),                # east edge just clears ring A (r 3.5 ft) at x=0
    "L": (150, 200),                         # 150 ft from the A-B-C line; 50 ft wide
    "S": (250, 300),                         # 50 ft gap L-S; 50 ft wide
}
WAYPOINTS = {                                # name: (x_ft, y_ft, diameter_ft)
    "A": (0, 10, 7), "B": (0, 0, 5), "C": (0, -10, 3),
    "H": (275, 0, 15),                       # "somewhere inside S": centre of S assumed
}
GZ_FT = (0, 65)                              # judge position (not painted)

# Marking style. No past-event photo shows the marks (field/SOURCES.md), so these follow the RFP
# text + marking-paint practice; colour is unknown (white or fluorescent orange: render both).
# Override with --course-json.
COURSE = {
    "paint_zone": "white",                   # paint name from PAINTS
    "paint_ring": "white",
    "line_width_in": 3.0,                    # inverted turf paint: 2-4 in stripe
    "ring_line_width_in": 3.0,
    "letters": False,                        # waypoint letters painted on the ground?
    "grass_dry_fraction": 0.18,              # April photos 2024-26: green turf, 10-20% tan/thatch
    "gravel_track": True,                    # N-S track by the flight line (Fig. 2)
}

# Spectral reflectances (nm, value). Paint values are for an opaque film; the grass shows
# through where the spray missed (paint probability A*Q). Fluorescent paints exceed 1 near their emission peak in
# total radiance factor; PBRT has no fluorescence, so they are capped at 1.
SPECTRA = {
    "grass_green": [400, .040, 450, .045, 500, .060, 550, .110, 600, .075, 650, .055, 670, .045,
                    700, .110, 720, .280, 750, .430, 800, .480, 830, .490],
    "grass_green_dark": [400, .025, 450, .028, 500, .038, 550, .070, 600, .045, 650, .033, 670, .028,
                         700, .075, 720, .200, 750, .320, 800, .360, 830, .370],
    "grass_dry": [400, .060, 450, .075, 500, .100, 550, .140, 600, .190, 650, .230, 700, .270,
                  750, .310, 800, .340, 830, .350],
    "grass_dry_dark": [400, .040, 450, .050, 500, .066, 550, .092, 600, .125, 650, .150, 700, .178,
                       750, .205, 800, .225, 830, .232],
    "soil": [400, .050, 450, .065, 500, .085, 550, .105, 600, .130, 650, .150, 700, .170, 830, .210],
    "gravel": [400, .120, 450, .140, 500, .160, 550, .175, 600, .190, 650, .200, 700, .210, 830, .230],
}
PAINTS = {
    "white": [400, .55, 420, .75, 450, .82, 500, .85, 600, .86, 700, .86, 830, .86],
    "fluor_orange": [400, .06, 450, .05, 500, .05, 550, .09, 575, .28, 590, .70, 600, .95, 620, 1.0,
                     700, .95, 830, .90],
    "fluor_pink": [400, .45, 450, .35, 500, .16, 550, .15, 580, .35, 600, .70, 620, .92, 700, .95,
                   830, .92],
    "fluor_green": [400, .06, 450, .10, 500, .40, 530, .80, 550, .75, 580, .40, 620, .12, 700, .40,
                    830, .70],
    "fluor_yellow": [400, .06, 450, .07, 500, .35, 530, .85, 560, 1.0, 600, 1.0, 700, .95, 830, .92],
    "red": [400, .05, 450, .05, 500, .05, 550, .06, 580, .12, 600, .40, 650, .62, 700, .68, 830, .75],
    "blue": [400, .30, 450, .38, 480, .33, 520, .15, 560, .07, 600, .05, 650, .05, 700, .12, 830, .50],
}

# NIR tails 830-1000 nm. The B0332 has no IR-cut filter and the OV9281 still has QE 0.27 at 900 nm,
# so with the NIR pbrt build (395-1005 nm) the 700-1000 nm band carries most of the grass signal
# (dbvf_beacon_detect FINDINGS: ~74% for turf). pbrt returns 0 outside a spectrum's range, so every
# spectrum must reach 1005 nm. Vegetation: NIR plateau with the weak 970 nm water band (healthy
# leaves dip ~6%; dry leaves have little water). Soil/gravel rise slowly; paints stay flat-ish
# (TiO2 white and pigment binders are NIR-bright; phthalo blue rises past 700 nm).
NIR_TAIL = {
    "grass_green": [900, .49, 970, .45, 1005, .46],
    "grass_green_dark": [900, .37, 970, .34, 1005, .35],
    "grass_dry": [900, .37, 1005, .38],
    "grass_dry_dark": [900, .245, 1005, .25],
    "soil": [1005, .27],
    "gravel": [1005, .25],
    "white": [900, .86, 1005, .85],
    "fluor_orange": [900, .88, 1005, .86],
    "fluor_pink": [900, .90, 1005, .90],
    "fluor_green": [900, .75, 1005, .75],
    "fluor_yellow": [900, .90, 1005, .90],
    "red": [900, .80, 1005, .80],
    "blue": [900, .55, 1005, .55],
}
for _d in (SPECTRA, PAINTS):
    for _k, _v in _d.items():
        _v += NIR_TAIL[_k]

# Venue: SURVICE ATO, Harford Airport (0W3), Churchville MD.
LAT, LON = 39.567, -76.250
UTC_OFFSET_H = -4                             # EDT in April


def sun_position(local: datetime):
    """NOAA solar position: (elevation_deg, azimuth_deg clockwise from north)."""
    t = local - timedelta(hours=UTC_OFFSET_H)
    jd = (t - datetime(2000, 1, 1, 12)).total_seconds() / 86400 + 2451545.0
    jc = (jd - 2451545.0) / 36525
    l0 = (280.46646 + jc * (36000.76983 + jc * 0.0003032)) % 360
    m = 357.52911 + jc * (35999.05029 - 0.0001537 * jc)
    e = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)
    mr = math.radians(m)
    c = (math.sin(mr) * (1.914602 - jc * (0.004817 + 0.000014 * jc)) + math.sin(2 * mr) * (0.019993 - 0.000101 * jc)
         + math.sin(3 * mr) * 0.000289)
    app = l0 + c - 0.00569 - 0.00478 * math.sin(math.radians(125.04 - 1934.136 * jc))
    eps0 = 23 + (26 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813))) / 60) / 60
    eps = eps0 + 0.00256 * math.cos(math.radians(125.04 - 1934.136 * jc))
    decl = math.asin(math.sin(math.radians(eps)) * math.sin(math.radians(app)))
    y = math.tan(math.radians(eps / 2)) ** 2
    l0r = math.radians(l0)
    eqt = 4 * math.degrees(y * math.sin(2 * l0r) - 2 * e * math.sin(mr) + 4 * e * y * math.sin(mr) * math.cos(2 * l0r)
                           - 0.5 * y * y * math.sin(4 * l0r) - 1.25 * e * e * math.sin(2 * mr))
    minutes = t.hour * 60 + t.minute + t.second / 60
    tst = (minutes + eqt + 4 * LON) % 1440
    ha = math.radians(tst / 4 - 180)
    lat = math.radians(LAT)
    cz = math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(ha)
    zen = math.acos(max(-1, min(1, cz)))
    az = math.degrees(math.atan2(math.sin(ha), math.cos(ha) * math.sin(lat) - math.tan(decl) * math.cos(lat))) + 180
    return 90 - math.degrees(zen), az % 360


def clear_sky_illuminance(el_deg, sky_fraction):
    """Horizontal illuminance (lux), clear sky: direct normal 133.8 klx * exp(-0.21 m) (Kasten air
    mass m), plus diffuse sky as a fraction of the direct horizontal component."""
    el = math.radians(el_deg)
    z = math.pi / 2 - el
    m = 1 / (math.cos(z) + 0.50572 * (96.07995 - math.degrees(z)) ** -1.6364)
    direct_h = 133800 * math.exp(-0.21 * m) * math.sin(el)
    return direct_h * (1 + sky_fraction), direct_h


# ---------------------------------------------------------------------------------------------
# Ground maps; paint maps/exposure (s2r.scene.paint)
# ---------------------------------------------------------------------------------------------
BLADE_TILE_M = 2.0        # grass speckle tile
PAINT_RES = 0.01          # m per paint-map texel (the camera footprint at 30 ft is ~1 cm/px)
Q_ZMAX_M = 0.8            # paint exposure Q(z) map spans 0..0.8 m (tallest mustard ~0.55 m)
Q_BINS = 256              # 3 mm height bins


def periodic_noise(shape, scale_px, rng):
    """Smooth periodic noise (FFT-filtered white noise), zero mean, unit std."""
    f = np.fft.fft2(rng.standard_normal(shape))
    ky = np.fft.fftfreq(shape[0])[:, None]
    kx = np.fft.fftfreq(shape[1])[None, :]
    k2 = (kx * scale_px[1]) ** 2 + (ky * scale_px[0]) ** 2
    n = np.real(np.fft.ifft2(f * np.exp(-k2 * 2 * math.pi ** 2)))
    return (n - n.mean()) / (n.std() + 1e-12)


def save_map(path, v):
    """Save a 0..1 float map for a pbrt float imagemap, sRGB-ENCODED, to be read with the default
    (sRGB) encoding. pbrt's GPU image textures always sRGB-decode (texDesc.sRGB = 1) and ignore
    "encoding", while the CPU honours it: a "linear" map gives different values on the two devices
    (bisected 2026-12-06, scene/lint_tests/mix_bisect). sRGB storage reads back identically on both."""
    v = np.clip(np.asarray(v, np.float64), 0, 1)
    e = np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(v, 1 / 2.4) - 0.055)
    Image.fromarray(np.round(e * 255).astype(np.uint8)).save(path)


def write_ground_maps(tex_dir, size_m, dry_fraction, rng, n=4096, dry_scale_m=6.0):
    """Dry-turf and bare-soil fraction maps over the ground quad (size_m square, ~7 cm texels).
    Dry: patches 1-15 m across with ~0.4 m soft borders, covering ~dry_fraction of the field.
    Soil: sparse bare spots 0.3-1.5 m (~1.5% of the field). Mower lanes (~1.5 m) add a faint
    +-3% modulation of dryness, as seen in the 2022-23 photos."""
    px = size_m / n
    base = 0.7 * periodic_noise((n, n), (dry_scale_m / px,) * 2, rng) + 0.3 * periodic_noise((n, n), (dry_scale_m / 4 / px,) * 2, rng)
    base = (base - base.mean()) / base.std()
    thr = np.quantile(base, 1 - dry_fraction)
    dry = 1 / (1 + np.exp(-(base - thr) / 0.35))
    x = np.arange(n) * px
    dry = np.clip(dry + 0.03 * np.tanh(3 * np.sin(2 * math.pi * x / 3.0))[None, :], 0, 1)
    s = periodic_noise((n, n), (0.5 / px, 0.5 / px), rng)
    soil = 1 / (1 + np.exp(-(s - np.quantile(s, 0.985)) / 0.15))
    save_map(tex_dir / "ground_dry.png", dry)
    # Blade speckle tile (BLADE_TILE_M, periodic): 1 cm and 4 cm structure, values 0..1.
    m = 1024
    bp = BLADE_TILE_M / m
    b = 0.7 * periodic_noise((m, m), (0.004 / bp, 0.004 / bp), rng) + 0.3 * periodic_noise((m, m), (0.02 / bp, 0.02 / bp), rng)
    b = 0.45 + 0.18 * np.tanh(b / b.std())          # light/dark blade fraction 0.27-0.63: shading, not blotches
    save_map(tex_dir / "ground_blade.png", b)
    save_map(tex_dir / "ground_soil.png", soil)
    return dry, soil, px


# ---------------------------------------------------------------------------------------------
# Grass as geometry: instanced tiles of individual blades
# ---------------------------------------------------------------------------------------------
# Leaf optics of turf blades (PROSPECT-like; healthy blade: chlorophyll absorption at 450/670 nm,
# green peak, red edge; senescent blade: no chlorophyll, brighter and yellow-brown). Transmittance
# matters: light through blades is a large part of a canopy's radiance.
LEAF = {
    "leaf_green_a": ([400, .050, 450, .050, 500, .070, 550, .135, 600, .085, 650, .060, 680, .050, 700, .120, 750, .450, 830, .480, 900, .49, 970, .46, 1005, .47],
                     [400, .010, 450, .010, 500, .040, 550, .120, 600, .060, 650, .040, 680, .020, 700, .120, 750, .420, 830, .460, 900, .47, 970, .44, 1005, .45]),
    "leaf_green_b": ([400, .040, 450, .040, 500, .055, 550, .105, 600, .065, 650, .045, 680, .040, 700, .100, 750, .420, 830, .450, 900, .46, 970, .43, 1005, .44],
                     [400, .008, 450, .008, 500, .030, 550, .090, 600, .045, 650, .030, 680, .015, 700, .100, 750, .400, 830, .440, 900, .45, 970, .42, 1005, .43]),
    "leaf_dry": ([400, .100, 450, .130, 500, .170, 550, .220, 600, .300, 650, .350, 700, .400, 830, .450, 900, .48, 1005, .50],
                 [400, .020, 450, .040, 500, .080, 550, .120, 600, .200, 650, .250, 700, .300, 830, .350, 900, .38, 1005, .40]),
}
TILE = 0.25               # m; instanced grass tile
BLADES_PER_M2 = 12000     # mowed cool-season turf: dense, closed canopy
THATCH = 0.05            # dead blades everywhere (always leaf_dry)
GRASS_LEVELS = {"full": 1.0, "sparse": 0.35}   # tile density factor; sparse = bare-soil spots
# Live blades use material "blade" = mix(green, dry) with the amount read from the dry-patch map
# in WORLD space (planar mapping), so dryness varies continuously and tile edges can't show.


def blade_tile(rng, density, lean_sign, n_seg=4, length=(0.055, 0.10), lean_deg=(5, 50), spread_deg=80):
    """Blades on a TILE x TILE patch: mowed to ~3 in, curved, tapered, random lean with a mower
    bias toward +-y. Returns {material: (verts, faces)}."""
    n = int(BLADES_PER_M2 * TILE * TILE * density)
    base = rng.uniform(0, TILE, (n, 2))
    L = rng.uniform(*length, n)                          # blade length (cut at ~3 in)
    w0 = rng.uniform(0.0025, 0.0045, n)                  # blade width at the base
    phi0 = np.radians(rng.uniform(*lean_deg, n))         # lean from vertical at the base
    alpha = math.pi / 2 * lean_sign + rng.normal(0, math.radians(spread_deg), n)   # lean azimuth (mower bias)
    twist = rng.normal(0, math.radians(25), n)           # blade face rotation about its axis
    s = np.linspace(0, 1, n_seg + 1)
    ang = phi0[:, None] * (0.5 + 0.9 * s[None, :])       # bends further over toward the tip
    ds = L[:, None] / n_seg
    dz = np.cos(ang) * ds
    dr = np.sin(ang) * ds
    z = np.concatenate([np.zeros((n, 1)), np.cumsum(dz[:, :-1], 1)], 1)
    r = np.concatenate([np.zeros((n, 1)), np.cumsum(dr[:, :-1], 1)], 1)
    cx = base[:, :1] + r * np.cos(alpha)[:, None]
    cy = base[:, 1:] + r * np.sin(alpha)[:, None]
    half = (w0[:, None] * (1 - 0.55 * s[None, :])) / 2   # tapered; blunt cut tip
    bx = -np.sin(alpha + twist)[:, None]                 # across-blade direction (horizontal)
    by = np.cos(alpha + twist)[:, None]
    verts = np.zeros((n, n_seg + 1, 2, 3))
    verts[:, :, 0, 0], verts[:, :, 0, 1] = cx + bx * half, cy + by * half
    verts[:, :, 1, 0], verts[:, :, 1, 1] = cx - bx * half, cy - by * half
    verts[:, :, :, 2] = z[:, :, None]
    verts = verts.reshape(n, -1, 3)
    k = np.arange(n_seg)
    f1 = np.stack([2 * k, 2 * k + 1, 2 * k + 2], 1)
    f2 = np.stack([2 * k + 1, 2 * k + 3, 2 * k + 2], 1)
    faces_one = np.concatenate([f1, f2])
    u = rng.random(n)
    mat = np.where(u < THATCH, "leaf_dry", "blade")
    out = {}
    nv = verts.shape[1]
    for m in np.unique(mat):
        idx = np.nonzero(mat == m)[0]
        v = verts[idx].reshape(-1, 3)
        f = (faces_one[None, :, :] + (np.arange(len(idx)) * nv)[:, None, None]).reshape(-1, 3)
        out[str(m)] = (v, f)
    return out


# ---- the unpredictable field (user's April photos of the venue type, 2026-12-06): bright turf,
# dense flowering wild-mustard patches, dandelions, tan dormant patches, taller unmown tufts, mower
# lanes. Each is a patch map (probability per tile) and a tile type; --randomize draws the amounts.
FIELD = {
    "grass_dry_fraction": 0.18, "dry_scale_m": 6.0,
    "mustard_fraction": 0.08, "mustard_scale_m": 5.0,     # flowering Brassica patches, 25-50 cm
    "tall_fraction": 0.05, "tall_scale_m": 2.0,           # unmown tufts 12-35 cm
    "dandelion_fraction": 0.10, "dandelion_scale_m": 8.0, # areas where dandelions flower
    "dandelion_density": 0.35,                            # P(a tile in such an area has flowers)
    "noodles": 0,                                         # orange pool noodles lying in the grass
    "sward": dict(SWARD),                                 # turf model state (s2r.scene.sward)
    "paint": dict(PAINT),                                 # spray-paint state (s2r.scene.paint)
}


# Yellow petals (carotenoids: blue-absorbing, bright from 520 nm, NIR-bright, no chlorophyll red edge).
PETAL = ([395, .05, 450, .05, 480, .06, 500, .12, 520, .45, 540, .62, 560, .68, 600, .70, 700, .72,
          800, .74, 900, .74, 1005, .72],
         [395, .01, 450, .01, 500, .04, 520, .15, 560, .22, 700, .25, 900, .30, 1005, .30])


def randomize_field(rng):
    """Domain randomisation of the field's state: the course on the day is unknown."""
    pick = lambda p, lo, hi: float(rng.uniform(lo, hi)) if rng.random() < p else 0.0
    return {
        "grass_dry_fraction": float(rng.uniform(0.05, 0.40)), "dry_scale_m": float(rng.uniform(2, 12)),
        "mustard_fraction": pick(0.7, 0.03, 0.30), "mustard_scale_m": float(rng.uniform(2, 10)),
        "tall_fraction": pick(0.7, 0.02, 0.15), "tall_scale_m": float(rng.uniform(0.8, 4)),
        "dandelion_fraction": pick(0.7, 0.05, 0.50), "dandelion_scale_m": float(rng.uniform(3, 15)),
        "dandelion_density": float(rng.uniform(0.15, 0.7)),
        "noodles": int(rng.choice([0, 0, 1, 2, 3])),
        "sward": randomize_sward(rng),                    # drawn after the weeds: earlier draws keep their values
        "paint": randomize_paint(rng),                    # drawn last
    }


def patch_map(n, px, scale_m, fraction, rng, soft=0.3):
    """Probability map (0..1) of patches ~scale_m across covering ~fraction of the area."""
    if fraction <= 0:
        return np.zeros((n, n), np.float32)
    b = 0.75 * periodic_noise((n, n), (scale_m / px,) * 2, rng) + 0.25 * periodic_noise((n, n), (scale_m / 5 / px,) * 2, rng)
    b = (b - b.mean()) / b.std()
    return (1 / (1 + np.exp(-(b - np.quantile(b, 1 - fraction)) / soft))).astype(np.float32)


def _add(out, mat, v, f):
    if mat in out:
        v0, f0 = out[mat]
        out[mat] = (np.concatenate([v0, v]), np.concatenate([f0, f + len(v0)]))
    else:
        out[mat] = (np.asarray(v, float), np.asarray(f))


def _disc(c, r, normal, nseg=8):
    """Flat polygon (fan) of radius r at c facing `normal`."""
    nrm = normal / np.linalg.norm(normal)
    a = np.cross(nrm, [1.0, 0, 0] if abs(nrm[0]) < 0.9 else [0, 1.0, 0])
    a /= np.linalg.norm(a)
    b = np.cross(nrm, a)
    t = np.linspace(0, 2 * math.pi, nseg, endpoint=False)
    v = np.vstack([c, c + r * (np.cos(t)[:, None] * a + np.sin(t)[:, None] * b)])
    f = np.array([[0, 1 + k, 1 + (k + 1) % nseg] for k in range(nseg)])
    return v, f


def _stem(p0, p1, w):
    """Two crossed quads from p0 to p1 (a thin stem seen from any side)."""
    v, f = [], []
    for d in (np.array([w / 2, 0, 0]), np.array([0, w / 2, 0])):
        k = len(v)
        v += [p0 - d, p0 + d, p1 - d, p1 + d]
        f += [[k, k + 1, k + 2], [k + 1, k + 3, k + 2]]
    return np.array(v), np.array(f)


def _leaf(p, length, width, az, tilt):
    """Flat leaf quad from p, pointing along azimuth az, tilted up by `tilt` rad."""
    d = np.array([math.cos(az) * math.cos(tilt), math.sin(az) * math.cos(tilt), math.sin(tilt)])
    s = np.array([-math.sin(az), math.cos(az), 0]) * width / 2
    v = np.array([p - s, p + s, p + d * length - s * 0.3, p + d * length + s * 0.3])
    return v, np.array([[0, 1, 2], [1, 3, 2]])


def mustard_plants(rng, n):
    """Flowering wild mustard: a 25-50 cm stem, a few lobed leaves, and a raceme of small yellow
    flowers (~1.5 cm) clustered 6-10 cm across at the top: dense yellow from above."""
    out = {}
    for _ in range(n):
        b = np.array([*rng.uniform(0, TILE, 2), 0.0])
        h = rng.uniform(0.25, 0.50)
        top = b + np.array([*rng.normal(0, 0.04, 2), h])
        _add(out, "leaf_green_b", *_stem(b, top, 0.004))
        for _ in range(rng.integers(2, 5)):
            p = b + (top - b) * rng.uniform(0.05, 0.5)
            _add(out, "leaf_green_a", *_leaf(p, rng.uniform(0.06, 0.12), rng.uniform(0.02, 0.04),
                                             rng.uniform(0, 2 * math.pi), rng.uniform(0.1, 0.8)))
        R = rng.uniform(0.03, 0.05)
        for _ in range(rng.integers(12, 25)):
            off = rng.normal(0, 1, 3)
            off /= np.linalg.norm(off)
            off[2] = -abs(off[2]) * 1.5                  # raceme: flowers on top and down the stem
            c = top + off * R * rng.uniform(0.3, 1)
            nrm = np.array([*rng.normal(0, 0.5, 2), 1.0])
            _add(out, "petal", *_disc(c, rng.uniform(0.006, 0.009), nrm, 6))
    return out


def dandelions(rng, n):
    """Dandelion heads: 3-4.5 cm yellow discs on 4-12 cm stalks (mowed turf flowers low)."""
    out = {}
    for _ in range(n):
        b = np.array([*rng.uniform(0, TILE, 2), 0.0])
        top = b + np.array([*rng.normal(0, 0.01, 2), rng.uniform(0.04, 0.12)])
        _add(out, "leaf_green_b", *_stem(b, top, 0.003))
        nrm = np.array([*rng.normal(0, 0.3, 2), 1.0])
        _add(out, "petal", *_disc(top, rng.uniform(0.015, 0.022), nrm, 10))
        for _ in range(rng.integers(3, 7)):                # rosette leaves, flat-ish
            _add(out, "leaf_green_a", *_leaf(b + [0, 0, 0.005], rng.uniform(0.08, 0.15), rng.uniform(0.015, 0.03),
                                             rng.uniform(0, 2 * math.pi), rng.uniform(0.05, 0.3)))
    return out


def tube_mesh(r, length, nseg=16):
    """Closed tube along x, centred at the origin: (verts, faces)."""
    t = np.linspace(0, 2 * math.pi, nseg, endpoint=False)
    ring = np.stack([np.zeros(nseg), r * np.cos(t), r * np.sin(t)], 1)
    v = np.vstack([ring + [-length / 2, 0, 0], ring + [length / 2, 0, 0], [[-length / 2, 0, 0], [length / 2, 0, 0]]])
    k = np.arange(nseg)
    k1 = (k + 1) % nseg
    side = np.concatenate([np.stack([k, k1, nseg + k], 1), np.stack([k1, nseg + k1, nseg + k], 1)])
    caps = np.concatenate([np.stack([np.full(nseg, 2 * nseg), k1, k], 1),
                           np.stack([np.full(nseg, 2 * nseg + 1), nseg + k, nseg + k1], 1)])
    return v, np.concatenate([side, caps])


def tile_geometry(kind, rng, lean, sw):
    """Turf tile from the per-seed sward model (s2r.scene.sward) plus any weeds of this kind."""
    if kind == "tall":       # unmown: long, floppy, no mower bias
        return sward_tile(rng, sw, density=0.8, lane=0, tall=True, thatch=THATCH)
    g = sward_tile(rng, sw, density=GRASS_LEVELS.get(kind, 1.0), lane=lean, thatch=THATCH)
    if kind == "mustard":    # ~120 stems/m^2 in a patch
        extra = mustard_plants(rng, max(1, rng.poisson(120 * TILE * TILE)))
    elif kind == "dandelion":
        extra = dandelions(rng, int(rng.integers(1, 4)))
    else:
        return g
    for m, (v, f) in extra.items():
        _add(g, m, v, f)
    return g


TILE_KINDS = ("full", "sparse", "tall", "mustard", "dandelion")


def grass_instances(out, rng, dry, soil, px, ground_origin, region, exclude_x, weeds, field, cut=None):
    """Write turf tiles (geometry/grass_*.ply) and return pbrt lines: ObjectBegin blocks + one
    ObjectInstance per tile over `region` (x0, x1, y0, y1). Tile type is drawn per tile from the
    soil / mustard / tall / dandelion probability maps. Mower lanes (sward lane_dir/lane_width_m):
    "ns" lanes alternate in x with blades leaning +-y; "ew" rotates tiles 90 deg and alternates in
    y; "none" uses unbiased tiles. Random mirroring breaks up repetition.
    cut (s2r.scene.tilecut.cutter) re-triangulates each mesh as it is written; the returned sample
    tiles (the paint model's) are the uncut ones."""
    sw = field["sward"]
    variants = int(sw["tile_variants"])
    leans = (0,) if sw["lane_dir"] == "none" else (1, -1)
    tag = {1: "p", -1: "m", 0: "n"}
    lines, names, samples = [], [], {}
    for level in TILE_KINDS:
        for lean in leans:
            for v in range(variants):
                nm = f"grass_{level}_{tag[lean]}{v}"
                lines.append(f'ObjectBegin "{nm}"')
                g = tile_geometry(level, rng, lean, sw)
                samples.setdefault(level, g)          # one per kind for the paint exposure Q(z)
                for mat, (vv, ff) in g.items():
                    fn = f"{nm}_{mat}.ply"
                    if cut:
                        vv, ff = cut(level, vv, ff)
                    write_ply(out / "geometry" / fn, vv, np.zeros((len(vv), 2)), ff)
                    # "<mat>_p_<kind>": painted variant with this tile kind's exposure Q(z)
                    lines += [f'  NamedMaterial "{mat}_p_{level}"', f'  Shape "plymesh" "string filename" ["geometry/{fn}"]']
                lines.append("ObjectEnd")
                names.append(nm)
    x0, x1, y0, y1 = region
    gx0, gy0 = ground_origin
    n = dry.shape[0]
    count, kinds = 0, {}
    for x in np.arange(x0, x1, TILE):
        if exclude_x[0] - TILE < x < exclude_x[1]:
            continue
        for y in np.arange(y0, y1, TILE):
            if sw["lane_dir"] == "none":
                lane = 0
            else:
                c = x if sw["lane_dir"] == "ns" else y
                lane = 1 if math.floor(c / sw["lane_width_m"]) % 2 == 0 else -1
            # ground maps are images over the ground quad's uv (row 0 = v = 1 in pbrt's convention)
            i = int(np.clip((1 - (y + TILE / 2 - gy0) / (n * px)) * n, 0, n - 1))
            j = int(np.clip((x + TILE / 2 - gx0) / (n * px) * n, 0, n - 1))
            s = soil[i, j]
            if rng.random() < s:
                level = "sparse"
            elif rng.random() < weeds["mustard"][i, j]:
                level = "mustard"
            elif rng.random() < weeds["tall"][i, j]:
                level = "tall"
            elif rng.random() < weeds["dandelion"][i, j] * field["dandelion_density"]:
                level = "dandelion"
            else:
                level = "full"
            kinds[level] = kinds.get(level, 0) + 1
            # tall tiles have no lean bias, so any lean variant set works for them
            nm = f"grass_{level}_{tag[lane]}{rng.integers(variants)}"
            rot = (f"Translate {TILE / 2:g} {TILE / 2:g} 0 Rotate 90 0 0 1 Translate {-TILE / 2:g} {-TILE / 2:g} 0 "
                   if sw["lane_dir"] == "ew" else "")
            mirror = "Scale -1 1 1 Translate " + f"{-TILE:g} 0 0 " if rng.random() < 0.5 else ""
            lines.append(f'AttributeBegin Translate {x:.3f} {y:.3f} 0 {rot}{mirror}ObjectInstance "{nm}" AttributeEnd')
            count += 1
    return lines, count, kinds, samples


def write_ply(path, verts, uvs, faces):
    """Binary little-endian PLY with x y z u v and triangle faces (pbrt plymesh)."""
    hdr = ("ply\nformat binary_little_endian 1.0\n"
           f"element vertex {len(verts)}\nproperty float x\nproperty float y\nproperty float z\n"
           "property float u\nproperty float v\n"
           f"element face {len(faces)}\nproperty list uchar int vertex_indices\nend_header\n")
    with open(path, "wb") as f:
        f.write(hdr.encode())
        f.write(np.hstack([verts, uvs]).astype("<f4").tobytes())
        fa = np.empty(len(faces), dtype=[("n", "u1"), ("i", "<i4", 3)])
        fa["n"] = 3
        fa["i"] = faces
        f.write(fa.tobytes())


def ring_pts(cx, cy, r, rng, n=None):
    n = n or max(256, int(2 * math.pi * r / 0.01))              # ~1 cm segments
    th = np.linspace(0, 2 * math.pi, n, endpoint=False)
    # A hand-painted circle (string from a centre stake) is round to ~1 in; radius drifts slowly.
    dr = sum(a * np.sin(k * th + rng.uniform(0, 2 * math.pi)) for k, a in ((1, .008), (2, .010), (3, .006), (5, .003)))
    rr = r + dr
    return np.stack([cx + rr * np.cos(th), cy + rr * np.sin(th)], 1)


def line_pts(a, b, step=0.05):
    a, b = np.asarray(a, float), np.asarray(b, float)
    n = max(2, int(np.linalg.norm(b - a) / step) + 1)
    t = np.linspace(0, 1, n)[:, None]
    return a + (b - a) * t


def spd(vals):
    """pbrt (nm, value) list. pbrt returns 0 outside the listed range and the fork's first band
    spans 395-405 nm, so a curve starting at 400 nm is held flat down to 395."""
    vals = list(vals)
    if vals[0] > 395:
        vals = [395, vals[1]] + vals
    return "[" + " ".join(f"{v:g}" for v in vals) + "]"


# ---------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--intrinsics", type=Path,
                    default=INTRINSICS)
    ap.add_argument("--local-time", default="2027-04-07 11:00", help="EDT, during the Fly-Off (Apr 6-9 2027)")
    ap.add_argument("--sky-fraction", type=float, default=0.18, help="diffuse sky / direct horizontal")
    ap.add_argument("--course-json", type=Path, help="overrides for COURSE (marking style)")
    ap.add_argument("--paint", choices=sorted(PAINTS), help="paint for all marks (overrides COURSE)")
    ap.add_argument("--grass", choices=["blades", "flat"], default="blades",
                    help="blades: instanced blade geometry over the course; flat: textured plane only")
    ap.add_argument("--spp", type=int, default=256)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--randomize", action="store_true",
                    help="draw the field state (dry/mustard/tall/dandelion amounts, noodles) from --seed")
    ap.add_argument("--field-json", type=Path, help="overrides for FIELD (field state)")
    ap.add_argument("--out", type=Path, default=SCENES / "field_scene")
    # Render speed (s2r.scene.tilecut). All off by default: the written files are then unchanged.
    ap.add_argument("--blade-slabs", type=int, nargs="+", metavar="N",
                    help="exact cut: every tile triangle is cut across its length into N slabs on its own "
                         "plane (same surface); a second number is used for the tall-tuft tiles (e.g. 3 5)")
    ap.add_argument("--blade-mid", type=int, default=0, metavar="N",
                    help="NOT exact (a model change): blade strips get N sub-segments per segment; other "
                         "tile meshes get the exact cut of --blade-slabs")
    args = ap.parse_args()
    if args.blade_slabs and (len(args.blade_slabs) > 2 or min(args.blade_slabs) < 2):
        ap.error("--blade-slabs takes one or two numbers, each 2 or more")
    if args.blade_mid == 1 or args.blade_mid < 0:
        ap.error("--blade-mid takes 2 or more")

    course = dict(COURSE)
    if args.course_json:
        course.update(json.loads(args.course_json.read_text()))
    if args.paint:
        course["paint_zone"] = course["paint_ring"] = args.paint
    rng = np.random.default_rng(args.seed)
    field = dict(FIELD, grass_dry_fraction=course.get("grass_dry_fraction", FIELD["grass_dry_fraction"]))
    if args.randomize:
        field.update(randomize_field(np.random.default_rng(10_000 + args.seed)))
    if args.field_json:
        field.update(json.loads(args.field_json.read_text()))
    cal = json.loads(args.intrinsics.read_text())
    w, h = cal["image_size"]
    fx, fy = cal["camera_matrix"][0][0], cal["camera_matrix"][1][1]
    fov_short = math.degrees(2 * math.atan((min(w, h) / 2) / (fy if h < w else fx)))

    out = args.out.resolve()
    (out / "geometry").mkdir(parents=True, exist_ok=True)
    (out / "textures").mkdir(exist_ok=True)
    name = out.name

    # ---- paint: spray deposition along every mark (s2r.scene.paint) ----
    # Paint is no longer geometry: every plant/ground material gets a painted variant whose paint
    # probability is A(x, y) (coverage from simulated passes, world-space map) x Q(z) (fraction of
    # surface the spray reaches at height z, ray-cast through the actual tiles). Paint therefore lands
    # on whatever is there - tall tufts, mustard, dandelions, clippings, noodles.
    pp = field["paint"]
    zw = course["line_width_in"] * 0.0254
    rw = course["ring_line_width_in"] * 0.0254
    marks_by_paint = {}                # paint name -> [mark dicts]
    mark_names = []
    for zname, (x0, x1) in ZONES.items():
        X0, X1, Y = x0 * FT, x1 * FT, ZONE_HALF_H_FT * FT
        # each side is its own stroke, run a little past the corner (as a crew would)
        ext = zw * rng.uniform(0.3, 1.5)
        sides = {"S": ((X0 - ext, -Y), (X1 + ext, -Y)), "N": ((X0 - ext, Y), (X1 + ext, Y)),
                 "W": ((X0, -Y - ext), (X0, Y + ext)), "E": ((X1, -Y - ext), (X1, Y + ext))}
        for sname, (a, b) in sides.items():
            marks_by_paint.setdefault(course["paint_zone"], []).append(
                dict(pts=line_pts(a, b), closed=False, width=zw))
            mark_names.append(f"zone_{zname}_{sname}")
    for wname, (x, y, dia) in WAYPOINTS.items():
        marks_by_paint.setdefault(course["paint_ring"], []).append(
            dict(pts=ring_pts(x * FT, y * FT, dia * FT / 2, rng), closed=True, width=rw))
        mark_names.append(f"ring_{wname}")
    allpts = np.vstack([m["pts"] for ms in marks_by_paint.values() for m in ms])
    pb = (allpts[:, 0].min() - 0.5, allpts[:, 0].max() + 0.5, allpts[:, 1].min() - 0.5, allpts[:, 1].max() + 0.5)
    paint_maps = {}
    for pname, ms in marks_by_paint.items():
        T = paint_deposit(ms, pb, PAINT_RES, pp, rng)
        fn = f"paint_{pname}.png"
        save_map(out / "textures" / fn, paint_coverage(T, pp))
        paint_maps[pname] = fn
    if course["letters"]:
        raise SystemExit("letters=True not implemented yet")

    # ---- scene file ----
    lt = datetime.strptime(args.local_time, "%Y-%m-%d %H:%M")
    el, az = sun_position(lt)
    e_total, e_direct = clear_sky_illuminance(el, args.sky_fraction)
    G = 150.0                          # ground half-size, m (course spans ~-25..+92 m in x)
    gx0, gx1, gy0, gy1 = -G + 35, G + 35, -G, G
    dry, soil, px = write_ground_maps(out / "textures", 2 * G, field["grass_dry_fraction"], rng,
                                      dry_scale_m=field["dry_scale_m"])
    nmap = 2048                        # weed maps: ~15 cm cells, finer than a tile is not needed
    weeds = {k: patch_map(nmap, 2 * G / nmap, field[f"{k}_scale_m"], field[f"{k}_fraction"], rng)
             for k in ("mustard", "tall", "dandelion")}
    weeds = {k: np.kron(v, np.ones((2, 2), np.float32)) for k, v in weeds.items()}   # onto the 4096 grid
    n_inst, kinds, glines = 0, {}, []
    region = (-35.0, 95.0, -20.0, 20.0)   # blades over the course area; the textured plane continues beyond
    if args.grass == "blades":
        glines, n_inst, kinds, samples = grass_instances(
            out, rng, dry, soil, px, (gx0, gy0), region,
            exclude_x=(315 * FT, 325 * FT) if course["gravel_track"] else (1e9, 1e9), weeds=weeds, field=field,
            cut=cutter(args.blade_slabs, args.blade_mid))
        # Q(z) per tile kind: spray exposure vs height ray-cast through that kind's tile (a tall
        # tuft's interior at 8 cm is shaded by its own top; open turf at 8 cm is the canopy top).
        qrng = np.random.default_rng(30_000 + args.seed)
        qm, q_info, gsum = {}, {}, 0.0
        for k, g in samples.items():
            q, info = exposure_profile([(1.0, g)], TILE, pp, Q_ZMAX_M, nbins=Q_BINS, rng=qrng)
            for c, v in q_maps(q, pp).items():
                if c != "ground":
                    qm[f"{k}_{c}"] = v
            qm[f"{k}_clip"] = np.ones(Q_BINS) if pp["mowed_after"] else qm[f"{k}_dead"]   # mown painted tips lie on top
            q_info[k] = info
            gsum += kinds.get(k, 0) * info["ground_fraction"]
        del samples
        # thatch/soil under the canopy: the open fraction seen by the spray, averaged over the tiles
        qm["ground"] = np.full(Q_BINS, gsum / max(sum(kinds.values()), 1))
    else:                                  # flat: the textured plane is all there is; paint lands on it
        q_info = dict(flat=True)
        qm = {"ground": np.ones(Q_BINS)}
    zc = (np.arange(Q_BINS) + 0.5) * Q_ZMAX_M / Q_BINS
    for c, v in qm.items():
        save_map(out / "textures" / f"paint_q_{c}.png", np.repeat(np.asarray(v)[None, :], 4, 0))
        q_info[f"q_{c}_at_cm"] = {str(z): round(float(np.interp(z / 100, zc, v)), 3) for z in (0, 4, 8, 12, 20, 40)}
    L = [
        f"# DBVF 2026-27 Fly-Off course (RFP v2 Fig. 2), sun el {el:.1f} az {az:.1f} at {args.local_time} EDT",
        f'Film "gbuffer" "integer xresolution" [{w}] "integer yresolution" [{h}] "string filename" "{name}.exr"',
        'PixelFilter "box" "float xradius" [0.5] "float yradius" [0.5]',
        f'Sampler "halton" "integer pixelsamples" [{args.spp}]',
        'Integrator "path" "integer maxdepth" [5]',
        "Scale -1 1 1 #avoid the 'flipped image' bug..",
        f"LookAt {WAYPOINTS['H'][0] * FT} 0 9.144  {WAYPOINTS['H'][0] * FT} 0 0  0 1 0",
        f'Camera "perspective" "float fov" [{fov_short:.6f}]',
        "WorldBegin",
        "",
        "# --- grass: spectral mix of green and dormant turf, metre-scale patches, cm-scale blades ---",
        # blade-scale light/dark speckle: a tiled 2 m image (GPU mix materials need an image amount)
        f'Texture "blade" "float" "imagemap" "string filename" "textures/ground_blade.png" '
        f'"float uscale" [{2 * G / BLADE_TILE_M:g}] "float vscale" [{2 * G / BLADE_TILE_M:g}] "string wrap" "repeat"',
        "AttributeBegin",
        "Scale 0.0035 0.0035 0.0035",
        'Texture "bladebump0" "float" "wrinkled" "integer octaves" [4] "float roughness" [0.5]',
        "AttributeEnd",
        'Texture "bladebump" "float" "scale" "texture tex" "bladebump0" "float scale" [0.0025]',
        # metre-scale maps over the ground quad's uv, values in [0, 1]
        'Texture "drymap" "float" "imagemap" "string filename" "textures/ground_dry.png"',
        'Texture "soilmap" "float" "imagemap" "string filename" "textures/ground_soil.png"',
        # Nested MIX MATERIALS, not spectrum mix textures: pbrt's spectrum "mix" texture crashes this
        # GPU build (illegal memory access; CPU is fine). A mix material picks one leaf per ray with
        # probability = amount, which averages to the same reflectance.
    ]
    for leaf in ("grass_green", "grass_green_dark", "grass_dry", "grass_dry_dark", "soil"):
        L.append(f'MakeNamedMaterial "{leaf}" "string type" "diffuse" "spectrum reflectance" {spd(SPECTRA[leaf])} '
                 '"texture displacement" "bladebump"')
    L += [
        'MakeNamedMaterial "green" "string type" "mix" "string materials" ["grass_green" "grass_green_dark"] "texture amount" "blade"',
        'MakeNamedMaterial "dry" "string type" "mix" "string materials" ["grass_dry" "grass_dry_dark"] "texture amount" "blade"',
        'MakeNamedMaterial "turf" "string type" "mix" "string materials" ["green" "dry"] "texture amount" "drymap"',
        'MakeNamedMaterial "grass" "string type" "mix" "string materials" ["turf" "soil"] "texture amount" "soilmap"',
        f'MakeNamedMaterial "gravel" "string type" "diffuse" "spectrum reflectance" {spd(SPECTRA["gravel"])} '
        '"texture displacement" "bladebump"',
    ]
    for leaf, (refl, trans) in LEAF.items():
        L.append(f'MakeNamedMaterial "{leaf}" "string type" "diffusetransmission" '
                 f'"spectrum reflectance" {spd(refl)} "spectrum transmittance" {spd(trans)}')
    L += [f'Texture "drymap_world" "float" "imagemap" "string filename" "textures/ground_dry.png" '
          f'"string mapping" "planar" "vector3 v1" [{1 / (2 * G):.8g} 0 0] '
          f'"vector3 v2" [0 {1 / (2 * G):.8g} 0] "float udelta" [{-gx0 / (2 * G):.8g}] "float vdelta" [{-gy0 / (2 * G):.8g}]',
          ]
    # Turf leaves for this seed: PROSPECT-D variants (s2r.scene.sward). Each blade<k> mixes a green
    # variant with a dormant leaf by the world-space dry map (mix MATERIAL, image amount: GPU-safe).
    sw = field["sward"]
    for leaf, (refl, trans) in leaf_spectra(np.random.default_rng(20_000 + args.seed), sw).items():
        L.append(f'MakeNamedMaterial "{leaf}" "string type" "diffusetransmission" '
                 f'"spectrum reflectance" {spd(refl)} "spectrum transmittance" {spd(trans)}')
    for k in range(sw["n_green_variants"]):
        L.append(f'MakeNamedMaterial "blade{k}" "string type" "mix" "string materials" '
                 f'["leaf_g{k}" "leaf_dry{k % 2}"] "texture amount" "drymap_world"')
    L.append(f'MakeNamedMaterial "petal" "string type" "diffusetransmission" '
             f'"spectrum reflectance" {spd(PETAL[0])} "spectrum transmittance" {spd(PETAL[1])}')
    L.append(f'MakeNamedMaterial "noodle" "string type" "diffuse" "spectrum reflectance" {spd(PAINTS["fluor_orange"])}')
    L.append(f'MakeNamedMaterial "thatch" "string type" "diffuse" "spectrum reflectance" '
             f'{spd([400, .04, 500, .06, 600, .09, 700, .12, 830, .16, 900, .19, 1005, .22])}')
    # --- spray paint: every surface M gets M_p = mix(M, M_pin, Q_class(z)), with
    # M_pin = mix(M, paint, A(x, y)) chained over the paint colours. Mix materials pick one material
    # per hit with probability = amount, so P(paint) = A(x, y) * Q(z). Amounts are sRGB-stored image
    # maps (GPU-safe, see save_map); A is planar in world x/y, Q planar in world z.
    L.append("# --- spray paint (s2r.scene.paint): A(x,y) coverage maps x Q(z) exposure ---")
    x0p, x1p, y0p, y1p = pb
    Wm, Hm = x1p - x0p, y1p - y0p
    for pname, fn in sorted(paint_maps.items()):
        L.append(f'MakeNamedMaterial "paint_{pname}" "string type" "diffuse" "spectrum reflectance" {spd(PAINTS[pname])}')
        L.append(f'Texture "paint_{pname}_a" "float" "imagemap" "string filename" "textures/{fn}" "string wrap" "clamp" '
                 f'"string mapping" "planar" "vector3 v1" [{1 / Wm:.8g} 0 0] "vector3 v2" [0 {1 / Hm:.8g} 0] '
                 f'"float udelta" [{-x0p / Wm:.8g}] "float vdelta" [{-y0p / Hm:.8g}]')
    for c in qm:
        L.append(f'Texture "paint_q_{c}" "float" "imagemap" "string filename" "textures/paint_q_{c}.png" '
                 f'"string wrap" "clamp" "string mapping" "planar" "vector3 v1" [0 0 {1 / Q_ZMAX_M:.8g}] '
                 '"vector3 v2" [0 0 0] "float udelta" [0] "float vdelta" [0.5]')
    painted = {"grass": "ground", "thatch": "ground", "leaf_dry0": "dead", "leaf_clip": "clip",
               "leaf_green_a": "live", "leaf_green_b": "live", "petal": "live",
               **{f"blade{k}": "live" for k in range(sw["n_green_variants"])}}
    used = {}                              # material -> tile kinds that use it (from the written objects)
    for ln in glines:
        if ln.startswith('  NamedMaterial "'):
            m = ln.split('"')[1]
            for k in TILE_KINDS:
                if m.endswith(f"_p_{k}"):
                    used.setdefault(m[: -len(f"_p_{k}")], set()).add(k)
    missing = set(used) - set(painted)
    if missing:
        raise SystemExit(f"tile materials without a painted variant: {sorted(missing)}")
    for base, cls in painted.items():
        if cls != "ground" and base not in used:
            continue
        cur = base
        for pname in sorted(paint_maps):
            L.append(f'MakeNamedMaterial "{base}_pin_{pname}" "string type" "mix" "string materials" '
                     f'["{cur}" "paint_{pname}"] "texture amount" "paint_{pname}_a"')
            cur = f"{base}_pin_{pname}"
        targets = ([(f"{base}_p", "ground")] if cls == "ground" else
                   [(f"{base}_p_{k}", f"{k}_{cls}") for k in sorted(used[base])])
        for nm, qname in targets:
            L.append(f'MakeNamedMaterial "{nm}" "string type" "mix" "string materials" ["{base}" "{cur}"] '
                     f'"texture amount" "paint_q_{qname}"')
    L += ["", "AttributeBegin", "#ObjName ground", '\tNamedMaterial "grass_p"',
          f'\tShape "bilinearmesh" "point3 P" [{gx0} {gy0} 0  {gx1} {gy0} 0  {gx0} {gy1} 0  {gx1} {gy1} 0] '
          '"point2 uv" [0 0 1 0 0 1 1 1]', "AttributeEnd"]
    if course["gravel_track"]:
        x0, x1 = 315 * FT, 325 * FT     # INFERRED: track ~15-25 ft east of S (Fig. 2 flight line)
        L += ["AttributeBegin", "#ObjName gravel_track", '\tNamedMaterial "gravel"',
              f'\tShape "bilinearmesh" "point3 P" [{x0} {gy0} 0.001  {x1} {gy0} 0.001  {x0} {gy1} 0.001  {x1} {gy1} 0.001]',
              "AttributeEnd"]
    if args.grass == "blades":
        x0, x1, y0, y1 = region
        L += ["", "# --- grass blades: instanced tiles; thatch/soil underneath ---",
              "AttributeBegin", '	NamedMaterial "thatch_p"',
              f'	Shape "bilinearmesh" "point3 P" [{x0} {y0} 0.0005  {x1} {y0} 0.0005  {x0} {y1} 0.0005  {x1} {y1} 0.0005]',
              "AttributeEnd", *glines]
    # Pool noodles (photo: a faded orange noodle half-buried in the turf): 1.5 m foam tubes, 6.5 cm
    # across, lying anywhere on the course - an orange distractor next to orange paint.
    noodles = []
    for k in range(field["noodles"]):
        nx, ny = rng.uniform(-10, 92), rng.uniform(-12, 12)
        if k == 0 and rng.random() < 0.5:          # sometimes right by a ring
            wp = WAYPOINTS[rng.choice(list(WAYPOINTS))]
            nx, ny = wp[0] * FT + rng.uniform(-3, 3), wp[1] * FT + rng.uniform(-3, 3)
        yaw = rng.uniform(0, 360)
        noodles.append(dict(x=float(nx), y=float(ny), yaw_deg=float(yaw)))
        # Triangle mesh, not pbrt's cylinder/disk shapes: those are unverified on this GPU build
        # (s2r.render.lint allowlist); plymesh is proven.
        v, f = tube_mesh(0.0325, 1.5)
        c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        v = v @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) + [nx, ny, 0.045]   # 0.045: ~1/3 buried
        fn = f"noodle_{k}.ply"
        write_ply(out / "geometry" / fn, v, np.zeros((len(v), 2)), f)
        L += ["AttributeBegin", f"#ObjName noodle_{k}", '\tNamedMaterial "noodle"',
              f'\tShape "plymesh" "string filename" ["geometry/{fn}"]', "AttributeEnd"]
    L.append("")
    # The world goes in an Include: ISET3d's piRead parses MakeNamedMaterial lines even with the
    # 'Copy' exporter and mangles mix materials' string arrays; an included file is copied verbatim.
    wb = L.index("WorldBegin")
    (out / "field_world.pbrt").write_text("\n".join(L[wb + 1:]))
    (out / f"{name}.pbrt").write_text("\n".join(L[:wb + 1] + ['Include "field_world.pbrt"', ""]))

    # White reference: same lights, a reflectance-1 plane -> absolute luminance scale (E/pi).
    ref = out.parent / f"{name}_whiteref"
    ref.mkdir(exist_ok=True)
    (ref / f"{ref.name}.pbrt").write_text("\n".join([
        "# white Lambertian reference plane for the illuminance calibration",
        f'Film "gbuffer" "integer xresolution" [64] "integer yresolution" [40] "string filename" "{ref.name}.exr"',
        'Sampler "halton" "integer pixelsamples" [64]', 'Integrator "path" "integer maxdepth" [5]',
        "Scale -1 1 1", "LookAt 0 0 9.144  0 0 0  0 1 0", f'Camera "perspective" "float fov" [{fov_short:.6f}]',
        "WorldBegin", 'MakeNamedMaterial "white" "string type" "diffuse" "spectrum reflectance" [395 1 1005 1]',
        "AttributeBegin", '\tNamedMaterial "white"',
        '\tShape "bilinearmesh" "point3 P" [-500 -500 0  500 -500 0  -500 500 0  500 500 0]', "AttributeEnd", ""]))

    meta = dict(
        course=course, zones_ft=ZONES, zone_half_height_ft=ZONE_HALF_H_FT, waypoints_ft=WAYPOINTS, gz_ft=GZ_FT,
        frame="metres; x east, y north, z up; origin = centre of waypoint B",
        local_time_edt=args.local_time, site_latlon=[LAT, LON], sun_elevation_deg=el, sun_azimuth_deg=az,
        sky_fraction=args.sky_fraction, illuminance_lux=e_total, direct_horizontal_lux=e_direct,
        field=field, tile_kinds=kinds if args.grass == "blades" else {}, noodles=noodles,
        grass=args.grass, marks=mark_names, paint_maps=dict(paint_maps, box_m=list(pb), res_m=PAINT_RES),
        paint_exposure=q_info, fov_short_deg=fov_short, resolution=[w, h], spp=args.spp, seed=args.seed,
        white_reference=f"../{ref.name}/{ref.name}.pbrt")   # relative to this scene folder
    if args.blade_slabs or args.blade_mid:                 # (absent when off: the file is then unchanged)
        meta["tile_cut"] = dict(blade_slabs=args.blade_slabs, blade_mid=args.blade_mid)
    (out / "scene_meta.json").write_text(json.dumps(meta, indent=2))
    print(f"wrote {out / (name + '.pbrt')}: {len(mark_names)} painted marks; sun el {el:.1f} deg az {az:.1f} deg; "
          f"E = {e_total / 1000:.0f} klx; grass {args.grass} ({n_inst} tiles)")
    print("field:", json.dumps(field))
    print("tiles:", kinds if args.grass == "blades" else "-")


if __name__ == "__main__":
    main()
