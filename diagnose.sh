#!/usr/bin/env bash
# Linux-Gegenstück zu diagnose.bat: prüft, ob die erwarteten Felder in einer echten Demo vorhanden sind.
# Optional: Pfad zu einer Demo als Argument.
cd "$(dirname "$0")" || exit 1
VPY=".venv/bin/python"
[ -d ".venv/Scripts" ] && VPY=".venv-linux/bin/python"
if [ ! -x "$VPY" ]; then
  echo "Bitte zuerst einmal ./start.sh ausführen, damit die Python-Umgebung eingerichtet wird."
  exit 1
fi
exec "$VPY" diagnose.py "$@"
