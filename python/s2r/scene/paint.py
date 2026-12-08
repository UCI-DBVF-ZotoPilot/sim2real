"""Spray-paint marks on turf: deposition from simulated spray passes, canopy exposure, ageing.

Paint probability for any surface hit at world (x, y, z) is   A(x, y) * Q(z)
- A(x, y): coverage from the deposited coat thickness T of simulated passes along each mark's
  centreline: A = (1 - exp(-coat_k * T)) * (1 - fade). A thin coat is partly see-through over green
  (pbrt mixes paint and leaf per ray with probability A: a linear blend, no multiple scattering).
- Q(z): fraction of plant surface at height z that the spray reaches, ray-cast (trimesh + Embree)
  through the actual turf/weed tiles with the nozzle's cone. Tall weeds above the canopy get paint
  on top; leaves deep in the canopy and the thatch only through gaps.
Both are image textures on mix MATERIALS (GPU-safe; sRGB-stored, see s2r.render.lint).

Known approximations (stated in scene/field/SOURCES.md):
- Q depends on absolute height only, not on whether a face points up or down, and is a field-wide
  profile (the same at every x, y).
- Ageing: leaves are pushed up from the crown, so painted tips stay on top; leaves that emerged
  after painting are unpainted (geometry split in s2r.scene.sward); mowing after painting keeps only
  mow_residual of the exposure and leaves painted clippings.
- Fluorescence is not modelled (pbrt has none); see PAINTS in s2r.scene.field.

Sources: scene/field/SOURCES.md "Spray paint".
"""
import math

import numpy as np
from scipy import ndimage

PAINT = {  # defaults: hand-held inverted cans along a string line, painted the day before
    "method": "can",                # "can" (inverted aerosol, Gaussian fan) or "striper" (wheeled, shielded)
    "passes": 1,
    "width_scale": 1.0,             # actual / nominal line width
    "wobble_amp_m": 0.012,          # lateral hand wobble (can); striper is steadier
    "wobble_wl_m": 1.5,
    "speed_cv": 0.25,               # walking-speed variation -> thickness variation along the line
    "gaps_per_m": 0.04,             # sputter / can shake gaps
    "drips_per_m": 0.3,
    "overspray": 0.08,              # fraction of paint in a wide, faint halo
    "overspray_sigma_m": 0.05,
    "edge_sigma_m": 0.005,          # striper edge softness
    "dwell": 0.5,                   # extra coat at the start/end of each stroke (blob), in coats
    "ring_overlap_m": 0.15,         # re-stroke where a ring closes
    "coat_k": 2.3,                  # coverage = 1 - exp(-k T): one nominal coat -> 90%
    "fade": 0.05,
    "age_days": 1.0,                # days since painting
    "mowed_after": False,
    "mow_residual": 0.25,
    "nozzle_cone_deg": 15.0,        # half-angle of the spray reaching the turf
}


def randomize_paint(rng):
    method = str(rng.choice(["can", "striper"], p=[0.6, 0.4]))
    can = method == "can"
    age = float(rng.uniform(0, 4))
    return {
        "method": method,
        "passes": int(rng.choice([1, 1, 2])),
        "width_scale": float(rng.uniform(0.8, 1.5) if can else rng.uniform(0.9, 1.2)),
        "wobble_amp_m": float(rng.uniform(0.005, 0.03) if can else rng.uniform(0.0, 0.008)),
        "wobble_wl_m": float(rng.uniform(0.6, 3.0)),
        "speed_cv": float(rng.uniform(0.1, 0.4) if can else rng.uniform(0.05, 0.15)),
        "gaps_per_m": float(rng.uniform(0, 0.15)),
        "drips_per_m": float(rng.uniform(0, 1.0) if can else rng.uniform(0, 0.2)),
        "overspray": float(rng.uniform(0.03, 0.2) if can else rng.uniform(0.01, 0.06)),
        "overspray_sigma_m": float(rng.uniform(0.03, 0.10)),
        "edge_sigma_m": float(rng.uniform(0.003, 0.01)),
        "dwell": float(rng.uniform(0.2, 1.0) if can else rng.uniform(0.0, 0.3)),
        "ring_overlap_m": float(rng.uniform(0.0, 0.4)),
        "coat_k": float(rng.uniform(1.5, 3.5)),
        "fade": float(np.clip(0.03 * age + rng.uniform(0, 0.1), 0, 0.4)),
        "age_days": age,
        "mowed_after": bool(rng.random() < 0.15),
        "mow_residual": float(rng.uniform(0.1, 0.35)),
        "nozzle_cone_deg": float(rng.uniform(10, 25) if can else rng.uniform(15, 30)),
    }


def fresh_fraction(p):
    """Leaves emerged since painting (unpainted). Same emergence law as s2r.scene.sward since mowing."""
    return min(0.6, 0.08 * p["age_days"])


def _smooth_noise(s, wl, rng, n=4):
    """Sum of a few random-phase sines along arc length s, unit RMS."""
    out = np.zeros_like(s)
    for _ in range(n):
        k = 2 * math.pi / (wl * rng.uniform(0.5, 2.0))
        out += math.sqrt(2 / n) * np.sin(k * s + rng.uniform(0, 2 * math.pi))
    return out


def deposit(marks, box, res, p, rng):
    """Coat thickness T (in nominal coats) on a grid over box = (x0, x1, y0, y1), row 0 = y1.
    marks: [dict(pts=(N,2) centreline, closed=bool, width=m)]."""
    x0, x1, y0, y1 = box
    W, H = int(math.ceil((x1 - x0) / res)), int(math.ceil((y1 - y0) / res))
    core = np.zeros((H, W), np.float32)
    can = p["method"] == "can"
    for mk in marks:
        pts = np.asarray(mk["pts"], float)
        if mk["closed"]:
            pts = np.vstack([pts, pts[:1]])
        seg = np.diff(pts, axis=0)
        L = np.hypot(seg[:, 0], seg[:, 1])
        s_nodes = np.concatenate([[0], np.cumsum(L)])
        total = s_nodes[-1] + (p["ring_overlap_m"] if mk["closed"] else 0.0)
        for _ in range(p["passes"]):
            ds = 0.004
            s = np.arange(0, total, ds)
            sm = np.mod(s, s_nodes[-1]) if mk["closed"] else s
            cx, cy = np.interp(sm, s_nodes, pts[:, 0]), np.interp(sm, s_nodes, pts[:, 1])
            k = np.clip(np.searchsorted(s_nodes, sm) - 1, 0, len(seg) - 1)
            tx, ty = seg[k, 0] / L[k], seg[k, 1] / L[k]
            off = p["wobble_amp_m"] * _smooth_noise(s, p["wobble_wl_m"], rng)
            cx, cy = cx - ty * off, cy + tx * off
            w = np.clip(1 + p["speed_cv"] * _smooth_noise(s, rng.uniform(0.5, 3), rng), 0.3, 3.0)
            for _g in range(rng.poisson(p["gaps_per_m"] * total)):          # sputter gaps
                g0 = rng.uniform(0, total)
                w[(s > g0) & (s < g0 + rng.uniform(0.02, 0.15))] *= rng.uniform(0, 0.3)
            dw = p["dwell"] * np.exp(-0.5 * (s / 0.03) ** 2) + p["dwell"] * np.exp(-0.5 * ((total - s) / 0.03) ** 2)
            w = w + dw * 3                                                   # dwell blobs at stroke ends
            width = mk["width"] * p["width_scale"]
            if can:   # Gaussian fan, FWHM ~ line width: line density for unit centre coat = sqrt(2 pi) sigma
                lam = math.sqrt(2 * math.pi) * width / 2.355
                acr = np.zeros((1, len(s)))
            else:     # shielded striper: flat top of the line width
                lam = width
                acr = ((np.arange(9) + 0.5) / 9 - 0.5)[:, None] * width * np.ones((1, len(s)))   # cell centres
            for a in acr:
                px = (cx - ty * a - x0) / res
                py = (y1 - (cy + tx * a)) / res
                wt = w * lam * ds / (res * res) / len(acr)
                _splat(core, px, py, wt)
    sig = (p["edge_sigma_m"] if not can else None)
    T = ndimage.gaussian_filter(core, (sig if sig else _can_sigma(marks, p)) / res)
    T = (1 - p["overspray"]) * T + p["overspray"] * ndimage.gaussian_filter(core, p["overspray_sigma_m"] / res)
    # drips: small heavy spots beside the line
    for mk in marks:
        pts = np.asarray(mk["pts"], float)
        nl = np.sum(np.hypot(*np.diff(pts, axis=0).T))
        for _ in range(rng.poisson(p["drips_per_m"] * nl)):
            q = pts[rng.integers(len(pts))] + rng.normal(0, mk["width"] * 0.6, 2)
            r = rng.uniform(0.004, 0.012) / res
            i, j = (y1 - q[1]) / res, (q[0] - x0) / res
            ii, jj = np.ogrid[int(i - 2 * r):int(i + 2 * r) + 1, int(j - 2 * r):int(j + 2 * r) + 1]
            m = ((ii - i) ** 2 + (jj - j) ** 2) <= r * r
            ii, jj = np.broadcast_to(ii, m.shape)[m], np.broadcast_to(jj, m.shape)[m]
            ok = (ii >= 0) & (ii < H) & (jj >= 0) & (jj < W)
            T[ii[ok], jj[ok]] += rng.uniform(1.5, 3.0)
    return T


def _can_sigma(marks, p):
    return np.mean([m["width"] for m in marks]) * p["width_scale"] / 2.355


def _splat(img, px, py, w):
    """Bilinear splat of weights w at fractional pixel coords (px = column, py = row)."""
    H, W = img.shape
    j0, i0 = np.floor(px).astype(int), np.floor(py).astype(int)
    fx, fy = px - j0, py - i0
    for di, dj, ww in ((0, 0, (1 - fx) * (1 - fy)), (0, 1, fx * (1 - fy)), (1, 0, (1 - fx) * fy), (1, 1, fx * fy)):
        ii, jj = i0 + di, j0 + dj
        ok = (ii >= 0) & (ii < H) & (jj >= 0) & (jj < W)
        np.add.at(img, (ii[ok], jj[ok]), (w * ww)[ok])


def coverage(T, p):
    return ((1 - np.exp(-p["coat_k"] * T)) * (1 - p["fade"])).astype(np.float32)


def exposure_profile(tiles, tile_size, p, zmax, nbins=256, rays_per_tile=60000, rng=None):
    """Q(z) on nbins over [0, zmax]: fraction of plant surface at height z reached by the spray.
    tiles: [(weight, {material: (verts, faces)})]. Rays fall from above inside the nozzle cone onto
    a 3 x 3 repeat of each tile (tiles repeat in the world), counted in the centre tile only."""
    import trimesh
    rng = rng or np.random.default_rng(0)
    edges = np.linspace(0, zmax, nbins + 1)
    hit_area = np.zeros(nbins)
    surf_area = np.zeros(nbins)
    ground = 0.0
    wsum = 0.0
    cone = math.radians(p["nozzle_cone_deg"])
    for wt, g in tiles:
        V = np.vstack([v for v, f in g.values()])
        F = np.vstack([f + o for (v, f), o in zip(g.values(), np.cumsum([0] + [len(v) for v, f in g.values()])[:-1])])
        m0 = trimesh.Trimesh(V, F, process=False)
        tri = m0.triangles
        zc = tri[:, :, 2].mean(1)
        a_h = np.abs(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])[:, 2]) / 2   # horizontal projection
        surf_area += wt * np.histogram(np.clip(zc, 0, zmax - 1e-9), edges, weights=a_h)[0]
        rep = trimesh.util.concatenate([m0.copy().apply_translation([dx * tile_size, dy * tile_size, 0])
                                        for dx in (-1, 0, 1) for dy in (-1, 0, 1)])
        n = rays_per_tile
        ct = np.cos(cone) + (1 - np.cos(cone)) * rng.random(n)     # uniform in the cone's solid angle
        st, ph = np.sqrt(1 - ct * ct), rng.uniform(0, 2 * math.pi, n)
        d = np.stack([st * np.cos(ph), st * np.sin(ph), -ct], 1)
        target = np.c_[rng.uniform(0, tile_size, (n, 2)), np.zeros(n)]
        o = target - d * (1.0 / ct)[:, None]                        # start 1 m above, aimed at target
        loc, ri, ti = rep.ray.intersects_location(o, d, multiple_hits=False)
        inside = (loc[:, 0] >= 0) & (loc[:, 0] < tile_size) & (loc[:, 1] >= 0) & (loc[:, 1] < tile_size)
        a_ray = tile_size * tile_size / n
        hit_area += wt * np.histogram(np.clip(loc[inside, 2], 0, zmax - 1e-9), edges)[0] * a_ray
        ground += wt * (1 - len(ri) / n)
        wsum += wt
    with np.errstate(invalid="ignore", divide="ignore"):
        q = np.where(surf_area > 1e-9, hit_area / surf_area, np.nan)
    q = np.clip(q, 0, 1)
    # bins with little surface: fill from neighbours; above the tallest geometry everything is exposed
    top = edges[1:][surf_area > 1e-9].max() if np.any(surf_area > 1e-9) else 0
    idx = np.arange(nbins)
    good = ~np.isnan(q)
    q = np.interp(idx, idx[good], q[good]) if good.any() else np.ones(nbins)
    q[edges[:-1] > top] = 1.0
    q = ndimage.uniform_filter1d(q, 5)
    q[0] = max(q[0], ground / max(wsum, 1e-9))                     # thatch/soil seen through gaps
    return q.astype(np.float32), dict(ground_fraction=ground / max(wsum, 1e-9), canopy_top_m=float(top))


def q_maps(q, p):
    """Per-surface-class paint exposure from Q(z):
    live   - living leaves/flowers: leaves emerged since painting are clean (fresh_fraction), and a
             mow after painting removes most painted tips (mow_residual);
    dead   - dead blades: no new growth, but mowing still removes painted tips;
    ground - thatch/soil: neither grows nor gets mowed.
    (Mown painted clippings lying on top are fully painted: the writer uses Q = 1 for them.)
    Fresh leaves are sub-pixel at >= 5 ft, so lowering the per-hit probability is equivalent to
    leaving whole leaves clean."""
    mow = p["mow_residual"] if p["mowed_after"] else 1.0
    return dict(live=q * (1 - fresh_fraction(p)) * mow, dead=q * mow, ground=q)
