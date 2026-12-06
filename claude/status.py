"""
Report on an export from its files on disk. Run with normal Python, outside Fusion:

    python claude/status.py                  # uses ~/FusionCloudExport
    python claude/status.py "D:\\FusionBackup"

Tells you whether a batch is still running, finished, or stopped (and why), what it is working on,
how much is on disk, and which files have failed and never succeeded since.
"""
import csv, os, sys, time

dest = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.expanduser("~"), "FusionCloudExport")
if not os.path.isdir(dest):
    sys.exit("No export folder at %s" % dest)


def read(name):
    p = os.path.join(dest, name)
    return open(p, encoding="utf-8", errors="replace").read().strip() if os.path.exists(p) else None


crash, summary, inprog = read("_CRASH.txt"), read("_summary.txt"), read("_in_progress.txt")
if crash:
    print("STATE: CRASHED\n" + crash)
elif summary:
    print("STATE: batch ended -> " + summary.splitlines()[0])
    print("\n".join("  " + ln for ln in summary.splitlines()[1:]))
else:
    last_end = None
    log_path = os.path.join(dest, "_export.log")
    if os.path.exists(log_path):
        with open(log_path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                if "=== run start" in ln:
                    last_end = None
                elif "=== run end" in ln:
                    last_end = ln.strip()
    print("STATE: " + ("idle - last run ended: " + last_end if last_end else "running (no _summary.txt yet)"))
if inprog:
    print("Now exporting: " + inprog.split("\t", 1)[-1])

# Files and size on disk (excluding the bookkeeping files)
n_files, n_bytes, by_ext = 0, 0, {}
for root, _, files in os.walk(dest):
    for f in files:
        if root == dest and f.startswith("_"):
            continue
        n_files += 1
        n_bytes += os.path.getsize(os.path.join(root, f))
        ext = os.path.splitext(f)[1].lower() or "(none)"
        by_ext[ext] = by_ext.get(ext, 0) + 1
print("On disk: %d files, %.2f GB  %s" % (n_files, n_bytes / 1024 ** 3,
      ", ".join("%s %d" % kv for kv in sorted(by_ext.items(), key=lambda kv: -kv[1])[:8])))

# Latest status per cloud file, across all runs
man = os.path.join(dest, "_manifest.csv")
if os.path.exists(man):
    latest = {}
    with open(man, encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            key = (row["hub"], row["project"], row["folder_path"], row["name"], row["ext"])
            st = row["status"]
            prev = latest.get(key)
            # a success or an "exists" for any format wins over an earlier error
            if prev is None or st != "error" or prev["status"] == "error":
                latest[key] = row
    counts = {}
    for r in latest.values():
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print("Cloud files seen: %d  %s" % (len(latest), ", ".join("%s %d" % kv for kv in sorted(counts.items()))))
    errors = [r for r in latest.values() if r["status"] == "error"]
    if errors:
        print("Failing files (%d):" % len(errors))
        for r in errors[:25]:
            print("  %s / %s / %s  ->  %s" % (r["project"], r["folder_path"], r["name"], r["note"]))
        if len(errors) > 25:
            print("  ... %d more (see _manifest.csv / _export.log)" % (len(errors) - 25))

hung = read("_hung_files.txt")
if hung:
    print("Hung files (skipped on purpose): %d - see _hung_files.txt" % len(hung.splitlines()))

log = os.path.join(dest, "_export.log")
if os.path.exists(log):
    age = time.time() - os.path.getmtime(log)
    print("Log last written %.0f s ago. Last lines:" % age)
    with open(log, encoding="utf-8", errors="replace") as f:
        for ln in f.readlines()[-6:]:
            print("  " + ln.rstrip()[:200])
