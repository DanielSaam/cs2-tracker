"""
Diagnose für den Demo-Download: fragt über den laufenden Steam-Client die letzten Matches ab und prüft,
ob die Download-Links noch erreichbar sind. Es wird nichts heruntergeladen (das macht der Tracker selbst).
Steam muss laufen und angemeldet sein, CS2 muss geschlossen sein.

Aufruf:
    python diagnose_download.py          # Matches und Links auflisten
    python diagnose_download.py --raw    # zusätzlich die komplette GC-Antwort als Baum ausgeben
Ausgabe auch in diagnose_download.txt (nicht committen).
"""
from __future__ import annotations

import argparse
import urllib.error
import urllib.request
from datetime import datetime

import cs2tracker as t

OUT_PATH = t.BASE / "diagnose_download.txt"
lines: list[str] = []


def out(s: str = "") -> None:
    print(s, flush=True)
    lines.append(s)


def pb_dump(msg: dict, indent: int = 0) -> None:
    for field, vals in sorted(msg.items()):
        for v in vals:
            pad = "  " * indent
            if isinstance(v, dict):
                out(f"{pad}{field}:")
                pb_dump(v, indent + 1)
            elif isinstance(v, bytes):
                out(f"{pad}{field}: <{len(v)} Bytes> {v[:24].hex()}")
            else:
                out(f"{pad}{field}: {v!r}")


def check_url(url: str) -> str:
    """Prüft ohne Download, ob die Demo noch auf dem Valve-Server liegt."""
    for method, headers in (("HEAD", {}), ("GET", {"Range": "bytes=0-0"})):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": "cs2-tracker", **headers})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                size = r.headers.get("Content-Length")
                rng = r.headers.get("Content-Range", "")
                if "/" in rng:
                    size = rng.rsplit("/", 1)[1]
                return f"verfügbar, {int(size) / 1e6:.0f} MB" if size and size.isdigit() else "verfügbar"
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                return f"nicht mehr verfügbar (HTTP {e.code})"
            if method == "GET":
                return f"HTTP {e.code}"
        except OSError as e:
            if method == "GET":
                return f"nicht erreichbar ({e})"
    return "unbekannt"


def main() -> None:
    ap = argparse.ArgumentParser(description="Diagnose: Download-Links der letzten Matches abfragen")
    ap.add_argument("--raw", action="store_true", help="komplette GC-Antwort als Baum ausgeben")
    args = ap.parse_args()

    out(f"Download-Diagnose {datetime.now():%d.%m.%Y %H:%M}")
    out(f"Steam-Bibliothek: {t.find_steam_api() or 'nicht gefunden'}")
    cfg = t.load_config()
    try:
        steamid, body = t.recent_steam_matches()
        matches = t.parse_match_list(body)
    except t.SteamError as e:
        out(f"! {e}")
        return
    cfg_id = str(cfg.get("steamid64") or "").strip()
    out(f"Angemeldet bei Steam: {steamid}" + (f"   (config.json: {cfg_id})" if cfg_id else ""))
    if cfg_id and cfg_id != steamid:
        out("! In Steam ist ein anderer Account angemeldet als in config.json eingetragen.")
    out(f"Download-Ordner: {t.download_folder(cfg)}   (auto_download: {cfg.get('auto_download')})")
    if args.raw:
        out("\n--- Rohantwort (Feldnummern) ---")
        pb_dump(t.pb_decode(body) or {})
        out("--- Ende Rohantwort ---")

    present = {t.demo_base(d.name) for d in t.collect_demos(cfg)}
    out(f"\n{len(matches)} Matches in der Antwort:\n")
    for m in matches:
        date = datetime.fromtimestamp(m["time"]).strftime("%d.%m.%Y %H:%M") if m["time"] else "?"
        out(f"  {date}  Match {m['matchid']}  Stand {m['score'] or '?'}")
        if not m["url"]:
            out("    kein Download-Link in der Antwort")
            continue
        out(f"    {m['url']}")
        out(f"    -> schon vorhanden: {m['name']}" if m["name"] in present else f"    -> {check_url(m['url'])}")
    if not matches:
        out("Keine Matches. Mit --raw prüfen, was der Game Coordinator geantwortet hat.")


if __name__ == "__main__":
    try:
        main()
    finally:
        OUT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"\nAusgabe gespeichert in {OUT_PATH.name}")
