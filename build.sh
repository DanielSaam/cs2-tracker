#!/usr/bin/env bash
# Linux-Gegenstück zu build.bat: baut dist/CS2-Tracker/ und dist/CS2-Tracker-<Version>-linux-x64.tar.gz.
# Nutzt die Python-Umgebung von start.sh.
set -eu
cd "$(dirname "$0")"
VENV=".venv"
[ -d ".venv/Scripts" ] && VENV=".venv-linux"
VPY="$VENV/bin/python"
if [ ! -x "$VPY" ]; then
  echo "Bitte zuerst einmal ./start.sh ausführen, das legt die Python-Umgebung an."
  exit 1
fi
"$VPY" -m pip install --disable-pip-version-check -q -r requirements.txt -r packaging/build-requirements.txt
"$VPY" -m PyInstaller --noconfirm packaging/cs2tracker.spec
dist/CS2-Tracker/CS2-Tracker --selftest
VER=$("$VPY" packaging/version.py)
tar -czf "dist/CS2-Tracker-$VER-linux-x64.tar.gz" -C dist CS2-Tracker
echo "Fertig: dist/CS2-Tracker-$VER-linux-x64.tar.gz"
