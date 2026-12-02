#!/usr/bin/env bash
# Linux-Gegenstück zu backup.bat: sichert Datenbank und Replays nach backups/ im Datenordner.
cd "$(dirname "$0")" || exit 1
exec ./start.sh --backup
