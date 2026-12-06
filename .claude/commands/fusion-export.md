---
description: Back up the Fusion cloud (all hubs/projects) to local disk as STEP + f3d, in resumable batches
argument-hint: "[destination folder] [project names, comma separated]"
---

Export the user's Autodesk Fusion cloud data with this repo. Follow CLAUDE.md exactly, especially
"Rules learned the hard way".

Arguments (optional): $ARGUMENTS
- First argument: destination folder (`DEST_ROOT`). Default: `~/FusionCloudExport`.
- Anything after it: project names to limit the export to (`PROJECT_FILTER`). Default: all projects.

Steps:
1. Check the `fusion_execute` tool exists. If not, tell the user to install and register the
   fusion360 MCP bridge (README → Setup) and restart Claude, then stop.
2. Send `claude/ping.py` via `fusion_execute`. Stop and explain if Fusion isn't reachable, nobody
   is signed in, or an export is already running.
3. If this destination has no `_manifest.csv` yet: send `claude/list_projects.py`, show the
   hubs/projects, and confirm the destination, filters and formats (default STEP + f3d) with the user.
4. Fill in `EXPORTER` (absolute path to `export/FusionCloudExport/FusionCloudExport.py` here) and
   `OVERRIDES` in a copy of `claude/launch_export.py`, and send it once.
5. Watch progress with `python claude/status.py "<DEST_ROOT>"` (background loop, every 2–5 minutes).
6. When a batch ends STOPPED by the batch limit or memory guard, restart Fusion with
   `scripts/restart-fusion.ps1` (Windows) / `scripts/restart-fusion-mac.sh` (macOS), ping, and
   launch again. Repeat until the state is COMPLETE.
7. Finish with: number of designs and files exported, total size on disk, and the failing/hung files
   with what to do about each.
