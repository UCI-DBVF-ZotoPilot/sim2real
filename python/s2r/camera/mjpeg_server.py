"""MJPEG stage as one long-lived process (s2r.frameAsync in MATLAB): the same files as
`python -m s2r.camera.mjpeg <png>` for every request, without starting Python once per frame.

    python -m s2r.camera.mjpeg_server

Protocol (stdin/stdout, UTF-8, one line each): the server prints `ready`; each request is the path of a
2_sensor_dn.png; the answer is `ok <path>` after 3_mjpeg.jpg and then 3_mjpeg.png are written beside it (the
same order as s2r.camera.mjpeg), or `fail <path> :: <error>`. `quit` or end of input ends the server.
The quantization table is read once at start. Requests are served strictly in order.
"""
import sys
from pathlib import Path

from PIL import Image
from s2r.camera.mjpeg import encode, luma_table


def serve(src: Path, table):
    img = Image.open(src).convert("L")
    data, dec = encode(img, table)
    out = src.with_name("3_mjpeg")
    out.with_suffix(".jpg").write_bytes(data)
    dec.save(out.with_suffix(".png"))


def main():
    table = luma_table()
    out = sys.stdout.buffer

    def say(text):
        out.write((text + "\n").encode("utf-8"))
        out.flush()

    say("ready")
    for raw in sys.stdin.buffer:
        req = raw.decode("utf-8").strip()
        if not req:
            continue
        if req == "quit":
            break
        try:
            serve(Path(req), table)
            say(f"ok {req}")
        except Exception as e:                           # one bad frame must not end the server
            say(f"fail {req} :: {type(e).__name__}: {e}".replace("\r", " ").replace("\n", " "))


if __name__ == "__main__":
    main()
