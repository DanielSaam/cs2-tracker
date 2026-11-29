#!/usr/bin/env bash
# Linux-Gegenstück zu diagnose_download.bat: fragt über den laufenden Steam-Client die Download-Links
# der letzten Matches ab. Steam muss laufen, CS2 muss geschlossen sein. Optional: --raw
cd "$(dirname "$0")" || exit 1
VPY=".venv/bin/python"
[ -d ".venv/Scripts" ] && VPY=".venv-linux/bin/python"
if [ ! -x "$VPY" ]; then
  echo "Bitte zuerst einmal ./start.sh ausführen, damit die Python-Umgebung eingerichtet wird."
  exit 1
fi
exec "$VPY" diagnose_download.py "$@"
