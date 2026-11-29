#!/usr/bin/env bash
# Linux-Gegenstück zu test.bat: Regressionstest mit simulierten Demos. Fasst die eigenen Daten nicht an.
cd "$(dirname "$0")" || exit 1
VPY=".venv/bin/python"
[ -d ".venv/Scripts" ] && VPY=".venv-linux/bin/python"
if [ ! -x "$VPY" ]; then
  echo "Bitte zuerst einmal ./start.sh ausführen, damit die Python-Umgebung eingerichtet wird."
  exit 1
fi
exec "$VPY" tests/run_tests.py "$@"
