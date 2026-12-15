"""Sun elevation, azimuth and clear-sky illuminance for a list of local times at the venue.

Re-uses s2r.scene.field's NOAA sun position (SURVICE ATO, Harford Airport, EDT) and its clear-sky
illuminance (Kasten air mass, same sky fraction), so every time of day is lit exactly like the default
11:00 field scene apart from the sun's position and strength.

    .venv/Scripts/python.exe -m s2r.scene.sun_schedule [--date 2027-04-07] [--times 08:00 09:00 ...]
                                                       [--every-h 1 --from 08:00 --to 18:00] [--out sun.json]

Writes a JSON list, one entry per time: local_time_edt, sun_elevation_deg, sun_azimuth_deg,
illuminance_lux, direct_horizontal_lux, sky_fraction. MATLAB passes [elevation azimuth lux] to
s2r.renderPayloadPoses(..., 'Sun', ...).

Limits (APPROXIMATE, same as the field scene): the sun and sky spectra are fixed (AM1.5) at every
elevation, and the sky is a uniform dome whose radiance follows the direct horizontal light (constant
sky fraction). Low morning/evening sun is really redder and its shadows relatively brighter.
"""
import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

from s2r.scene.field import clear_sky_illuminance, sun_position

FLY_OFF = ("2027-04-06", "2027-04-09")   # RFP v2: Fly-Off dates at the venue


def schedule(date, times, sky_fraction=0.18):
    out = []
    for hm in times:
        local = datetime.strptime(f"{date} {hm}", "%Y-%m-%d %H:%M")
        el, az = sun_position(local)
        e_total, e_direct = clear_sky_illuminance(el, sky_fraction) if el > 0 else (0.0, 0.0)
        out.append(dict(local_time_edt=f"{date} {hm}", sun_elevation_deg=round(el, 3), sun_azimuth_deg=round(az, 3),
                        illuminance_lux=round(e_total, 1), direct_horizontal_lux=round(e_direct, 1),
                        sky_fraction=sky_fraction))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", default="2027-04-07", help="the sun moves < 1 deg between Apr 6 and Apr 9")
    ap.add_argument("--times", nargs="*", help="local times HH:MM (EDT); overrides --from/--to/--every-h")
    ap.add_argument("--from", dest="t0", default="08:00")
    ap.add_argument("--to", dest="t1", default="18:00")
    ap.add_argument("--every-h", type=float, default=1.0)
    ap.add_argument("--sky-fraction", type=float, default=0.18, help="as s2r.scene.field")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    times = a.times
    if not times:
        t = datetime.strptime(a.t0, "%H:%M"); end = datetime.strptime(a.t1, "%H:%M")
        times = []
        while t <= end:
            times.append(t.strftime("%H:%M")); t += timedelta(hours=a.every_h)
    s = schedule(a.date, times, a.sky_fraction)
    text = json.dumps(s, indent=1)
    if a.out:
        a.out.write_text(text)
    for e in s:
        print(f"{e['local_time_edt']}  el {e['sun_elevation_deg']:6.2f}  az {e['sun_azimuth_deg']:6.2f}  "
              f"{e['illuminance_lux'] / 1000:6.1f} klx")


if __name__ == "__main__":
    main()
