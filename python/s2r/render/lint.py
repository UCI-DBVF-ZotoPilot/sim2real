"""Static GPU-safety lint for a pbrt-v4 scene, run on the exact file pbrt will read.

Policy: ALLOWLIST. A scene may only use features that have rendered correctly on THIS build
(pbrt-v4-cu129 build_nir, RTX 5080 Laptop, driver 621.24, CUDA 12.9, OptiX 8.0) - each entry in
VERIFIED cites the render that proved it. Anything else is an error until a small test scene
proves it (render it alone at low res/spp first, then add it here with the evidence).

Also checks: known crashers of this build, nested instancing, missing files, spectral range for the
NIR build, and an estimate of GPU memory and render time against hard budgets.

usage: python -m s2r.render.lint scene.pbrt [--bands 61] [--vram-gb GiB] [--max-samples N]
exit 0 = clean (warnings allowed), 1 = errors.
"""
import argparse
import math
import os
import re
import sys
from pathlib import Path

# feature -> evidence (a render on this build that used it and finished with a correct image)
VERIFIED = {
    "shape": {
        "plymesh": "field_scene blades + paint, 2026-12-06",
        "trianglemesh": "ISET3d chess set / payload, 2026-12-06",
        "bilinearmesh": "field ground/whiteref, 2026-12-06",
    },
    "material": {
        "diffuse": "field ground, whiteref", "coateddiffuse": "payload_scene",
        "diffusetransmission": "field blades (leaf_*)", "mix": "field blade/turf (amount = imagemap/constant only)",
        "conductor": "ISET3d chess set", "dielectric": "ISET3d chess set",
    },
    "texture": {   # (class, type)
        ("float", "imagemap"): "drymap/alpha maps", ("float", "scale"): "bladebump",
        ("float", "wrinkled"): "bladebump0 (bump only)", ("spectrum", "imagemap"): "ISET3d chess set",
    },
    "light": {"distant": "field sun", "infinite": "field sky"},
}
KNOWN_CRASH = {
    ("spectrum", "mix"): "illegal memory access on this GPU build (bisected 2026-12-06); use mix materials",
}
MIX_AMOUNT_OK = {"imagemap", "constant"}   # GPU: 'only supports basic textures for its amount'
SAMPLES_PER_S = 2.1e6                      # measured: field_nir_base 1344x840x256 spp in 137 s (61 bands)
MAX_FRAME_S = 600                          # a frame we would never be tempted to interrupt
VRAM_RESERVE_GIB = 3.0                     # user 2026-12-08: budget = the card's VRAM (nvidia-smi) - 3 GiB
                                           # (15.9 GiB card -> 12.9 GiB; was 0.79 x 16 = 12.6, before that 0.6:
                                           # Blackwell hang reports cluster at >90% VRAM). s2r.renderLocal also
                                           # refuses if 1.25 x estimate + VRAM already in use > the card.
# Opt-in memory model for builds whose rays carry K < bands wavelengths (pbrt patch 0008,
# PBRT_S2R_LAMBDA_PER_RAY; build_nir_k16). OFF unless --lambda-per-ray / env S2R_LINT_LAMBDA_PER_RAY is set.
# The default model sizes the queues at 225 B per film band per slot; a K16 build's queues hold K-sample
# spectra, so it over-estimates them ~4x, while it leaves out the CUDA/OptiX context. Calibrated
# 2026-12-15 (tracking_tests validation_07, Part 2 speed pass) on measured nvidia-smi peaks of
# payload_grass 1344x840 K16 renders at 4 caps: 282240 / 376320 / 564480 / 1128960 slots peaked at
# 3500 / 3776 / 4978 / 7224 MiB. Growth with slots is not linear (3.1-6.7 kB per extra slot between
# points), so per slot is set to cover every point with >= 5 % margin: estimates 3.88 / 4.30 / 5.14 /
# 7.67 GiB (+14 / +17 / +6 / +9 %). context = the remaining intercept minus this scene's `fixed`
# term. Only calibrated K values are accepted.
# K = 8 (opt-in, 2026-12-18): nvidia-smi peaks on the RTX 5090 (0.4 GiB desktop included), speed-next P-023 K8
# build, payload_grass_sq 1344x840, at 282240 / 376320 / 564480 / 1128960 slots and 2 x / 4 x 1128960 (samples
# in flight): 4609 / 4629 / 5333 / 6203 / 7935 / 11419 MiB. Estimates 5.3 / 5.5 / 5.8 / 6.7 / 8.6 / 12.4 GiB, all
# at least 5 % above the peak. The 16 entry is unchanged.
K_MODEL = {16: {"per_slot_b": 4800, "context_b": int(1.6 * 2 ** 30)},
           8: {"per_slot_b": 1800, "context_b": int(3.8 * 2 ** 30)}}


def card_vram_gib():
    """Total VRAM of GPU 0 from nvidia-smi (no CUDA context); None if it does not answer in 15 s."""
    import subprocess
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits", "-i", "0"],
                             capture_output=True, text=True, timeout=15, check=True).stdout
        return float(out.split()[0]) / 1024
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None

TOK = re.compile(r'"[^"]*"|\[|\]|[^\s\[\]"]+')


def tokens(path, seen):
    path = path.resolve()
    if path in seen:
        raise SystemExit(f"include cycle at {path}")
    seen.add(path)
    for line in path.read_text(errors="replace").splitlines():
        line = line.split("#", 1)[0] if '"' not in line.split("#", 1)[0][-1:] else line
        for t in TOK.findall(line.split("#")[0] if line.count('"') % 2 == 0 else line):
            yield t, path


def statements(root):
    """Yield (directive, [params...], file) with Include expanded."""
    seen, cur, args, src = set(), None, [], root
    stack = [tokens(root, seen)]
    while stack:
        try:
            t, f = next(stack[-1])
        except StopIteration:
            stack.pop()
            continue
        if t[0].isupper() and not t.startswith('"'):
            if cur:
                yield cur, args, src
            cur, args, src = t, [], f
        else:
            args.append(t)
            if cur in ("Include", "Import") and len(args) == 1:
                inc = (f.parent / args[0].strip('"'))
                yield cur, args, src
                cur, args = None, []
                stack.append(tokens(inc, seen))
    if cur:
        yield cur, args, src


def params(args):
    """'"type name" [v ...]' pairs -> {name: (type, [values])}; positional strings first."""
    pos, out, i = [], {}, 0
    while i < len(args):
        a = args[i]
        if a.startswith('"') and " " in a.strip('"'):
            typ, name = a.strip('"').split(None, 1)
            vals, i = [], i + 1
            if i < len(args) and args[i] == "[":
                i += 1
                while args[i] != "]":
                    vals.append(args[i].strip('"')); i += 1
                i += 1
            elif i < len(args):
                vals.append(args[i].strip('"')); i += 1
            out[name] = (typ, vals)
        else:
            pos.append(a.strip('"')); i += 1
    return pos, out


def ply_faces(p):
    with open(p, "rb") as f:
        head = f.read(4096).split(b"end_header")[0].decode("ascii", "replace")
    m = re.search(r"element face (\d+)", head)
    v = re.search(r"element vertex (\d+)", head)
    return int(m.group(1)) if m else 0, int(v.group(1)) if v else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene", type=Path)
    ap.add_argument("--bands", type=int, default=61, help="31 (visible build) or 61 (NIR build)")
    ap.add_argument("--vram-gb", type=float, default=None, help="card VRAM, GiB (default: from nvidia-smi, else 16)")
    ap.add_argument("--max-samples", type=int, default=int(os.environ.get("PBRT_MAX_SAMPLES", 1024 * 1024)),
                    help="pbrt wavefront slot cap (env PBRT_MAX_SAMPLES; pbrt default 1048576)")
    ap.add_argument("--lambda-per-ray", type=int, default=int(os.environ.get("S2R_LINT_LAMBDA_PER_RAY", 0) or 0),
                    help="opt-in: wavelengths per ray of a K build (K_MODEL); 0 = the default per-band model "
                         "(env S2R_LINT_LAMBDA_PER_RAY)")
    ap.add_argument("--samples-in-flight", type=int,
                    default=int(os.environ.get("PBRT_S2R_SAMPLES_IN_FLIGHT", 1) or 1),
                    help="samples of every pixel in flight per wavefront pass (pbrt speed-next P-017, env "
                         "PBRT_S2R_SAMPLES_IN_FLIGHT): the queues hold this many times the slots")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    lo, hi = (395, 705) if a.bands == 31 else (395, 1005)
    err, warn = [], []
    ftex, mats = {}, {}
    film = {"x": 1280, "y": 720}
    spp, in_object, obj_tris, cur_obj, inst = 1, False, {}, None, {}
    tex_bytes, files_seen = 0, set()

    for d, args, src in statements(a.scene):
        pos, pr = params(args)
        where = f"{src.name}"
        for name, (typ, vals) in pr.items():
            if typ == "spectrum" and len(vals) >= 4 and all(re.fullmatch(r"[-+.\deE]+", v) for v in vals):
                w = [float(x) for x in vals[0::2]]
                if min(w) > lo or max(w) < hi:
                    err.append(f"{where}: {d} '{name}' spectrum covers {min(w):g}-{max(w):g} nm; the {a.bands}-band build "
                               f"needs {lo}-{hi} (pbrt returns 0 outside the listed range)")
            if typ == "string" and name in ("filename", "mapname") and vals and d != "Film":
                fp = (src.parent / vals[0])
                if not fp.is_file():
                    err.append(f"{where}: {d} missing file {vals[0]}")
                elif fp.suffix.lower() == ".ply":
                    files_seen.add(fp)
                elif fp.suffix.lower() in (".png", ".exr", ".tga", ".pfm") and fp not in files_seen:
                    files_seen.add(fp)
                    try:
                        from PIL import Image
                        with Image.open(fp) as im:
                            tex_bytes += im.width * im.height * len(im.getbands()) * (4 if fp.suffix == ".exr" else 1) * 4 / 3
                    except Exception:
                        tex_bytes += fp.stat().st_size * 4
        if d == "Film":
            film["x"] = int(pr.get("xresolution", ("", [film["x"]]))[1][0])
            film["y"] = int(pr.get("yresolution", ("", [film["y"]]))[1][0])
        elif d == "Sampler":
            spp = int(pr.get("pixelsamples", ("", [16]))[1][0])
        elif d == "Texture":
            name, cls, typ = pos[0], pos[1], pos[2]
            if (cls, typ) in KNOWN_CRASH:
                err.append(f"{where}: Texture '{name}' {cls} {typ}: KNOWN GPU CRASH - {KNOWN_CRASH[(cls, typ)]}")
            elif (cls, typ) not in VERIFIED["texture"]:
                err.append(f"{where}: Texture '{name}' {cls} {typ} is not verified on this GPU build")
            # GPU image textures hard-code texDesc.sRGB = 1 (pbrt textures.cpp, GPUFloat/SpectrumImageTexture):
            # the "encoding" parameter is ignored on the GPU, so a "linear" map reads as sRGB-decoded there
            # while the CPU honours it (bisected 2026-12-06: amount 0.502 -> 0.217 on the GPU). Store maps
            # sRGB-encoded with the default encoding (s2r.scene.field.save_map) so both devices agree.
            enc = pr.get("encoding", ("", ["sRGB"]))[1][0]
            if typ == "imagemap" and enc.lower() != "srgb":
                err.append(f"{where}: Texture '{name}' encoding '{enc}': the GPU ignores it (always sRGB) - "
                           "CPU and GPU would differ; store the map sRGB-encoded and drop the encoding parameter")
            if cls == "float":
                ftex[name] = typ
        elif d in ("MakeNamedMaterial", "Material"):
            typ = pr.get("type", ("", [pos[0] if d == "Material" and pos else "?"]))[1][0]
            if typ not in VERIFIED["material"]:
                err.append(f"{where}: material type '{typ}' is not verified on this GPU build")
            if typ == "mix":
                amt = pr.get("amount")
                if amt and amt[0] == "texture" and ftex.get(amt[1][0]) not in MIX_AMOUNT_OK:
                    err.append(f"{where}: mix material amount texture '{amt[1][0]}' is {ftex.get(amt[1][0])}; "
                               f"the GPU renderer accepts only {sorted(MIX_AMOUNT_OK)}")
        elif d == "Shape":
            typ = pos[0]
            if typ not in VERIFIED["shape"]:
                err.append(f"{where}: Shape '{typ}' is not verified on this GPU build (prove it in a small scene first)")
            n = 0
            if typ == "plymesh":
                fn = pr.get("filename", ("", [""]))[1][0]
                if (src.parent / fn).is_file():
                    n = ply_faces(src.parent / fn)[0]
            elif typ == "trianglemesh":
                n = len(pr.get("indices", ("", []))[1]) // 3
            elif typ == "bilinearmesh":
                n = 2 * max(1, len(pr.get("P", ("", []))[1]) // 12)
            else:
                n = 64
            if in_object:
                obj_tris[cur_obj] = obj_tris.get(cur_obj, 0) + n
            else:
                obj_tris["<world>"] = obj_tris.get("<world>", 0) + n
        elif d == "ObjectBegin":
            if in_object:
                err.append(f"{where}: nested ObjectBegin")
            in_object, cur_obj = True, pos[0]
        elif d == "ObjectEnd":
            in_object = False
        elif d == "ObjectInstance":
            if in_object:
                err.append(f"{where}: ObjectInstance inside ObjectBegin (nested instancing is not supported on the GPU)")
            inst[pos[0]] = inst.get(pos[0], 0) + 1
        elif d == "LightSource":
            if pos[0] not in VERIFIED["light"]:
                err.append(f"{where}: LightSource '{pos[0]}' is not verified on this GPU build")
        elif d == "AttributeEnd" and in_object:
            pass

    for o in inst:
        if o not in obj_tris:
            err.append(f"ObjectInstance of undefined object '{o}'")
    # Memory model. Dominant term: pbrt's wavefront queues (src/pbrt/wavefront/integrator.cpp:230-234):
    # maxQueueSize = xres * scanlinesPerPass with maxSamples = 1024*1024, i.e. ~1M sample slots
    # whatever the film size; ~9 queues per slot each carry several SampledSpectrum/SampledWavelengths
    # (one float per band). Calibrated on the one measured render (field_nir_base 1344x840, 61 bands:
    # 8.9 GB device memory in use, taken as all pbrt = conservative; that film renders in 2 passes of
    # 1344x420 = 564k slots): ~225 B per band per slot + 500 B.
    # Plus geometry (~150 B/tri incl. BVH), instances, film (bands + 25 aux floats, x2), textures.
    # PBRT_MAX_SAMPLES (our patch, default 1M) caps the slots.
    tris = sum(obj_tris.values())
    pix = film["x"] * film["y"]
    per_slot = 500 + 225 * a.bands

    def slots_for(max_samples):
        lines = max(1, max_samples // film["x"])
        passes = math.ceil(film["y"] / lines)
        return film["x"] * math.ceil(film["y"] / passes)

    fixed = tris * 150 + sum(inst.values()) * 200 + pix * (a.bands + 25) * 4 * 2 + tex_bytes
    kmodel = ""
    if a.lambda_per_ray:
        if a.lambda_per_ray not in K_MODEL:
            err.append(f"--lambda-per-ray {a.lambda_per_ray}: no calibrated memory model (have {sorted(K_MODEL)})")
        else:
            km = K_MODEL[a.lambda_per_ray]
            per_slot = km["per_slot_b"]
            fixed += km["context_b"]
            kmodel = f"; K{a.lambda_per_ray} memory model (opt-in)"
    k_in_flight = max(1, a.samples_in_flight)
    slots = slots_for(a.max_samples) * k_in_flight  # P-017: K samples per pixel in flight = K x the slots
    est = slots * per_slot + fixed
    if a.vram_gb is None:
        a.vram_gb = card_vram_gib()
        if a.vram_gb is None:
            a.vram_gb = 16.0
            warn.append("nvidia-smi did not answer: assuming a 16 GiB card")
    budget = (a.vram_gb - VRAM_RESERVE_GIB) * 2 ** 30
    safe = int(max(65536, (budget - fixed) / (per_slot * k_in_flight)) // 65536 * 65536)
    if est > budget:
        err.append(f"estimated GPU memory {est / 2**30:.1f} GiB exceeds the {budget / 2**30:.1f} GiB budget; "
                   f"set PBRT_MAX_SAMPLES <= {safe}")
    t = pix * spp / SAMPLES_PER_S * (a.bands / 61) ** 0.5
    if t > MAX_FRAME_S:
        err.append(f"estimated frame time {t:.0f} s > {MAX_FRAME_S} s: lower spp/resolution (never interrupt a GPU render)")
    summary = (f"{a.scene.name}: {len(err)} errors, {len(warn)} warnings; film {film['x']}x{film['y']} @ {spp} spp; "
               f"{tris / 1e6:.2f} M unique tris, {sum(inst.values())} instances, textures {tex_bytes / 2**20:.0f} MiB; "
               f"{slots} queue slots; est. GPU memory {est / 2**30:.2f} GiB (budget {budget / 2**30:.1f}; "
               f"safe PBRT_MAX_SAMPLES <= {safe}), est. time {t:.0f} s{kmodel}"
               + (f"; {k_in_flight} samples in flight" if k_in_flight > 1 else ""))
    for e in err:
        print("ERROR", e)
    for w in warn:
        print("warn ", w)
    print(summary)
    sys.exit(1 if err else 0)


if __name__ == "__main__":
    main()
