"""Open a camera from a profile (TOML). OpenCV VideoCapture does the work; profiles record the quirks."""
from __future__ import annotations

import time
import tomllib
from importlib import resources
from pathlib import Path

import cv2

BACKENDS = {"dshow": cv2.CAP_DSHOW, "v4l2": cv2.CAP_V4L2, "msmf": cv2.CAP_MSMF, "any": cv2.CAP_ANY}


def list_profiles() -> list[str]:
    return sorted(p.name[:-5] for p in resources.files("calibkit").joinpath("profiles").iterdir() if p.name.endswith(".toml"))


def load_profile(name_or_path: str) -> dict:
    p = Path(name_or_path)
    if p.suffix == ".toml" and p.exists():
        text = p.read_text()
    else:
        f = resources.files("calibkit").joinpath("profiles", f"{name_or_path}.toml")
        if not f.is_file():
            raise SystemExit(f"unknown profile '{name_or_path}'. Known: {', '.join(list_profiles())}")
        text = f.read_text()
    prof = tomllib.loads(text)
    prof.setdefault("name", p.stem)
    return prof


class Camera:
    def __init__(self, prof: dict, index: int | None = None):
        idx = prof.get("index", 0) if index is None else index
        self.cap = cv2.VideoCapture(idx, BACKENDS[prof.get("backend", "any")])
        if not self.cap.isOpened():
            raise SystemExit(f"No camera at index {idx}. Is it plugged in, or open in another program? "
                             f"Only one program can use it at a time.")
        props = {"width": cv2.CAP_PROP_FRAME_WIDTH, "height": cv2.CAP_PROP_FRAME_HEIGHT, "fps": cv2.CAP_PROP_FPS}
        for key in prof.get("set_order", ["width", "height", "fps", "fourcc"]):
            if key == "fourcc" and prof.get("fourcc"):
                self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*prof["fourcc"]))
            elif key in props and key in prof:
                self.cap.set(props[key], prof[key])
        if "exposure" in prof:
            self.cap.set(cv2.CAP_PROP_EXPOSURE, prof["exposure"])
        ok, frame = False, None
        for _ in range(30):                      # first frames can be empty while the stream starts
            ok, frame = self.cap.read()
            if ok and frame is not None:
                break
            time.sleep(0.05)
        if not ok:
            raise SystemExit("The camera opened but sends no frames (busy, or the mode is not supported).")
        h, w = frame.shape[:2]
        fourcc = int(self.cap.get(cv2.CAP_PROP_FOURCC)).to_bytes(4, "little").decode(errors="replace")
        self.description = f"{w}x{h} {fourcc} @ {self.cap.get(cv2.CAP_PROP_FPS):g} fps"
        if (w, h) != (prof.get("width", w), prof.get("height", h)):
            raise SystemExit(f"Camera gives {w}x{h}, profile wants {prof['width']}x{prof['height']}: "
                             f"check the profile's set_order (the driver ignored a setting).")

    def read_gray(self):
        ok, frame = self.cap.read()
        if not ok:
            return None
        return frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)   # luma

    def settings_dialog(self):
        self.cap.set(cv2.CAP_PROP_SETTINGS, 1)

    def release(self):
        self.cap.release()
