# Paste into `fusion_execute` to check that Fusion is ready before launching a batch.
# Prints Fusion's version, the signed-in user, whether an export is already running and memory use.
import sys

try:
    import ctypes
    from ctypes import wintypes
    class _PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + \
                   [(n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize",
                    "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]
    _c = _PMC(); _c.cb = ctypes.sizeof(_PMC)
    _k = ctypes.WinDLL("kernel32"); _k.GetCurrentProcess.restype = wintypes.HANDLE
    _p = ctypes.WinDLL("psapi")
    _p.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
    _p.GetProcessMemoryInfo(_k.GetCurrentProcess(), ctypes.byref(_c), _c.cb)
    mem = "%.1f GB" % (_c.PrivateUsage / 1024 ** 3)
except Exception:
    mem = "n/a (not Windows)"

user = app.currentUser
print("pong")
print("Fusion version :", app.version)
print("signed in as   :", user.displayName if user else "NOT SIGNED IN")
print("export running :", bool(getattr(adsk, "_fce_running", False)))
print("Fusion memory  :", mem)
print("open documents :", app.documents.count)
