# Cleanly restart Fusion between export batches (Windows), then wait until the MCP bridge is listening.
#   powershell -ExecutionPolicy Bypass -File scripts\restart-fusion.ps1 [-Port 7654] [-TimeoutSec 420]
# Exit code 0 = Fusion is back and the bridge port is open; 1 = not ready in time.
param([int]$Port = 7654, [int]$TimeoutSec = 420)

# 1. Close normally first. A force-close makes Fusion show a modal "Recovered Documents" dialog on the
#    next start, which blocks the bridge until someone clicks it.
$p = Get-Process Fusion360 -ErrorAction SilentlyContinue
if ($p) {
    $null = $p.CloseMainWindow()
    if (-not $p.WaitForExit(90000)) {
        Stop-Process -Name Fusion360 -Force -Confirm:$false
        "force-closed (expect a Recovered Documents dialog: click Close, never Delete)"
    } else { "closed cleanly" }
}
Start-Sleep 3

# 2. Start Fusion again from its Start Menu shortcut (name differs between versions).
$menu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Autodesk"
$lnk = Get-ChildItem $menu -Filter "*Fusion*.lnk" -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $lnk) { "Could not find a Fusion shortcut in $menu - start Fusion yourself."; exit 1 }
Start-Process $lnk.FullName

# 3. Wait for the main window and for the FusionMCPBridge add-in to listen on its port.
$t0 = Get-Date
while (((Get-Date) - $t0).TotalSeconds -lt $TimeoutSec) {
    Start-Sleep 5
    $t = (Get-Process Fusion360 -ErrorAction SilentlyContinue).MainWindowTitle
    $listening = netstat -an | Select-String "127.0.0.1:$Port\s+.*LISTENING"
    if ($listening -and $t -and $t -notmatch 'Preparing|Loading') {
        "ready after {0:N0}s: {1}" -f ((Get-Date) - $t0).TotalSeconds, $t
        exit 0
    }
}
"NOT READY after $TimeoutSec s; window title: '$t'. Is FusionMCPBridge set to Run on Startup?"
exit 1
