"""Turf sward model for the field scene: randomised per seed, physically based leaf optics.

Replaces the fixed 5.5-10 cm "trimmed hair" blades (user feedback 2026-12-06) with a mown sward:
- tillered shoots (2-3 leaves from one base), optionally clumped (bunch-type tall fescue);
- a species mix with each species' leaf width;
- leaf length from mowing height plus growth since mowing;
- droop that grows toward the tip, some blades folded over, blunt mown tips vs pointed new leaves;
- mower lanes N-S / E-W / none, with randomised width and lean contrast;
- fresh clippings lying on the canopy;
- leaf spectra from PROSPECT-D (prosail package): chlorophyll, carotenoids, water, dry matter and
  brown pigments drawn per seed. Spectra run 395-1005 nm (the B0332 has no IR-cut filter).

Sources (scene/field/SOURCES.md, "Turf"):
- Mowing heights 1.5-4 in by species: Univ. Kentucky AGR-209; Purdue Turf 101. One-third rule.
- Blade widths: Kentucky bluegrass 2-4 mm, perennial ryegrass 2-5 mm (NC State TurfFiles);
  tall fescue is "coarse-textured, bunch-type" (Purdue) -> 4-8 mm assumed.
- Spring growth: ~0.2 in/day (Purdue mowing table) ~ 0.5 cm/day; 1.5 in/week (Nebraska via STMA).
- Density: seeding targets 7-14 plants/in^2 = 11-22k /m^2 (UMass); mature turf tillers further.
- Leaf optics: PROSPECT-D (Feret et al. 2017), via prosail 2.0.5 (J. Gomez-Dans).
"""
import math

import numpy as np

TILE = 0.25  # m; must match write_field_scene.TILE

SPECIES = {  # leaf width at the base (m); tip shape of uncut leaves
    "kbg": dict(width=(0.002, 0.004)),   # Kentucky bluegrass (boat-shaped tip)
    "prg": dict(width=(0.002, 0.005)),   # perennial ryegrass
    "tf": dict(width=(0.004, 0.008)),    # turf-type tall fescue (coarse; assumed range)
}

SWARD = {  # defaults = a cool-season sports/park sward mown a few days ago
    "mow_height_m": 0.064,          # 2.5 in
    "days_since_mow": 3.0,
    "growth_m_per_day": 0.005,
    "shoots_per_m2": 9000,          # x leaves_per_shoot ~ 22k leaves/m^2
    "leaves_per_shoot": 2.5,
    "species": {"kbg": 0.6, "prg": 0.3, "tf": 0.1},
    "clump": 0.3,                   # 0 = uniform, 1 = strongly clumped (bunch type)
    "lean_deg": [8.0, 50.0],        # base lean from vertical
    "droop": 0.8,                   # extra bend toward the tip (rad at the tip, scaled per blade)
    "folded_fraction": 0.08,        # blades lying over
    "lane_dir": "ns",               # mower lanes: "ns", "ew", "none"
    "lane_width_m": 1.5,
    "lane_spread_deg": 70.0,        # lean azimuth spread around the lane direction (low = strong stripes)
    "cab_mean": 42.0, "cab_sd": 8.0,          # chlorophyll a+b, ug/cm^2
    "cw_mean": 0.013,                         # water, g/cm^2 (= cm)
    "n_green_variants": 6,
    "clippings_per_m2": 600.0,      # fresh mown pieces on top (decays with days since mowing)
    "tile_variants": 5,
}


def randomize_sward(rng):
    """Everything that varies on the day; recorded in scene_meta.json."""
    sp = rng.dirichlet([2.0, 1.5, 0.8])
    days = float(rng.uniform(0, 10))
    return {
        "mow_height_m": float(rng.uniform(0.038, 0.10)),      # 1.5-4 in
        "days_since_mow": days,
        "growth_m_per_day": float(rng.uniform(0.003, 0.010)),
        "shoots_per_m2": float(rng.uniform(6000, 12000)),
        "leaves_per_shoot": float(rng.uniform(2.0, 3.0)),
        "species": {"kbg": float(sp[0]), "prg": float(sp[1]), "tf": float(sp[2])},
        "clump": float(rng.uniform(0, 0.8)),
        "lean_deg": [float(rng.uniform(3, 15)), float(rng.uniform(35, 70))],
        "droop": float(rng.uniform(0.3, 1.4)),
        "folded_fraction": float(rng.uniform(0.02, 0.18)),
        "lane_dir": str(rng.choice(["ns", "ew", "none"], p=[0.4, 0.4, 0.2])),
        "lane_width_m": float(rng.uniform(0.5, 2.5)),          # push mower .. wide reel/rotary deck
        "lane_spread_deg": float(rng.uniform(40, 110)),
        "cab_mean": float(rng.uniform(28, 55)), "cab_sd": float(rng.uniform(4, 12)),
        "cw_mean": float(rng.uniform(0.009, 0.017)),
        "n_green_variants": 6,
        # fresh clippings wither and settle in a few days
        "clippings_per_m2": float(rng.uniform(0, 1500) * math.exp(-days / 2.5)),
        "tile_variants": 5,
    }


# ---------------------------------------------------------------------------------------------
# Leaf optics (PROSPECT-D)
# ---------------------------------------------------------------------------------------------
_WL = list(range(400, 1001, 10))


def _prospect(n, cab, car, cbrown, cw, cm):
    import prosail                                       # imported lazily: numba JIT takes a moment
    w, r, t = prosail.run_prospect(n, cab, car, cbrown, cw, cm, ant=0.0, prospect_version="D")
    idx = [int(l - 400) for l in _WL]
    rv, tv = [float(r[i]) for i in idx], [float(t[i]) for i in idx]
    # pbrt list: 395 held flat (fork's first band spans 395-405), 1005 = value at 1000
    R = [395, rv[0]] + [x for l, v in zip(_WL, rv) for x in (l, round(v, 4))] + [1005, rv[-1]]
    T = [395, tv[0]] + [x for l, v in zip(_WL, tv) for x in (l, round(v, 4))] + [1005, tv[-1]]
    return R, T


def leaf_spectra(rng, sward):
    """{name: (reflectance, transmittance)} pbrt lists: green variants, dormant (tan) leaves and
    clippings, drawn around the seed's mean chlorophyll and water."""
    out = {}
    for k in range(sward["n_green_variants"]):
        cab = float(np.clip(rng.normal(sward["cab_mean"], sward["cab_sd"]), 12, 80))
        cw = float(np.clip(rng.normal(sward["cw_mean"], 0.002), 0.005, 0.025))
        out[f"leaf_g{k}"] = _prospect(rng.uniform(1.3, 1.8), cab, cab / rng.uniform(4, 5.5),
                                      rng.uniform(0, 0.05), cw, rng.uniform(0.004, 0.007))
    for k in range(2):  # dormant / senescent: chlorophyll gone, brown pigments, little water
        out[f"leaf_dry{k}"] = _prospect(rng.uniform(1.8, 2.3), rng.uniform(0.5, 4), rng.uniform(2, 5),
                                        rng.uniform(0.5, 1.2), rng.uniform(0.001, 0.003), rng.uniform(0.005, 0.008))
    cab = sward["cab_mean"] * 0.85
    out["leaf_clip"] = _prospect(1.6, cab, cab / 4.5, 0.15, sward["cw_mean"] * 0.4, 0.006)   # wilting
    return out


# ---------------------------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------------------------
def _strips(base, L, w0, phi0, bend, alpha, tip_w, n_seg, rng):
    """Blades as bent, tapered strips: verts (n, 2(n_seg+1), 3) and faces for one blade."""
    n = len(L)
    s = np.linspace(0, 1, n_seg + 1)
    ang = np.minimum(phi0[:, None] + bend[:, None] * s[None, :] ** 1.6, math.radians(100))
    ds = L[:, None] / n_seg
    dz, dr = np.cos(ang) * ds, np.sin(ang) * ds
    z = np.concatenate([np.zeros((n, 1)), np.cumsum(dz[:, :-1], 1)], 1)
    r = np.concatenate([np.zeros((n, 1)), np.cumsum(dr[:, :-1], 1)], 1)
    z = np.maximum(z, 0.002)                              # folded tips rest on the thatch
    cx = base[:, :1] + r * np.cos(alpha)[:, None]
    cy = base[:, 1:] + r * np.sin(alpha)[:, None]
    taper = 1 - (1 - tip_w[:, None]) * s[None, :] ** 1.5
    half = w0[:, None] * taper / 2
    twist = rng.normal(0, math.radians(25), n)[:, None] * s[None, :]
    bx, by = -np.sin(alpha[:, None] + twist), np.cos(alpha[:, None] + twist)
    v = np.zeros((n, n_seg + 1, 2, 3))
    v[:, :, 0, 0], v[:, :, 0, 1] = cx + bx * half, cy + by * half
    v[:, :, 1, 0], v[:, :, 1, 1] = cx - bx * half, cy - by * half
    v[:, :, :, 2] = z[:, :, None]
    k = np.arange(n_seg)
    f = np.concatenate([np.stack([2 * k, 2 * k + 1, 2 * k + 2], 1), np.stack([2 * k + 1, 2 * k + 3, 2 * k + 2], 1)])
    return v.reshape(n, -1, 3), f


def _pack(out, mats, verts, faces_one):
    nv = verts.shape[1]
    for m in np.unique(mats):
        idx = np.nonzero(mats == m)[0]
        v = verts[idx].reshape(-1, 3)
        f = (faces_one[None] + (np.arange(len(idx)) * nv)[:, None, None]).reshape(-1, 3)
        if m in out:
            v0, f0 = out[m]
            out[m] = (np.concatenate([v0, v]), np.concatenate([f0, f + len(v0)]))
        else:
            out[str(m)] = (v, f)


def sward_tile(rng, sw, density=1.0, lane=1, tall=False, thatch=0.05, n_seg=6):
    """One TILE x TILE patch of turf. lane: +1/-1 lean bias toward +-y, 0 = no mower bias.
    Returns {material: (verts, faces)}; materials blade<k> (green mixed with dry by the world dry
    map), leaf_dry0 (dead blades) and leaf_clip (clippings)."""
    area = TILE * TILE
    n_shoot = rng.poisson(sw["shoots_per_m2"] * area * density * (0.6 if tall else 1.0))
    # shoot bases: clumped (Neyman-Scott) blend with uniform
    n_cl = int(round(n_shoot * sw["clump"]))
    centres = rng.uniform(0, TILE, (max(1, n_cl // 6), 2))
    clumped = centres[rng.integers(len(centres), size=n_cl)] + rng.normal(0, 0.012, (n_cl, 2))
    bases = np.mod(np.vstack([clumped, rng.uniform(0, TILE, (n_shoot - n_cl, 2))]), TILE)
    per = rng.poisson(sw["leaves_per_shoot"] - 1, len(bases)) + 1
    base = np.repeat(bases, per, 0) + rng.normal(0, 0.0015, (per.sum(), 2))
    n = len(base)
    names = list(sw["species"])
    sp = rng.choice(len(names), n, p=np.array([sw["species"][k] for k in names]) / sum(sw["species"].values()))
    wlo = np.array([SPECIES[names[i]]["width"][0] for i in sp])
    whi = np.array([SPECIES[names[i]]["width"][1] for i in sp])
    w0 = rng.uniform(wlo, whi)
    if tall:   # unmown: long floppy leaves and seed-head-free tufts, little mower bias
        h_c = rng.uniform(0.12, 0.35)
        L = h_c * rng.uniform(0.6, 1.3, n)
        cut = np.zeros(n, bool)
        lane = 0
    else:
        h_c = sw["mow_height_m"] + sw["growth_m_per_day"] * sw["days_since_mow"]
        new = rng.random(n) < min(0.6, 0.08 * sw["days_since_mow"])   # leaves emerged since mowing
        L = np.where(new, h_c * rng.uniform(0.3, 1.0, n), h_c * rng.uniform(0.85, 1.25, n))
        cut = ~new
    phi0 = np.radians(rng.uniform(*sw["lean_deg"], n))
    bend = sw["droop"] * rng.uniform(0.3, 1.2, n) * (1.6 if tall else 1.0)
    fold = rng.random(n) < sw["folded_fraction"] * (2 if tall else 1)
    phi0[fold] = np.radians(rng.uniform(55, 80, fold.sum()))
    bend[fold] = rng.uniform(0.4, 1.0, fold.sum())
    L = L / np.maximum(np.cos(np.minimum(phi0 + 0.4 * bend, 1.2)), 0.45)   # length along the bent leaf
    shoot_az = rng.uniform(0, 2 * math.pi, len(bases))
    if lane:
        shoot_az = math.pi / 2 * lane + rng.normal(0, math.radians(sw["lane_spread_deg"]), len(bases))
    # leaves of a shoot fan out in two ranks around the shoot azimuth
    alpha = np.repeat(shoot_az, per) + rng.choice([0, math.pi], n) * (rng.random(n) < 0.35) + rng.normal(0, 0.5, n)
    tip_w = np.where(cut, rng.uniform(0.55, 0.8, n), 0.04)
    verts, f1 = _strips(base, L, w0, phi0, bend, alpha, tip_w, n_seg + (2 if tall else 0), rng)
    mats = np.array([f"blade{k}" for k in rng.integers(sw["n_green_variants"], size=n)], dtype=object)
    mats[rng.random(n) < thatch] = "leaf_dry0"
    out = {}
    _pack(out, mats, verts, f1)
    # clippings: 1-4 cm pieces resting on the canopy top, mostly flat
    nc = rng.poisson(sw["clippings_per_m2"] * area * density) if not tall else 0
    if nc:
        cb = rng.uniform(0, TILE, (nc, 2))
        cl = rng.uniform(0.01, 0.04, nc)
        cw = rng.uniform(0.002, 0.005, nc)
        cz = h_c * rng.uniform(0.5, 1.0, nc)
        ca = rng.uniform(0, 2 * math.pi, nc)
        cv, cf = _strips(cb, cl, cw, np.radians(rng.uniform(70, 88, nc)), np.zeros(nc), ca,
                         np.full(nc, 0.9), 1, rng)
        cv[:, :, 2] += cz[:, None] - 0.002
        _pack(out, np.full(nc, "leaf_clip", dtype=object), cv, cf)
    return out


def tile_tris(g):
    return sum(len(f) for _, f in g.values())
