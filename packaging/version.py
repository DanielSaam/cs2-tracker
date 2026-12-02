"""Gibt APP_VERSION aus cs2tracker.py aus (ohne den Tracker zu importieren) – für Build-Skripte und CI."""
import re
import sys
from pathlib import Path

src = (Path(__file__).resolve().parent.parent / "cs2tracker.py").read_text(encoding="utf-8")
m = re.search(r'^APP_VERSION = "([0-9]+\.[0-9]+\.[0-9]+)"', src, re.M)
if not m:
    sys.exit("APP_VERSION nicht gefunden")
print(m[1])
