#!/usr/bin/env bash
# Cleanly restart Fusion between export batches (macOS), then wait until the MCP bridge is listening.
#   bash scripts/restart-fusion-mac.sh [port] [timeout_seconds]
PORT="${1:-7654}"
TIMEOUT="${2:-420}"

if pgrep -xq "Autodesk Fusion" || pgrep -fq "Autodesk Fusion"; then
  osascript -e 'tell application "Autodesk Fusion" to quit' 2>/dev/null
  for _ in $(seq 1 90); do pgrep -fq "Autodesk Fusion.app" || break; sleep 1; done
  if pgrep -fq "Autodesk Fusion.app"; then
    pkill -f "Autodesk Fusion.app"
    echo "force-closed (expect a Recovered Documents dialog: click Close, never Delete)"
  else
    echo "closed cleanly"
  fi
fi
sleep 3
open -a "Autodesk Fusion" || { echo "Could not start Fusion - start it yourself."; exit 1; }

start=$(date +%s)
while [ $(( $(date +%s) - start )) -lt "$TIMEOUT" ]; do
  sleep 5
  if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "ready after $(( $(date +%s) - start ))s"
    exit 0
  fi
done
echo "NOT READY after ${TIMEOUT}s. Is FusionMCPBridge set to Run on Startup?"
exit 1
