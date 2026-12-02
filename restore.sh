#!/usr/bin/env bash
# Linux-Gegenstück zu restore.bat: spielt eine Sicherung zurück (ohne Angabe Auswahl aus backups/ im Datenordner).
cd "$(dirname "$0")" || exit 1
exec ./start.sh --restore "$@"
