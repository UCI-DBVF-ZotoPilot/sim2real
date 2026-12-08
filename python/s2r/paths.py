"""Where things live in sim2real. One place, so no module computes paths from its own location.

Machine-specific settings (pbrt.exe, ...) are in config/ (read by MATLAB's s2r.config).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

ASSETS = ROOT / "assets"                         # versioned inputs (assets/README.md)
STEP = ASSETS / "payload" / "FullAssembly.STEP"
MESHES = ASSETS / "payload" / "meshes"
PAYLOAD_GEOMETRY = ASSETS / "payload" / "geometry.json"   # payload dimensions (top, ring plane, lift)
CAMERA = ASSETS / "camera"
INTRINSICS = CAMERA / "calibration" / "combined" / "intrinsics.json"
SPECTRA = ASSETS / "spectra"
TARGETS = ASSETS / "targets"                     # calibration boards, flat-field images

WORK = ROOT / "work"                             # generated, not versioned
SCENES = WORK / "scenes"
RENDERS = WORK / "renders"
STOP_FILE = WORK / "STOP_SWEEP"                  # create it to stop a sweep between renders

DOCS = ROOT / "docs"


def rel(p):
    """`p` relative to ROOT (POSIX) when inside it, else unchanged: keeps machine paths out of metadata."""
    p = Path(p).resolve()
    return p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(p)
