#!/usr/bin/env bash
# Linux-Gegenstück zu reset.bat: leert die Datenbank (mit Rückfrage) und liest alle Demos neu ein.
cd "$(dirname "$0")" || exit 1
exec ./start.sh --reset
