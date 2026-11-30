#!/usr/bin/env bash
# Linux-Gegenstück zu live.bat: wertet neue Demos aus und läuft dann als Live-Ansicht weiter (Strg+C beendet).
cd "$(dirname "$0")" || exit 1
exec ./start.sh --serve "$@"
