"""MJPEG stage of the twin: compress the sensor's 8-bit output the way the B0332 does.

The camera's MJPEG stream uses one fixed set of quantization tables (measured by
capture/probe_camera.py -> assets/camera/mjpeg/b0332_probe.json; about IJG quality 64, 4:2:2). The OV9281
is monochrome, so only the luma table carries the image (chroma is flat); a single-component JPEG
with the measured luma table reproduces the luma artefacts.

    python scene/mjpeg_stage.py scene/renders/payload_scene/2_sensor_dn.png
writes 3_mjpeg.jpg (the compressed frame) and 3_mjpeg.png (decoded, what the Jetson sees) beside it.
"""
import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def luma_table():
    probe = json.load(open(ROOT / "assets/camera/mjpeg/b0332_probe.json"))
    return list(probe["mjpeg"]["quant_tables"]["0"])      # natural (row-major) order, 64 values


def encode(img: Image.Image, table):
    buf = io.BytesIO()
    img.save(buf, format="JPEG", qtables=[table], subsampling=0, optimize=False)
    data = buf.getvalue()
    back = Image.open(io.BytesIO(data))
    if list(back.quantization[0]) != table:             # Pillow must write the table as given
        raise RuntimeError("quantization table did not round-trip; check natural vs zigzag order")
    return data, back.convert("L")


def main():
    src = Path(sys.argv[1])
    img = Image.open(src).convert("L")
    data, dec = encode(img, luma_table())
    out = src.with_name("3_mjpeg")
    out.with_suffix(".jpg").write_bytes(data)
    dec.save(out.with_suffix(".png"))
    a = np.asarray(img, float)
    b = np.asarray(dec, float)
    mse = ((a - b) ** 2).mean()
    print(f"{src.name}: {len(data) / 1024:.1f} KiB, PSNR {10 * np.log10(255 ** 2 / mse):.1f} dB, "
          f"max abs diff {np.abs(a - b).max():.0f} DN")
    print(f"wrote {out.with_suffix('.jpg')} and {out.with_suffix('.png')}")


if __name__ == "__main__":
    main()
