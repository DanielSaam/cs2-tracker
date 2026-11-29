#!/usr/bin/env bash
# Linux-Gegenstück zu start.bat: legt beim ersten Start eine eigene Python-Umgebung an,
# installiert demoparser2 und startet den Tracker. Argumente werden durchgereicht (z. B. --rebuild).
set -u
cd "$(dirname "$0")" || exit 1

# Liegt hier schon eine Windows-Umgebung (gemeinsamer Ordner bei Dual-Boot), eine eigene für Linux nehmen
VENV=".venv"
[ -d ".venv/Scripts" ] && VENV=".venv-linux"
VPY="$VENV/bin/python"

if [ ! -x "$VPY" ]; then
  PY=""
  for c in python3.13 python3.12 python3.11 python3.14 python3.10 python3; do
    if command -v "$c" >/dev/null 2>&1 &&
       "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
      PY="$c"
      break
    fi
  done
  if [ -z "$PY" ]; then
    echo "Es wurde kein Python ab Version 3.10 gefunden."
    echo "Bitte installieren, z. B. unter Debian/Ubuntu:  sudo apt install python3 python3-venv"
    exit 1
  fi
  if ! "$PY" -c 'import venv, ensurepip' 2>/dev/null; then
    ver=$("$PY" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')
    echo "Deinem Python ($PY, Version $ver) fehlt das Modul zum Anlegen der Umgebung."
    echo "Unter Debian/Ubuntu installieren mit:  sudo apt install python3-venv"
    echo "(falls das nicht reicht:  sudo apt install python$ver-venv)"
    echo "Danach ./start.sh erneut starten."
    exit 1
  fi
  echo "Richte die Python-Umgebung ein, das passiert nur beim ersten Start ..."
  if ! "$PY" -m venv "$VENV"; then
    echo "Die Python-Umgebung konnte nicht angelegt werden."
    exit 1
  fi
fi

if ! "$VPY" -c 'import demoparser2' 2>/dev/null; then
  echo "Installiere demoparser2 (ca. 150 MB, mit Fortschrittsanzeige) ..."
  if ! "$VPY" -m pip install --disable-pip-version-check --timeout 30 -r requirements.txt; then
    echo
    echo "Die Installation von demoparser2 ist fehlgeschlagen. Bitte die Meldung oben an Claude schicken."
    echo "Danach den Ordner $VENV löschen und ./start.sh neu starten."
    exit 1
  fi
fi

exec "$VPY" cs2tracker.py "$@"
