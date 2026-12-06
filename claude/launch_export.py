# Paste this whole file into the `fusion_execute` MCP tool to start (or resume) an export batch.
#
# Why it looks like this: the bridge gives every fusion_execute call about 30 seconds, and a full
# export takes hours. So this snippet only *schedules* the export on Fusion's main thread (via a
# custom event) and returns at once with "started". Progress is then read from files on disk
# (see claude/status.py), not from this call.
#
# Rules for Claude:
#   - Set EXPORTER to the absolute path of export/FusionCloudExport/FusionCloudExport.py in this clone.
#   - Do NOT add a `def run(...)` to this snippet: the bridge auto-calls run(), which would start the
#     export a second time.
#   - Send it once per batch, only after the bridge answers a ping (claude/ping.py). If Fusion is
#     still starting up, a queued request can fire twice.
#   - The `app`, `ui` and `adsk` names are provided by the bridge.

EXPORTER = r"C:\path\to\fusionMCPEXPORT\export\FusionCloudExport\FusionCloudExport.py"

# Per-run overrides of the CONFIG block in FusionCloudExport.py. Leave empty to use the file's defaults.
OVERRIDES = {
    # "DEST_ROOT": r"D:\FusionBackup",
    # "PROJECT_FILTER": ["Bracket", "Enclosure"],
    # "DESIGN_FORMATS": ["step"],
    # "DRY_RUN": True,
}

import importlib.util, os, traceback

if getattr(adsk, "_fce_running", False):
    print("already running - not starting another batch")
else:
    spec = importlib.util.spec_from_file_location("fusion_cloud_export", EXPORTER)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    for k, v in OVERRIDES.items():
        if not hasattr(m, k):
            raise KeyError("unknown setting %r" % k)
        setattr(m, k, v)
    os.makedirs(m.DEST_ROOT, exist_ok=True)
    for f in ("_summary.txt", "_CRASH.txt"):
        p = os.path.join(m.DEST_ROOT, f)
        if os.path.exists(p):
            os.remove(p)

    EVT = "fusion_cloud_export_run"

    class _ExportHandler(adsk.core.CustomEventHandler):
        def notify(self, args):
            try:
                m.Exporter(app, ui).run()
            except Exception:
                with open(os.path.join(m.DEST_ROOT, "_CRASH.txt"), "w", encoding="utf-8") as f:
                    f.write(traceback.format_exc())

    try:
        app.unregisterCustomEvent(EVT)
    except Exception:
        pass
    evt = app.registerCustomEvent(EVT)
    handler = _ExportHandler()
    evt.add(handler)
    adsk._fce_keepalive = (m, evt, handler)  # keep references alive after this call returns
    app.fireCustomEvent(EVT, "")
    print("started -> %s (Fusion memory %.1f GB)" % (m.DEST_ROOT, m.fusion_mem_gb()))
