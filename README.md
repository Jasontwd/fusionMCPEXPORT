# fusionMCPEXPORT — back up your whole Fusion cloud with Claude

Export **every design in your Autodesk Fusion cloud** (all hubs, projects and folders) to your own
disk as **STEP** and/or full **`.f3d` archives** (with timeline/history). Files you uploaded (STEP,
STL, PDF, images…) are downloaded as-is. You ask Claude Code to do it, and it runs the export in
batches, restarts Fusion when needed, and reports what failed.

```
Claude Code ──MCP──▶ fusion360 bridge ──HTTP──▶ FusionMCPBridge add-in ──▶ Fusion API
                                                                           │
          claude/status.py ◀── _manifest.csv, _export.log, _summary.txt ◀──┘ export folder
```

The result mirrors your cloud:

```
FusionCloudExport/
├── <Hub name>/
│   └── <Project>/
│       └── <Folder>/<Sub-folder>/
│           ├── Bracket.step
│           ├── Bracket.f3d
│           └── datasheet.pdf
├── _manifest.csv     one row per file: status, path, version, date modified, error note
├── _export.log       timestamped log with full error tracebacks
├── _summary.txt      result of the last batch: COMPLETE or STOPPED (reason) + counts
└── _hung_files.txt   files Fusion hung on (skipped in later runs)
```

**Proven on a real hub:** about 1,950 designs exported as both STEP and f3d (19 GB) on Windows 11,
in batches of 150, with 4 failures (all reported by name). The macOS restart helper has not been
tested yet.

---

## Why batches?

Fusion keeps leaking memory with every design it opens, and some files (meshes, scans, broken
cache copies) hang it. So the exporter:

- stops cleanly after **150 opened designs** or when Fusion passes **12 GB** of memory (Windows);
- **skips everything already on disk**, so every new run picks up where the last one stopped;
- remembers any file Fusion hung on and **skips it next time** instead of hanging again;
- never closes a document you already had open.

Claude restarts Fusion between batches and runs the next one until it reports `COMPLETE`.

---

## Requirements

| | |
|---|---|
| Autodesk Fusion | Signed in to the account whose cloud you want to back up |
| [Claude Code](https://claude.com/claude-code) | CLI, desktop app or VS Code extension |
| Python 3.10+ | For the MCP bridge and `claude/status.py` |
| Disk space | Roughly 10 MB per design for STEP + f3d. Run a dry run first (below) to count designs |
| OS | Windows (tested). macOS should work: the exporter is cross-platform, but the memory guard is Windows-only and `restart-fusion-mac.sh` is untested |

---

## Setup (one time, about 10 minutes)

### 1. Install the Fusion MCP bridge

This repo uses [ndoo/fusion360-mcp-bridge](https://github.com/ndoo/fusion360-mcp-bridge) (MIT) to
let Claude run Python inside Fusion. On macOS, its `scripts/quickstart-mac.sh` does all of this
for you. On **Windows** (PowerShell):

```powershell
git clone https://github.com/ndoo/fusion360-mcp-bridge.git $HOME\tools\fusion360-mcp-bridge
cd $HOME\tools\fusion360-mcp-bridge
python -m venv .venv
.venv\Scripts\pip install -r mcp-server\requirements.txt

# shared secret (written by Python so the file is plain ASCII, not UTF-16)
python -c "import secrets, pathlib; pathlib.Path.home().joinpath('.fusion-mcp-secret').write_text(secrets.token_hex(32))"

# install the Fusion add-in
Copy-Item -Recurse fusion-addin\FusionMCPBridge "$env:APPDATA\Autodesk\Autodesk Fusion 360\API\AddIns\"

# register it with Claude Code for all folders
claude mcp add fusion360 --scope user -- "$HOME\tools\fusion360-mcp-bridge\.venv\Scripts\python.exe" "$HOME\tools\fusion360-mcp-bridge\mcp-server\server.py"
```

### 2. Clone this repo and patch the add-in's startup popup

```powershell
git clone https://github.com/Jasontwd/fusionMCPEXPORT.git $HOME\tools\fusionMCPEXPORT
cd $HOME\tools\fusionMCPEXPORT
python scripts\patch-bridge-startup.py
```

The patch replaces the add-in's "FusionMCPBridge started" message box with a log line. Without it,
every automatic restart of Fusion stops at that box until someone clicks OK. The script keeps a
`.bak` copy and is safe to run twice.

### 3. Start the add-in in Fusion

Open Fusion → **Utilities → Add-Ins** (`Shift+S`) → **My Add-Ins** → **FusionMCPBridge** → **Run**,
and tick **Run on Startup** so it comes back after each restart.

### 4. Check it

Restart Claude Code (MCP servers load at startup), open it in the `fusionMCPEXPORT` folder, and ask:

> Run claude/ping.py in Fusion

You should see `pong`, your Fusion version and `signed in as <you>`.

---

## Use it

Open Claude Code in the repo folder and type:

```
/fusion-export
```

or with a destination and specific projects:

```
/fusion-export D:\FusionBackup Bracket, Enclosure
```

Or just ask in your own words, for example:

> Back up my entire Fusion cloud to D:\FusionBackup as STEP and f3d. Restart Fusion between
> batches and tell me what failed at the end.

Claude reads [CLAUDE.md](CLAUDE.md), lists your hubs and projects, confirms the destination with you,
and then runs batches until done. You can keep working while it runs, but **leave Fusion alone**:
it will be opening and closing designs.

### Useful variations

| Ask Claude for… | What it sets |
|---|---|
| "Do a dry run first" | `DRY_RUN: True`: writes `_manifest.csv` of what *would* be exported, opens nothing |
| "STEP only" | `DESIGN_FORMATS: ["step"]` (faster and smaller than f3d) |
| "Only the Bracket project" | `PROJECT_FILTER: ["Bracket"]` |
| "Skip the Archive folders" | `SKIP_FOLDERS: ["Archive"]` |
| "Now export the drawings as PDF" | `EXPORT_DRAWINGS: True, DESIGN_FORMATS: []` (a separate pass; see Limitations) |
| "How's the export going?" | runs `python claude/status.py <folder>` |
| "Stop the export" | creates `_STOP` in the folder; it stops after the current file |

To refresh a backup later, run the same export again. Only designs that are missing on disk are
exported. Note that it does **not** re-export designs that changed in the cloud since; delete the
local copy (or use a new destination) to force a fresh export.

### Without Claude

The exporter is a normal Fusion script. In Fusion: **Utilities → Scripts and Add-Ins → Scripts →
(+)** → choose `export/FusionCloudExport` → **Run**. Edit the CONFIG block at the top of
`FusionCloudExport.py` first. A progress dialog with a **Stop** button shows while it runs. When a
batch stops, restart Fusion and run it again.

---

## What's in the repo

```
export/FusionCloudExport/
  FusionCloudExport.py        the exporter (runs inside Fusion; CONFIG block at the top)
  FusionCloudExport.manifest  makes the folder a Fusion script
claude/
  ping.py                     health check, sent through fusion_execute
  list_projects.py            lists hubs + projects, sent through fusion_execute
  launch_export.py            starts one batch in the background, sent through fusion_execute
  status.py                   progress report from the export folder (plain Python)
scripts/
  restart-fusion.ps1          clean Fusion restart + wait for the bridge (Windows)
  restart-fusion-mac.sh       same for macOS (untested)
  patch-bridge-startup.py     removes the bridge add-in's blocking startup popup
.claude/commands/fusion-export.md   the /fusion-export slash command
CLAUDE.md                     the full procedure and gotchas Claude follows
```

### Settings (top of `FusionCloudExport.py`)

| Setting | Default | Meaning |
|---|---|---|
| `DEST_ROOT` | `~/FusionCloudExport` | Where files go |
| `HUB_FILTER` | `None` | List of hub names, or `None` for all |
| `PROJECT_FILTER` | `None` | List of project names, or `None` for all |
| `DESIGN_FORMATS` | `["step", "f3d"]` | Formats for each design |
| `SKIP_FOLDERS` | `[]` | Folder names to skip, along with everything inside them |
| `SKIP_NAME_PATTERNS` | `["scan"]` | Design names containing these are skipped (scans can hang Fusion) |
| `EXPORT_DRAWINGS` | `False` | Export `.f2d` drawings as PDF |
| `DRY_RUN` | `False` | Only write the manifest |
| `MAX_OPENS_PER_RUN` | `150` | Designs opened per batch before stopping |
| `MAX_FUSION_MEM_GB` | `12` | Stop the batch above this memory use (Windows) |

When Claude runs the export, it sets these per run in `claude/launch_export.py`, so you don't need
to edit the exporter.

---

## Limitations and known problems

- **Changed designs aren't re-exported.** A design is skipped if its file already exists locally,
  whatever its cloud version.
- **Drawings are off by default.** Opening `.f2d` drawings through the API has crashed Fusion.
  Export them in a separate pass, and expect to restart Fusion more often.
- **Electronics** (`.fsch`, `.fbrd`, `.flbr`) and other non-design Fusion types can't be exported
  through the API. They are listed in the manifest as `skipped-unsupported`.
- **Some designs fail**, and `status.py` lists each one:
  - `not a valid zip package`: Fusion's local cache copy is corrupt. Open the design once by hand,
    then re-run.
  - `InternalValidationError`: Fusion can't load it through the API. Export it by hand.
  - `hung/closed on this file`: Fusion froze on it. Delete its line from `_hung_files.txt` to retry.
- **Leave Fusion alone while a batch runs.** The exporter opens and closes designs in the
  foreground.
- **"Recovered Documents" dialog after a crash:** click **Close**, never **Delete**. It may hold
  your real unsaved work.
- Only what your Autodesk account can see is exported. Names that are invalid on disk are cleaned up
  (`a/b` → `a_b`). Two cloud files with the same name in one folder get a `__v<version>_<id>` suffix.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Claude has no `fusion_execute` tool | Bridge not registered, or Claude Code was not restarted after `claude mcp add`. Run `claude mcp list` |
| `Cannot connect to Fusion 360` | Fusion isn't open, or the FusionMCPBridge add-in isn't running |
| `401 Unauthorized` | `~/.fusion-mcp-secret` changed after the add-in started. Restart Fusion |
| Fusion restarted but the bridge never answers | A dialog is open (startup popup → run `patch-bridge-startup.py`; Recovered Documents → click Close) |
| Batch always stops at once with the memory guard | Fusion is already above `MAX_FUSION_MEM_GB` at start; restart it, or close other open designs |
| `_CRASH.txt` in the export folder | The exporter itself failed; the traceback is in that file |

## Privacy

Your export contains your design IP (and possibly your clients'). Nothing in this repo sends it
anywhere; everything stays on your machine. Keep the export folder out of git.

## Credits and license

MIT, see [LICENSE](LICENSE). The Claude ↔ Fusion connection is
[ndoo/fusion360-mcp-bridge](https://github.com/ndoo/fusion360-mcp-bridge) (MIT), which is installed
separately and not included here.
