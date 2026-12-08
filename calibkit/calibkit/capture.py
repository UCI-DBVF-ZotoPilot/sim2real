"""`calibkit capture`: guided, automatic capture with an uncertainty-based stop.

The Guide decides; the drawing code only shows its decision. Guide.process() takes one grey frame
and returns what happened, with no camera or window involved, so the whole UI can be replayed
offline from saved frames (--replay) and tested.

Requirements the guide works through, in order (all from quality.py / rules.py):
  1. coverage: every image zone needs saved corners within rules.cover_px of every pixel
  2. tilt:     one view >= rules.TILT_DEG with each board edge nearer the camera
  3. uncertainty: keep adding the most useful view (next-best-pose, Peng & Sturm 2019 style) until
     the 95% projection uncertainty is below rules.BUDGET_PX everywhere.
A frame is saved automatically when the board is still, it is not a pose already saved, and it
makes progress on an unmet requirement. Nothing else is ever saved, so holding still cannot flood.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from . import core, quality, rules
from .board import BoardSpec
from .detect import Detection, Detector

log = logging.getLogger("calibkit.capture")

ZONE_ORDER = ["centre", "top-left", "top", "top-right", "right", "bottom-right", "bottom", "bottom-left", "left"]

GREEN, YELLOW, RED, WHITE, CYAN, GREY = (0, 220, 0), (0, 230, 255), (0, 0, 255), (255, 255, 255), (255, 220, 0), (150, 150, 150)


@dataclass
class Step:
    kind: str          # "zone" | "tilt" | "more" | "done"
    target: str = ""   # zone name or tilt direction

    def title(self) -> str:
        return {"zone": f"corners near the {self.target}", "tilt": f"tilt, {self.target} edge nearer",
                "more": "extra views", "done": "done"}[self.kind]


@dataclass
class FrameResult:
    det: Detection
    status: str
    saved: bool = False
    tilt: float | None = None
    tilt_dir: str | None = None
    quad: np.ndarray | None = None      # detected board outline (4 x 2), from the pose
    gain: float = 0.0
    saturation: float = 0.0


@dataclass
class Guide:
    spec: BoardSpec
    size: tuple
    hfov_deg: float = 70.0
    budget: float = rules.BUDGET_PX
    saved: list = field(default_factory=list)       # Detections counted as saved (incl. --extend)
    n_prior: int = 0

    def __post_init__(self):
        self.detector = Detector(self.spec)
        self.K = core.nominal_K(self.size, self.hfov_deg)
        self.dist = np.zeros(5)
        self.fit = None
        self.H = None
        self.sigma = rules.DEFAULT_SIGMA_PX
        self.steps_done = 0
        self.history: list[tuple[float, Detection]] = []
        self.last_save_t = -1e9
        self.n_saved_here = 0
        w, h = self.size
        self.Jr = core.ray_jacobian(self.K, self.dist, core.grid_pixels(self.size))
        sq = self.spec.square_mm
        self.outline_obj = np.array([[0, 0, 0], [self.spec.squares_x * sq, 0, 0],
                                     [self.spec.squares_x * sq, self.spec.squares_y * sq, 0],
                                     [0, self.spec.squares_y * sq, 0]], float)
        self._refresh()
        self.steps_total = self.steps_done + len(self.remaining())

    # ---------------------------------------------------------------- state
    def points(self) -> np.ndarray:
        return np.vstack([d.corners for d in self.saved]) if self.saved else np.zeros((0, 2))

    def _refresh(self):
        """Recompute coverage, the quick fit and the plan after a save."""
        self.dmap = quality.coverage_distance(self.size, [d.corners for d in self.saved])
        self.gap = self.dmap > rules.cover_px(self.size)
        self.gaps = quality.gap_zones(self.size, self.dmap)
        views = core.views_from(self.saved, self.spec, rules.MIN_CORNERS)
        self.fit = None
        if len(views) >= 4:
            try:
                f = core.fit(views, self.size, "standard", self.K, self.dist)
                if np.all(np.isfinite(f.cov)) and abs(f.K[0, 0] / self.K[0, 0] - 1) < 0.3:
                    self.fit = f
                    self.K, self.dist, self.sigma = f.K, f.dist, max(f.sigma, 0.03)
                    self.H = f.extra["info"]
                    self.Jr = core.ray_jacobian(self.K, self.dist, core.grid_pixels(self.size))
            except (cv2.error, np.linalg.LinAlgError):
                pass
        rvecs = [core.solve_pose(v, self.K, self.dist)[0] for v in views] if self.fit is None else self.fit.rvecs
        self.tilts = quality.tilt_status(rvecs)
        self.worst95 = self._worst95(self.H) if self.H is not None else np.inf
        self.target_pose = None

    def _worst95(self, H) -> float:
        cov = self.sigma ** 2 * np.linalg.pinv(H)
        return float(rules.K95 * core.projection_sigma(self.K, self.dist, cov, self.size, Jr=self.Jr).max())

    def remaining(self) -> list[Step]:
        out = [Step("zone", z) for z in ZONE_ORDER if self.gaps[z] > 0]
        out += [Step("tilt", d) for d in rules.TILT_DIRECTIONS if self.tilts[d] < rules.TILT_DEG]
        if not (self.worst95 <= self.budget):
            out.append(Step("more"))
        return out

    def current(self) -> Step:
        r = self.remaining()
        return r[0] if r else Step("done")

    # ---------------------------------------------------------------- per frame
    def _moving(self, det: Detection, t: float) -> bool:
        self.history = [(tt, d) for tt, d in self.history if t - tt <= rules.STILL_WINDOW_S] + [(t, det)]
        for (t0, a), (t1, b) in zip(self.history[:-1], self.history[1:]):
            c, ia, ib = np.intersect1d(a.ids, b.ids, return_indices=True)
            if len(c) < 4 or t1 <= t0:
                return True
            if np.median(np.linalg.norm(a.corners[ia] - b.corners[ib], axis=1)) / (t1 - t0) > rules.STILL_PX_PER_S:
                return True
        return len(self.history) < 2 or self.history[-1][0] - self.history[0][0] < 0.5 * rules.STILL_WINDOW_S

    def _new_area(self, det: Detection) -> float:
        """Uncovered area (px^2) this view would cover: discs of rules.cover_px around its corners
        plus its corner hull, intersected with the current gaps."""
        m = np.zeros(self.gap.shape, np.uint8)
        r = int(round(rules.cover_px(self.size)))
        for x, y in det.corners.astype(int):
            cv2.circle(m, (int(x), int(y)), r, 1, -1)
        if det.n >= 3:
            cv2.fillConvexPoly(m, cv2.convexHull(det.corners.astype(np.int32)), 1)
        return float(np.count_nonzero(m.astype(bool) & self.gap))

    def process(self, gray: np.ndarray, t: float, still_override: bool | None = None, name: str = "") -> FrameResult:
        det = self.detector.detect(gray, name)
        res = FrameResult(det, "")
        step = self.current()
        if det.n == 0:
            res.status = "board not seen"
            self.history.clear()
            return res
        if det.n < rules.MIN_CORNERS:
            res.status = "too little of the board visible"
            return res
        hull = cv2.convexHull(det.corners.astype(np.int32))
        m = np.zeros(gray.shape, np.uint8)
        cv2.fillConvexPoly(m, hull, 1)
        res.saturation = float((gray[m > 0] >= 250).mean()) if m.any() else 0.0
        obj = self.detector.obj[det.ids]
        view = core.View(name, det.ids, obj, det.corners)
        try:
            rv, tv = core.solve_pose(view, self.K, self.dist)
            res.tilt, res.tilt_dir = quality.tilt_direction(rv)
            res.quad = cv2.projectPoints(self.outline_obj, rv, tv, self.K, self.dist)[0].reshape(-1, 2)
        except cv2.error:
            rv = None
        moving = self._moving(det, t) if still_override is None else not still_override
        if time.monotonic() - self.last_save_t < 1.2 and still_override is None:
            res.status = "SAVED - move on"
            return res
        if any(core_same(det, s) for s in self.saved):
            res.status = "already have this spot - shift a little"
            return res
        # does it make progress on anything still needed?
        helps = []
        if self._new_area(det) >= rules.cover_px(self.size) ** 2:
            helps.append("coverage")
        if res.tilt is not None and res.tilt >= rules.TILT_DEG and self.tilts[res.tilt_dir] < rules.TILT_DEG:
            helps.append("tilt")
        if not helps and step.kind == "more" and rv is not None and self.H is not None:
            Hi, _ = core.view_information(view, rv, tv, self.K, self.dist)
            res.gain = 1 - self._worst95(self.H + Hi) / self.worst95
            if res.gain >= rules.SAVE_GAIN:
                helps.append("uncertainty")
        if not helps:
            res.status = {"zone": "follow the arrow to the flashing area", "tilt": "turn the glowing edge toward the camera",
                          "more": "match the dashed outline", "done": "all done - press Q"}[step.kind]
            return res
        if moving:
            res.status = "hold still"
            return res
        res.saved, res.status = True, "SAVED - move on"
        before = len(self.remaining())
        self.saved.append(det)
        self.n_saved_here += 1
        self.last_save_t = time.monotonic() if still_override is None else -1e9
        self._refresh()
        after = self.remaining()
        self.steps_done += max(0, before - len(after))
        self.steps_total = self.steps_done + len(after)
        log.info("saved %s helps=%s corners=%d tilt=%s worst95=%.3f remaining=%s", name, helps, det.n,
                 None if res.tilt is None else round(res.tilt, 1), self.worst95, [s.title() for s in after])
        return res

    # ---------------------------------------------------------------- next best pose
    def suggest_pose(self):
        """Board outline (4 x 2 px) for the candidate pose that most reduces the worst uncertainty."""
        if self.target_pose is not None or self.H is None:
            return self.target_pose
        w, h = self.size
        bw = self.spec.squares_x * self.spec.square_mm
        d = bw * self.K[0, 0] / (0.5 * w)                      # board spans half the image width
        best, best_val = None, np.inf
        obj = self.detector.obj
        centre = self.outline_obj.mean(0)
        for fx in (0.25, 0.5, 0.75):
            for fy in (0.3, 0.5, 0.7):
                ray = core.unproject(self.K, self.dist, np.array([[fx * w, fy * h]]))[0]
                for ax, ang in [(None, 0), ("x", 40), ("x", -40), ("y", 40), ("y", -40)]:
                    rv = np.zeros(3) if ax is None else np.radians(ang) * (np.array([1, 0, 0]) if ax == "x" else np.array([0, 1, 0]))
                    R = cv2.Rodrigues(rv)[0]
                    tv = ray / np.linalg.norm(ray) * d - R @ centre
                    p = cv2.projectPoints(obj, rv, tv, self.K, self.dist)[0].reshape(-1, 2)
                    inside = (p[:, 0] >= 0) & (p[:, 0] < w) & (p[:, 1] >= 0) & (p[:, 1] < h)
                    if inside.mean() < 0.8:
                        continue
                    v = core.View("", np.arange(len(obj))[inside], obj[inside], p[inside])
                    Hi, _ = core.view_information(v, rv, tv, self.K, self.dist)
                    val = self._worst95(self.H + Hi)
                    if val < best_val:
                        best_val = val
                        best = cv2.projectPoints(self.outline_obj, rv, tv, self.K, self.dist)[0].reshape(-1, 2)
        self.target_pose = best
        return best


def core_same(a: Detection, b: Detection) -> bool:
    from .solve import is_same_pose
    return is_same_pose(a.ids, a.corners, b.ids, b.corners)


# ==================================================================== drawing
def instructions(step: Step) -> tuple[str, str]:
    """At most two short lines, physical and without left/right words: the screen points."""
    if step.kind == "zone":
        if step.target == "centre":
            return ("Hold the board in the middle, facing the camera.", "Fill about half the picture.")
        return ("Move the board so its corners reach into the flashing area.",
                "Let part of the board go off the edge - that is fine.")
    if step.kind == "tilt":
        return ("Turn the board so the GLOWING edge comes toward the camera,",
                "like opening a door, until the bar passes the white mark.")
    if step.kind == "more":
        return ("Move the board onto the dashed outline.", "A rough match is enough; it saves when it helps.")
    return ("DONE. Press Q to finish and calibrate.", "")


def _arrow(img, p0, p1, col):
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    if np.linalg.norm(p1 - p0) < 40:
        return
    q = p0 + 0.85 * (p1 - p0)
    cv2.arrowedLine(img, tuple(int(x) for x in p0), tuple(int(x) for x in q), (0, 0, 0), 12, cv2.LINE_AA, tipLength=0.15)
    cv2.arrowedLine(img, tuple(int(x) for x in p0), tuple(int(x) for x in q), col, 6, cv2.LINE_AA, tipLength=0.15)


def _text(img, s, org, scale, col, thick=2):
    cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thick + 3, cv2.LINE_AA)
    cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, scale, col, thick, cv2.LINE_AA)


def draw(gray: np.ndarray, g: Guide, r: FrameResult, blink: bool, mirror: bool = False) -> np.ndarray:
    h, w = gray.shape
    view = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    step = g.current()
    # ---- graphics, in image coordinates (flipped with the image when mirrored)
    shade = view.copy()
    shade[g.gap] = (0.6 * shade[g.gap] + 0.4 * np.array([0, 0, 120])).astype(np.uint8)       # all gaps: dim red
    target_pt = None
    if step.kind == "zone":
        zm = np.zeros_like(g.gap)
        for name, sl in quality.zone_slices(g.size):
            if name == step.target:
                zm[sl] = g.gap[sl]
        if blink:
            shade[zm] = (0, 0, 255)
        ys, xs = np.nonzero(zm)
        if len(xs):
            target_pt = (xs.mean(), ys.mean())
            cnts, _ = cv2.findContours(zm.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(shade, cnts, -1, RED, 3)
    cv2.addWeighted(shade, 0.7, view, 0.3, 0, view)
    if r.det.n:
        for x, y in r.det.corners.astype(int):
            cv2.circle(view, (x, y), 3, GREEN, -1)
    if r.quad is not None:
        cv2.polylines(view, [r.quad.astype(np.int32)], True, CYAN, 2, cv2.LINE_AA)
    board_c = r.det.corners.mean(0) if r.det.n else (w / 2, h / 2)
    if step.kind == "zone" and target_pt is not None:
        _arrow(view, board_c, target_pt, YELLOW)
    if step.kind == "tilt" and r.quad is not None:
        q = r.quad
        edges = [(q[i], q[(i + 1) % 4]) for i in range(4)]
        key = {"left": lambda e: (e[0][0] + e[1][0]), "right": lambda e: -(e[0][0] + e[1][0]),
               "top": lambda e: (e[0][1] + e[1][1]), "bottom": lambda e: -(e[0][1] + e[1][1])}[step.target]
        a, b = min(edges, key=key)
        cv2.line(view, tuple(a.astype(int)), tuple(b.astype(int)), YELLOW if blink else WHITE, 14, cv2.LINE_AA)
    if step.kind == "more":
        quad = g.suggest_pose()
        if quad is not None:
            for i in range(4):
                a, b = quad[i], quad[(i + 1) % 4]
                n = int(np.linalg.norm(b - a) / 20) + 1
                for k in range(0, n, 2):
                    p0, p1 = a + (b - a) * k / n, a + (b - a) * min(k + 1, n) / n
                    cv2.line(view, tuple(p0.astype(int)), tuple(p1.astype(int)), YELLOW, 4, cv2.LINE_AA)
            _arrow(view, board_c, quad.mean(0), YELLOW)
    if mirror:
        view = cv2.flip(view, 1)
    # ---- text, always readable
    if step.kind == "tilt":
        x0, y0, bw, bh = int(0.3 * w), int(0.12 * h), int(0.4 * w), 26
        right_way = r.tilt_dir == step.target
        val = (r.tilt or 0.0) if right_way else 0.0
        frac = min(val / 50.0, 1.0)
        cv2.rectangle(view, (x0, y0), (x0 + bw, y0 + bh), (50, 50, 50), -1)
        cv2.rectangle(view, (x0, y0), (x0 + int(frac * bw), y0 + bh), GREEN if val >= rules.TILT_DEG else YELLOW, -1)
        tx = x0 + int(rules.TILT_DEG / 50.0 * bw)
        cv2.line(view, (tx, y0 - 8), (tx, y0 + bh + 8), WHITE, 3)
        label = "tilt" if r.tilt is None or right_way or r.tilt < 10 else "tilt - other edge is nearer: turn the other way"
        _text(view, label, (x0, y0 - 10), 0.6, WHITE)
    col = GREEN if r.status.startswith("SAVED") else YELLOW if r.status.startswith("hold") else WHITE
    head = f"step {min(g.steps_done + 1, g.steps_total)} of {g.steps_total}" if step.kind != "done" else "done"
    cv2.rectangle(view, (0, 0), (w, 44), (0, 0, 0), -1)
    _text(view, head, (12, 30), 0.8, WHITE)
    _text(view, r.status, (260, 30), 0.8, col)
    if r.saturation > rules.SATURATION_WARN:
        _text(view, "too bright: lower exposure or screen brightness", (12, 72), 0.6, RED)
    l1, l2 = instructions(step)
    cv2.rectangle(view, (0, h - 78), (w, h), (0, 0, 0), -1)
    _text(view, l1, (12, h - 46), 0.75, GREEN if step.kind == "done" else YELLOW)
    _text(view, l2, (12, h - 14), 0.65, WHITE)
    return view


# ==================================================================== loops
def _beep():
    def go():
        try:
            import winsound
            winsound.Beep(1500, 80)
        except Exception:
            print("\a", end="", flush=True)
    threading.Thread(target=go, daemon=True).start()


def run_replay(spec: BoardSpec, frames: list[Path], out: Path, hfov: float, prior: list[Detection] = (),
               mirror: bool = False, fps: float | None = None, say=print) -> Guide:
    """Feed saved frames through the guide and write overlay_###.png. fps=None treats every frame as
    held still (frames saved by calibkit always were)."""
    from .detect import load_gray
    out.mkdir(parents=True, exist_ok=True)
    g0 = load_gray(frames[0])
    g = Guide(spec, g0.shape[::-1], hfov, saved=list(prior), n_prior=len(prior))
    for i, f in enumerate(frames):
        gray = load_gray(f)
        t = i / fps if fps else float(i)
        r = g.process(gray, t, still_override=None if fps else True, name=f"{f.parent.name}/{f.name}")
        if r.saved:
            say(save_line(g, r))
        cv2.imwrite(str(out / f"overlay_{i:03d}.png"), draw(gray, g, r, blink=True, mirror=mirror))
    return g


def save_line(g: Guide, r: FrameResult) -> str:
    nxt = g.current()
    return (f"saved #{len(g.saved):03d}  ({r.det.n} corners)   next: step {min(g.steps_done + 1, g.steps_total)} "
            f"of {g.steps_total}, {nxt.title()}")


def run_live(spec: BoardSpec, prof: dict, out: Path, prior: list[Detection] = (), index: int | None = None,
             say=print) -> Guide:
    from .camera import Camera
    cam = Camera(prof, index)
    say(f"camera: {cam.description}. Saving to {out}")
    out.mkdir(parents=True, exist_ok=True)
    gray = cam.read_gray()
    g = Guide(spec, gray.shape[::-1], prof.get("hfov_deg", 70.0), saved=list(prior), n_prior=len(prior))
    mirror = bool(prof.get("mirror", False))
    win = "calibkit capture   (Q finish, M mirror, S camera settings)"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    n = 0
    try:
        while True:
            gray = cam.read_gray()
            if gray is None:
                say("camera stopped sending frames")
                break
            r = g.process(gray, time.monotonic(), name=f"{out.name}/frame_{n:03d}.png")
            if r.saved:
                cv2.imwrite(str(out / f"frame_{n:03d}.png"), gray)
                n += 1
                _beep()
                say(save_line(g, r))
            cv2.imshow(win, draw(gray, g, r, blink=int(time.monotonic() * 3) % 2 == 0, mirror=mirror))
            k = cv2.waitKey(1) & 0xFF
            if k in (ord("q"), 27) or cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
                break
            if k == ord("m"):
                mirror = not mirror
            if k == ord("s"):
                cam.settings_dialog()
    finally:
        cam.release()
        cv2.destroyAllWindows()
    return g
