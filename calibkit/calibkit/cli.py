"""calibkit: camera calibration in four verbs.

  calibkit board screen ipad_pro_11_m2        make a target (or: board paper letter; board list)
  calibkit capture --board B.json             guided capture: follow the screen, it saves by itself
  calibkit solve FOLDER [FOLDER...]           intrinsics + uncertainty + verdict
  calibkit check CAL.json [--frames F | --against OTHER.json]
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from . import rules


def _logfile(out: Path, name: str):
    out.mkdir(parents=True, exist_ok=True)
    h = logging.FileHandler(out / name, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(name)s %(message)s"))
    root = logging.getLogger("calibkit")
    root.setLevel(logging.INFO)
    root.addHandler(h)


def _board_for(folders: list[Path], given: Path | None):
    from .board import BoardSpec
    if given:
        return BoardSpec.load(given), given
    for f in folders:
        if (Path(f) / "board.json").exists():
            return BoardSpec.load(Path(f) / "board.json"), Path(f) / "board.json"
    raise SystemExit("Which board? Pass --board <board.json> (the JSON written by `calibkit board`).")


def cmd_board(a):
    from .board import devices, make_paper, make_screen
    dv = devices()
    if a.kind == "list" or not a.name:
        for kind in ("screen", "paper"):
            for k, v in dv[kind].items():
                print(f"  calibkit board {kind} {k:22s} {v['label']}")
        return
    out = Path(a.out)
    path, js, msg = (make_screen if a.kind == "screen" else make_paper)(a.name, out)
    print(msg)
    print(f"wrote {path} and {js}")


def cmd_capture(a):
    from .board import BoardSpec
    from .camera import load_profile
    from .capture import run_live, run_replay
    from .detect import detect_folders, frame_files
    from .solve import dedupe, solve, summary_lines, write_outputs
    spec = BoardSpec.load(a.board)
    out = Path(a.out) if a.out else Path("captures") / datetime.now().strftime("%Y%m%d_%H%M%S")
    _logfile(out, "capture.log")
    prior = []
    if a.extend:
        prior, _ = dedupe([d for d in detect_folders(spec, a.extend) if d.n >= rules.MIN_CORNERS])
        print(f"starting from {len(prior)} poses already in {', '.join(map(str, a.extend))}")
    prof = load_profile(a.profile)
    if a.mirror:
        prof["mirror"] = True
    if a.replay:
        g = run_replay(spec, frame_files([a.replay]), out, prof.get("hfov_deg", 70.0), prior, prof.get("mirror", False))
        print(f"replay: {len(g.saved) - g.n_prior} of the frames would be saved; overlays in {out}")
        return
    spec.save(out / "board.json")
    g = run_live(spec, prof, out, prior, a.index)
    if g.n_saved_here == 0 and not prior:
        print("nothing saved")
        return
    folders = list(a.extend or []) + ([out] if g.n_saved_here else [])
    print("calibrating...")
    res = solve(spec, folders, say=lambda *x: None)
    cal = write_outputs(res, spec, folders, out / "calibration")
    print("\n".join(summary_lines(res)))
    print(f"wrote {cal / 'intrinsics.json'} and report.png")


def cmd_solve(a):
    from .solve import solve, summary_lines, write_outputs
    spec, _ = _board_for(a.folders, a.board)
    out = Path(a.out) if a.out else Path(a.folders[-1]) / "calibration"
    _logfile(out, "solve.log")
    res = solve(spec, a.folders, models=a.models, budget=a.budget_px)
    write_outputs(res, spec, a.folders, out)
    print("\n".join(summary_lines(res)))
    print(f"wrote {out / 'intrinsics.json'} and {out / 'report.png'}")


def cmd_check(a):
    from .check import check_against, check_frames, load_cal
    cal = load_cal(a.cal)
    if a.frames:
        spec, _ = _board_for(a.frames, a.board)
        line, info = check_frames(cal, spec, a.frames, a.budget_px)
    elif a.against:
        line, info = check_against(cal, load_cal(a.against), a.budget_px)
    else:
        d = cal.extra["json"]
        line = d.get("verdict") or "This file has no verdict (not made by calibkit): use --frames or --against."
    print(line)


def cmd_profiles(a):
    from .camera import list_profiles, load_profile
    for p in list_profiles():
        print(f"  {p:18s} {load_profile(p).get('label', '')}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="calibkit", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("board", help="make a calibration target (screen PNG or exact-scale PDF)")
    b.add_argument("kind", choices=["screen", "paper", "list"])
    b.add_argument("name", nargs="?", help="device or paper size, see `calibkit board list`")
    b.add_argument("--out", default="boards")
    b.set_defaults(fn=cmd_board)

    c = sub.add_parser("capture", help="guided capture; saves frames by itself and calibrates at the end")
    c.add_argument("--board", type=Path, required=True)
    c.add_argument("--profile", default="b0332_windows", help="camera profile (calibkit profiles), or a .toml path")
    c.add_argument("--index", type=int, help="override the profile's camera index")
    c.add_argument("--out", type=Path, help="default: captures/<date_time>")
    c.add_argument("--extend", type=Path, nargs="+", help="earlier capture folders to build on (only the gaps are asked for)")
    c.add_argument("--mirror", action="store_true", help="mirrored preview (natural when you face the camera)")
    c.add_argument("--replay", type=Path, help="no camera: run saved frames through the guide, write overlay images")
    c.set_defaults(fn=cmd_capture)

    s = sub.add_parser("solve", help="calibrate from capture folders")
    s.add_argument("folders", type=Path, nargs="+")
    s.add_argument("--board", type=Path, help="default: board.json in a capture folder")
    s.add_argument("--out", type=Path, help="default: <last folder>/calibration")
    s.add_argument("--models", nargs="+", default=["standard", "rational"], choices=["standard", "rational", "thin_prism"])
    s.add_argument("--budget-px", type=float, default=rules.BUDGET_PX, help=argparse.SUPPRESS)
    s.set_defaults(fn=cmd_solve)

    k = sub.add_parser("check", help="validate a calibration")
    k.add_argument("cal", type=Path, help="intrinsics.json")
    k.add_argument("--frames", type=Path, nargs="+", help="new capture folder(s) to test against")
    k.add_argument("--against", type=Path, help="another intrinsics.json to compare with")
    k.add_argument("--board", type=Path)
    k.add_argument("--budget-px", type=float, default=rules.BUDGET_PX, help=argparse.SUPPRESS)
    k.set_defaults(fn=cmd_check)

    p = sub.add_parser("profiles", help="list camera profiles")
    p.set_defaults(fn=cmd_profiles)

    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    a.fn(a)


if __name__ == "__main__":
    main()
