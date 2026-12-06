# CLAUDE.md — running a Fusion cloud export

This repo backs up everything in a person's Autodesk Fusion cloud (Fusion Team hubs) to their disk:
every design as STEP and/or a full `.f3d` archive, plus every uploaded file as-is, in the same
hub / project / folder tree. You drive it through the **fusion360** MCP server
([ndoo/fusion360-mcp-bridge](https://github.com/ndoo/fusion360-mcp-bridge)), which gives you
`fusion_execute` (run Python inside Fusion).

The slash command `/fusion-export` in `.claude/commands/` walks through the same steps.

## Files

| File | Runs where | Purpose |
|---|---|---|
| `export/FusionCloudExport/FusionCloudExport.py` | inside Fusion | The exporter. CONFIG block at the top. Resumable. |
| `claude/ping.py` | `fusion_execute` | Health check: version, signed-in user, export running?, memory |
| `claude/list_projects.py` | `fusion_execute` | Lists hubs and projects (to pick filters) |
| `claude/launch_export.py` | `fusion_execute` | Starts one batch in the background and returns at once |
| `claude/status.py` | normal shell Python | Reads the export folder and reports progress, state and failures |
| `scripts/restart-fusion.ps1` / `restart-fusion-mac.sh` | shell | Restarts Fusion between batches and waits for the bridge |
| `scripts/patch-bridge-startup.py` | shell | One-off: stops the bridge's startup popup that blocks restarts |

## How to send a snippet

Read the snippet file, edit the variables at its top in your copy (never edit the repo file for
one run), and pass the whole text as the `script` argument of `fusion_execute`. The bridge provides
`app`, `ui` and `adsk`. In `launch_export.py`, set `EXPORTER` to the absolute path of
`export/FusionCloudExport/FusionCloudExport.py` in this clone, and put per-run settings
(`DEST_ROOT`, `PROJECT_FILTER`, `DESIGN_FORMATS`, `DRY_RUN`, ...) in `OVERRIDES`.

## The batch loop

1. `ping.py` → must print `pong` and `signed in as` a real user. If the tool errors, Fusion or the
   bridge add-in is not running: ask the person to start Fusion and run FusionMCPBridge
   (Utilities → Add-Ins). If `export running: True`, do not launch again.
2. First time only: run `list_projects.py`, agree filters and destination with the person, and
   suggest a `DRY_RUN: True` batch to see the scale in `_manifest.csv` (it opens nothing).
3. `launch_export.py` → prints `started -> <folder>`. Send it **once**.
4. Poll with `python claude/status.py "<DEST_ROOT>"` every few minutes (use the Monitor tool or a
   background wait loop; don't spam). The batch is over when `_summary.txt` exists (state line
   `COMPLETE` or `STOPPED (...)`) or `_CRASH.txt` appears.
5. If `STOPPED (batch limit…)` or `STOPPED (memory guard…)`: restart Fusion with
   `scripts/restart-fusion.ps1` (Windows) or `scripts/restart-fusion-mac.sh`, then go to step 1.
   Each batch skips everything already on disk, so repeating is always safe.
6. When `COMPLETE`, report: counts, total size, and the "Failing files" list from `status.py`.

To stop a running batch cleanly, create an empty file named `_STOP` in `DEST_ROOT`; it stops after
the current file. (The progress dialog in Fusion also has a Stop button.)

## Rules learned the hard way

- **Never define `run()` in a snippet.** The bridge auto-calls `run(None)` if it exists, so the
  export would start twice. `launch_export.py` uses a custom event instead.
- **Don't run the export inside a `fusion_execute` call directly.** Calls time out after ~30 s; the
  export takes minutes to hours. The custom-event pattern returns immediately.
- **Only launch after a successful ping.** A request queued while Fusion is still starting can be
  delivered twice.
- **Fusion leaks memory with every opened document.** That is why batches stop after
  `MAX_OPENS_PER_RUN` (150) opens or `MAX_FUSION_MEM_GB` (12 GB, Windows only). Don't raise these
  much; a big mesh can push Fusion into the page file and fill the system drive.
- **3D scans / meshes can hang Fusion.** Designs whose name contains anything in
  `SKIP_NAME_PATTERNS` (default `"scan"`) are skipped. If Fusion hangs or dies mid-file, the next
  run moves that file into `_hung_files.txt` and skips it from then on. To retry it, delete its line.
- **Drawings (.f2d) are off by default** (`EXPORT_DRAWINGS = False`); opening them has crashed Fusion.
  Do them as a separate pass with `OVERRIDES = {"EXPORT_DRAWINGS": True, "DESIGN_FORMATS": []}`.
- **Force-closing Fusion brings up a modal "Recovered Documents" dialog** on the next start, which
  blocks the bridge. The restart scripts close Fusion cleanly first. If the dialog appears, ask the
  person to click **Close**. Never pick Delete: it may hold their real unsaved work.
- **The bridge's own startup popup also blocks restarts.** Run `python scripts/patch-bridge-startup.py`
  once (it swaps the popup for a log line) and tick *Run on Startup* for the add-in.
- Never close a document the person already had open; the exporter only closes what it opened.
- Electronics files (`.fsch`, `.fbrd`, `.flbr`) can't be exported through the API; they are logged as
  `skipped-unsupported`.
- Typical failures you will see in the list, and what they mean:
  - `... is not a valid zip package`: the local cache copy is corrupt. Opening the design once in
    Fusion by hand usually fixes it; then re-run.
  - `InternalValidationError`: Fusion couldn't load the design via the API; export it by hand.
  - `skipped: Fusion hung/closed on this file`: see `_hung_files.txt` above.

## Privacy

The export folder contains the person's (or their clients') design IP. Don't upload it, paste file
lists into external services, or commit it. `.gitignore` already excludes `.step`, `.f3d` and the
default `FusionCloudExport/` folder.
