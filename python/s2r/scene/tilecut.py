"""Hand the same turf to the ray tracer as shorter triangles (render speed; s2r.scene.field options).

A blade is a strip of long thin triangles (about 19 x 2.8 mm, tall tufts 48 mm), and a ray tracer boxes each
triangle: the boxes of today's tiles have 15 times the leaf area, so most rays that enter a box miss the
leaf. Shorter triangles on the same leaves have tighter boxes.

  slab_cut  EXACT: every triangle is cut across its length into n slabs (2n - 1 triangles on its own plane).
            The surface, its outline and its normals are the same; only the hit point's last bits change.

It works on the float32 vertices that the PLY file holds, draws no random numbers, and is applied only
when a tile is written (s2r.scene.field.grass_instances): the tile the paint model ray-casts is unchanged.
"""
import numpy as np


def slab_cut(verts, faces, n):
    """(verts, faces) with every triangle cut into n slabs of equal length across its two longer edges.
    Points on a shared edge are computed once per edge (from its lower-index end), so neighbours stay
    joined. verts come back as float32: the given ones first, unchanged, then the new ones."""
    v = np.asarray(verts).astype(np.float32)
    f = np.asarray(faces).astype(np.int64)
    if len(f) == 0 or n < 2:
        return v, f
    p = v[f]
    e = np.stack([np.linalg.norm(p[:, 1] - p[:, 2], axis=1), np.linalg.norm(p[:, 2] - p[:, 0], axis=1),
                  np.linalg.norm(p[:, 0] - p[:, 1], axis=1)], 1)   # edge opposite vertex k
    k = e.argmin(1)
    m = np.arange(len(f))
    R, P, Q = f[m, k], f[m, (k + 1) % 3], f[m, (k + 2) % 3]        # shortest edge is P-Q, apex R
    nv = len(v)

    def key(a, b):
        return np.minimum(a, b) * (nv + 1) + np.maximum(a, b)
    u, inv = np.unique(np.concatenate([key(P, R), key(Q, R)]), return_inverse=True)
    lo, hi = u // (nv + 1), u % (nv + 1)
    ks = (np.arange(1, n, dtype=np.float32) / np.float32(n))[None, :, None]
    newv = (v[lo][:, None, :] + (v[hi] - v[lo])[:, None, :] * ks).reshape(-1, 3)

    def pt(edge, a, i):                                 # index of the point i/n of the way from a to R
        if i == 0:
            return a
        kk = np.where(a < R, i, n - i)
        return nv + edge * (n - 1) + (kk - 1)
    ea, eb = inv[:len(f)], inv[len(f):]
    out = []
    for i in range(n - 1):
        a0, b0, a1, b1 = pt(ea, P, i), pt(eb, Q, i), pt(ea, P, i + 1), pt(eb, Q, i + 1)
        out += [np.stack([a0, b0, b1], 1), np.stack([a0, b1, a1], 1)]
    out.append(np.stack([pt(ea, P, n - 1), pt(eb, Q, n - 1), R], 1))
    return np.concatenate([v, newv]), np.concatenate(out)


def cutter(slabs=None):
    """The cut for s2r.scene.field's tiles: cut(kind, verts, faces) -> (verts, faces), or None for no cut.
    slabs = (n, n_tall): exact cut, n slabs (n_tall for the tall-tuft tiles, whose triangles are longer).
    (An extra-cross-section variant, G-1b, was tested and dropped 2026-12-20: it changes the blade surface
    and its low-sun pattern exceeded the 0.2 DN limit.)"""
    if not slabs:
        return None
    n, n_tall = (tuple(slabs) + tuple(slabs))[:2]

    def cut(kind, verts, faces):
        return slab_cut(verts, faces, n_tall if kind == "tall" else n)
    return cut
