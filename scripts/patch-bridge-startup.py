"""
Make the FusionMCPBridge add-in start silently.

Upstream, the add-in shows a modal "FusionMCPBridge started" message box when Fusion starts. During an
unattended export Fusion is restarted between batches, and that box blocks everything until someone
clicks OK. This replaces it with a line in Fusion's text log.

    python scripts/patch-bridge-startup.py            # patch the installed add-in (auto-detected)
    python scripts/patch-bridge-startup.py PATH.py    # patch a specific FusionMCPBridge.py

Safe to run more than once. Keeps a .bak copy. Restart Fusion (or stop/run the add-in) afterwards.
"""
import os, re, shutil, sys

if len(sys.argv) > 1:
    target = sys.argv[1]
elif sys.platform == "win32":
    target = os.path.join(os.environ["APPDATA"], "Autodesk", "Autodesk Fusion 360", "API", "AddIns",
                          "FusionMCPBridge", "FusionMCPBridge.py")
else:
    target = os.path.expanduser("~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/"
                                "FusionMCPBridge/FusionMCPBridge.py")

if not os.path.exists(target):
    sys.exit("Add-in not found at %s - install FusionMCPBridge first, or pass the path." % target)

src = open(target, encoding="utf-8").read()
if "_app.log(f\"FusionMCPBridge started" in src:
    print("Already patched: " + target)
    sys.exit(0)

pattern = re.compile(r'^(?P<indent>[ \t]*)_ui\.messageBox\(\s*f"FusionMCPBridge started.*?\n(?P=indent)\)\n',
                     re.S | re.M)
m = pattern.search(src)
if not m:
    sys.exit("Could not find the startup messageBox - the add-in may have changed upstream. Nothing written.")
ind = m.group("indent")
new = (ind + "# Non-blocking: a modal messageBox here stalls Fusion startup until someone clicks OK.\n" +
       ind + '_app.log(f"FusionMCPBridge started on port {PORT} ({auth_status})")\n')
shutil.copy2(target, target + ".bak")
open(target, "w", encoding="utf-8").write(src[:m.start()] + new + src[m.end():])
print("Patched: " + target + "  (backup: .bak)")
