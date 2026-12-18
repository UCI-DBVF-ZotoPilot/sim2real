# Handoff: continuing DBVF work in a Claude project (cloud + local sessions)

**Plain summary.** From 2026-12-16 the three DBVF repos are worked on from one Claude project, which has
both cloud sessions and local sessions. The work splits three ways:
- **Cloud sessions:** code, docs, analysis and writing.
- **The desktop:** a local session sets the machine up from this file, then does all GPU rendering.
- **The bench laptop:** camera tuning with real photos stays local only. Real frames never reach git,
  the cloud or a cloud chat.

Read this, then [`../CLAUDE.md`](../CLAUDE.md) (rules and a map of the three repos), then the "Now"
section of [`../RESUME.md`](../RESUME.md).

## 1. The repos

All three are **public** in the `UCI-DBVF-ZotoPilot` GitHub org (since 2026-12-16; recreated that day with
clean history).

| GitHub repo | local folder (names matter) | role |
|---|---|---|
| `sim2real` | `sim2real` | engine: scene writers, pbrt patches, the B0332 camera model, scoring |
| `payload-vision` | `payload_vision` | flight-side ring detector |
| `tracking-tests` | `tracking_tests` | studies, results, reports |

Clone them side by side in one folder, e.g. `%USERPROFILE%\projects\dbvf_studies\`. Scripts find each other
as `..\sim2real`, `..\payload_vision` and `..\tracking_tests`.

**Clones from before 2026-12-16 are invalid.** History was rewritten and the GitHub repos recreated.
Don't pull into an old clone and never push from one: rename it (e.g. `dbvf_studies_old`), clone fresh, and
copy over only untracked work you still need, such as `work/` and `frame_following/renders/`.

## 2. Where each kind of work happens

| work | where | why |
|---|---|---|
| Code, docs, reports, scoring scripts, literature, analysis of committed data | cloud sessions | needs only the repos |
| Rendering and sweeps (pbrt on the GPU, MATLAB + ISETCam) | **desktop**, local session | needs the GPU, MATLAB and the local pbrt build |
| Camera tuning and calibration with real frames | **bench laptop**, local session | the frames can show a room or people (section 5) |
| Pushing | whichever machine made the commit, only when the user asks | rules in `CLAUDE.md` |

Cloud sessions can't render: there is no GPU, MATLAB or pbrt there. They can read results that a local
session has committed and pushed.

## 3. Privacy rules (every session, every machine)

The repos are public, so everything pushed is world-readable and stays in history forever.
- **Never commit or upload real camera frames, photos, screenshots or videos.** That covers B0332
  captures, phone photos, dark and flat frames, and screenshots of any app or desktop. Renders, plots and
  diagrams are fine. Every repo's `.gitignore` excludes `captures/` and `*.mp4` as a backstop, not as
  permission.
- **No personal identifiers in files or commits:** no personal email addresses, no Windows usernames in
  paths (write `%USERPROFILE%`, `$env:USERPROFILE` or relative paths), and no phone serials, hostnames,
  IPs, Wi-Fi names or home locations.
- **Commit identity:** in each repo, set
  `git config user.email 46701665+sam6fa50@users.noreply.github.com` (the GitHub no-reply address). The
  machine's global address may be something else; check with `git config user.email` before the first
  commit.
- **Before every push,** run this in each repo:
  ```powershell
  git diff --stat '@{u}..HEAD'
  git log '@{u}..HEAD' --format='%an <%ae>'
  git diff '@{u}..HEAD' | Select-String -Pattern '@gmail\.com', 'Users[\\/]+(?![%$<.])[A-Za-z0-9._-]+'
  git diff --name-only '@{u}..HEAD' | Select-String -Pattern '\.(png|jpe?g|heic|mp4|mov|npz|npy|mat|raw|dng)$'
  ```
  Every author must be the no-reply address. The pattern search must print nothing. Open and look at
  every image the last command lists before pushing it.
- **SSH prompts:** the user's SSH agent asks for approval on every SSH connection. Never loop or retry SSH
  git operations. Do one push at a time. For anything bulk or retried, push over HTTPS with the `gh` login
  for that one command:
  ```powershell
  git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push https://github.com/UCI-DBVF-ZotoPilot/<repo>.git main
  ```
  This network drops large uploads (100+ MB). Push in commit-sized chunks over HTTPS, never over SSH.
- Sign-ins (GitHub, MathWorks, NVIDIA developer) are done by the user, never by Claude.

## 4. Desktop: setup a local session can do from this file

The goal is to render on the desktop's GPU with exactly the laptop's renderer. Do the steps in order;
each ends in a check. Stop and report if a check fails.

**Automated:** [`../setup/windows/setup_workstation.ps1`](../setup/windows/setup_workstation.ps1) does steps 2-4 (and installs the
toolchain), with the user doing only the sign-ins. How to run it: [`CLAUDE_PROJECT.md`](CLAUDE_PROJECT.md),
"Task 1". The manual steps below stay as the reference for what it does.

1. **The user signs in first:** `gh auth login` (GitHub). MATLAB's licence, and the NVIDIA developer
   account for OptiX, come up in step 4.
2. **Clone** (section 1; public, so HTTPS needs no key):
   ```powershell
   mkdir $env:USERPROFILE\projects\dbvf_studies -Force; cd $env:USERPROFILE\projects\dbvf_studies
   git clone https://github.com/UCI-DBVF-ZotoPilot/sim2real.git sim2real
   git clone https://github.com/UCI-DBVF-ZotoPilot/payload-vision.git payload_vision
   git clone https://github.com/UCI-DBVF-ZotoPilot/tracking-tests.git tracking_tests
   foreach ($r in 'sim2real','payload_vision','tracking_tests') { git -C $r config user.email 46701665+sam6fa50@users.noreply.github.com }
   ```
   **Check:** `git -C sim2real log -1 --oneline` shows the same commit as `main` on GitHub.
3. **Remotes:** the rules call the remote `dbvf`. Rename it with `git -C <repo> remote rename origin dbvf`
   in each repo.
4. **Toolchain:** follow [`HANDOFF_test_render.md`](HANDOFF_test_render.md) **section 2**, steps 1-7
   (MATLAB R2026b with its toolboxes; ISETCam and ISET3d at the pinned commits; Python venv with
   `payload_vision` and the pinned OpenCV; pbrt through
   [`../renderer/SETUP_WINDOWS_GPU.md`](../renderer/SETUP_WINDOWS_GPU.md); `config/sim2real.local.json`;
   K16 environment). Two updates to that file:
   - The pbrt tree check is `git rev-parse HEAD^{tree}` = **`53877ce5d76068dbec9ca3e81eae55bb9c6100ac`**
     (`9b82980` before patches 0012-0013 and `6a0d5da` before patch 0011, both 2026-12-18, `30c879a` before 2026-12-15).
   - Its section 1 shows `git@github.com:` clone URLs. The HTTPS URLs above are fine too.
5. **Safety:** [`HANDOFF_test_render.md`](HANDOFF_test_render.md) section 3 and the GPU rules in
   `CLAUDE.md`:
   - one render at a time;
   - never kill pbrt or MATLAB; stop with `sim2real\work\STOP_SWEEP`;
   - every render goes through `s2r.renderLocal`'s gates;
   - check the event log before GPU work.
6. **Prove it small:** run `tests\renderer_check` (it must say IDENTICAL or CLOSE), then option A and one
   frame of option C from `HANDOFF_test_render.md` section 4, then `tests\regression\run.py check --matlab`.
7. **Then the work, in order** (details in `RESUME.md` "Next"):
   1. Finish the time-of-day sweep: `HANDOFF_test_render.md` section 6 (8 jobs, 368 frames, in
      `tracking_tests\frame_following\time_of_day\jobs_remaining.csv`). The laptop's 752 finished frames
      are not in git; they stay on the laptop.
   2. Score the sweep (`eval_tod.py`) and write `tracking_tests/frame_following/results/time_of_day/report.md`.
      The report must say which GPU rendered which jobs. Scoring needs all 1,120 frames on one machine:
      either the laptop zips its 752 frames to the desktop over the local network or a USB drive (not a
      cloud upload), or the desktop zips its 8 job folders back to the laptop. Ask the user which.
   3. CPU/GPU pipelining: [`prompts/10-cpu-gpu-pipelining.md`](prompts/10-cpu-gpu-pipelining.md).

## 5. Bench laptop: camera tuning stays local

The camera work uses real B0332 frames of whatever the camera sees, which may include a room or people.
It runs only on the bench laptop, in a local session.
- **Protocol:** [`sensor/calibration_20261216/PROTOCOL.md`](sensor/calibration_20261216/PROTOCOL.md).
  Kit: `SHOPPING.md`. Record results in a copy of `RESULTS_TEMPLATE.md`.
- **Frames go to `%TEMP%\sim2real\captures\...`,** outside every repo. Run commands from `%TEMP%`, as
  the protocol says. Never point `--out` into a repo.
- **What may leave the laptop:** derived numbers only. That means fitted intrinsics, noise and response
  fits, tone curves, MTF/blur values and their plots, once the user has looked at them. These go to git
  through normal commits. Before committing, replace absolute capture paths inside JSON (tools write
  e.g. `C:\Users\<name>\AppData\Local\Temp\...`) with `%TEMP%\...`.
- **Claude on the laptop** should read frame statistics, not look at frames, unless the user asks.
  Never paste or attach a frame or preview screenshot into any chat. Delete local chats about the bench
  session when done, per the user's preference.
- **When finished:** keep the raw captures only as long as the user wants. They stay out of git,
  bundles and cloud folders. Calibration results then feed into the twin (RESUME "Next" item 5).
  Results-driven changes to the camera model need the user's decision (`CLAUDE.md`: camera parameters
  stay unchanged unless the user decides otherwise).

## 6. Left for the user to decide

- A licence. There is none yet, so the public code is "all rights reserved".
- Collaborator access. divyaprs-chungus was re-invited with read access on 2026-12-16 and must accept;
  org members have access through the org.
- Pushes, visibility changes and deleting anything on GitHub.
