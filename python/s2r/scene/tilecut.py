"""Hand the same turf to the ray tracer as shorter triangles (render speed; s2r.scene.field options).

A blade is a strip of long thin triangles (about 19 x 2.8 mm, tall tufts 48 mm), and a ray tracer boxes each
triangle: the boxes of today's tiles have 15 times the leaf area, so most rays that enter a box miss the
leaf. Shorter triangles on the same leaves have tighter boxes.

  slab_cut  EXACT: every triangle is cut across its length into n slabs (2n - 1 triangles on its own plane).
            The surface, its outline and its normals are the same; only the hit point's last bits change.
  mid_cut   NOT exact (a model change): blade strips get n - 1 extra cross-sections per segment, by linear
            interpolation of the two side edges. Each twisted segment (one fold) becomes n narrower twisted
            pieces (n folds), so the surface moves by the segment's non-planarity (tens of micrometres).

Both work on the float32 vertices that the PLY file holds, draw no random numbers, and are applied only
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


def _strip_faces(n_blades, n_seg):
    k = np.arange(n_seg)
    one = np.concatenate([np.stack([2 * k, 2 * k + 1, 2 * k + 2], 1), np.stack([2 * k + 1, 2 * k + 3, 2 * k + 2], 1)])
    return (one[None] + (np.arange(n_blades) * 2 * (n_seg + 1))[:, None, None]).reshape(-1, 3)


def mid_cut(verts, faces, n, segs=(6, 8)):
    """Blade strips as s2r.scene.sward._strips writes them (2 (n_seg + 1) vertices per blade, rows of two)
    with n sub-segments per segment, or None when the mesh is not such a set of strips."""
    v = np.asarray(verts).astype(np.float32).astype(np.float64)
    f = np.asarray(faces)
    for n_seg in segs:
        nv = 2 * (n_seg + 1)
        if len(v) == 0 or len(v) % nv or len(f) != len(v) // nv * 2 * n_seg:
            continue
        nb = len(v) // nv
        if not np.array_equal(f, _strip_faces(nb, n_seg)):
            continue
        r = v.reshape(nb, n_seg + 1, 2, 3)
        t = (np.arange(n) / n)[None, None, :, None, None]
        fine = (r[:, :-1, None] * (1 - t) + r[:, 1:, None] * t).reshape(nb, n_seg * n, 2, 3)
        vv = np.concatenate([fine, r[:, -1:]], 1).reshape(-1, 3)
        return vv.astype(np.float32), _strip_faces(nb, n_seg * n)
    return None


def cutter(slabs=None, mid=0):
    """The cut for s2r.scene.field's tiles: cut(kind, verts, faces) -> (verts, faces), or None for no cut.
    slabs = (n, n_tall): exact cut, n slabs (n_tall for the tall-tuft tiles, whose triangles are longer).
    mid = n: blade strips get n sub-segments per segment; every other mesh gets the exact cut `slabs`."""
    if not slabs and not mid:
        return None
    n, n_tall = (tuple(slabs) + tuple(slabs))[:2] if slabs else (0, 0)

    def cut(kind, verts, faces):
        if mid > 1:
            r = mid_cut(verts, faces, mid)
            if r is not None:
                return r
        return slab_cut(verts, faces, n_tall if kind == "tall" else n)
    return cut
