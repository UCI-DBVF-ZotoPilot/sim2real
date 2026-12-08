"""Compare evaluate_field.py results for the same scene rendered 400-1000 nm (renders/<field>) and
400-700 nm only (renders/<field>_vis, PBRT_EXE=build\\pbrt.exe). Writes renders/<field>/nir_vs_vis.md
and a side-by-side image per view.

  python scene/compare_nir.py scene/renders/field_nir_base
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def main(nir_dir: Path):
    vis_dir = nir_dir.with_name(nir_dir.name + "_vis")
    rows = ["| view | mark | paint / grass DN (NIR) | CNR (NIR) | paint / grass DN (vis) | CNR (vis) | found NIR / vis |",
            "|---|---|---|---|---|---|---|"]
    for v in sorted(p for p in nir_dir.iterdir() if (p / "eval.json").is_file()):
        w = vis_dir / v.name
        if not (w / "eval.json").is_file():
            continue
        a, b = json.loads((v / "eval.json").read_text()), json.loads((w / "eval.json").read_text())
        for kind in ("rings", "zone_lines"):
            for k, ra in a[kind].items():
                rb = b[kind].get(k)
                if not rb or "paint_dn" not in ra or "paint_dn" not in rb:
                    continue
                f = lambda r: "yes" if r.get("detection", {}).get("found") else ("no" if kind == "rings" else "-")
                rows.append(f"| {v.name} | {kind[:-1]} {k} | {ra['paint_dn']:.0f} / {ra['grass_dn']:.0f} | {ra['cnr']:.1f} | "
                            f"{rb['paint_dn']:.0f} / {rb['grass_dn']:.0f} | {rb['cnr']:.1f} | {f(ra)} / {f(rb)} |")
        ia, ib = Image.open(v / "3_mjpeg.png").convert("L"), Image.open(w / "3_mjpeg.png").convert("L")
        sbs = Image.new("L", (ia.width * 2 + 8, ia.height), 0)
        sbs.paste(ia, (0, 0)); sbs.paste(ib, (ia.width + 8, 0))
        sbs.save(v / "nir_vs_vis.png")
        va, vb = json.loads((v / "view.json").read_text()), json.loads((w / "view.json").read_text())
        share = f", {100 * vb['nir_share_full']:.0f}% of signal >700 nm" if "nir_share_full" in vb else ""
        rows.append(f"| {v.name} | exposure | {1e3 * va['exposure_s']:.3f} ms{share} | | {1e3 * vb['exposure_s']:.3f} ms | | |")
    md = [f"# {nir_dir.name}: 400-1000 nm vs 400-700 nm", "",
          "Same scene, lights, sensor and auto-exposure; only the rendered band differs. Left image = NIR.", "", *rows, ""]
    (nir_dir / "nir_vs_vis.md").write_text("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    for d in sys.argv[1:]:
        main(Path(d))
