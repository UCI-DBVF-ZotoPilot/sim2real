# Overnight run, 2026-12-15

The user went to sleep at about 03:30 PST and asked for this chain:
1. A validation pass (speed and accuracy) against the original ISETCam setup, plus continuing research
   passes on accuracy and speed. This is prompt 07.
2. More realistic noise and jitter for a downward camera on a descending drone, using a reference video.
   This is prompt 08.
3. Decide what makes sense next, run it in its own thread, and end the night with an attempted render.
   VRAM use may go near max: 14-15 GiB measured, never above 15.

## Rollback point

The annotated tag `overnight-start-20261215` is local only:

| repo | commit |
|---|---|
| sim2real | 62205bc3392418b351b9492dbedeaad582a964e3 |
| payload_vision | 972a314667dadd2937f52830be54ebf618ff5030 |
| tracking_tests | 50eb6c75cc9f360f3604d6122478b463931eaadb (this commit holds leftover trajectory CSVs) |
| pbrt-v4-cu129 | 367b3d9b4532726c273a95c7f6adae0f921518d0 |
| ProtoCam | e2732db8851ea1940b05e08a08dfe45b7e28c59d |

To roll back one repo:

```powershell
git -C <repo> reset --hard overnight-start-20261215
```

Untracked files and the videos are left untouched.

## Progress

Each session appends a dated section below.
