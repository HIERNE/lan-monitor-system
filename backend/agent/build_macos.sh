#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

PYTHON="${ROOT}/.venv_mac/bin/python"
if [ ! -x "$PYTHON" ]; then
  PYTHON="python3"
fi

"$PYTHON" -m pip install -r requirements-build.txt

"$PYTHON" -m PyInstaller --clean --noconfirm --windowed --onedir \
  --name LANMonitorAgent \
  --osx-bundle-identifier vn.lanmonitor.agent \
  --specpath "${ROOT}/build" \
  --paths "${ROOT}" \
  --collect-all pystray \
  --collect-all PIL \
  --hidden-import AppKit \
  --hidden-import Foundation \
  "${ROOT}/backend/agent/main.py"

APP_PATH="${ROOT}/dist/LANMonitorAgent.app"
DMG_PATH="${ROOT}/dist/LANMonitorAgent.dmg"

if [ ! -d "$APP_PATH" ]; then
  echo "Build failed: $APP_PATH not found" >&2
  exit 1
fi

hdiutil create -volname "LAN Monitor Agent" \
  -srcfolder "$APP_PATH" \
  -ov -format UDZO \
  "$DMG_PATH"

echo "Agent app: $APP_PATH"
echo "Agent dmg: $DMG_PATH"
