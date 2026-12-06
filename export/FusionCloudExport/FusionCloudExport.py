"""
FusionCloudExport - mirror every Fusion Team hub / project / folder / file to local disk.

Two ways to run it:
  1. From Claude, through the Fusion MCP bridge (recommended for big hubs): see claude/launch_export.py
  2. By hand in Fusion: Utilities > Scripts and Add-Ins > (+) add this folder > Run

What it does
- Walks every hub -> project -> folder (recursively) -> file.
- Fusion designs (.f3d / .f3z) are opened once and exported in each format in DESIGN_FORMATS
  (STEP and/or a full Fusion archive .f3d with timeline/history).
- Drawings (.f2d) are opened and exported as PDF (only if EXPORT_DRAWINGS = True).
- Non-Fusion files (STEP, STL, PDF, images, ...) are downloaded as-is.
- Files that already exist locally are skipped, so you can stop and re-run at any time to resume.
- Works in batches: stops cleanly after MAX_OPENS_PER_RUN opened designs or when Fusion's memory
  passes MAX_FUSION_MEM_GB. Restart Fusion and run it again to continue.

Files it writes in DEST_ROOT
  _manifest.csv     one row per file per run (status, hub, project, folder, name, version, local path, note)
  _export.log       timestamped log, including full tracebacks for errors
  _in_progress.txt  the file currently being exported (deleted when it finishes)
  _hung_files.txt   files that were mid-export when Fusion hung or was killed; skipped from then on
  _summary.txt      written at the end of every run: counts + COMPLETE / STOPPED
  _STOP             create this file (any content) to ask a running export to stop after the current file
"""
import adsk.core, adsk.fusion
import os, re, csv, time, traceback
try:
    import adsk.drawing  # needed only for EXPORT_DRAWINGS
except ImportError:
    pass

# ---------------------------------------------------------------- CONFIG
# Every value here can also be overridden per run from claude/launch_export.py (OVERRIDES dict).
DEST_ROOT = os.path.join(os.path.expanduser("~"), "FusionCloudExport")
HUB_FILTER = None          # e.g. ["My Team Hub"]; None = all hubs you can see
PROJECT_FILTER = None      # e.g. ["Bracket", "Enclosure"]; None = all projects
DRY_RUN = False            # True = only build the manifest (what WOULD be exported), no downloads/exports
DESIGN_FORMATS = ["step", "f3d"]  # any of "step", "f3d" (f3d = full Fusion archive incl. history)
SKIP_FOLDERS = []          # folder names to skip (with everything under them), e.g. ["Archive"]
SKIP_NAME_PATTERNS = ["scan"]  # case-insensitive substrings of design names to skip; scans/meshes can hang Fusion
EXPORT_DRAWINGS = False    # opening .f2d drawings has crashed Fusion; turn on for a separate pass
MAX_OPENS_PER_RUN = 150    # Fusion leaks memory per opened doc: stop after this many opens. 0 = no limit
MAX_FUSION_MEM_GB = 12     # stop the batch cleanly once Fusion's private memory passes this (Windows only). 0 = off
# -----------------------------------------------------------------------

FUSION_DESIGN_EXT = {"f3d", "f3z"}
FUSION_DRAWING_EXT = {"f2d"}
FUSION_OTHER_EXT = {"fsch", "fbrd", "flbr", "fprj", "cam360"}  # electronics etc.: logged, skipped


def fusion_mem_gb():
    """Private bytes of this (Fusion) process in GB. Windows only; returns 0 elsewhere."""
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                        ("PrivateUsage", ctypes.c_size_t)]
        c = PMC(); c.cb = ctypes.sizeof(PMC)
        k32 = ctypes.WinDLL("kernel32"); psapi = ctypes.WinDLL("psapi")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        if psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return c.PrivateUsage / 1024 ** 3
    except Exception:
        pass
    return 0


_bad = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe(name):
    """Make a cloud name safe to use as a Windows/macOS file or folder name."""
    name = _bad.sub("_", name).strip().rstrip(".")
    return name or "_"


class Exporter:
    def __init__(self, app, ui):
        self.app, self.ui = app, ui
        os.makedirs(DEST_ROOT, exist_ok=True)
        self.log_f = open(os.path.join(DEST_ROOT, "_export.log"), "a", encoding="utf-8")
        new_manifest = not os.path.exists(os.path.join(DEST_ROOT, "_manifest.csv"))
        self.man_f = open(os.path.join(DEST_ROOT, "_manifest.csv"), "a", newline="", encoding="utf-8")
        self.man = csv.writer(self.man_f)
        if new_manifest:
            self.man.writerow(["status", "hub", "project", "folder_path", "name", "ext",
                               "version", "modified", "local_path", "note"])
        self.counts = {}
        self.opens = 0
        # A file that was mid-export when Fusion hung or was killed is skipped from then on.
        self.inprog_path = os.path.join(DEST_ROOT, "_in_progress.txt")
        self.hung_path = os.path.join(DEST_ROOT, "_hung_files.txt")
        self.stop_path = os.path.join(DEST_ROOT, "_STOP")
        if os.path.exists(self.inprog_path):
            with open(self.inprog_path, encoding="utf-8") as f, open(self.hung_path, "a", encoding="utf-8") as h:
                h.write(f.read().strip() + "\n")
            os.remove(self.inprog_path)
        if os.path.exists(self.stop_path):
            os.remove(self.stop_path)
        self.hung_ids = set()
        if os.path.exists(self.hung_path):
            with open(self.hung_path, encoding="utf-8") as h:
                self.hung_ids = {ln.split("\t")[0] for ln in h if ln.strip()}
        self.progress = None
        self.cancelled = False
        self.stop_reason = ""

    def log(self, msg):
        line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
        self.log_f.write(line + "\n")
        self.log_f.flush()

    def record(self, status, hub, proj, rel, df, local, note=""):
        self.counts[status] = self.counts.get(status, 0) + 1
        try:
            modified = time.strftime("%Y-%m-%d %H:%M", time.localtime(df.dateModified))
        except Exception:
            modified = ""
        self.man.writerow([status, hub, proj, rel, df.name, df.fileExtension,
                           df.versionNumber, modified, local, note])
        self.man_f.flush()

    def stop(self, reason):
        if not self.cancelled:
            self.cancelled = True
            self.stop_reason = reason
            self.log("stopping: " + reason)

    def tick(self, text):
        adsk.doEvents()
        if self.progress and self.progress.wasCancelled:
            self.stop("Stop button pressed")
        if os.path.exists(self.stop_path):
            self.stop("_STOP file found")
        if self.progress:
            self.progress.message = text[:200]
            self.progress.progressValue = (self.progress.progressValue + 1) % 100

    # ------------------------------------------------------------ walking
    def run(self):
        if getattr(adsk, "_fce_running", False):  # never allow two overlapping runs
            self.log("another run is already active - not starting")
            self.log_f.close(); self.man_f.close()
            self.stop_reason = "another run is already active"
            self.cancelled = True
            return
        adsk._fce_running = True
        try:
            self._run()
        finally:
            adsk._fce_running = False

    def _run(self):
        self.progress = self.ui.createProgressDialog()
        self.progress.cancelButtonText = "Stop"
        self.progress.isBackgroundTranslucent = False
        self.progress.show("Fusion cloud export", "Starting...", 0, 100, 0)
        self.log("=== run start (DRY_RUN=%s, formats=%s) ===" % (DRY_RUN, DESIGN_FORMATS))
        try:
            hubs = self.app.data.dataHubs
            for i in range(hubs.count):
                hub = hubs.item(i)
                if HUB_FILTER and hub.name not in HUB_FILTER:
                    continue
                self.app.data.activeHub = hub
                projects = hub.dataProjects
                for j in range(projects.count):
                    proj = projects.item(j)
                    if PROJECT_FILTER and proj.name not in PROJECT_FILTER:
                        continue
                    self.log("project: %s / %s" % (hub.name, proj.name))
                    base = os.path.join(DEST_ROOT, safe(hub.name), safe(proj.name))
                    self.walk(hub.name, proj.name, proj.rootFolder, base, "")
                    if self.cancelled:
                        return
        finally:
            state = ("STOPPED (%s)" % self.stop_reason) if self.cancelled else "COMPLETE"
            self.log("=== run end: %s %s ===" % (self.counts, state))
            with open(os.path.join(DEST_ROOT, "_summary.txt"), "w", encoding="utf-8") as s:
                s.write("%s\n%s\nopened this run: %d\nfinished: %s\n" % (
                    state, "\n".join("%s: %d" % kv for kv in sorted(self.counts.items())),
                    self.opens, time.strftime("%Y-%m-%d %H:%M:%S")))
            self.progress.hide()
            self.log_f.close()
            self.man_f.close()

    def walk(self, hub, proj, folder, local_dir, rel):
        files = folder.dataFiles
        used = set()
        for k in range(files.count):
            if self.cancelled:
                return
            df = files.item(k)
            self.tick("%s / %s / %s" % (proj, rel, df.name))
            if self.cancelled:
                return
            try:
                self.handle(hub, proj, rel, df, local_dir, used)
            except Exception:
                self.log("ERROR %s/%s/%s\n%s" % (proj, rel, df.name, traceback.format_exc()))
                self.record("error", hub, proj, rel, df, "", traceback.format_exc().splitlines()[-1])
        subs = folder.dataFolders
        for k in range(subs.count):
            if self.cancelled:
                return
            sub = subs.item(k)
            if sub.name in SKIP_FOLDERS:
                self.log("skipping folder %s/%s/%s" % (proj, rel, sub.name))
                continue
            self.walk(hub, proj, sub, os.path.join(local_dir, safe(sub.name)),
                      (rel + "/" + sub.name).lstrip("/"))

    # ------------------------------------------------------------ files
    def target(self, local_dir, df, ext, used):
        stem = safe(df.name)
        fname = "%s.%s" % (stem, ext)
        if fname.lower() in used:  # two cloud files with the same name in one folder
            fname = "%s__v%s_%s.%s" % (stem, df.versionNumber, safe(df.id)[-8:], ext)
        used.add(fname.lower())
        return os.path.join(local_dir, fname)

    def handle(self, hub, proj, rel, df, local_dir, used):
        ext = (df.fileExtension or "").lower()

        if ext in FUSION_DESIGN_EXT and any(p.lower() in df.name.lower() for p in SKIP_NAME_PATTERNS):
            self.record("skipped-name", hub, proj, rel, df, "", "name matches SKIP_NAME_PATTERNS")
            return
        if ext in FUSION_DESIGN_EXT:
            self.handle_design(hub, proj, rel, df, local_dir, used)
            return
        elif ext in FUSION_DRAWING_EXT and not EXPORT_DRAWINGS:
            self.record("skipped-drawing", hub, proj, rel, df, "", "EXPORT_DRAWINGS is off")
            return
        elif ext in FUSION_DRAWING_EXT:
            path = self.target(local_dir, df, "pdf", used)
            mode = "drawing"
        elif ext in FUSION_OTHER_EXT:
            self.record("skipped-unsupported", hub, proj, rel, df, "", "Fusion %s not exportable via API" % ext)
            return
        else:
            path = self.target(local_dir, df, ext or "bin", used)
            mode = "download"

        if os.path.exists(path) and os.path.getsize(path) > 0:
            self.record("exists", hub, proj, rel, df, path)
            return
        if DRY_RUN:
            self.record("planned-" + mode, hub, proj, rel, df, path)
            return

        os.makedirs(local_dir, exist_ok=True)
        if mode == "download":
            ok = df.download(path, None)
            self.record("downloaded" if ok else "error", hub, proj, rel, df, path, "" if ok else "download returned False")
        else:
            self.export_doc(df, path, mode)
            ok = os.path.exists(path)
            self.record("exported" if ok else "error", hub, proj, rel, df, path, "" if ok else "no output file")
        self.log("%s %s" % (mode, path))

    def handle_design(self, hub, proj, rel, df, local_dir, used):
        # One target path per requested format; the design is opened once for all of them.
        stem_path = self.target(local_dir, df, "f3d", used)[:-4]
        targets = {}
        for fmt in DESIGN_FORMATS:
            if fmt == "step":
                targets[fmt] = stem_path + ".step"
            elif fmt == "f3d":
                targets[fmt] = stem_path + ".f3d"  # Fusion always writes .f3d for an archive export
        todo = {}
        for fmt, path in targets.items():
            if os.path.exists(path) and os.path.getsize(path) > 0:
                self.record("exists", hub, proj, rel, df, path)
            elif DRY_RUN:
                self.record("planned-" + fmt, hub, proj, rel, df, path)
            else:
                todo[fmt] = path
        if not todo:
            return
        os.makedirs(local_dir, exist_ok=True)
        self.export_doc(df, todo, "design")
        for fmt, path in todo.items():
            ok = os.path.exists(path)
            self.record("exported-" + fmt if ok else "error", hub, proj, rel, df, path,
                        "" if ok else "no output file")
            self.log("design %s %s" % (fmt, path))

    def export_doc(self, df, path, mode):
        """path: str for drawings; {fmt: path} dict for designs."""
        docs = self.app.documents
        already_open = None
        for i in range(docs.count):
            d = docs.item(i)
            try:
                if d.dataFile and d.dataFile.id == df.id:
                    already_open = d
                    break
            except Exception:
                pass
        if df.id in self.hung_ids:
            raise RuntimeError("skipped: Fusion hung/closed on this file in an earlier run "
                               "(remove its line from _hung_files.txt to retry)")
        mem = fusion_mem_gb()
        if MAX_FUSION_MEM_GB and mem > MAX_FUSION_MEM_GB:
            self.stop("memory guard: Fusion at %.1f GB - restart Fusion and re-run" % mem)
            raise RuntimeError("deferred: Fusion memory %.1f GB over limit (will retry next run)" % mem)
        with open(self.inprog_path, "w", encoding="utf-8") as f:
            f.write(df.id + "\t" + str(path))
        doc = already_open or docs.open(df, mode == "design")  # drawings must be opened visible
        self.opens += 1
        if MAX_OPENS_PER_RUN and self.opens >= MAX_OPENS_PER_RUN:
            self.stop("batch limit reached (%d opens) - restart Fusion and re-run" % self.opens)
        if doc is None:
            raise RuntimeError("could not open document")
        try:
            adsk.doEvents()
            if mode == "design":
                design = adsk.fusion.Design.cast(doc.products.itemByProductType("DesignProductType"))
                em = design.exportManager
                for fmt, p in path.items():
                    if fmt == "step":
                        em.execute(em.createSTEPExportOptions(p, design.rootComponent))
                    elif fmt == "f3d":
                        em.execute(em.createFusionArchiveExportOptions(p))
            else:
                drawing = None
                for _ in range(300):  # drawings load lazily; wait up to ~30 s
                    for i in range(doc.products.count):
                        drawing = adsk.drawing.Drawing.cast(doc.products.item(i)) or drawing
                    if drawing:
                        break
                    adsk.doEvents()
                    time.sleep(0.1)
                if not drawing:
                    raise RuntimeError("drawing product never loaded")
                em = drawing.exportManager
                opts = em.createPDFExportOptions(path)
                opts.openPDF = False
                em.execute(opts)
        finally:
            if already_open is None:  # never close a document the user already had open
                doc.close(False)
            if os.path.exists(self.inprog_path):
                os.remove(self.inprog_path)


def run(context):
    """Entry point when run by hand from Fusion's Scripts and Add-Ins dialog."""
    app = adsk.core.Application.get()
    ui = app.userInterface
    try:
        ex = Exporter(app, ui)
        ex.run()
        ui.messageBox("Export %s.\n\n%s\n\nSee %s" % (
            ("stopped: " + ex.stop_reason) if ex.cancelled else "finished",
            "\n".join("%s: %d" % kv for kv in sorted(ex.counts.items())),
            os.path.join(DEST_ROOT, "_manifest.csv")))
    except Exception:
        ui.messageBox("Failed:\n" + traceback.format_exc())
