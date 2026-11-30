#!/usr/bin/env bash
# Linux-Gegenstück zu live.bat: wertet neue Demos aus und läuft dann als Live-Ansicht weiter (Strg+C beendet).
cd "$(dirname "$0")" || exit 1
# Eigener Fenstertitel, damit man den Live-Server erkennt (Python ergänzt Port und Zustand)
[ -t 1 ] && printf '\033]0;CS2-Tracker LIVE-SERVER · startet …\007'
exec ./start.sh --serve "$@"
