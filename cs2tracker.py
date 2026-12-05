"""
CS2 Match Tracker
-----------------
Liest CS2-Demos (.dem, .dem.gz, .dem.bz2), wertet deine eigenen Stats pro Match aus,
speichert sie in einer SQLite-Datenbank und erzeugt ein Dashboard (dashboard.html).

Aufruf:
    python cs2tracker.py            # neue Demos einlesen + Dashboard bauen
    python cs2tracker.py --rebuild  # alle Demos neu einlesen
    python cs2tracker.py --only-dashboard
"""
from __future__ import annotations

import argparse
import base64
import bz2
import gzip
import hashlib
import json
import math
import os
import queue
import re
import secrets
import shlex
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import webbrowser
import zlib
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime
from html import unescape as html_unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP_VERSION = "1.2.0"   # Programmversion (Releases: Tag v<APP_VERSION>); unabhängig von DATA_VERSION
APP_NAME = "CS2-Tracker"
API_VERSION = 1         # Schnittstelle /api/v1/* für die Android-App; erhöhen, wenn sich Felder inkompatibel ändern
FROZEN = bool(getattr(sys, "frozen", False))   # als Programm verpackt (PyInstaller)
# Programmordner: Skripte bzw. die verpackte Exe. Nur lesen – nach einer Installation fehlt dort das Schreibrecht.
BASE = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
RES_DIR = Path(getattr(sys, "_MEIPASS", BASE))  # mitgelieferte Dateien (Dashboard-Vorlage)


def default_data_dir() -> Path:
    """Datenordner des Nutzers: Windows %LOCALAPPDATA%\\CS2-Tracker, sonst $XDG_DATA_HOME/cs2-tracker.
    CS2_DATA_DIR überschreibt (Tests, mehrere Profile)."""
    if os.environ.get("CS2_DATA_DIR"):
        return Path(os.environ["CS2_DATA_DIR"]).expanduser().resolve()
    if sys.platform == "win32":
        root = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(root) / "CS2-Tracker"
    root = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(root) / "cs2-tracker"


DATA_DIR = default_data_dir()   # alles, was der Tracker schreibt: Konfiguration, Datenbank, Replays, Sicherungen …
CONFIG_PATH = DATA_DIR / "config.json"
DB_PATH = DATA_DIR / "cs2stats.db"
TEMPLATE_PATH = RES_DIR / "dashboard_template.html"
DASHBOARD_PATH = DATA_DIR / "dashboard.html"
REPLAY_DIR = DATA_DIR / "replays"
# Was früher neben cs2tracker.py lag und beim ersten Start in den Datenordner umzieht
LEGACY_DATA = ("config.json", "cs2stats.db", "cs2stats.db-wal", "cs2stats.db-shm", "dashboard.html",
               "replays", "maps", "backups", "clips", "demos")

if FROZEN:   # für Hinweistexte
    START_CMD = Path(sys.executable).name if sys.platform == "win32" else f"./{Path(sys.executable).name}"
else:
    START_CMD = "start.bat" if sys.platform == "win32" else "./start.sh"

TICKRATE = 64
TRADE_WINDOW_S = 5
UTILITY_WEAPONS = {"hegrenade", "inferno", "molotov", "incgrenade"}
DEMO_SUFFIXES = (".dem", ".dem.gz", ".dem.bz2")

DEFAULT_CONFIG = {
    "steamid64": "",
    "auto_detect_cs2_replays": True,
    "demo_folders": [],
    "open_dashboard": True,
    "update_check": True,      # Live-Ansicht fragt bei GitHub nach einer neuen Version (nur die Versionsnummer)
    "auto_download": None,     # None = beim nächsten Start einmal fragen
    "download_folder": "",     # leer = CS2-replays-Ordner (sonst demos/ im Tracker)
    "live_port": 8730,         # Port der Live-Ansicht (--serve), bei Belegung der nächste freie
    "coach_url": "http://127.0.0.1:11434/v1",   # OpenAI-kompatibel: Ollama, llama.cpp-Server, LM Studio …
    "coach_model": "",         # leer = KI-Coach aus, z. B. "gemma4-32k"
    "coach_auto": True,        # Live-Ansicht: Bericht für neue Matches automatisch (nur bei geschlossenem CS2)
    "lan_access": False,       # Live-Ansicht auch im WLAN (Handy), nur für gekoppelte Geräte und nur lesend
    "lan_devices": [],         # gekoppelte Geräte (Name, Datum, Prüfsumme des Tokens; das Token selbst nie)
    "gsi_token": "",           # Ingame-Daten aus CS2: Token in game/csgo/cfg/gamestate_integration_cs2tracker.cfg
    "csdm_steam_start": True,  # Linux-Clips: CS Demo Manager startet CS2 über den Steam-Client (docs/clips.md)
}


# --------------------------------------------------------------------------- Datenordner
def migrate_legacy_data(old: Path = BASE) -> list[str]:
    """Daten aus dem Programmordner (bis Version 1 lag alles neben cs2tracker.py) in den Datenordner verschieben.
    Läuft nur, solange der Datenordner noch keine config.json hat, und überschreibt dort nie etwas.
    Gibt die verschobenen Namen zurück."""
    if CONFIG_PATH.parent != DATA_DIR or CONFIG_PATH.exists() or old.resolve() == DATA_DIR.resolve():
        return []   # Pfade umgebogen (Tests), schon umgezogen oder Datenordner = Programmordner
    if not (old / "config.json").is_file() and not (old / "cs2stats.db").is_file():
        return []
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    moved, failed = [], []
    # config.json zuletzt: solange sie im Datenordner fehlt, wird ein abgebrochener Umzug beim nächsten Start fortgesetzt
    for name in sorted(LEGACY_DATA, key=lambda n: n == "config.json"):
        src, dst = old / name, DATA_DIR / name
        if not src.exists() or dst.exists():
            continue
        try:
            shutil.move(str(src), str(dst))   # anderes Laufwerk: kopieren, dann löschen
            moved.append(name)
        except OSError as e:
            failed.append(f"{name} ({e})")
    if moved:
        print(f"Daten in den Datenordner verschoben: {DATA_DIR}\n  " + ", ".join(moved))
        try:
            (old / "DATEN_UMGEZOGEN.txt").write_text(
                f"Die Daten des CS2-Trackers (config.json, Datenbank, Replays, Sicherungen …) liegen jetzt hier:\n"
                f"{DATA_DIR}\n", encoding="utf-8")
        except OSError:
            pass
    if failed:
        print("  ! Nicht verschoben (z. B. noch geöffnet), bitte von Hand nachholen: " + ", ".join(failed))
    return moved


def open_folder(path: Path) -> None:
    """Ordner im Explorer bzw. Dateimanager öffnen (Fehler nur melden)."""
    try:
        if sys.platform == "win32":
            os.startfile(str(path))   # noqa: S606
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        print(f"  ! Ordner ließ sich nicht öffnen: {e}")


# --------------------------------------------------------------------------- config
def load_config() -> dict:
    migrate_legacy_data()   # vor dem Anlegen einer neuen config.json, sonst bliebe die alte zurück
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, indent=2), encoding="utf-8")
        print(f"Neue Konfiguration angelegt: {CONFIG_PATH}")
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


# --------------------------------------------------------------------------- demo folders
def find_cs2_replay_folders() -> list[Path]:
    """Sucht den CS2-Ordner 'game/csgo/replays' in allen Steam-Bibliotheken."""
    return [d / "replays" for d in cs2_game_dirs() if (d / "replays").is_dir()]


def cs2_game_dirs() -> list[Path]:
    """CS2-Spielordner 'game/csgo' in allen Steam-Bibliotheken (Demos in replays/, GSI-Konfiguration in cfg/)."""
    steam_roots: list[Path] = []
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                steam_roots.append(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
        except OSError:
            pass
        steam_roots += [Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")]
    else:
        home = Path.home()
        steam_roots += [home / ".steam/steam", home / ".steam/root", home / ".local/share/Steam",
                        home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",   # Flatpak
                        home / "snap/steam/common/.local/share/Steam"]                  # Snap

    libraries: list[Path] = []
    for root in steam_roots:
        vdf = root / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            libraries.append(root)
            text = vdf.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                libraries.append(Path(m.group(1).replace("\\\\", "\\")))

    found = []
    # resolve(): ~/.steam/steam ist unter Linux oft ein Link auf ~/.local/share/Steam -> nicht doppelt zählen
    for lib in dict.fromkeys(p.resolve() for p in libraries):
        p = lib / "steamapps" / "common" / "Counter-Strike Global Offensive" / "game" / "csgo"
        if p.is_dir() and p not in found:
            found.append(p)
    return found


def collect_demos(cfg: dict) -> list[Path]:
    folders = [Path(f) for f in cfg.get("demo_folders", [])]
    if cfg.get("auto_detect_cs2_replays", True):
        folders += find_cs2_replay_folders()
    if cfg.get("auto_download"):
        dl = download_folder(cfg)
        if dl.is_dir():
            folders.append(dl)
    demos = []
    for folder in dict.fromkeys(folders):
        if not folder.is_dir():
            print(f"  ! Ordner nicht gefunden: {folder}")
            continue
        for f in folder.rglob("*"):
            if f.is_file() and f.name.lower().endswith(DEMO_SUFFIXES):
                demos.append(f)
    return sorted(demos, key=lambda f: f.stat().st_mtime)


def demo_key(path: Path) -> str:
    return f"{path.name}|{path.stat().st_size}"


def _read_varint(buf: bytes, i: int) -> tuple[int, int]:
    val = shift = 0
    while True:
        b = buf[i]
        i += 1
        val |= (b & 0x7F) << shift
        if not b & 0x80:
            return val, i
        shift += 7


def info_matchtime(path: Path) -> int | None:
    """Liest den Spielzeitpunkt aus der .dem.info-Datei, die CS2 neben jede heruntergeladene Demo legt.
    Format: Protobuf CDataGCCStrike15_v2_MatchInfo, Feld 2 = matchtime (Unix-Zeit)."""
    base = path.name[:-len(".gz")] if path.name.endswith(".gz") else path.name
    base = base[:-len(".bz2")] if base.endswith(".bz2") else base
    info = path.with_name(base + ".info")
    if not info.is_file():
        return None
    try:
        buf = info.read_bytes()
        i = 0
        while i < len(buf):
            tag, i = _read_varint(buf, i)
            field, wire = tag >> 3, tag & 7
            if wire == 0:
                val, i = _read_varint(buf, i)
                if field == 2:
                    lo, hi = 1693526400, datetime.now().timestamp() + 2 * 86400  # Sep 2023 bis morgen
                    return val if lo <= val <= hi else None
            elif wire == 2:
                ln, i = _read_varint(buf, i)
                i += ln
            elif wire == 1:
                i += 8
            elif wire == 5:
                i += 4
            else:
                return None
    except Exception:
        return None
    return None


def match_date(path: Path) -> tuple[str, str]:
    """(Datum, Quelle). Quelle 'match' = echtes Spieldatum, 'file' = Dateidatum als Notlösung."""
    t = info_matchtime(path)
    if t:
        return datetime.fromtimestamp(t).isoformat(timespec="minutes"), "match"
    return datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="minutes"), "file"


def open_demo(path: Path) -> tuple[Path, Path | None]:
    """Entpackt .gz/.bz2 in eine Temp-Datei. Gibt (Pfad, Temp-Pfad zum Löschen) zurück."""
    name = path.name.lower()
    if name.endswith(".dem"):
        return path, None
    opener = gzip.open if name.endswith(".gz") else bz2.open
    fd, name = tempfile.mkstemp(suffix=".dem")
    tmp = Path(name)
    with opener(path, "rb") as src, os.fdopen(fd, "wb") as dst:   # fd schließen, sonst bleibt die Datei unter Windows gesperrt
        shutil.copyfileobj(src, dst)
    return tmp, tmp


# --------------------------------------------------------------------------- Demo-Download über Steam
# Der laufende Steam-Client wird über die steam_api-Bibliothek aus dem CS2-Ordner angesprochen: Der Tracker meldet
# sich als CS2 an und fragt beim Game Coordinator (GC) die letzten eigenen Matches samt Download-Link ab.
# Kein Passwort, kein API-Key. CS2 darf dabei nicht laufen (Steam erlaubt nur eine Sitzung als CS2).
STEAMID_BASE = 76561197960265728   # SteamID64 = Basis + Account-ID
GC_PROTO_FLAG = 0x80000000
GC_MSG_CLIENT_HELLO = 4006         # gcsystemmsgs.proto
GC_MSG_MATCH_LIST = 9139           # cstrike15_gcmessages.proto: CMsgGCCStrike15_v2_MatchList
GC_MSG_REQUEST_RECENT = 9141       # CMsgGCCStrike15_v2_MatchListRequestRecentUserGames
GC_TIMEOUT_S = 30
DOWNLOAD_CHUNK = 1 << 20


class SteamError(RuntimeError):
    pass


def pb_varint(v: int) -> bytes:
    b = bytearray()
    while True:
        x, v = v & 0x7F, v >> 7
        b.append(x | 0x80 if v else x)
        if not v:
            return bytes(b)


def pb_field_varint(field: int, v: int) -> bytes:
    return pb_varint(field << 3) + pb_varint(v)


def pb_field_bytes(field: int, data: bytes) -> bytes:
    return pb_varint(field << 3 | 2) + pb_varint(len(data)) + data


def pb_split(buf: bytes) -> list[tuple[int, int | bytes]] | None:
    """Oberste Ebene einer Protobuf-Nachricht ohne Schema: [(Feldnummer, Zahl oder Rohbytes)], None wenn ungültig."""
    scan = _pb_scan(buf)
    return None if scan is None else [(f, v) for f, v, _ in scan]


def _pb_scan(buf: bytes) -> list[tuple[int, int | bytes, bytes]] | None:
    """Wie pb_split, zusätzlich mit den Originalbytes jedes Eintrags (Kopf + Wert) zum unveränderten Kopieren."""
    res = []
    i = 0
    try:
        while i < len(buf):
            start = i
            key, i = _read_varint(buf, i)
            field, wt = key >> 3, key & 7
            if field == 0:
                return None
            if wt == 0:
                v, i = _read_varint(buf, i)
            elif wt in (1, 5):
                n = 8 if wt == 1 else 4
                if i + n > len(buf):
                    return None
                v, i = int.from_bytes(buf[i:i + n], "little"), i + n
            elif wt == 2:
                n, i = _read_varint(buf, i)
                if i + n > len(buf):
                    return None
                v, i = buf[i:i + n], i + n
            else:
                return None
            res.append((field, v, buf[start:i]))
    except IndexError:
        return None
    return res


def dem_info(match_info: bytes) -> bytes:
    """Inhalt der .dem.info, wie CS2 sie schreibt: die MatchInfo des GC ohne Download-Link
    (Feld 3 = map in den Rundenständen 4/5). Alles andere bleibt Byte für Byte erhalten."""
    out = bytearray()
    for field, v, raw in _pb_scan(match_info) or []:
        inner = _pb_scan(v) if field in (4, 5) and isinstance(v, bytes) else None
        if inner is None:
            out += raw
        else:
            kept = b"".join(r for f, _, r in inner if f != 3)
            out += pb_field_bytes(field, kept)
    return bytes(out)


def pb_decode(buf: bytes) -> dict[int, list] | None:
    """Ganze Nachricht als Baum {Feldnummer: [Werte]}. Längenfelder: lesbarer Text -> str,
    sonst Unter-Nachricht, wenn sie sauber aufgeht, sonst Rohbytes."""
    parts = pb_split(buf)
    if parts is None:
        return None
    res: dict[int, list] = {}
    for field, v in parts:
        if isinstance(v, bytes):
            try:
                text = v.decode("utf-8")
                v = text if text.isprintable() else (pb_decode(v) or v)
            except UnicodeDecodeError:
                v = pb_decode(v) or v
        res.setdefault(field, []).append(v)
    return res


def _pb_first(msg, field: int, default=None):
    vals = msg.get(field) if isinstance(msg, dict) else None
    return vals[0] if vals else default


def cs2_demo_name(url: str) -> str | None:
    """Dateiname, den CS2 beim Download vergibt:
    http://replay273.valve.net/730/0038..._0700354145.dem.bz2 -> match730_0038..._0700354145_273.dem"""
    m = re.match(r"https?://replay(\d+)\.valve\.net/730/(\w+)\.dem", url)
    return f"match730_{m.group(2)}_{m.group(1)}.dem" if m else None


def parse_match_list(body: bytes) -> list[dict]:
    """GC-Antwort CMsgGCCStrike15_v2_MatchList -> Matches mit Link. 'info' sind die Rohbytes der
    CDataGCCStrike15_v2_MatchInfo, genau das, was CS2 als .dem.info neben die Demo legt."""
    parts = pb_split(body)
    if parts is None:
        raise SteamError(f"Antwort des Game Coordinators ist unlesbar ({len(body)} Bytes)")
    res = []
    for field, raw in parts:
        if field != 4 or not isinstance(raw, bytes):    # Feld 4 = matches
            continue
        m = pb_decode(raw) or {}
        stats = (m.get(5) or m.get(4) or [None])[-1]    # roundstatsall (letzter Stand), sonst roundstats_legacy
        url = _pb_first(stats, 3, "")
        scores = [s for s in (stats.get(12, []) if isinstance(stats, dict) else []) if isinstance(s, int)]
        res.append({"matchid": _pb_first(m, 1), "time": _pb_first(m, 2), "info": raw,
                    "url": url if isinstance(url, str) and url.startswith("http") else "",
                    "name": cs2_demo_name(url) if isinstance(url, str) else None,
                    # Stand pro Team (nicht aus eigener Sicht) -> neutral als höher:niedriger
                    "score": ":".join(map(str, sorted(scores, reverse=True))) if len(scores) == 2 else ""})
    return res


def find_steam_api() -> Path | None:
    sub, name = ("win64", "steam_api64.dll") if sys.platform == "win32" else ("linuxsteamrt64", "libsteam_api.so")
    for replays in find_cs2_replay_folders():
        p = replays.parent.parent / "bin" / sub / name   # .../game/csgo/replays -> .../game/bin/...
        if p.exists():
            return p
    return None


def cs2_running() -> bool:
    try:
        if sys.platform == "win32":
            # Rohbytes prüfen: tasklist antwortet in der Konsolen-Codepage (Umlaute in "keine Aufgaben")
            r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cs2.exe", "/NH"], capture_output=True)
            return b"cs2.exe" in r.stdout.lower()
        return subprocess.run(["pgrep", "-x", "cs2"], capture_output=True).returncode == 0
    except OSError:
        return False


@contextmanager
def native_output_muted():
    """Die Steam-Bibliothek schreibt Debug-Zeilen direkt auf stderr -> währenddessen ins Leere umleiten."""
    try:
        sys.stderr.flush()
        fd = sys.stderr.fileno()
    except (AttributeError, OSError, ValueError):
        yield
        return
    saved, null = os.dup(fd), os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, fd)
    try:
        yield
    finally:
        os.dup2(saved, fd)
        os.close(saved)
        os.close(null)


class GameCoordinator:
    """Dünne Hülle um ISteamGameCoordinator (virtuelle Methoden über die vtable aufgerufen)."""

    def __init__(self, lib_path: Path):
        import ctypes
        self.ct = ct = ctypes
        os.environ["SteamAppId"] = os.environ["SteamGameId"] = "730"
        if sys.platform == "win32":
            os.add_dll_directory(str(lib_path.parent))
        try:
            self.lib = lib = ct.CDLL(str(lib_path))
            lib.SteamAPI_InitFlat.restype = ct.c_int
            lib.SteamAPI_InitFlat.argtypes = [ct.c_char_p]
            lib.SteamAPI_GetHSteamUser.restype = ct.c_int32
            lib.SteamInternal_FindOrCreateUserInterface.restype = ct.c_void_p
            lib.SteamInternal_FindOrCreateUserInterface.argtypes = [ct.c_int32, ct.c_char_p]
            lib.SteamAPI_SteamUser_v023.restype = ct.c_void_p
            lib.SteamAPI_ISteamUser_GetSteamID.restype = ct.c_uint64
            lib.SteamAPI_ISteamUser_GetSteamID.argtypes = [ct.c_void_p]
        except (OSError, AttributeError) as e:
            raise SteamError(f"Steam-Bibliothek nicht nutzbar ({e})") from e

        err = ct.create_string_buffer(1024)
        with native_output_muted():
            res = lib.SteamAPI_InitFlat(err)
            user = lib.SteamAPI_SteamUser_v023() if res == 0 else None
            self.steamid = str(lib.SteamAPI_ISteamUser_GetSteamID(user)) if user else ""
        if res != 0:
            reasons = {2: "Steam läuft nicht oder ist nicht angemeldet", 3: "Steam-Version passt nicht zur Bibliothek"}
            raise SteamError(reasons.get(res, f"Steam-Verbindung fehlgeschlagen ({res}: "
                                              f"{err.value.decode(errors='replace')})"))

        gc = lib.SteamInternal_FindOrCreateUserInterface(lib.SteamAPI_GetHSteamUser(), b"SteamGameCoordinator001")
        if not gc:
            self.close()
            raise SteamError("Steam stellt die Game-Coordinator-Schnittstelle nicht bereit")
        self.gc = ct.c_void_p(gc)
        vt = ct.cast(gc, ct.POINTER(ct.POINTER(ct.c_void_p)))[0]
        u32p = ct.POINTER(ct.c_uint32)
        # Reihenfolge laut isteamgamecoordinator.h: SendMessage, IsMessageAvailable, RetrieveMessage
        self._send = ct.CFUNCTYPE(ct.c_int, ct.c_void_p, ct.c_uint32, ct.c_void_p, ct.c_uint32)(vt[0])
        self._available = ct.CFUNCTYPE(ct.c_bool, ct.c_void_p, u32p)(vt[1])
        self._retrieve = ct.CFUNCTYPE(ct.c_int, ct.c_void_p, u32p, ct.c_void_p, ct.c_uint32, u32p)(vt[2])

    def send(self, msg_type: int, body: bytes) -> None:
        # Protobuf-Nachricht: [Typ | Flag][Länge Kopf = 0][Inhalt]
        data = (msg_type | GC_PROTO_FLAG).to_bytes(4, "little") + bytes(4) + body
        self._send(self.gc, msg_type | GC_PROTO_FLAG, self.ct.create_string_buffer(data, len(data)), len(data))

    def receive(self) -> tuple[int, bytes] | None:
        ct = self.ct
        size = ct.c_uint32(0)
        if not self._available(self.gc, ct.byref(size)):
            return None
        buf = ct.create_string_buffer(max(size.value, 1))
        typ, got = ct.c_uint32(0), ct.c_uint32(0)
        if self._retrieve(self.gc, ct.byref(typ), buf, size.value, ct.byref(got)) != 0:
            return None
        raw = buf.raw[:got.value]
        if typ.value & GC_PROTO_FLAG and len(raw) >= 8:
            raw = raw[8 + int.from_bytes(raw[4:8], "little"):]   # Kopf überspringen
        return typ.value & ~GC_PROTO_FLAG, raw

    def request(self, msg_type: int, body: bytes, answer: int, timeout: float, every: float = 5.0) -> bytes | None:
        """Schickt eine Anfrage (alle `every` Sekunden erneut) und wartet auf die Antwort mit Typ `answer`."""
        end, last = time.time() + timeout, 0.0
        while time.time() < end:
            if time.time() - last >= every:
                self.send(msg_type, body)
                last = time.time()
            self.lib.SteamAPI_RunCallbacks()
            while (msg := self.receive()) is not None:
                if os.environ.get("CS2_DEBUG"):
                    print(f"    GC-Nachricht {msg[0]} ({len(msg[1])} Bytes)")
                if msg[0] == answer:
                    return msg[1]
            time.sleep(0.1)
        return None

    def close(self) -> None:
        with native_output_muted():
            self.lib.SteamAPI_Shutdown()


def recent_steam_matches() -> tuple[str, bytes]:
    """(SteamID des in Steam angemeldeten Accounts, GC-Antwort mit dessen letzten Matches). Wirft SteamError."""
    lib_path = find_steam_api()
    if not lib_path:
        raise SteamError("steam_api-Bibliothek im CS2-Ordner nicht gefunden")
    if cs2_running():
        raise SteamError("CS2 läuft gerade (Steam erlaubt nur eine Sitzung als CS2)")
    gc = GameCoordinator(lib_path)
    try:
        if not gc.steamid:
            raise SteamError("angemeldeter Steam-Account nicht ermittelbar")
        # CS2 antwortet auf das Hello ohne Begrüßung (4004), die Abfrage klappt trotzdem
        gc.send(GC_MSG_CLIENT_HELLO, b"")
        body = gc.request(GC_MSG_REQUEST_RECENT, pb_field_varint(1, int(gc.steamid) - STEAMID_BASE),
                          GC_MSG_MATCH_LIST, GC_TIMEOUT_S)
    finally:
        gc.close()
    if body is None:
        raise SteamError(f"keine Antwort vom CS2 Game Coordinator ({GC_TIMEOUT_S} s)")
    return gc.steamid, body


def download_folder(cfg: dict) -> Path:
    """Standard: der CS2-replays-Ordner (wie ein Download im Spiel), sonst demos/ im Tracker."""
    if cfg.get("download_folder"):
        p = Path(cfg["download_folder"])
        return p if p.is_absolute() else DATA_DIR / p
    found = find_cs2_replay_folders() if cfg.get("auto_detect_cs2_replays", True) else []
    return found[0] if found else DATA_DIR / "demos"


def demo_base(name: str) -> str:
    """Dateiname ohne Packendung: x.dem.bz2 / x.dem.gz / x.dem -> x.dem"""
    return name.split(".dem")[0] + ".dem"


def download_demo(url: str, target: Path, info: bytes) -> int:
    """Lädt eine Demo herunter und entpackt sie dabei. Erst als .part, dann umbenennen. Gibt die Größe zurück."""
    import urllib.request
    part = target.with_name(target.name + ".part")
    dec = bz2.BZ2Decompressor() if url.endswith(".bz2") else None
    req = urllib.request.Request(url, headers={"User-Agent": "cs2-tracker"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            got, shown = 0, -1
            while chunk := r.read(DOWNLOAD_CHUNK):
                got += len(chunk)
                f.write(dec.decompress(chunk) if dec else chunk)
                pct = got * 100 // total if total else -1
                if pct // 10 != shown // 10:
                    shown = pct
                    print(f"{pct}% " if pct >= 0 else ".", end="", flush=True)
            if total and got < total or dec and not dec.eof:
                raise OSError("Download unvollständig")
        target.parent.mkdir(parents=True, exist_ok=True)
        part.replace(target)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    target.with_name(target.name + ".info").write_bytes(dem_info(info))   # Spieldatum für match_date(), wie bei CS2
    return target.stat().st_size


def want_download(cfg: dict) -> bool:
    """auto_download aus der Config. Noch nie gefragt -> einmal fragen und merken (ohne Konsole: nein)."""
    val = cfg.get("auto_download")
    if val is None:
        if not (sys.stdin and sys.stdin.isatty()):
            return False
        try:
            ans = input("Neue Matches automatisch von Steam herunterladen? "
                        "(Steam muss laufen, CS2 geschlossen sein) [J/n] ")
        except EOFError:
            return False
        val = ans.strip().lower() not in ("n", "nein", "no")
        cfg["auto_download"] = val
        save_config(cfg)
        print("  -> Gespeichert in config.json (auto_download). Einmalig überspringen: --no-download\n")
    return bool(val)


def download_new_matches(cfg: dict) -> int:
    """Holt die letzten Matches von Steam und lädt fehlende Demos herunter. Fehler brechen den Lauf nie ab."""
    print("Suche neue Matches bei Steam ...")
    try:
        steamid, body = recent_steam_matches()
        matches = parse_match_list(body)
    except SteamError as e:
        print(f"  ! {e}. Es geht mit den vorhandenen Demos weiter.")
        return 0
    me = str(cfg.get("steamid64") or "").strip()
    if me and me != steamid:
        print(f"  ! In Steam ist ein anderer Account angemeldet ({steamid}) als in config.json ({me}). "
              "Kein Download.")
        return 0

    target = download_folder(cfg)
    present = {demo_base(d.name) for d in collect_demos(cfg)}
    if target.is_dir():
        present |= {demo_base(f.name) for f in target.iterdir() if f.name.lower().endswith(DEMO_SUFFIXES)}
    todo = [m for m in matches if m["name"] and m["name"] not in present]
    no_link = sum(1 for m in matches if not m["name"])
    print(f"  {len(matches)} Matches bei Steam, {len(todo)} noch nicht vorhanden"
          + (f", {no_link} ohne Download-Link" if no_link else "") + ".")

    loaded = 0
    for i, m in enumerate(sorted(todo, key=lambda m: m["time"] or 0), 1):
        when = datetime.fromtimestamp(m["time"]).strftime("%d.%m.%Y %H:%M") if m["time"] else "?"
        print(f"  [{i}/{len(todo)}] {when}" + (f"  ({m['score']})" if m["score"] else "") + " ... ",
              end="", flush=True)
        try:
            size = download_demo(m["url"], target / m["name"], m["info"])
        except Exception as e:
            code = getattr(e, "code", None)
            print("nicht mehr verfügbar (älter als ~4 Wochen)" if code in (403, 404, 410) else f"Fehler: {e}")
            continue
        loaded += 1
        print(f"{size / 1e6:.0f} MB")
    if todo:
        print(f"  {loaded} Demos gespeichert in {target}")
    return loaded


# --------------------------------------------------------------------------- helpers
def sid(v) -> str:
    if v is None:
        return ""
    try:
        if v != v:  # NaN
            return ""
    except Exception:
        pass
    s = str(v)
    return s[:-2] if s.endswith(".0") else s


# Rundenausgang: echte Demos liefern round_end.reason als Text, ältere Parser als Zahl (Valves RoundEndReason)
OUTCOMES = {"bomb_exploded": "explode", "bomb_defused": "defuse", "t_killed": "elim", "ct_killed": "elim",
            "target_saved": "time", "time_ran_out": "time", "1": "explode", "7": "defuse", "8": "elim", "9": "elim", "12": "time"}


def round_outcome(v) -> str:
    """explode / defuse / elim / time, sonst "" (z. B. Aufgabe, Unentschieden)."""
    if v is None:
        return ""
    s = str(int(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v).strip().lower()
    return OUTCOMES.get(s, "")


def norm_team(v) -> int:
    mapping = {"T": 2, "TERRORIST": 2, "CT": 3, "2": 2, "3": 3}
    if isinstance(v, str):
        return mapping.get(v.strip().upper(), 0)
    try:
        return int(v)
    except Exception:
        return 0


def ev(parser, name, **kw):
    """parse_event, das bei unbekannten Events eine leere Liste liefert."""
    try:
        df = parser.parse_event(name, **kw)
    except Exception:
        return []
    if df is None or len(df) == 0:
        return []
    return df.to_dict("records")


# --------------------------------------------------------------------------- Radar-Karten aus CS2
# Die echten Radar-Bilder liegen im Spielarchiv pak01_dir.vpk: Übersichtsdatei resource/overviews/<map>.txt
# (Umrechnung Welt -> Bild, Ebenen) und panorama/images/overheadmaps/<map>[_lower]_radar_psd.vtex_c (Bild).
# Sie werden einmalig als PNG nach maps/ geschrieben (nicht committen, Valves Bilder).
RADAR_DIR = DATA_DIR / "maps"
VPK_SIGNATURE = 0x55AA1234
VPK_SAME_FILE = 0x7FFF        # Daten liegen direkt in der _dir.vpk hinter dem Verzeichnis
VTEX_BGRA8888 = 28            # Bildformat aller Defuse-Radare (ungepackt oder mit LZ4 gepackt)


class Vpk:
    """Liest Dateien aus einem Valve-Archiv (VPK Version 1/2): Verzeichnis in <name>_dir.vpk,
    Daten in <name>_000.vpk, <name>_001.vpk, ..."""

    def __init__(self, path: Path):
        self.path = path
        self.raw = d = path.read_bytes()
        sig, ver, tree = struct.unpack_from("<III", d, 0)
        if sig != VPK_SIGNATURE:
            raise ValueError(f"{path.name} ist kein VPK-Archiv")
        hdr = 28 if ver == 2 else 12
        self.data_start = hdr + tree
        self.files: dict[str, tuple[int, int, int, bytes]] = {}
        i = hdr

        def text() -> str:
            nonlocal i
            j = d.index(b"\0", i)
            s, i = d[i:j].decode("utf-8", "replace"), j + 1
            return s

        while ext := text():
            while folder := text():
                while name := text():
                    _crc, pre, arc, off, ln, _end = struct.unpack_from("<IHHIIH", d, i)
                    i += 18
                    full = f"{name}.{ext}" if folder == " " else f"{folder}/{name}.{ext}"
                    self.files[full.lower()] = (arc, off, ln, d[i:i + pre])
                    i += pre

    def read(self, name: str) -> bytes | None:
        e = self.files.get(name.lower())
        if e is None:
            return None
        arc, off, ln, pre = e
        if not ln:
            return pre
        if arc == VPK_SAME_FILE:
            return pre + self.raw[self.data_start + off:self.data_start + off + ln]
        with open(self.path.with_name(self.path.name.replace("_dir.vpk", f"_{arc:03d}.vpk")), "rb") as f:
            f.seek(off)
            return pre + f.read(ln)


def find_cs2_vpk() -> Path | None:
    for replays in find_cs2_replay_folders():
        p = replays.parent / "pak01_dir.vpk"    # .../game/csgo/replays -> .../game/csgo/pak01_dir.vpk
        if p.is_file():
            return p
    return None


def parse_kv(text: str) -> dict:
    """Valve-KeyValues (Übersichtsdateien): "key" "value" und "key" { ... }, Kommentare mit //. Schlüssel klein."""
    tokens: list[tuple[str, str]] = []           # (Text, Klammer) – Klammer "{" / "}" oder ""
    # Kommentare nur außerhalb von Anführungszeichen ("uri" "http://…" in der GSI-Datei)
    for m in re.finditer(r'"([^"]*)"|//[^\n]*|([{}])|([^\s{}"]+)', text):
        quoted, brace, bare = m.groups()
        if quoted is None and not brace and not bare:
            continue
        tokens.append(("", brace) if brace else (bare or quoted, ""))

    def block(i: int) -> tuple[dict, int]:
        res = {}
        while i < len(tokens):
            key, brace = tokens[i]
            if brace == "}":
                return res, i + 1
            if i + 1 >= len(tokens):
                break
            val, vbrace = tokens[i + 1]
            if vbrace == "{":
                res[key.lower()], i = block(i + 2)
            else:
                res[key.lower()], i = val, i + 2
        return res, i

    return block(0)[0]


def lz4_block(buf: bytes, out_size: int) -> bytes:
    """Entpackt einen LZ4-Block (ohne Frame-Kopf), wie ihn Source-2-Texturen nutzen."""
    out = bytearray()
    i, n = 0, len(buf)
    while i < n:
        tok = buf[i]
        i += 1
        lit = tok >> 4
        if lit == 15:
            while True:
                b = buf[i]
                i += 1
                lit += b
                if b != 255:
                    break
        out += buf[i:i + lit]
        i += lit
        if i >= n or len(out) >= out_size:
            break
        off = buf[i] | buf[i + 1] << 8
        i += 2
        ml = tok & 15
        if ml == 15:
            while True:
                b = buf[i]
                i += 1
                ml += b
                if b != 255:
                    break
        ml += 4
        start = len(out) - off
        if off <= 0 or start < 0:
            raise ValueError("LZ4: ungültiger Verweis")
        if off >= ml:
            out += out[start:start + ml]
        else:                                     # überlappende Kopie (Muster wiederholen)
            for k in range(ml):
                out.append(out[start + k])
    return bytes(out)


def png_rgba(width: int, height: int, rgba: bytes) -> bytes:
    def chunk(typ: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + typ + data + struct.pack(">I", zlib.crc32(typ + data))
    stride = width * 4
    rows = b"".join(b"\0" + rgba[y * stride:(y + 1) * stride] for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


RADAR_ALPHA_MIN = 100         # Pixel mit weniger Deckkraft (Hilfsraster am Rand) zählen nicht zum Kartenausschnitt
_ALPHA_MASK = bytes(0 if a < RADAR_ALPHA_MIN else 1 for a in range(256))


def alpha_box(width: int, height: int, rgba: bytes) -> list[int] | None:
    """Rechteck [x0, y0, x1, y1] der deckenden Pixel, None bei leerem Bild."""
    alpha = rgba[3::4].translate(_ALPHA_MASK)
    x0, y0, x1, y1 = width, height, -1, -1
    for y in range(height):
        row = alpha[y * width:(y + 1) * width]
        left = len(row) - len(row.lstrip(b"\0"))
        if left == width:
            continue
        right = len(row.rstrip(b"\0"))
        x0, x1, y0, y1 = min(x0, left), max(x1, right), min(y0, y), y + 1
    return [x0, y0, x1, y1] if x1 > 0 else None


def vtex_decode(vtex: bytes) -> tuple[int, int, bytes] | None:
    """Source-2-Textur (.vtex_c) im Format BGRA8888 mit einer Stufe -> (Breite, Höhe, RGBA). Andere Formate: None."""
    data_end = struct.unpack_from("<I", vtex, 0)[0]     # Pixel beginnen hinter dem Ressourcen-Teil
    boff, bcnt = struct.unpack_from("<II", vtex, 8)
    for k in range(bcnt):
        o = 8 + boff + k * 12
        if vtex[o:o + 4] != b"DATA":
            continue
        do = o + 4 + struct.unpack_from("<I", vtex, o + 4)[0]
        w, h = struct.unpack_from("<HH", vtex, do + 20)
        fmt, mips = vtex[do + 26], vtex[do + 27]
        if fmt != VTEX_BGRA8888 or mips != 1 or not w or not h:
            return None
        need, pix = w * h * 4, vtex[data_end:]
        px = pix[:need] if len(pix) == need else lz4_block(pix, need)
        if len(px) != need:
            return None
        rgba = bytearray(px)
        rgba[0::4], rgba[2::4] = px[2::4], px[0::4]       # BGRA -> RGBA
        return w, h, bytes(rgba)
    return None


def extract_radar(vpk: Vpk, map_name: str) -> dict | None:
    """Übersichtsdatei lesen und Radar-Bild(er) als PNG nach RADAR_DIR schreiben. None, wenn es keins gibt."""
    txt = vpk.read(f"resource/overviews/{map_name}.txt")
    img = vpk.read(f"panorama/images/overheadmaps/{map_name}_radar_psd.vtex_c")
    if txt is None or img is None:
        return None
    kv = parse_kv(txt.decode("utf-8", "replace"))
    ov = kv.get(map_name.lower()) or next((v for v in kv.values() if isinstance(v, dict)), {})
    try:
        info = {"x": float(ov["pos_x"]), "y": float(ov["pos_y"]), "scale": float(ov["scale"])}
    except (KeyError, ValueError):
        return None
    dec = vtex_decode(img)
    if dec is None:
        return None
    w, h, rgba = dec
    RADAR_DIR.mkdir(parents=True, exist_ok=True)
    info["img"] = f"{map_name}.png"
    info["size"] = w
    info["box"] = alpha_box(w, h, rgba) or [0, 0, w, h]   # sichtbarer Kartenteil in Bildpixeln
    (RADAR_DIR / info["img"]).write_bytes(png_rgba(w, h, rgba))
    # Zweite Ebene (Nuke, Vertigo, Train): Abschnitt neben "default", Grenze = dessen AltitudeMax
    for name, sec in (ov.get("verticalsections") or {}).items():
        if name == "default" or not isinstance(sec, dict):
            continue
        try:
            info["split"] = float(sec["altitudemax"])
        except (KeyError, ValueError):
            continue
        lower = vpk.read(f"panorama/images/overheadmaps/{map_name}_{name}_radar_psd.vtex_c")
        ldec = vtex_decode(lower) if lower else None
        if ldec and ldec[0] == w and ldec[1] == h:          # gleiche Umrechnung wie das Hauptbild
            info["lower"] = f"{map_name}_{name}.png"
            (RADAR_DIR / info["lower"]).write_bytes(png_rgba(*ldec))
            lb = alpha_box(*ldec)
            if lb:
                b = info["box"]
                info["box"] = [min(b[0], lb[0]), min(b[1], lb[1]), max(b[2], lb[2]), max(b[3], lb[3])]
        break
    return info


_radar_cache: dict | None = None


def radar_infos(maps) -> dict[str, dict]:
    """Radar-Infos für die genannten Maps, fehlende werden einmalig aus der CS2-VPK geholt.
    Gemerkt in maps/radar.json (auch Maps ohne Radar, damit die VPK nicht jedes Mal gelesen wird)."""
    global _radar_cache
    cache_path = RADAR_DIR / "radar.json"
    if _radar_cache is None:
        try:
            _radar_cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _radar_cache = {}
    cache = _radar_cache
    maps = [m for m in dict.fromkeys(maps) if m]

    def usable(m):
        i = cache.get(m)
        return i is None or (RADAR_DIR / i["img"]).is_file()

    missing = [m for m in maps if m not in cache or not usable(m)]
    vpk_path = find_cs2_vpk() if missing or cache.get("_vpk") is None else None
    stamp = f"{vpk_path}|{vpk_path.stat().st_mtime_ns}" if vpk_path else None
    if stamp and cache.get("_vpk") not in (None, stamp):          # CS2-Update -> Radare neu holen
        missing = maps
        cache.clear()
    if missing and vpk_path:
        try:
            vpk = Vpk(vpk_path)
        except (OSError, ValueError, struct.error) as e:
            print(f"  ! CS2-Archiv nicht lesbar ({e}), Karten ohne Radar-Bild.")
            vpk = None
        for m in missing if vpk else []:
            try:
                cache[m] = extract_radar(vpk, m)
            except Exception as e:          # kaputte Datei darf den Lauf nicht abbrechen
                if os.environ.get("CS2_DEBUG"):
                    traceback.print_exc()
                print(f"  ! Radar für {m} nicht lesbar ({e}).")
                cache[m] = None
        cache["_vpk"] = stamp
        try:
            RADAR_DIR.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(cache, indent=1), encoding="utf-8")
        except OSError:
            pass
    return {m: cache[m] for m in maps if cache.get(m) and usable(m)}


def ensure_levels(map_name: str) -> None:
    """Ebenengrenze aus der Übersichtsdatei übernehmen (überschreibt den eingebauten Wert in LEVELS)."""
    info = radar_infos([map_name]).get(map_name)
    if info and info.get("split") is not None:
        LEVELS[map_name] = info["split"]


# --------------------------------------------------------------------------- analysis
# Z-Grenze: darunter = untere Ebene. Wird aus Valves Übersichtsdatei übernommen, wenn CS2 installiert ist
# (ensure_levels). Diese Werte sind der Rückfall und stimmen mit den Übersichtsdateien überein (29.11.2026).
LEVELS = {"de_nuke": -495, "de_vertigo": 11700, "de_train": -50}
WALK_CELL = 24            # Rastergröße (Units) für den Map-Grundriss
WALK_EVERY = 64           # jede wievielte Tick-Position (1 s) für den Grundriss gesammelt wird
DATA_VERSION = 25# erhöhen, wenn neue Stats dazukommen -> alte Einträge werden neu ausgewertet
MOVING_SPEED = 100        # ab dieser Geschwindigkeit (Units/s) gilt ein Schuss als "in Bewegung"
FIRST_SHOT_GAP = 32       # Ticks Pause (0,5 s), nach denen ein Schuss als "erster Schuss" zählt
HIT_WINDOW = 2            # Ticks zwischen Schuss und Treffer-Event
NON_GUNS = {"hegrenade", "flashbang", "smokegrenade", "molotov", "incgrenade", "decoy",
            "c4", "taser", "inferno", "world", ""}
SHOTGUNS = {"nova", "xm1014", "mag7", "sawedoff"}


def wname(w) -> str:
    w = str(w or "").lower()
    w = w[7:] if w.startswith("weapon_") else w
    return w[:-4] if w.endswith("_off") else w   # z. B. m4a1_silencer_off = M4A1-S ohne Schalldämpfer


def hurt_damage(h: dict, left: int) -> int:
    """Echter Schaden eines player_hurt bei left Rest-Leben vorher. dmg_health ist in echten Demos bei ~25 % der
    Treffer um 1 zu klein (abgerundet), health (Leben danach) stimmt mit der Tick-Prop -> Differenz. Ohne health
    (ältere Parser): dmg_health, auf das Rest-Leben gedeckelt."""
    after = num(h.get("health"))
    if after is not None:
        return max(0, left - int(round(after)))
    return max(0, min(int(h.get("dmg_health") or 0), left))


def is_gun(w: str) -> bool:
    return not (w in NON_GUNS or "knife" in w or "bayonet" in w)


UNIT_M = 0.0254                 # 1 Hammer-Unit ≈ 1 Zoll
DUEL_BUCKETS = (10, 20, 30)     # Grenzen in Metern: <10, 10–20, 20–30, ab 30


def duel_bucket(d: dict) -> int | None:
    """Distanzklasse eines Kills aus den Positionen von Angreifer und Opfer (Index in duels)."""
    a = [num(d.get(f"attacker_{c}")) for c in "XYZ"]
    u = [num(d.get(f"user_{c}")) for c in "XYZ"]
    if None in a[:2] or None in u[:2]:
        return None
    dz = (a[2] - u[2]) if a[2] is not None and u[2] is not None else 0
    m = ((a[0] - u[0]) ** 2 + (a[1] - u[1]) ** 2 + dz ** 2) ** 0.5 * UNIT_M
    return sum(m >= g for g in DUEL_BUCKETS)


def is_head(v) -> bool:
    return v in (1, "1", "head", "Head", "HEAD")


def detect_players(parser) -> dict[str, str]:
    """steamid -> name aller Spieler in der Demo."""
    out = {}
    for d in ev(parser, "player_death"):
        for pre in ("attacker", "user"):
            s = sid(d.get(f"{pre}_steamid"))
            if s and s != "0":
                out[s] = d.get(f"{pre}_name") or out.get(s) or s
    return out


def level_of(map_name: str, z) -> int:
    lim = LEVELS.get(map_name)
    try:
        return 1 if lim is not None and float(z) < lim else 0
    except (TypeError, ValueError):
        return 0


OVERPEEK_S = 3     # Tod so kurz nach dem eigenen Kill = nachgesetzt statt zurückgezogen
ALONE_M = 15       # ab diesem Abstand zum nächsten lebenden Mitspieler gilt ein Tod als "allein"


def death_context(parser, me: str, my_deaths: list, my_kills: list, my_team: list) -> list[list]:
    """Pro eigenem Tod: [Runde (ab 1), Sekunden seit meinem letzten Kill in dieser Runde (None = keiner in den
    letzten OVERPEEK_S), Abstand zum nächsten lebenden Mitspieler in m (-1 = keiner mehr am Leben,
    None = unbekannt), getradet 0/1]. Positionen der Mitspieler am Todes-Tick, eigene aus dem Event."""
    if not my_deaths:
        return []
    rows: dict[int, list] = defaultdict(list)
    try:
        df = parser.parse_ticks(["X", "Y", "Z", "health", "team_num"], ticks=sorted({t for t, *_ in my_deaths}))
        for row in df.to_dict("records"):
            rows[int(row["tick"])].append(row)
    except Exception:
        pass
    out = []
    for t, r, traded, d in my_deaths:
        prev = [k for k, kr in my_kills if kr == r and k < t]    # gleicher Tick = gegenseitiger Kill, kein Nachsetzen
        since = round((t - max(prev)) / TICKRATE, 1) if prev and t - max(prev) <= OVERPEEK_S * TICKRATE else None
        mx, my, mz = (num(d.get(f"user_{c}")) for c in "XYZ")
        dist = None
        if rows.get(t) and mx is not None and my is not None:
            ds = []
            for row in rows[t]:
                x, y = num(row.get("X")), num(row.get("Y"))
                if (sid(row.get("steamid")) == me or norm_team(row.get("team_num")) != my_team[r]
                        or (num(row.get("health")) or 0) <= 0 or x is None or y is None):
                    continue
                dz = (num(row.get("Z")) or 0) - (mz or 0)
                ds.append(((x - mx) ** 2 + (y - my) ** 2 + dz ** 2) ** 0.5 * UNIT_M)
            dist = round(min(ds), 1) if ds else -1
        out.append([r + 1, since, dist, int(traded)])
    return out


def num(v):
    try:
        f = float(v)
        return None if f != f else f
    except (TypeError, ValueError):
        return None


def walk_grid(parser, map_name: str, start_tick: int, end_tick: int) -> dict[str, int]:
    """Wo sich Spieler aufgehalten haben, als Raster. Daraus zeichnet das Dashboard den Map-Grundriss."""
    ticks = list(range(start_tick, end_tick, WALK_EVERY))
    if not ticks:
        return {}
    try:
        df = parser.parse_ticks(["X", "Y", "Z", "health"], ticks=ticks)
    except Exception:
        try:
            df = parser.parse_ticks(["X", "Y", "Z"], ticks=ticks)
        except Exception:
            return {}
    grid = Counter()
    for r in df.to_dict("records"):
        x, y = num(r.get("X")), num(r.get("Y"))
        if x is None or y is None or (x == 0 and y == 0):
            continue
        hp = num(r.get("health"))
        if hp is not None and hp <= 0:
            continue
        grid[f"{int(x // WALK_CELL)},{int(y // WALK_CELL)},{level_of(map_name, r.get('Z'))}"] += 1
    return dict(grid)


REPLAY_STEP = 16          # Ticks zwischen zwei Replay-Bildern (64 Tick -> 4 Bilder pro Sekunde)
REPLAY_TAIL = 3 * TICKRATE  # nach Rundenende noch 3 s zeigen
GRENADES = {  # Event -> (Typ, Dauer in Ticks falls kein Ende-Event, Ende-Event); Smoke in echten Demos 22,06 s
    "smokegrenade_detonate": ("smoke", 22 * TICKRATE, "smokegrenade_expired"),
    "inferno_startburn": ("fire", 7 * TICKRATE, "inferno_expire"),
    "flashbang_detonate": ("flash", TICKRATE // 2, None),
    "hegrenade_detonate": ("he", TICKRATE // 2, None),
    "decoy_started": ("decoy", 15 * TICKRATE, "decoy_detonate"),
}


def build_replay(parser, map_name, me, start_tick, end_ticks, boundaries, round_teams,
                 names, deaths, winners, round_of, throws=(), hurts=()) -> dict | None:
    """Daten für das 2D-Replay: Positionen, Blickrichtung und Leben aller Spieler pro Runde,
    Granaten (Wirkung von t bis e) mit Flugbahnen aller Spieler (throws aus nade_throws())."""
    n_rounds = len(end_ticks)
    freeze = {}
    for e in ev(parser, "round_freeze_end"):
        t = int(e["tick"])
        r = round_of(t)
        if r >= 0 and r not in freeze:
            freeze[r] = t

    windows = []
    for r in range(n_rounds):
        s = freeze.get(r, boundaries[r - 1] if r > 0 else start_tick)
        e = end_ticks[r] + REPLAY_TAIL
        if r < len(boundaries):
            e = min(e, max(boundaries[r], end_ticks[r]))
        windows.append((s, e, list(range(s, e + 1, REPLAY_STEP))))
    all_ticks = sorted({t for _, _, ts in windows for t in ts})
    if not all_ticks:
        return None

    df = None
    for props in (["X", "Y", "Z", "yaw", "health"], ["X", "Y", "Z", "health"], ["X", "Y", "Z"]):
        try:
            df = parser.parse_ticks(props, ticks=all_ticks)
            break
        except Exception:
            continue
    if df is None or len(df) == 0:
        return None

    players = sorted({s for rt in round_teams for s, t in rt.items() if t in (2, 3) and s and s != "0"})
    idx = {s: i for i, s in enumerate(players)}
    levels = map_name in LEVELS
    stride = 5 if levels else 4

    cols = {c: df[c].tolist() for c in df.columns if c in ("tick", "steamid", "X", "Y", "Z", "yaw", "health")}
    frame: dict[int, dict[int, list]] = defaultdict(dict)
    for i, t in enumerate(cols["tick"]):
        p = idx.get(sid(cols["steamid"][i]))
        if p is None:
            continue
        x, y = num(cols["X"][i]), num(cols["Y"][i])
        if x is None or y is None:
            continue
        yaw = num(cols["yaw"][i]) if "yaw" in cols else None
        hp = num(cols["health"][i]) if "health" in cols else None
        v = [round(x), round(y), round(yaw) if yaw is not None else None, int(hp) if hp is not None else 100]
        if levels:
            v.append(level_of(map_name, cols["Z"][i] if "Z" in cols else None))
        frame[int(t)][p] = v

    # Granaten und Bombe
    nades = []
    for name, (kind, dur, end_name) in GRENADES.items():
        ends = defaultdict(list)   # entityid -> Ende-Ticks (entityids werden über Runden wiederverwendet)
        if end_name:
            for e in ev(parser, end_name):
                ends[e.get("entityid")].append(int(e["tick"]))
        for e in ev(parser, name):
            t = int(e["tick"])
            r = round_of(t)
            x, y = num(e.get("x", e.get("X"))), num(e.get("y", e.get("Y")))
            if r < 0 or x is None or y is None:
                continue
            # erstes Ende danach, aber nicht das einer späteren Granate mit derselben entityid
            end = min((te for te in ends.get(e.get("entityid"), ()) if t < te <= t + 2 * dur), default=t + dur)
            nades.append({"r": r, "t": t, "e": end, "k": kind, "x": round(x), "y": round(y),
                          "l": level_of(map_name, e.get("z", e.get("Z"))),
                          "p": idx.get(sid(e.get("user_steamid")), -1)})
    bomb = []
    for name, kind in (("bomb_planted", "plant"), ("bomb_defused", "defuse"), ("bomb_exploded", "explode")):
        for e in ev(parser, name, player=["X", "Y", "Z"]):
            t = int(e["tick"])
            r = round_of(t)
            if r >= 0:
                x, y = num(e.get("user_X")), num(e.get("user_Y"))
                bomb.append({"r": r, "t": t, "k": kind, "x": round(x) if x is not None else None,
                             "y": round(y) if y is not None else None,
                             "l": level_of(map_name, e.get("user_Z")), "p": idx.get(sid(e.get("user_steamid")), -1)})

    # Schüsse: Richtung jeder Kugel inklusive Rückstoß (fire_bullets) für die Schusslinien, [Tick, Spieler, Yaw]
    shots: dict[int, list] = defaultdict(list)
    for e in ev(parser, "fire_bullets"):
        t, p, yaw = int(e["tick"]), idx.get(sid(e.get("user_steamid"))), num(e.get("angles_y"))
        r = round_of(t)
        if r >= 0 and p is not None and yaw is not None:
            shots[r].append([t, p, round(yaw, 1)])
    flights = nade_flights(throws, idx, round_of, map_name)

    # Treffer: [Tick, Opfer, Angreifer, Schaden (hurt_damage()), Kopf] für Schadenszahlen und das Leben im Replay
    hits: dict[int, list] = defaultdict(list)
    for h in hurts:
        v = idx.get(sid(h.get("user_steamid")))
        if v is not None and h.get("_dmg"):
            hits[h["_r"]].append([int(h["tick"]), v, idx.get(sid(h.get("attacker_steamid")), -1), h["_dmg"],
                                  1 if str(h.get("hitgroup", "")).lower() in ("head", "1") else 0])
    # Blendungen: [Tick, Spieler, Dauer in Ticks]; tote Spieler (Zuschauer) werden auch „geblendet“ -> weglassen
    died = {(d["_r"], idx.get(d["_vic"])): int(d["tick"]) for d in deaths}
    blinds: dict[int, list] = defaultdict(list)
    for b in ev(parser, "player_blind"):
        t, p, dur = int(b["tick"]), idx.get(sid(b.get("user_steamid"))), num(b.get("blind_duration"))
        r = round_of(t)
        if r < 0 or p is None or not dur or dur < 0.1 or died.get((r, p), 1 << 40) <= t:
            continue
        blinds[r].append([t, p, round(dur * TICKRATE)])

    rounds = []
    for r, (s, e, ts) in enumerate(windows):
        frames = []
        for t in ts:
            f = frame.get(t, {})
            row = []
            for p in range(len(players)):
                row.extend(f.get(p, [None] * stride))
            frames.append(row)
        kills = [{"t": int(d["tick"]), "a": idx.get(d["_att"], -1), "v": idx.get(d["_vic"], -1),
                  "w": wname(d.get("weapon")), "hs": bool(d.get("headshot"))}
                 for d in deaths if d["_r"] == r]
        rounds.append({
            "s": s, "e": e, "teams": [round_teams[r].get(p, 0) for p in players],
            "win": winners[r], "frames": frames, "kills": kills,
            "nades": [{k: v for k, v in n.items() if k != "r"} for n in nades if n["r"] == r],
            "bomb": [{k: v for k, v in b.items() if k != "r"} for b in bomb if b["r"] == r],
            "shots": sorted(shots[r]),
            "fly": flights.get(r, []),
            "hits": sorted(hits[r]),
            "blind": sorted(blinds[r]),
        })
    return {
        "v": 1, "map": map_name, "tickrate": TICKRATE, "step": REPLAY_STEP, "stride": stride,
        "levels": levels, "players": [{"id": p, "name": names.get(p, p), "me": p == me} for p in players],
        "rounds": rounds,
    }


def write_replay(key: str, data: dict) -> str:
    """Speichert ein Replay als JS-Datei (lädt im Browser auch ohne Server). Gibt den relativen Pfad zurück."""
    import hashlib

    rid = hashlib.sha1(key.encode()).hexdigest()[:16]
    REPLAY_DIR.mkdir(exist_ok=True)
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    (REPLAY_DIR / f"{rid}.js").write_text(
        f'(window.__replays=window.__replays||{{}})["{rid}"]={blob};', encoding="utf-8")
    return f"replays/{rid}.js"


SPECIAL_KILLS = [  # (Prüfung, Bezeichnung, Punkte)
    (lambda d, w: bool(d.get("noscope")) and w in ("awp", "ssg08", "scar20", "g3sg1"), "Noscope", 25),
    (lambda d, w: "knife" in w or "bayonet" in w, "Messer-Kill", 30),
    (lambda d, w: w == "taser", "Zeus-Kill", 25),
    # Einzelschuss-Pistolen: ein Headshot ist hier fast immer ein One-Tap (echte Demos: ~1 pro Match)
    (lambda d, w: bool(d.get("headshot")) and w == "deagle", "Deagle-Headshot", 20),
    (lambda d, w: bool(d.get("headshot")) and w == "revolver", "R8-Headshot", 20),
    (lambda d, w: (num(d.get("penetrated")) or 0) > 0, "Wallbang", 15),
    (lambda d, w: bool(d.get("thrusmoke")), "Durch Smoke", 15),
    (lambda d, w: bool(d.get("attackerblind")), "Geblendet", 15),
    (lambda d, w: bool(d.get("attackerinair")), "Im Sprung", 15),
]
MULTI = {3: ("3K", 40), 4: ("4K", 70), 5: ("ACE", 100)}


def find_highlights(deaths, me, n_rounds, won, clutch_round, team_of) -> list[dict]:
    """Deine besten Runden mit Punktzahl, Titel und Zeitfenster zum Anspringen."""
    out = []
    for r in range(n_rounds):
        kills = [d for d in deaths if d["_r"] == r and d["_att"] == me and d["_vic"] != me
                 and team_of(d["_vic"], r) != team_of(me, r)]
        score, parts, tags = 0, [], []
        n = min(len(kills), 5)
        if n >= 3:
            title, pts = MULTI[n]
            span = (int(kills[-1]["tick"]) - int(kills[0]["tick"])) / TICKRATE
            if span <= 10:
                pts += 15
                tags.append(f"in {span:.0f} s")
            score += pts
            parts.append(title)
        c = clutch_round[r]
        if c and won[r]:
            x = int(c[2:])
            score += 20 * x + (10 if x >= 3 else 0)
            parts.append(f"Clutch {c}")
        for d in kills:
            w = wname(d.get("weapon"))
            for check, label, pts in SPECIAL_KILLS:
                try:
                    hit = check(d, w)
                except Exception:
                    hit = False
                if hit:
                    score += pts
                    tags.append(label)
        if not score:
            continue
        if not parts:
            n_same = tags.count(tags[0]) if tags else 0
            parts.append((f"{n_same}× " if n_same > 1 else "") + tags[0] if tags else "Highlight")
        ticks = [int(d["tick"]) for d in kills] or [None]
        out.append({
            "r": r, "score": score, "title": " + ".join(parts),
            "tags": list(dict.fromkeys(tags)), "kills": len(kills),
            "weapons": list(dict.fromkeys(wname(d.get("weapon")) for d in kills)),
            "hs": sum(bool(d.get("headshot")) for d in kills),
            "t0": (ticks[0] - 4 * TICKRATE) if ticks[0] else None,
            "t1": (ticks[-1] + 2 * TICKRATE) if ticks[-1] else None,
        })
    return sorted(out, key=lambda h: -h["score"])


def playdemo_cmd(path: Path) -> str | None:
    """Konsolenbefehl, um die Demo in CS2 zu öffnen (gepackte Demos kann CS2 nicht direkt abspielen)."""
    if not path.name.lower().endswith(".dem"):
        return None
    parts = [p.lower() for p in path.parts]
    if len(parts) >= 3 and parts[-2] == "replays" and parts[-3] == "csgo":
        return f"playdemo replays/{path.stem}"
    return f'playdemo "{path}"'


def hltv_rating(kills: int, deaths: int, rounds: int, mk: Counter) -> float:
    if not rounds:
        return 0.0
    kpr = kills / rounds
    spr = (rounds - deaths) / rounds
    rmk = (mk[1] + 4 * mk[2] + 9 * mk[3] + 16 * mk[4] + 25 * mk[5]) / rounds
    return (kpr / 0.679 + 0.7 * spr / 0.317 + rmk / 1.277) / 2.7


def shot_speeds(parser, fires: list[dict], me: str) -> list[float | None]:
    """Horizontale Geschwindigkeit beim Schuss. Erst aus den Event-Props, sonst aus Positionen."""
    out = []
    for f in fires:
        vx, vy = f.get("user_velocity_X"), f.get("user_velocity_Y")
        try:
            out.append((float(vx) ** 2 + float(vy) ** 2) ** 0.5 if vx == vx and vy == vy else None)
        except (TypeError, ValueError):
            out.append(None)
    if fires and all(v is None for v in out):
        # Fallback: Position 4 Ticks vor dem Schuss vergleichen
        ticks = sorted({int(f["tick"]) for f in fires} | {int(f["tick"]) - 4 for f in fires})
        try:
            df = parser.parse_ticks(["X", "Y"], ticks=ticks)
            pos = {int(r["tick"]): (float(r["X"]), float(r["Y"]))
                   for r in df.to_dict("records") if sid(r.get("steamid")) == me}
            out = []
            for f in fires:
                t = int(f["tick"])
                a, b = pos.get(t - 4), pos.get(t)
                out.append(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 * TICKRATE / 4 if a and b else None)
        except Exception:
            pass
    return out


FLASH_MIN_S = 1.0   # ab dieser Blenddauer zählt eine Blendung als wirksam (kürzere sind kaum spürbar)


def flash_stats(parser, me: str, deaths: list[dict], round_of, team_of, per: dict | None = None) -> dict:
    """Wirkung der eigenen Flashbangs. per (optional) bekommt pro Flash (Tick, entityid) ->
    [geblendete Gegner, geblendete Mitspieler inkl. mir, Blendzeit der Gegner in s], jeweils ab FLASH_MIN_S.
    player_blind hat denselben Tick und dieselbe entityid wie flashbang_detonate. entityids werden
    über Runden wiederverwendet, deshalb wird über (Tick, entityid) zugeordnet. Tote Spieler
    (Zuschauer) werden in echten Demos auch „geblendet“ und deshalb über health herausgefiltert."""
    mine = {(int(e["tick"]), e.get("entityid")) for e in ev(parser, "flashbang_detonate")
            if sid(e.get("user_steamid")) == me and round_of(int(e["tick"])) >= 0}
    res = {"thrown": len(mine), "effective": 0, "enemies": 0, "enemy_time": 0.0,
           "team": 0, "self": 0, "kills": 0}
    if not mine:
        return res
    blinds = [b for b in ev(parser, "player_blind") if (int(b["tick"]), b.get("entityid")) in mine]
    alive = None
    try:
        df = parser.parse_ticks(["health"], ticks=sorted({int(b["tick"]) for b in blinds}))
        alive = {(int(r["tick"]), sid(r.get("steamid"))) for r in df.to_dict("records") if (num(r.get("health")) or 0) > 0}
    except Exception:
        pass
    hit_flashes = set()
    windows = []   # (Gegner, von, bis) für Kills an geblendeten Gegnern
    for b in blinds:
        t, vic = int(b["tick"]), sid(b.get("user_steamid"))
        dur = num(b.get("blind_duration")) or 0
        if alive is not None and (t, vic) not in alive:
            continue
        r = round_of(t)
        vt = team_of(vic, r)
        strong = dur >= FLASH_MIN_S
        one = per.setdefault((t, b.get("entityid")), [0, 0, 0.0]) if per is not None else [0, 0, 0.0]
        if vic == me:
            res["self"] += strong
            one[1] += strong
        elif vt not in (2, 3):
            continue
        elif vt == team_of(me, r):
            res["team"] += strong
            one[1] += strong
        else:
            if strong:
                one[0] += 1
                one[2] = round(one[2] + dur, 1)
            # Kills zählen während der ganzen Blenddauer, auch bei kurzen Blendungen
            windows.append((vic, t, t + dur * TICKRATE))
            if strong:
                res["enemies"] += 1
                res["enemy_time"] += dur
                hit_flashes.add((t, b.get("entityid")))
    res["effective"] = len(hit_flashes)
    res["enemy_time"] = round(res["enemy_time"], 1)
    # Kills des eigenen Teams (inkl. mir) an Gegnern, solange sie von meiner Flash geblendet sind
    for d in deaths:
        t, r = int(d["tick"]), d["_r"]
        if d["_att"] and team_of(d["_att"], r) == team_of(me, r) and team_of(d["_vic"], r) not in (0, team_of(me, r)):
            if any(v == d["_vic"] and a <= t <= z for v, a, z in windows):
                res["kills"] += 1
    return res


# Granaten-Flugbahnen: parse_grenades() liefert pro Tick die Position jedes Projektils (Klassen "...Projectile").
NADE_CLASSES = {"CSmokeGrenadeProjectile": "smoke", "CFlashbangProjectile": "flash", "CHEGrenadeProjectile": "he",
                "CMolotovProjectile": "fire", "CIncendiaryGrenadeProjectile": "fire", "CDecoyProjectile": "decoy"}
NADE_EVENTS = {"smoke": "smokegrenade_detonate", "flash": "flashbang_detonate", "he": "hegrenade_detonate",
               "decoy": "decoy_started", "fire": "inferno_startburn"}
FIRE_WEAPONS = {"inferno", "molotov", "incgrenade"}
FIRE_S = 7                # Brenndauer, falls inferno_expire fehlt
NADE_PATH_EPS = 4         # Units: Flugbahn vereinfachen (von oben gesehen ist jeder Flugabschnitt eine Gerade)


def simplify_path(pts: list[tuple[float, float]], eps: float) -> list[int]:
    """Ramer-Douglas-Peucker in 2D. Liefert die Indizes der behaltenen Punkte (erster und letzter immer)."""
    keep = {0, len(pts) - 1}
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        ln = math.hypot(dx, dy)
        best, bi = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts[i]
            d = abs(dy * (px - ax) - dx * (py - ay)) / ln if ln > 1e-9 else math.hypot(px - ax, py - ay)
            if d > best:
                best, bi = d, i
        if best > eps:
            keep.add(bi)
            stack += [(a, bi), (bi, b)]
    return sorted(keep)


def simplify_timed(pts: list[tuple[int, float, float]], eps: float) -> list[int]:
    """Ramer-Douglas-Peucker mit Zeit (Synchronized Euclidean Distance): Abstand jedes Punkts zur Position, die
    die Gerade zwischen zwei behaltenen Punkten zum selben Tick hätte. So bleibt beim Abspielen auch das Tempo
    erhalten (Abpraller, Rollen). pts = [(Tick, x, y)], liefert die Indizes der behaltenen Punkte."""
    keep = {0, len(pts) - 1}
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ta, ax, ay), (tb, bx, by) = pts[a], pts[b]
        best, bi = -1.0, -1
        for i in range(a + 1, b):
            ti, px, py = pts[i]
            f = (ti - ta) / (tb - ta) if tb > ta else 0.0
            d = math.hypot(px - (ax + (bx - ax) * f), py - (ay + (by - ay) * f))
            if d > best:
                best, bi = d, i
        if best > eps:
            keep.add(bi)
            stack += [(a, bi), (bi, b)]
    return sorted(keep)


def nade_rows(parser) -> list[dict]:
    """Alle fliegenden Granaten aller Spieler aus parse_grenades() (einmal pro Demo, ~3 s)."""
    try:
        df = parser.parse_grenades()
    except Exception:
        return []
    if df is None or len(df) == 0:
        return []
    df = df[df["grenade_type"].isin(list(NADE_CLASSES))]
    if len(df) == 0:
        return []
    c = {k: df[k].tolist() for k in ("grenade_type", "grenade_entity_id", "x", "y", "z", "tick", "steamid")}
    rows = []
    for i in range(len(df)):
        x, y = num(c["x"][i]), num(c["y"][i])
        if x is None or y is None:
            continue
        rows.append({"_ent": c["grenade_entity_id"][i], "_k": NADE_CLASSES[c["grenade_type"][i]],
                     "_t": int(c["tick"][i]), "_sid": sid(c["steamid"][i]), "x": x, "y": y, "z": num(c["z"][i])})
    return rows


def nade_end(s: list[dict], dets: dict) -> tuple[dict | None, int]:
    """Detonation eines Wurfs: über entityid und Tick, Molotov über Werfer und Tick (das Feuer hat eine eigene
    entityid). Ohne Detonation = erster Stillstand (Projektil bleibt liegen) oder letzter Tick."""
    k, t0, t_last = s[0]["_k"], s[0]["_t"], s[-1]["_t"]
    det = None
    for e in dets.get(k, ()):
        te = int(e["tick"])
        if k == "fire":
            if sid(e.get("user_steamid")) == s[0]["_sid"] and t_last - 2 <= te <= t_last + 8 \
                    and (det is None or abs(te - t_last) < abs(int(det["tick"]) - t_last)):
                det = e
        elif e.get("entityid") == s[0]["_ent"] and t0 <= te <= t_last + 2:
            det = e
            break
    if det is not None:
        return det, int(det["tick"])
    for a, b in zip(s, s[1:]):
        if abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]) + abs((a["z"] or 0) - (b["z"] or 0)) < 0.01:
            return None, a["_t"]
    return None, t_last


def nade_throws(parser, round_of) -> list[tuple[list[dict], dict | None, int]]:
    """Alle Würfe aller Spieler in Spielrunden: (Projektil-Zeilen, Detonations-Event oder None, End-Tick),
    zeitlich sortiert. Grundlage für grenade_paths() (eigene) und die Flugbahnen im Replay (alle)."""
    rows = nade_rows(parser)
    if not rows:
        return []
    segs = sorted((s for s in nade_segments(rows) if round_of(s[0]["_t"]) >= 0), key=lambda s: s[0]["_t"])
    dets = {k: ev(parser, name) for k, name in NADE_EVENTS.items()}
    return [(s, *nade_end(s, dets)) for s in segs]


def nade_path(s: list[dict], det: dict | None, t_end: int) -> list[dict]:
    """Flugbahn bis zur Detonation, Detonationspunkt aus dem Event als letzter Punkt."""
    path = [p for p in s if p["_t"] <= t_end] or s[:1]
    if det is not None and num(det.get("x")) is not None and num(det.get("y")) is not None:
        path = path + [{"_t": t_end, "x": num(det["x"]), "y": num(det["y"]), "z": num(det.get("z"))}]
    return path


NADE_FLY_EPS = 6          # Units: erlaubte Abweichung der Replay-Flugbahn zum selben Tick


def nade_flights(throws: list, idx: dict, round_of, map_name: str) -> dict[int, list]:
    """Flugbahnen aller Spieler fürs Replay, pro Runde: k Art, p Spieler-Index, t Wurf-Tick, l Ebene am Ende,
    q = [dTick, x, y, ...] (dTick seit t, zeitlich vereinfacht, letzter Punkt = Detonation)."""
    out: dict[int, list] = defaultdict(list)
    for s, det, t_end in throws:
        p = idx.get(s[0]["_sid"])
        path = nade_path(s, det, t_end)
        if p is None or len(path) < 2:
            continue
        t0 = path[0]["_t"]
        keep = simplify_timed([(q["_t"], q["x"], q["y"]) for q in path], NADE_FLY_EPS)
        flat = []
        for i in keep:
            flat += [path[i]["_t"] - t0, round(path[i]["x"]), round(path[i]["y"])]
        out[round_of(t0)].append({"k": s[0]["_k"], "p": p, "t": t0, "l": level_of(map_name, path[-1]["z"]), "q": flat})
    return out


def nade_segments(rows: list[dict]) -> list[list[dict]]:
    """Projektil-Zeilen in einzelne Würfe teilen. entityids werden über Runden wiederverwendet,
    deshalb beginnt bei einer Lücke in den Ticks ein neuer Wurf."""
    by_ent: dict = defaultdict(list)
    for r in rows:
        by_ent[(r["_ent"], r["_k"], r.get("_sid"))].append(r)
    segs = []
    for rs in by_ent.values():
        rs.sort(key=lambda r: r["_t"])
        cur = [rs[0]]
        for a, b in zip(rs, rs[1:]):
            if b["_t"] - a["_t"] > 1:
                segs.append(cur)
                cur = []
            cur.append(b)
        segs.append(cur)
    return segs


def grenade_paths(parser, throws: list, me: str, map_name: str, round_of, my_team: list[int], hurts: list[dict],
                  flash_per: dict) -> list[dict]:
    """Eigene Granaten mit Flugbahn, Wurfposition und Wirkung.
    Pro Wurf: k = smoke/flash/he/fire/decoy, r = Runde (0-basiert), s = Seite (2 = T, 3 = CT), t = Sekunden seit
    Rundenstart (Ende der Freezetime), tk = Tick des Wurfs, p = Flugbahn [x0, y0, x1, y1, ...] (vereinfacht, letzter Punkt = Detonation),
    l = Ebene am Ende, o = [X, Y, Z, Pitch, Yaw] einen Tick vor dem Wurf (für setpos/setang), m = Wurfart
    ("j" Sprung, "r" Laufen, "c" geduckt, "" stehend), e = Wirkung: Flash [Gegner, Mitspieler, Gegner-Blendzeit s],
    HE/Molotov [Schaden an Gegnern, Schaden an Mitspielern], x = True, wenn keine Detonation gefunden wurde."""
    # throws ist zeitlich sortiert, damit ein Treffer bei überlappenden Molotovs dem früheren zugerechnet wird
    mine = [t for t in throws if t[0][0]["_sid"] == me]
    if not mine:
        return []
    segs = [s for s, _, _ in mine]
    fire_end = {}
    for e in ev(parser, "inferno_expire"):
        fire_end.setdefault(e.get("entityid"), []).append(int(e["tick"]))
    freeze = {}
    for e in ev(parser, "round_freeze_end"):
        t = int(e["tick"])
        freeze.setdefault(round_of(t), t)

    # Wurfposition und Blick einen Tick vor dem ersten Projektil-Tick, Geschwindigkeit aus 2 Ticks davor
    starts = [s[0]["_t"] for s in segs]
    want = sorted({t - d for t in starts for d in (1, 3)})
    stand = {}
    for props in (["X", "Y", "Z", "pitch", "yaw", "is_airborne", "duck_amount"], ["X", "Y", "Z", "pitch", "yaw"]):
        try:
            tdf = parser.parse_ticks(props, ticks=want)
            stand = {int(r["tick"]): r for r in tdf.to_dict("records") if sid(r.get("steamid")) == me}
            break
        except Exception:
            continue

    my_hurts = [h for h in hurts if sid(h.get("attacker_steamid")) == me and "_dmg" in h]
    out = []
    for s, det, t_end in mine:
        k, t0 = s[0]["_k"], s[0]["_t"]
        r = round_of(t0)
        path = nade_path(s, det, t_end)
        idx = simplify_path([(p["x"], p["y"]) for p in path], NADE_PATH_EPS)
        flat = []
        for i in idx:
            flat += [round(path[i]["x"]), round(path[i]["y"])]
        item = {"k": k, "r": r, "s": my_team[r], "t": round((t0 - freeze.get(r, t0)) / TICKRATE, 1), "tk": t0,
                "p": flat, "l": level_of(map_name, path[-1]["z"])}
        st, pre = stand.get(t0 - 1), stand.get(t0 - 3)
        if st is not None and num(st.get("X")) is not None:
            item["o"] = [round(num(st["X"]), 1), round(num(st["Y"]), 1), round(num(st.get("Z")) or 0, 1),
                         round(num(st.get("pitch")) or 0, 2), round(num(st.get("yaw")) or 0, 2)]
            speed = None
            if pre is not None and num(pre.get("X")) is not None:
                speed = math.hypot(num(st["X"]) - num(pre["X"]), num(st["Y"]) - num(pre["Y"])) / 2 * TICKRATE
            if st.get("is_airborne") is True or st.get("is_airborne") == 1:
                item["m"] = "j"
            elif speed is not None and speed > MOVING_SPEED:
                item["m"] = "r"
            elif (num(st.get("duck_amount")) or 0) > 0.5:
                item["m"] = "c"
            else:
                item["m"] = ""
        if det is None:
            item["x"] = True
        elif k == "flash":
            item["e"] = flash_per.get((t_end, det.get("entityid")), [0, 0, 0.0])
        elif k in ("he", "fire"):
            if k == "he":
                lo, hi, weps = t0, t_end + 2, {"hegrenade"}   # ab dem Wurf: Direkttreffer im Flug = 1 Schaden
            else:
                ends = [te for te in fire_end.get(det.get("entityid"), []) if te > t_end]
                lo, hi, weps = t_end, min(ends) if ends else t_end + FIRE_S * TICKRATE, FIRE_WEAPONS
            e = [0, 0]
            for h in my_hurts:
                if lo <= int(h["tick"]) <= hi and wname(h.get("weapon")) in weps and not h.get("_used"):
                    h["_used"] = True
                    e[0 if h["_enemy"] else 1] += h["_dmg"]
            item["e"] = e
        out.append(item)
    out.sort(key=lambda n: (n["r"], n["t"]))
    return out


KNIFE_WORDS = ("knife", "bayonet", "karambit", "dagger", "messer")
UTILITY_WORDS = ("grenade", "flashbang", "molotov", "incendiary", "decoy", "c4")


def weapon_group(name) -> str | None:
    """Anzeigename aus active_weapon_name vereinheitlichen (Messer-Skins, Granaten)."""
    if name is None or name != name or not str(name).strip():
        return None
    n = str(name).strip()
    low = n.lower()
    if any(w in low for w in KNIFE_WORDS):
        return "Messer"
    if any(w in low for w in UTILITY_WORDS):
        return "Granate/C4"
    return n


def weapon_duels(parser, me: str, events: list[tuple]) -> tuple[dict, dict]:
    """Duelle nach eigener Waffe (mit Distanzklasse) und nach Waffe des Gegners.
    active_weapon_name wird einen Tick vor dem Kill gelesen: Am Todes-Tick ist die Waffe des Opfers schon leer."""
    if not events:
        return {}, {}
    try:
        df = parser.parse_ticks(["active_weapon_name"], ticks=sorted({t - 1 for t, *_ in events}))
        held = {(int(r["tick"]), sid(r.get("steamid"))): weapon_group(r.get("active_weapon_name"))
                for r in df.to_dict("records")}
    except Exception:
        return {}, {}
    mine: dict[str, list] = {}
    theirs: dict[str, list] = {}
    for t, opp, won, b in events:
        w, o = held.get((t - 1, me)), held.get((t - 1, opp))
        if w:
            # [gewonnen, verloren, [[gewonnen, verloren] je Distanzklasse]] – Duelle ohne Position nur in der Summe
            row = mine.setdefault(w, [0, 0, [[0, 0] for _ in range(len(DUEL_BUCKETS) + 1)]])
            row[0 if won else 1] += 1
            if b is not None:
                row[2][b][0 if won else 1] += 1
        if o:
            theirs.setdefault(o, [0, 0])[0 if won else 1] += 1
    return mine, theirs


CP_STEP = 2               # Ticks zwischen zwei Messpunkten für Sichtkontakte
CP_GAP_S = 2              # so lange muss ein Gegner unsichtbar gewesen sein, damit es eine neue Begegnung ist
CP_MAX_DEG = 90           # Begegnungen außerhalb des Sichtfelds (Gegner hinter mir) nicht werten
CP_HIT_S = 3              # Zeit bis zum ersten Treffer nur werten, wenn er so schnell kommt
EYE_STAND, EYE_DUCK = 64, 46   # Augen- bzw. Kopfhöhe über den Füßen (mit One-Tap-Headshots geprüft)


def _eye(z, duck) -> float:
    return z + EYE_STAND - (EYE_STAND - EYE_DUCK) * (num(duck) or 0)


# --------------------------------------------------------------------------- Spray
# fire_bullets kommt für jede Kugel und enthält die Schussrichtung inklusive Rückstoß (angles_x = Pitch,
# angles_y = Yaw). Geprüft an echten Demos: Schussrichtung = Blickwinkel (Tick-Prop) + aim_punch aus bullet_damage.
SPRAY_WEAPONS = {7: "AK-47", 60: "M4A1-S", 16: "M4A4", 10: "FAMAS", 13: "Galil AR", 8: "AUG", 39: "SG 553",
                 34: "MP9", 17: "MAC-10", 33: "MP7", 24: "UMP-45", 19: "P90", 26: "PP-Bizon", 23: "MP5-SD",
                 14: "M249", 28: "Negev"}   # item_def_index -> Anzeigename (Automatikwaffen)
SPRAY_GAP = 12            # Ticks: längere Pause zwischen zwei Kugeln = neue Salve (Kugeln kommen alle 4–7 Ticks)
SPRAY_MIN = 3             # erst ab so vielen Kugeln ist es eine Salve (Taps zählen nicht)
SPRAY_MAX = 30            # so viele Kugeln einer Salve werden ausgewertet
SPRAY_TARGET_DEG = 8      # Ziel = Gegner, dessen Kopf der ersten Kugel am nächsten liegt (höchstens so weit weg)
SPRAY_LOST_DEG = 15       # liegt eine Kugel weiter vom Ziel weg, wurde das Ziel gewechselt -> Salve endet dort


def _wrap(a: float) -> float:
    return (a + 180) % 360 - 180


def spray_stats(parser, me: str, round_of) -> tuple[list, dict]:
    """Eigene Salven: [Waffe, Distanz m, [[dx, dy, Treffer 0/1, Ticks seit erster Kugel], ...], Start-Tick, Ziel],
    dx/dy = Abstand der Kugel zum Kopf des Ziels in Grad aus meiner Sicht (rechts/oben positiv). Das Ziel bewegt sich mit, Mitziehen zählt also nicht als Fehler.
    Rückstoß-Referenz aus den durchgehenden Salven aller Spieler: {Waffe: [[Anzahl, Σx, Σy], ...]} pro Kugel-Nummer,
    Rückstoß = Schussrichtung − Blickwinkel (rechts/oben positiv) = wohin die Kugeln ohne Gegenziehen fliegen."""
    bullets = []
    for e in ev(parser, "fire_bullets"):
        w = SPRAY_WEAPONS.get(int(num(e.get("item_def_index")) or -1))
        t = int(e["tick"])
        if w and round_of(t) >= 0 and num(e.get("angles_x")) is not None and num(e.get("angles_y")) is not None:
            bullets.append((t, sid(e.get("user_steamid")), w, e))
    if not bullets:
        return [], {}
    try:
        df = parser.parse_ticks(["X", "Y", "Z", "pitch", "yaw", "health", "team_num", "duck_amount"],
                                ticks=sorted({b[0] for b in bullets}))
    except Exception:
        return [], {}
    state: dict[int, dict[str, dict]] = defaultdict(dict)
    for row in df.to_dict("records"):
        state[int(row["tick"])][sid(row.get("steamid"))] = row
    died_at: dict[str, set[int]] = defaultdict(set)          # SteamID -> Todes-Ticks
    for d in ev(parser, "player_death"):
        died_at[sid(d.get("user_steamid"))].add(int(d["tick"]))
    my_hits: dict[int, list[float]] = defaultdict(list)     # Tick -> recoil_index meiner Kugeln mit Schaden
    for b in ev(parser, "bullet_damage"):
        if sid(b.get("attacker_steamid")) == me:
            my_hits[int(b["tick"])].append(num(b.get("recoil_index")) or 0)

    # Salven: Kugeln desselben Spielers mit derselben Waffe und kurzen Abständen
    runs: list[list] = []
    current: dict[str, list] = {}
    for t, s, w, e in sorted(bullets, key=lambda b: b[0]):
        run = current.get(s)
        if run and run[-1][2] == w and t - run[-1][0] <= SPRAY_GAP:
            run.append((t, s, w, e))
        else:
            current[s] = [(t, s, w, e)]
            runs.append(current[s])

    ref: dict[str, list[list[float]]] = {}
    sprays = []
    for run in runs:
        w = run[0][2]
        # Rückstoß-Referenz nur aus durchgehenden Salven (recoil_index = Kugel-Nummer, kein Abklingen durch Pausen)
        for i, (t, s, _w, e) in enumerate(run[:SPRAY_MAX]):
            eye = state[t].get(s)
            p, y = (num(eye.get("pitch")), num(eye.get("yaw"))) if eye else (None, None)
            if p is None or y is None or abs((num(e.get("recoil_index")) or 0) - i) > 0.01:
                break
            acc = ref.setdefault(w, [])
            while len(acc) <= i:
                acc.append([0, 0.0, 0.0])
            acc[i][0] += 1
            acc[i][1] += -_wrap(num(e["angles_y"]) - y)
            acc[i][2] += -(num(e["angles_x"]) - p)
        if run[0][1] != me or len(run) < SPRAY_MIN:
            continue
        sprays.append(_my_spray(run, state, me, my_hits, died_at))
    sprays = [s for s in sprays if s and len(s[2]) >= SPRAY_MIN]
    return sprays, {w: [[n, round(sx, 3), round(sy, 3)] for n, sx, sy in acc] for w, acc in ref.items()}


SPRAY_RESULT_S = 1.5     # eigener Tod bis so lange nach der letzten Kugel zählt als Ergebnis der Salve
SPRAY_KILL_TICKS = 2     # Kill bis so viele Ticks nach der letzten Kugel gehört zur Salve (Todes-Tick = Treffer-Tick)


def spray_context(spray: list, deaths: list, names: dict, me: str, round_of, next_t0: int | None = None) -> list:
    """Salve für Liste und Replay: [Waffe, Distanz m, Kugeln, Runde (ab 1), Start-Tick, Ziel-SteamID, Ziel-Name,
    Ergebnis] mit Ergebnis "k" = Ziel getötet, "d" = selbst gestorben, "kd" = beides, "" = nichts davon.
    Kill: nur durch eine Kugel dieser Salve (Todes-Tick bis SPRAY_KILL_TICKS nach der letzten Kugel), sonst würde
    eine kurz darauf folgende Salve ihren Kill an diese weitergeben. Eigener Tod: bis SPRAY_RESULT_S nach der
    letzten Kugel, aber nicht mehr während der nächsten eigenen Salve (next_t0)."""
    w, dist, bullets, t0, target = spray
    last = t0 + bullets[-1][3]
    died_end = last + int(SPRAY_RESULT_S * TICKRATE)
    if next_t0 is not None:
        died_end = min(died_end, next_t0 - 1)
    kill = any(d["_att"] == me and d["_vic"] == target and t0 <= int(d["tick"]) <= last + SPRAY_KILL_TICKS for d in deaths)
    died = any(d["_vic"] == me and t0 <= int(d["tick"]) <= died_end for d in deaths)
    return [w, dist, bullets, round_of(t0) + 1, t0, target, names.get(target, target), ("k" if kill else "") + ("d" if died else "")]


def _my_spray(run: list, state: dict, me: str, my_hits: dict, died_at: dict) -> list | None:
    """Eine eigene Salve relativ zum Kopf des Ziels (siehe spray_stats). died_at: SteamID -> Todes-Ticks."""
    def offsets(t, e, target):
        enemy = state[t].get(target)
        # Im Todes-Tick hat das Ziel schon 0 HP, die tödliche Kugel gehört aber noch zur Salve
        if not enemy or ((num(enemy.get("health")) or 0) <= 0 and t not in died_at.get(target, ())):
            return None
        vals = [num(e.get(k)) for k in ("origin_x", "origin_y", "origin_z")] + [num(enemy.get(k)) for k in ("X", "Y", "Z")]
        if None in vals:
            return None
        ox, oy, oz, ex, ey, ez = vals
        dx, dy, dz = ex - ox, ey - oy, _eye(ez, enemy.get("duck_amount")) - oz
        flat = math.hypot(dx, dy)
        if flat < 1:
            return None
        h = -_wrap(num(e["angles_y"]) - math.degrees(math.atan2(dy, dx)))       # rechts positiv
        v = -(num(e["angles_x"]) - (-math.degrees(math.atan2(dz, flat))))      # oben positiv (Pitch: positiv = unten)
        return h, v, math.hypot(flat, dz) * UNIT_M

    t0, _s, w, e0 = run[0]
    me_row = state[t0].get(me)
    if not me_row:
        return None
    my_team = norm_team(me_row.get("team_num"))
    best = None
    for s, row in state[t0].items():
        if s == me or norm_team(row.get("team_num")) in (0, my_team):
            continue
        o = offsets(t0, e0, s)
        if o and math.hypot(o[0], o[1]) <= SPRAY_TARGET_DEG and (best is None or math.hypot(*o[:2]) < math.hypot(*best[1][:2])):
            best = (s, o)
    if best is None:
        return None
    target, (_h, _v, dist) = best
    out = []
    for t, _s2, _w, e in run[:SPRAY_MAX]:
        o = offsets(t, e, target)
        if o is None or math.hypot(o[0], o[1]) > SPRAY_LOST_DEG:
            break
        ri = num(e.get("recoil_index")) or 0
        hit = any(abs(r - ri) < 0.01 for tt in (t - 1, t, t + 1) for r in my_hits.get(tt, ()))
        out.append([round(o[0], 2), round(o[1], 2), int(hit), t - t0])
    return [w, round(dist, 1), out, t0, target]


def crosshair_stats(parser, me: str, end_ticks: list[int], round_of) -> list[list]:
    """Crosshair Placement: Winkel zwischen meinem Blick und dem Kopf eines Gegners in dem Moment,
    in dem er für mich sichtbar wird. Sichtbarkeit aus approximate_spotted_by (Berechnung des Spiels),
    also ohne Kartengeometrie. Dazu die Zeit bis zu meinem ersten Treffer an diesem Gegner.
    Rückgabe: [[horizontal °, vertikal ° (positiv = Fadenkreuz zu tief), Distanz m, Zeit bis Treffer s|None], ...]"""
    starts = {}
    for e in ev(parser, "round_freeze_end"):
        r = round_of(int(e["tick"]))
        if 0 <= r < len(end_ticks):
            starts.setdefault(r, int(e["tick"]))
    ticks = [tk for r, s in sorted(starts.items()) for tk in range(s, end_ticks[r] + 1, CP_STEP)]
    if not ticks:
        return []
    try:
        df = parser.parse_ticks(["approximate_spotted_by", "X", "Y", "Z", "yaw", "pitch", "duck_amount",
                                 "health", "team_num"], ticks=ticks)
    except Exception:
        return []
    if df is None or len(df) == 0 or "approximate_spotted_by" not in df.columns or "pitch" not in df.columns:
        return []
    # Spaltenweise statt to_dict("records"): bei ~300.000 Zeilen pro Match deutlich schneller
    names = ("approximate_spotted_by", "X", "Y", "Z", "yaw", "pitch", "duck_amount", "health", "team_num")
    cols = {c: df[c].tolist() for c in names if c in df.columns}
    tick_col, sid_col = df["tick"].tolist(), [sid(v) for v in df["steamid"].tolist()]
    at: dict[int, dict] = defaultdict(dict)
    for i, tk in enumerate(tick_col):
        at[int(tk)][sid_col[i]] = {c: cols[c][i] for c in cols}
    me_ids = {me}
    try:
        me_ids.add(int(me))
    except ValueError:
        pass
    hits = defaultdict(list)   # Gegner -> Ticks meiner Waffentreffer (Granatenschaden ist keine Reaktion)
    for h in ev(parser, "player_hurt"):
        if sid(h.get("attacker_steamid")) == me and is_gun(wname(h.get("weapon"))):
            hits[sid(h.get("user_steamid"))].append(int(h["tick"]))
    for v in hits.values():
        v.sort()

    def spotted_by_me(row) -> bool:
        v = row.get("approximate_spotted_by")
        try:
            return any(x in me_ids for x in v) if v is not None and len(v) else False
        except TypeError:
            return False

    out, last_seen, cur_round = [], {}, None
    for tk in ticks:
        r = round_of(tk)
        if r != cur_round:
            cur_round, last_seen = r, {}
        m = at.get(tk, {}).get(me)
        if not m or (num(m.get("health")) or 0) <= 0:
            continue
        for s, row in at[tk].items():
            if s == me or norm_team(row.get("team_num")) in (0, norm_team(m.get("team_num"))):
                continue
            if (num(row.get("health")) or 0) <= 0 or not spotted_by_me(row):
                continue
            new = tk - last_seen.get(s, -10**9) > CP_GAP_S * TICKRATE
            last_seen[s] = tk
            if not new:
                continue
            vals = [num(m.get(k)) for k in ("X", "Y", "Z", "yaw", "pitch")] + [num(row.get(k)) for k in ("X", "Y", "Z")]
            if None in vals:
                continue
            mx, my, mz, yaw, pitch, ex, ey, ez = vals
            dx, dy = ex - mx, ey - my
            dz = _eye(ez, row.get("duck_amount")) - _eye(mz, m.get("duck_amount"))
            flat = math.hypot(dx, dy)
            h = (math.degrees(math.atan2(dy, dx)) - yaw + 180) % 360 - 180
            v = pitch - (-math.degrees(math.atan2(dz, flat)))   # Pitch: positiv = nach unten
            if math.hypot(h, v) > CP_MAX_DEG:
                continue
            first_hit = next((x for x in hits.get(s, []) if tk <= x <= tk + CP_HIT_S * TICKRATE), None)
            out.append([round(h, 1), round(v, 1), round(flat * UNIT_M, 1),
                        round((first_hit - tk) / TICKRATE, 2) if first_hit is not None else None])
    return out


RANK_PREMIER = 11   # rank_type_id: 11 = Premier (CS Rating), 12 = Competitive (Rang pro Map), 7 = Wingman
RANK_MODES = {11: "premier", 12: "competitive", 7: "wingman"}


def match_mode(server_name: str, rank_type: int | None, n_players: int, max_rounds: int | None, path: str = "") -> str:
    """Art des Matches: premier, competitive, wingman, faceit, valve (Valve-Matchmaking ohne Rang-Info)
    oder community. FACEIT wird am Servernamen oder Dateipfad erkannt (mit echten FACEIT-Demos noch nicht geprüft)."""
    server = (server_name or "").lower()
    if "faceit" in server or "faceit" in path.lower():
        return "faceit"
    if server.startswith("valve"):
        if rank_type in RANK_MODES:
            return RANK_MODES[rank_type]
        if 0 < n_players <= 4 or max_rounds == 16:
            return "wingman"
        return "valve"
    return "community"


def last_cvar(parser, name: str) -> str | None:
    """Letzter Wert einer Server-Variable aus den server_cvar-Events."""
    vals = [e.get("value") for e in ev(parser, "server_cvar") if e.get("name") == name]
    return str(vals[-1]) if vals else None


def rank_updates(parser) -> dict[str, dict]:
    """Rang am Matchende aus rank_update (ein Eintrag pro Spieler).
    Bei Premier ist old/new das CS Rating. 0 heißt: kein sichtbares Rating (Platzierungsspiele);
    nach dem letzten Platzierungsspiel ist nur old 0, dann gibt es kein Vorher und keine Änderung."""
    out = {}
    for e in ev(parser, "rank_update"):
        s = sid(e.get("user_steamid"))
        if not s:
            continue
        old, new = int(num(e.get("rank_old")) or 0), int(num(e.get("rank_new")) or 0)
        out[s] = {"type": int(num(e.get("rank_type_id")) or 0), "old": old, "new": new,
                  "change": int(num(e.get("rank_change")) or 0) if old and new else None,
                  "wins": int(num(e.get("num_wins")) or 0)}
    return out


BUY_TIME_S = 20       # Kaufzeit nach Rundenstart, falls buytime_ended fehlt
ECO_MAX = 2000           # Team-Schnitt Ausrüstungswert: darunter Eco
FULL_MIN = 4000          # ab hier voller Kauf, dazwischen Halb-/Force-Buy
PISTOL_MAX = 1200        # erste Runde einer Hälfte mit so wenig Ausrüstung = Pistolenrunde
BUY_KINDS = ("pistol", "eco", "half", "full")


def buy_kind(avg: float, pistol: bool) -> str:
    if pistol:
        return "pistol"
    return "eco" if avg < ECO_MAX else "half" if avg < FULL_MIN else "full"


def econ_stats(parser, me, n_rounds, round_of, my_team, won, kills_per_round, died_round, dmg_round):
    """Wirtschaft: Ausrüstungswert beider Teams am Ende der Kaufzeit, Einordnung als
    Pistole/Eco/Halb/Voll und Siegquote je Kaufart. Liefert (Zusammenfassung, pro Runde)."""
    # Messpunkt pro Runde: erstes buytime_ended nach dem Rundenstart (Fallback: Start + Kaufzeit).
    # Die Runde wird über den Rundenstart bestimmt, weil eine Runde schon vor Ende der Kaufzeit enden kann.
    buy_ends = sorted(int(e["tick"]) for e in ev(parser, "buytime_ended"))
    sample: dict[int, int] = {}
    for f in sorted(int(e["tick"]) for e in ev(parser, "round_freeze_end")):
        r = round_of(f)
        if r < 0 or r in sample:
            continue
        limit = f + (BUY_TIME_S + 10) * TICKRATE
        sample[r] = next((b for b in buy_ends if f <= b <= limit), f + BUY_TIME_S * TICKRATE)
    empty = {"by": {}, "anti_eco": [0, 0], "upset": [0, 0], "solo_buy": 0, "solo_save": 0, "my_equip": None}
    if not sample:
        return empty, [None] * n_rounds
    try:
        df = parser.parse_ticks(["current_equip_value", "team_num"], ticks=sorted(set(sample.values())))
        rows = df.to_dict("records")
    except Exception:
        return empty, [None] * n_rounds
    at: dict[int, list] = defaultdict(list)
    for row in rows:
        at[int(row["tick"])].append(row)

    by = {k: [0, 0, 0, 0, 0] for k in BUY_KINDS}   # Runden, gewonnen, meine Kills, meine Tode, mein Schaden
    anti_eco, upset = [0, 0], [0, 0]
    solo_buy = solo_save = 0
    my_vals, buys = [], [None] * n_rounds
    for r in range(n_rounds):
        mt = my_team[r]
        if r not in sample or mt not in (2, 3):
            continue
        mine, mates, enemies = None, [], []
        for row in at.get(sample[r], []):
            v, tm = num(row.get("current_equip_value")), norm_team(row.get("team_num"))
            if v is None or tm not in (2, 3):
                continue
            if sid(row.get("steamid")) == me:
                mine = v
            (mates if tm == mt else enemies).append(v)
        if not mates or not enemies:
            continue
        own, opp = sum(mates) / len(mates), sum(enemies) / len(enemies)
        pistol = (r == 0 or my_team[r - 1] != mt) and max(own, opp) <= PISTOL_MAX
        kind, kind_opp = buy_kind(own, pistol), buy_kind(opp, pistol)
        b = by[kind]
        b[0] += 1
        b[1] += won[r]
        b[2] += kills_per_round[r]
        b[3] += died_round[r]
        b[4] += dmg_round[r]
        if kind == "full" and kind_opp == "eco":
            anti_eco[0] += 1
            anti_eco[1] += won[r]
        if kind in ("eco", "half") and kind_opp == "full":
            upset[0] += 1
            upset[1] += won[r]
        if mine is not None and not pistol:
            my_vals.append(mine)
            rest =(sum(mates) - mine) / (len(mates) - 1) if len(mates) > 1 else own
            if mine >= FULL_MIN and rest < ECO_MAX:
                solo_buy += 1
            elif mine < ECO_MAX and rest >= FULL_MIN:
                solo_save += 1
        buys[r] = {"b": kind, "eq": [round(own), round(opp)]}
    return {
        "by": {k: v for k, v in by.items() if v[0]},
        "anti_eco": anti_eco, "upset": upset, "solo_buy": solo_buy, "solo_save": solo_save,
        "my_equip": round(sum(my_vals) / len(my_vals)) if my_vals else None,
    }, buys


def analyze_demo(path: Path, me: str) -> dict | None:
    from demoparser2 import DemoParser

    real, tmp = open_demo(path)
    try:
        parser = DemoParser(str(real))
        header = parser.parse_header()
        map_name = str(header.get("map_name", "unbekannt"))
        ensure_levels(map_name)

        # Matchbeginn (Warmup überspringen)
        starts = [int(e["tick"]) for e in ev(parser, "round_announce_match_start")]
        start_tick = max(starts) if starts else 0

        round_ends = sorted(
            {int(e["tick"]): e for e in ev(parser, "round_end") if int(e["tick"]) >= start_tick}.items()
        )
        if not round_ends:
            return None
        end_ticks = [t for t, _ in round_ends]
        winners = [norm_team(e.get("winner")) for _, e in round_ends]
        n_rounds = len(end_ticks)

        # Rundengrenzen: Ende der Nachrundenzeit (Fallback: round_end).
        # Echte CS2-Demos enthalten round_officially_ended doppelt mit gleichem Tick -> als Menge sammeln.
        boundaries = sorted({
            int(e["tick"]) for e in ev(parser, "round_officially_ended") if int(e["tick"]) >= start_tick
        }) or end_ticks

        def round_of(tick: int) -> int:
            if tick < start_tick:
                return -1
            lo, hi = 0, len(boundaries)
            while lo < hi:  # Anzahl Grenzen < tick
                mid = (lo + hi) // 2
                if boundaries[mid] < tick:
                    lo = mid + 1
                else:
                    hi = mid
            return lo if lo < n_rounds else -1

        # Teamzugehörigkeit aller Spieler pro Runde (Seitenwechsel!)
        team_df = parser.parse_ticks(["team_num"], ticks=end_ticks)
        team_at: dict[int, dict[str, int]] = defaultdict(dict)
        names: dict[str, str] = {}
        for r in team_df.to_dict("records"):
            s = sid(r.get("steamid"))
            team_at[int(r["tick"])][s] = norm_team(r.get("team_num"))
            if r.get("name"):
                names[s] = r["name"]
        round_teams = [team_at.get(t, {}) for t in end_ticks]
        my_team = [rt.get(me, 0) for rt in round_teams]
        if not any(my_team):
            return None  # Spieler nicht in dieser Demo

        def team_of(s: str, r: int) -> int:
            return round_teams[r].get(s, 0)

        # ---------------- Kills / Tode
        deaths = []
        for d in ev(parser, "player_death", player=["X", "Y", "Z"]):
            r = round_of(int(d["tick"]))
            if r < 0:
                continue
            d["_r"] = r
            d["_att"] = sid(d.get("attacker_steamid"))
            d["_vic"] = sid(d.get("user_steamid"))
            d["_ast"] = sid(d.get("assister_steamid"))
            for pre, key in (("attacker", "_att"), ("user", "_vic"), ("assister", "_ast")):
                if d[key] and d.get(f"{pre}_name"):
                    names.setdefault(d[key], d[f"{pre}_name"])
            deaths.append(d)
        deaths.sort(key=lambda d: int(d["tick"]))

        kills = deaths_me = assists = hs = flash_assists = 0
        entry_k = entry_d = 0
        weapons = Counter()
        kills_per_round = [0] * n_rounds
        ka_round = [False] * n_rounds  # Kill oder Assist
        died_round = [False] * n_rounds
        traded_round = [False] * n_rounds
        trade_kills = 0                # Kills am Mörder eines Teamkollegen innerhalb des Trade-Fensters
        duels = [[0, 0] for _ in range(len(DUEL_BUCKETS) + 1)]  # pro Distanzklasse: [gewonnen, verloren]
        duel_events = []               # (Tick, Gegner, gewonnen, Distanzklasse) für Duelle nach Waffe
        entry_round = [0] * n_rounds   # 1 = Opening-Kill, -1 = Opening-Tod
        side = defaultdict(Counter)
        first_seen = set()
        trade_ticks = TICKRATE * TRADE_WINDOW_S
        my_kill_ticks: list[tuple[int, int]] = []          # (Tick, Runde) meiner Kills
        my_deaths: list[tuple[int, int, bool, dict]] = []  # (Tick, Runde, getradet, Event) meiner Tode
        # Positionen für die Heatmap: [x, y, Ebene, Seite (2=T, 3=CT), Runde]
        positions: dict[str, list] = {"k": [], "v": [], "d": [], "a": []}

        def add_pos(kind: str, d: dict, pre: str, r: int) -> None:
            x, y = num(d.get(f"{pre}_X")), num(d.get(f"{pre}_Y"))
            if x is not None and y is not None:
                positions[kind].append([round(x), round(y), level_of(map_name, d.get(f"{pre}_Z")), my_team[r], r + 1])

        # Scoreboard aller Spieler
        sb = defaultdict(Counter)
        sb_rk = defaultdict(Counter)   # Spieler -> Runde -> Kills

        for i, d in enumerate(deaths):
            r, att, vic, ast = d["_r"], d["_att"], d["_vic"], d["_ast"]
            teamkill = bool(att) and team_of(att, r) == team_of(vic, r)
            valid_kill = bool(att) and att != vic and not teamkill
            if valid_kill:
                sb[att]["k"] += 1
                sb[att]["hs"] += bool(d.get("headshot"))
                sb_rk[att][r] += 1
            if vic:
                sb[vic]["d"] += 1
            if ast and team_of(ast, r) != team_of(vic, r):
                sb[ast]["a"] += 1

            if r not in first_seen and valid_kill:
                first_seen.add(r)
                if att == me:
                    entry_k += 1
                    entry_round[r] = 1
                elif vic == me:
                    entry_d += 1
                    entry_round[r] = -1
            if att == me and valid_kill:
                add_pos("k", d, "attacker", r)   # wo ich stand
                add_pos("v", d, "user", r)       # wo das Opfer stand
                kills += 1
                kills_per_round[r] += 1
                my_kill_ticks.append((int(d["tick"]), r))
                ka_round[r] = True
                hs += bool(d.get("headshot"))
                weapons[wname(d.get("weapon")) or "?"] += 1
                side[my_team[r]]["kills"] += 1
                b = duel_bucket(d)
                if b is not None:
                    duels[b][0] += 1
                duel_events.append((int(d["tick"]), vic, True, b))
                # Trade-Kill: Opfer hat kurz vorher einen Teamkollegen getötet
                t0 = int(d["tick"])
                for d0 in reversed(deaths[:i]):
                    if t0 - int(d0["tick"]) > trade_ticks:
                        break
                    if (d0["_att"] == vic and d0["_vic"] not in ("", me)
                            and team_of(d0["_vic"], r) == my_team[r]):
                        trade_kills += 1
                        break
            if ast == me and team_of(vic, r) != my_team[r]:
                assists += 1
                ka_round[r] = True
                flash_assists += bool(d.get("assistedflash"))
            if vic == me:
                add_pos("d", d, "user", r)       # wo ich gestorben bin
                if att and att != me:
                    add_pos("a", d, "attacker", r)  # wo mein Killer stand
                deaths_me += 1
                died_round[r] = True
                side[my_team[r]]["deaths"] += 1
                if valid_kill:
                    b = duel_bucket(d)
                    if b is not None:
                        duels[b][1] += 1
                    duel_events.append((int(d["tick"]), att, False, b))
                # Trade: Mörder stirbt innerhalb des Fensters durch einen Teamkollegen
                t0 = int(d["tick"])
                traded = False
                for d2 in deaths[i + 1:]:
                    if int(d2["tick"]) - t0 > trade_ticks:
                        break
                    if d2["_vic"] == att and team_of(d2["_att"], r) == my_team[r]:
                        traded_round[r] = traded = True
                        break
                my_deaths.append((t0, r, traded, d))

        death_ctx = death_context(parser, me, my_deaths, my_kill_ticks, my_team)

        # ---------------- Schaden (ADR), pro Opfer und Runde auf 100 HP gedeckelt
        hurts = []
        for h in ev(parser, "player_hurt"):
            r = round_of(int(h["tick"]))
            if r >= 0:
                h["_r"] = r
                hurts.append(h)
        hurts.sort(key=lambda h: int(h["tick"]))
        hp_left: dict[tuple, int] = defaultdict(lambda: 100)
        dmg = util_dmg = 0
        dmg_round = [0] * n_rounds
        my_gun_hits = []   # (tick, weapon, head) für die Treffer-Zuordnung
        for h in hurts:
            r = h["_r"]
            vic, att = sid(h.get("user_steamid")), sid(h.get("attacker_steamid"))
            key = (r, vic)
            real_dmg = hurt_damage(h, hp_left[key])
            hp_left[key] -= real_dmg
            h["_dmg"], h["_enemy"] = real_dmg, team_of(att, r) != team_of(vic, r)   # für grenade_paths()
            if att and att != vic and team_of(att, r) != team_of(vic, r):
                sb[att]["dmg"] += real_dmg
            if att == me and vic != me and team_of(vic, r) != my_team[r]:
                dmg += real_dmg
                dmg_round[r] += real_dmg
                w = wname(h.get("weapon"))
                if w in UTILITY_WEAPONS:
                    util_dmg += real_dmg
                elif is_gun(w) and w not in SHOTGUNS:
                    my_gun_hits.append((int(h["tick"]), w, is_head(h.get("hitgroup"))))

        # ---------------- Schüsse: Genauigkeit und Bewegung
        fires = []
        for f in ev(parser, "weapon_fire", player=["velocity_X", "velocity_Y"]):
            if sid(f.get("user_steamid")) != me or round_of(int(f["tick"])) < 0:
                continue
            w = wname(f.get("weapon"))
            if is_gun(w) and w not in SHOTGUNS:
                f["_w"] = w
                fires.append(f)
        fires.sort(key=lambda f: int(f["tick"]))
        speeds = shot_speeds(parser, fires, me)

        aim = Counter()
        aim_weapons: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # Waffe -> [Schüsse, Treffer]
        # Treffer werden dem passenden Schuss zugeordnet, unabhängig vom Waffennamen,
        # weil CS2 eine Waffe beim Schuss und beim Treffer teils unterschiedlich benennt.
        hit_pool = sorted([t, head, False] for t, _w, head in my_gun_hits)
        j = 0
        last_shot = -10**9
        for f, speed in zip(fires, speeds):
            t, w = int(f["tick"]), f["_w"]
            first = t - last_shot > FIRST_SHOT_GAP
            last_shot = t
            hit = None
            while j < len(hit_pool) and hit_pool[j][0] < t:
                j += 1
            k = j
            while k < len(hit_pool) and hit_pool[k][0] <= t + HIT_WINDOW:
                if not hit_pool[k][2]:
                    hit_pool[k][2] = True
                    hit = hit_pool[k]
                    break
                k += 1
            moving = speed is not None and speed > MOVING_SPEED
            aim["shots"] += 1
            aim["hits"] += hit is not None
            aim["head_hits"] += bool(hit and hit[1])
            aim_weapons[w][0] += 1
            aim_weapons[w][1] += hit is not None
            if first:
                aim["first_shots"] += 1
                aim["first_hits"] += hit is not None
            if speed is not None:
                aim["speed_known"] += 1
                aim["moving_shots"] += moving
                aim["moving_hits"] += moving and hit is not None
                aim["standing_hits"] += (not moving) and hit is not None

        flash_per: dict = {}
        flash = flash_stats(parser, me, deaths, round_of, team_of, flash_per)
        throws = nade_throws(parser, round_of)   # Granaten aller Spieler (eigene + Replay)
        nades = grenade_paths(parser, throws, me, map_name, round_of, my_team, hurts, flash_per)
        wduels, oduels = weapon_duels(parser, me, duel_events)
        crosshair = crosshair_stats(parser, me, end_ticks, round_of)
        sprays, recoil_ref = spray_stats(parser, me, round_of)
        sprays.sort(key=lambda sp: sp[3])
        sprays = [spray_context(sp, deaths, names, me, round_of, sprays[i + 1][3] if i + 1 < len(sprays) else None)
                  for i, sp in enumerate(sprays)]

        # ---------------- Runden, KAST, Clutches
        won = [winners[r] == my_team[r] and my_team[r] != 0 for r in range(n_rounds)]
        entry_k_won = sum(won[r] for r in range(n_rounds) if entry_round[r] == 1)
        entry_d_won = sum(won[r] for r in range(n_rounds) if entry_round[r] == -1)
        kast = sum(ka_round[r] or not died_round[r] or traded_round[r] for r in range(n_rounds))
        for r in range(n_rounds):
            side[my_team[r]]["rounds"] += 1
            side[my_team[r]]["won"] += won[r]

        clutch_att = clutch_won = 0
        clutch_detail = Counter()
        clutch_round = [""] * n_rounds
        by_round = defaultdict(list)
        for d in deaths:
            by_round[d["_r"]].append(d)
        for r in range(n_rounds):
            mt = my_team[r]
            mates = {s for s, t in round_teams[r].items() if t == mt}
            enemies = {s for s, t in round_teams[r].items() if t in (2, 3) and t != mt}
            alive_m, alive_e = set(mates), set(enemies)
            situation = None
            for d in by_round[r]:
                alive_m.discard(d["_vic"])
                alive_e.discard(d["_vic"])
                if situation is None and alive_m == {me} and alive_e:
                    situation = len(alive_e)
            if situation:
                clutch_att += 1
                clutch_won += won[r]
                clutch_detail[f"1v{situation}"] += 1
                clutch_round[r] = f"1v{situation}"
                if won[r]:
                    clutch_detail[f"1v{situation}_won"] += 1

        mk = Counter(min(k, 5) for k in kills_per_round if k > 0)
        rating = hltv_rating(kills, deaths_me, n_rounds, mk)

        rounds_won = sum(won)
        rounds_lost = n_rounds - rounds_won
        result = "W" if rounds_won > rounds_lost else ("L" if rounds_won < rounds_lost else "D")

        # ---------------- Scoreboard (alle Spieler, Team aus Sicht der letzten Runde)
        last = n_rounds - 1
        ranks = rank_updates(parser)
        server = str(header.get("server_name") or "")
        try:
            max_rounds = int(last_cvar(parser, "mp_maxrounds") or 0) or None
        except ValueError:
            max_rounds = None
        n_players = sum(1 for s, tm in round_teams[last].items() if tm in (2, 3) and s and s != "0")
        my_rank = ranks.get(me)
        mode = match_mode(server, my_rank["type"] if my_rank else None, n_players, max_rounds, str(path))
        scoreboard = []
        for s, t in round_teams[last].items():
            if t not in (2, 3) or not s or s == "0":
                continue
            c = sb[s]
            pmk = Counter(min(k, 5) for k in sb_rk[s].values() if k > 0)
            scoreboard.append({
                "id": s, "name": names.get(s, s), "mate": t == my_team[last],
                "k": c["k"], "d": c["d"], "a": c["a"], "hs": c["hs"],
                "adr": round(c["dmg"] / n_rounds, 1),
                "rating": round(hltv_rating(c["k"], c["d"], n_rounds, pmk), 3),
                **({"cs": ranks[s]} if s in ranks else {}),
            })
        scoreboard.sort(key=lambda p: (-p["mate"], -p["rating"]))

        def safe_replay():
            try:
                return build_replay(parser, map_name, me, start_tick, end_ticks, boundaries, round_teams,
                                    names, deaths, winners, round_of, throws, hurts)
            except Exception:
                if os.environ.get("CS2_DEBUG"):
                    traceback.print_exc()
                return None

        highlights = find_highlights(deaths, me, n_rounds, won, clutch_round, team_of)

        econ, buys = econ_stats(parser, me, n_rounds, round_of, my_team, won,
                                kills_per_round, died_round, dmg_round)

        # Rundenausgang aus round_end.reason und ob die Bombe gelegt wurde (für den Runden-Zeitstrahl)
        planted = {round_of(int(e["tick"])) for e in ev(parser, "bomb_planted")}
        rounds_detail = [{
            "w": won[r], "s": "CT" if my_team[r] == 3 else "T" if my_team[r] == 2 else "?",
            "k": kills_per_round[r], "d": died_round[r], "dmg": dmg_round[r],
            "e": entry_round[r], "c": clutch_round[r],
            "o": round_outcome(round_ends[r][1].get("reason")), "pl": r in planted,
            **({"b": buys[r]["b"], "eq": buys[r]["eq"]} if buys[r] else {}),
        } for r in range(n_rounds)]

        return {
            "v": DATA_VERSION,
            "map": map_name,
            "date": match_date(path)[0],
            "date_src": match_date(path)[1],
            "rounds": n_rounds,
            "rounds_won": rounds_won,
            "rounds_lost": rounds_lost,
            "result": result,
            "kills": kills,
            "deaths": deaths_me,
            "assists": assists,
            "hs": hs,
            "damage": dmg,
            "util_damage": util_dmg,
            "flash_assists": flash_assists,
            "kast_rounds": kast,
            "entry_kills": entry_k,
            "entry_deaths": entry_d,
            "entry_k_won": entry_k_won,      # Runden gewonnen nach eigenem Opening-Kill
            "entry_d_won": entry_d_won,      # Runden gewonnen nach eigenem Opening-Tod
            "traded_deaths": sum(traded_round),
            "death_ctx": death_ctx,
            "trade_kills": trade_kills,
            "duels": duels,                  # [[gewonnen, verloren], ...] je DUEL_BUCKETS-Klasse
            "flash": flash,
            "nades": nades,                  # eigene Granaten mit Flugbahn, siehe grenade_paths()
            "econ": econ,
            "wduels": wduels,                # eigene Waffe -> [gewonnen, verloren, [[g, v] je Distanzklasse]]
            "oduels": oduels,                # Waffe des Gegners -> [gewonnen, verloren]
            "cs": my_rank,                   # Rang/CS Rating: {type, old, new, change, wins} oder None
            "mode": mode,                    # premier, competitive, wingman, faceit, valve, community
            "server": server,
            "spray": sprays,                # Salven, siehe spray_context()
            "recoil_ref": recoil_ref,       # Rückstoß aller Spieler pro Waffe und Kugel: [Anzahl, Σx °, Σy °]
            "cp": crosshair,                # Begegnungen: [horizontal °, vertikal °, Distanz m, Zeit bis Treffer s|None]
            "k2": mk[2], "k3": mk[3], "k4": mk[4], "k5": mk[5],
            "clutch_attempts": clutch_att,
            "clutch_won": clutch_won,
            "t_rounds": side[2]["rounds"], "t_won": side[2]["won"],
            "t_kills": side[2]["kills"], "t_deaths": side[2]["deaths"],
            "ct_rounds": side[3]["rounds"], "ct_won": side[3]["won"],
            "ct_kills": side[3]["kills"], "ct_deaths": side[3]["deaths"],
            "rating": round(rating, 3),
            "player_name": names.get(me, ""),
            "weapons": dict(weapons),
            "clutch_detail": dict(clutch_detail),
            "aim": dict(aim),
            "aim_weapons": {w: v for w, v in aim_weapons.items()},
            "scoreboard": scoreboard,
            "rounds_detail": rounds_detail,
            "positions": positions,
            "highlights": highlights,
            "playdemo": playdemo_cmd(path),
            "_walk": walk_grid(parser, map_name, start_tick, end_ticks[-1]),
            "_replay": safe_replay(),
        }
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------- database
SCHEMA = """
CREATE TABLE IF NOT EXISTS matches (
    demo_key TEXT PRIMARY KEY,
    file TEXT, steamid TEXT, data TEXT, parsed_at TEXT
);
CREATE TABLE IF NOT EXISTS walk (
    demo_key TEXT PRIMARY KEY, map TEXT, data TEXT
);
CREATE TABLE IF NOT EXISTS skipped (
    demo_key TEXT PRIMARY KEY, file TEXT, steamid TEXT, reason TEXT
);
CREATE TABLE IF NOT EXISTS coach (
    demo_key TEXT, steamid TEXT, model TEXT, created TEXT, text TEXT, unchecked TEXT, seconds REAL,
    PRIMARY KEY (demo_key, steamid)
);
CREATE TABLE IF NOT EXISTS coach_overview (
    steamid TEXT PRIMARY KEY, model TEXT, created TEXT, text TEXT, unchecked TEXT, matches INTEGER, until TEXT,
    goal TEXT, total INTEGER
);
CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT, steamid TEXT, metric TEXT, target REAL, matches INTEGER, start TEXT,
    source TEXT, closed TEXT
);
"""


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    return con


def known_keys(con, me: str) -> set[str]:
    """Bereits ausgewertete Demos. Einträge einer älteren Datenversion zählen nicht,
    damit sie automatisch neu ausgewertet werden, solange die Demo noch existiert."""
    keys = {r[0] for r in con.execute("SELECT demo_key FROM skipped WHERE steamid=?", (me,))}
    for key, data in con.execute("SELECT demo_key, data FROM matches WHERE steamid=?", (me,)):
        if json.loads(data).get("v", 1) >= DATA_VERSION:
            keys.add(key)
    return keys


def refresh_dates(con, me: str, demos: list[Path]) -> int:
    """Korrigiert gespeicherte Daten auf das echte Spieldatum, ohne die Demo neu auszuwerten."""
    by_key = {demo_key(d): d for d in demos}
    fixed = 0
    for key, data in con.execute("SELECT demo_key, data FROM matches WHERE steamid=?", (me,)).fetchall():
        m = json.loads(data)
        if m.get("date_src") == "match" or key not in by_key:
            continue
        date, src = match_date(by_key[key])
        if src == "match":
            m["date"], m["date_src"] = date, src
            con.execute("UPDATE matches SET data=? WHERE demo_key=? AND steamid=?", (json.dumps(m), key, me))
            fixed += 1
    con.commit()
    return fixed


def reset_database(con, demos: list[Path]) -> bool:
    """Löscht alle gespeicherten Matches nach Rückfrage."""
    present = {demo_key(d) for d in demos}
    total = con.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
    lost = sum(1 for (k,) in con.execute("SELECT demo_key FROM matches") if k not in present)
    print("\n  DATENBANK ZURÜCKSETZEN")
    print(f"  Gespeichert: {total} Matches. Davon haben {total - lost} noch eine Demo-Datei.")
    if lost:
        print(f"  ACHTUNG: {lost} Matches haben keine Demo mehr und sind danach endgültig weg.")
    print(f"  Alle {len(demos)} vorhandenen Demos werden anschließend neu eingelesen.")
    try:
        answer = input("  Wirklich zurücksetzen? Zum Bestätigen 'ja' eingeben: ").strip().lower()
    except EOFError:
        answer = ""
    if answer != "ja":
        print("  Abgebrochen, nichts wurde gelöscht.\n")
        return False
    if total and not auto_backup(con, "vor_reset"):
        print("  Ohne Sicherung wird nichts gelöscht.\n")
        return False
    con.execute("DELETE FROM matches")
    con.execute("DELETE FROM walk")
    shutil.rmtree(REPLAY_DIR, ignore_errors=True)
    con.execute("DELETE FROM skipped")
    con.commit()
    con.execute("VACUUM")
    print("  Datenbank geleert.\n")
    return True


# --------------------------------------------------------------------------- backup
BACKUP_DIR = DATA_DIR / "backups"
BACKUP_KEEP = 5            # so viele automatische Sicherungen bleiben, manuelle werden nie gelöscht
BACKUP_DB = "cs2stats.db"  # Name der Datenbank in der ZIP-Datei


def make_backup(con, reason: str = "manuell") -> Path:
    """Sichert Datenbank und Replays als ZIP nach backups/ im Datenordner. Gibt den Pfad der Sicherung zurück."""
    import zipfile

    BACKUP_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    path = BACKUP_DIR / f"cs2tracker_{stamp}_{reason}.zip"
    n = 1
    while path.exists():   # mehrere Sicherungen in derselben Sekunde
        n += 1
        path = BACKUP_DIR / f"cs2tracker_{stamp}-{n}_{reason}.zip"
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)   # unter Windows sonst gesperrt
    try:
        dst = sqlite3.connect(tmp)
        con.commit()
        con.backup(dst)    # konsistente Kopie, auch während die Datenbank offen ist
        info = {
            "created": datetime.now().isoformat(timespec="seconds"),
            "reason": reason,
            "data_version": DATA_VERSION,
            "matches": dst.execute("SELECT COUNT(*) FROM matches").fetchone()[0],
        }
        dst.close()
        part = path.with_suffix(".part")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(tmp, BACKUP_DB)
            if REPLAY_DIR.is_dir():
                for f in sorted(REPLAY_DIR.iterdir()):
                    if f.is_file():
                        z.write(f, f"replays/{f.name}")
            z.writestr("info.json", json.dumps(info, indent=2, ensure_ascii=False))
        part.replace(path)   # erst fertige Dateien tragen die Endung .zip
    finally:
        Path(tmp).unlink(missing_ok=True)
    return path


def list_backups() -> list[Path]:
    """Sicherungen, älteste zuerst."""
    if not BACKUP_DIR.is_dir():
        return []
    return sorted(BACKUP_DIR.glob("cs2tracker_*.zip"), key=lambda p: (p.stat().st_mtime, p.name))


def prune_backups(keep: int = BACKUP_KEEP) -> None:
    """Löscht die ältesten automatischen Sicherungen, manuelle bleiben."""
    auto = [p for p in list_backups() if not p.stem.endswith("_manuell")]
    for p in auto[:-keep] if keep else auto:
        p.unlink(missing_ok=True)


def auto_backup(con, reason: str) -> Path | None:
    """Sicherung vor Änderungen, die gespeicherte Daten überschreiben. Fehler brechen den Lauf nicht ab."""
    if reason.startswith("vor_version") and any(p.stem.endswith("_" + reason) for p in list_backups()):
        # schon gesichert (z. B. eine Demo scheitert bei jedem Lauf) -> die Sicherung vor dem Update nicht verdrängen
        return None
    try:
        path = make_backup(con, reason)
        prune_backups()
    except Exception as e:
        print(f"  WARNUNG: Sicherung fehlgeschlagen ({e}).")
        return None
    print(f"  Sicherung angelegt: {path}")
    return path


def overwritten_keys(con, me: str, todo: list[Path]) -> int:
    """Wie viele gespeicherte Matches der Lauf überschreibt (ältere Datenversion, Demo noch vorhanden)."""
    stored = {k for (k,) in con.execute("SELECT demo_key FROM matches WHERE steamid=?", (me,))}
    return sum(1 for d in todo if demo_key(d) in stored)


def backup_info(path: Path) -> dict:
    import zipfile

    with zipfile.ZipFile(path) as z:
        return json.loads(z.read("info.json")) if "info.json" in z.namelist() else {}


def restore_backup(con, path: Path) -> int:
    """Spielt eine Sicherung zurück: Datenbank komplett ersetzen, replays/ ersetzen. Gibt die Anzahl Matches zurück."""
    import zipfile

    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if BACKUP_DB not in names:
            raise ValueError(f"{path.name} enthält keine Datenbank")
        fd, tmp = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            Path(tmp).write_bytes(z.read(BACKUP_DB))
            src = sqlite3.connect(tmp)
            try:
                if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError(f"Datenbank in {path.name} ist beschädigt")
                count = src.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
                con.commit()
                src.backup(con)   # ersetzt den Inhalt der offenen Datenbank vollständig
            finally:
                src.close()
        finally:
            Path(tmp).unlink(missing_ok=True)
        con.executescript(SCHEMA)   # falls die Sicherung älter ist als eine neue Tabelle
        shutil.rmtree(REPLAY_DIR, ignore_errors=True)
        replays = [n for n in names if n.startswith("replays/") and not n.endswith("/")]
        if replays:
            REPLAY_DIR.mkdir(exist_ok=True)
            for n in replays:
                (REPLAY_DIR / Path(n).name).write_bytes(z.read(n))
    return count


def choose_and_restore(con, arg: str) -> bool:
    """--restore [datei]: Sicherung auswählen, nach Rückfrage zurückspielen. True = zurückgespielt."""
    if arg:
        path = Path(arg)
        if not path.exists() and (BACKUP_DIR / arg).exists():
            path = BACKUP_DIR / arg
        if not path.exists():
            print(f"  Sicherung nicht gefunden: {arg}")
            return False
    else:
        found = list_backups()[::-1]   # neueste zuerst
        if not found:
            print(f"  Keine Sicherungen in {BACKUP_DIR} gefunden.")
            return False
        print("\n  SICHERUNG ZURÜCKSPIELEN")
        for i, p in enumerate(found, 1):
            try:
                inf = backup_info(p)
            except Exception:
                inf = {"reason": "beschädigt?"}
            print(f"    {i:>2}) {inf.get('created', '?').replace('T', ' '):<19}  {inf.get('matches', '?'):>4} Matches  "
                  f"Version {inf.get('data_version', '?'):<3} {inf.get('reason', '')}")
        try:
            choice = input("  Nummer eingeben (leer = abbrechen): ").strip()
        except EOFError:
            choice = ""
        if not (choice.isdigit() and 1 <= int(choice) <= len(found)):
            print("  Abgebrochen.\n")
            return False
        path = found[int(choice) - 1]
    now = con.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
    print(f"  Die aktuelle Datenbank ({now} Matches) und replays/ werden durch {path.name} ersetzt.")
    print("  Vorher wird der aktuelle Stand automatisch gesichert.")
    try:
        answer = input("  Wirklich zurückspielen? Zum Bestätigen 'ja' eingeben: ").strip().lower()
    except EOFError:
        answer = ""
    if answer != "ja":
        print("  Abgebrochen, nichts wurde geändert.\n")
        return False
    if now and not auto_backup(con, "vor_wiederherstellung"):
        print("  Ohne Sicherung des aktuellen Stands wird nichts ersetzt.\n")
        return False
    count = restore_backup(con, path)
    print(f"  Zurückgespielt: {count} Matches.")
    ver = backup_info(path).get("data_version")
    if ver and ver < DATA_VERSION:
        print(f"  Hinweis: Die Sicherung stammt von Datenversion {ver}, der Tracker ist bei {DATA_VERSION}.")
        print(f"  Beim nächsten normalen Start werden Matches, deren Demo noch existiert, neu ausgewertet.")
    print()
    return True


# --------------------------------------------------------------------------- dashboard
def merged_walk(con) -> dict[str, list]:
    """Grundriss pro Map aus allen Demos: Liste [cx, cy, Ebene, Anzahl]."""
    per_map: dict[str, Counter] = defaultdict(Counter)
    for map_name, data in con.execute("SELECT map, data FROM walk"):
        per_map[map_name].update(json.loads(data))
    out = {}
    for map_name, grid in per_map.items():
        out[map_name] = [[*map(int, k.split(",")), v] for k, v in grid.items()]
    return out


def analyze_new(con, me: str, demos: list[Path], rebuild: bool = False, skip: set[str] | None = None,
                quiet: bool = False) -> list[dict]:
    """Wertet neue Demos aus (bei rebuild alle vorhandenen) und gibt die neu gespeicherten Matches zurück.
    skip: demo_keys, die nicht versucht werden. Fehlgeschlagene kommen dazu, damit der Live-Server sie nicht
    alle paar Sekunden erneut versucht. quiet: keine Zeile, wenn es nichts zu tun gibt."""
    if rebuild and overwritten_keys(con, me, demos):
        auto_backup(con, "vor_rebuild")
    if rebuild:
        # Nur Demos neu auswerten, die noch existieren. Einträge gelöschter Demos bleiben erhalten.
        present = [(demo_key(d), me) for d in demos]
        con.executemany("DELETE FROM matches WHERE demo_key=? AND steamid=?", present)
        con.executemany("DELETE FROM skipped WHERE demo_key=? AND steamid=?", present)
        con.commit()
        kept = con.execute("SELECT COUNT(*) FROM matches WHERE steamid=?", (me,)).fetchone()[0]
        if kept:
            print(f"{kept} Matches ohne vorhandene Demo bleiben unverändert gespeichert.")
    fixed = refresh_dates(con, me, demos)
    if fixed:
        print(f"Bei {fixed} Matches wurde das Datum auf das echte Spieldatum korrigiert.")
    done = known_keys(con, me) | (skip or set())
    todo = [d for d in demos if demo_key(d) not in done]
    if not rebuild and overwritten_keys(con, me, todo):
        # neue Datenversion: alte Auswertungen werden gleich überschrieben
        auto_backup(con, f"vor_version_{DATA_VERSION}")
    if todo or not quiet:
        print(f"{len(todo)} Demos werden ausgewertet (neu oder mit älterer Tracker-Version eingelesen) ...")

    new = []
    for i, path in enumerate(todo, 1):
        print(f"  [{i}/{len(todo)}] {path.name} ... ", end="", flush=True)
        key = demo_key(path)
        try:
            res = analyze_demo(path, me)
        except Exception as e:
            print(f"Fehler: {e}")
            if os.environ.get("CS2_DEBUG"):
                traceback.print_exc()
            if skip is not None:
                skip.add(key)
            continue  # nicht als übersprungen merken -> nächster Lauf versucht es erneut
        if res is None:
            con.execute("INSERT OR REPLACE INTO skipped VALUES (?,?,?,?)",
                        (key, path.name, me, "Spieler nicht gefunden / keine Runden"))
            print("übersprungen (du bist nicht drin)")
        else:
            replay = res.pop("_replay", None)
            if replay:
                res["replay"] = write_replay(key, replay)
            walk = res.pop("_walk", None)
            if walk:
                con.execute("INSERT OR REPLACE INTO walk VALUES (?,?,?)", (key, res["map"], json.dumps(walk)))
            con.execute("INSERT OR REPLACE INTO matches VALUES (?,?,?,?,?)",
                        (key, path.name, me, json.dumps(res), datetime.now().isoformat()))
            print(f"{res['map']} {res['rounds_won']}:{res['rounds_lost']}  "
                  f"{res['kills']}/{res['deaths']}/{res['assists']}  Rating {res['rating']:.2f}")
            new.append({"file": path.name, "map": res["map"], "won": res["rounds_won"], "lost": res["rounds_lost"],
                        "k": res["kills"], "d": res["deaths"], "a": res["assists"], "rating": res["rating"]})
        con.commit()
    return new


def dashboard_payload(con, me: str, img_base: str | None = None) -> dict:
    """Alle Daten für das Dashboard. img_base: Pfad zu maps/ aus Sicht der Seite (Standard: relativ zu dashboard.html)."""
    rows = con.execute("SELECT m.file, m.data, c.text, c.model, c.created, c.unchecked FROM matches m "
                       "LEFT JOIN coach c ON c.demo_key = m.demo_key AND c.steamid = m.steamid WHERE m.steamid=?",
                       (me,)).fetchall()
    matches = []
    for file, data, text, model, created, unchecked in rows:
        m = json.loads(data)
        m["file"] = file
        if text:
            m["coach"] = {"text": text, "model": model, "created": created, "unchecked": json.loads(unchecked or "[]")}
        matches.append(m)
    matches.sort(key=lambda m: m["date"])
    clips = clip_index()
    try:
        rel_clips = Path(os.path.relpath(CLIP_DIR, DASHBOARD_PATH.parent)).as_posix()
    except ValueError:      # anderes Laufwerk (Windows): absoluter Link
        rel_clips = CLIP_DIR.resolve().as_uri()
    for m in matches:
        c = clips.get(Path(m.get("replay") or "").stem)
        if c:
            m["clips"] = {k: f"{rel_clips}/{v}" for k, v in c.items()}
    walk = merged_walk(con)
    radar = radar_infos(sorted({m["map"] for m in matches} | set(walk)))
    rel = img_base or Path(os.path.relpath(RADAR_DIR, DASHBOARD_PATH.parent)).as_posix()   # Bilder relativ zum Dashboard
    radar = {m: dict(i, img=f"{rel}/{i['img']}", **({"lower": f"{rel}/{i['lower']}"} if i.get("lower") else {}))
             for m, i in radar.items()}
    for m, i in radar.items():
        if i.get("split") is not None:
            LEVELS[m] = i["split"]
    payload = {
        "generated": datetime.now().isoformat(timespec="minutes"),
        "steamid": me,
        "player": next((m["player_name"] for m in reversed(matches) if m.get("player_name")), ""),
        "matches": matches,
        "walk": walk,
        "walk_cell": WALK_CELL,
        "levels": {m: True for m in LEVELS},
        "radar": radar,
        "goals": goals_list(con, me, matches),
    }
    row = con.execute("SELECT model, created, text, unchecked, matches, until, goal, total FROM coach_overview "
                      "WHERE steamid=?", (me,)).fetchone()
    if row:
        payload["overview"] = {"model": row[0], "created": row[1], "text": row[2], "unchecked": json.loads(row[3] or "[]"),
                               "matches": row[4], "until": row[5], "goal": json.loads(row[6] or "null"), "total": row[7]}
    return payload


def page_consts() -> dict:
    """Konstanten, die das Dashboard schon beim Laden braucht (vor den Daten): Richtwerte und Mindestmengen der
    Kennzahlen (auch für „Woran du arbeiten kannst“) und Grenzen, die Python und Dashboard gleich verwenden."""
    return {
        "metrics": {k: {"label": v[0], "fmt": v[1], "higher": v[2], "ref": v[3], "min": v[4]} for k, v in METRICS.items()},
        "ALONE_M": ALONE_M, "OVERPEEK_S": OVERPEEK_S, "SESSION_GAP_H": SESSION_GAP_H, "LATE_FROM": LATE_FROM,
        "RANK_PREMIER": RANK_PREMIER, "OVERVIEW_MIN": OVERVIEW_MIN, "QUAL_MEH": QUAL_MEH,
        # Bombentimer, Rundenuhr und Kauf-Tipp stehen fertig im GSI-Snapshot (gsi_clock(), gsi_bomb(), buy_tip())
        "BUY": {"half": BUY_RULES["half"]}, "GSI_STALE_S": GSI_STALE_S, "ANTI_ECO": ANTI_ECO_MIN,
    }


# --------------------------------------------------------------------------- Schnittstelle für die Android-App
APP_FORM_N = 10      # Formkurve: so viele letzte Matches (wie lastCard() im Dashboard)
APP_HIGHLIGHTS = 3   # beste Highlights des letzten Matches


def match_mode_of(m: dict) -> str | None:
    """Spielmodus wie modeOf() im Dashboard (ältere Daten ohne "mode": aus dem Rang-Typ)."""
    return m.get("mode") or {11: "premier", 12: "competitive", 7: "wingman"}.get((m.get("cs") or {}).get("type"))


def metric_quality(key: str, v: float | None) -> str:
    """good/meh/bad wie quality() im Dashboard ("" ohne Wert)."""
    if v is None:
        return ""
    sc = metric_score(key, v)
    return "good" if sc >= 0 else "meh" if sc >= -QUAL_MEH else "bad"


def app_match_row(m: dict) -> dict:
    """Schlanke Zeile für Listen: nur Kopfdaten, keine Runden, Highlights oder Wege."""
    r, k = m.get("rounds") or 0, m.get("kills") or 0
    return {"file": m.get("file"), "date": m.get("date"), "map": m.get("map"), "mode": match_mode_of(m),
            "result": m.get("result"), "rounds_won": m.get("rounds_won"), "rounds_lost": m.get("rounds_lost"),
            "kills": m.get("kills"), "deaths": m.get("deaths"), "assists": m.get("assists"),
            "adr": (m.get("damage") or 0) / r if r else None, "hs": (m.get("hs") or 0) / k if k else None,
            "rating": m.get("rating"), "cs": m.get("cs"), "coach": bool(m.get("coach")),
            "replay": bool(m.get("replay")), "clips": len(m.get("clips") or {})}


def app_summary(payload: dict) -> dict:
    """Fertig berechnete Startseite für die App (/api/v1/summary). Die App zeigt nur an und rechnet nichts nach,
    damit es neben dem Dashboard keine zweite Stelle mit eigenen Formeln gibt. Kennzahlen über dieselben Matches
    wie das Gesamtbild des Coaches (overview_findings)."""
    ms = [m for m in payload["matches"] if m.get("date")]
    last = None
    if ms:
        m, prev = ms[-1], ms[-1 - APP_FORM_N:-1]
        last = dict(app_match_row(m), prev_rating=coach_stats(prev)["rating"] if prev else None, prev_n=len(prev),
                    highlights=sorted(m.get("highlights") or [], key=lambda h: -(h.get("score") or 0))[:APP_HIGHLIGHTS])
    metrics = {}
    if ms:
        fd = overview_findings(ms)
        for r in fd["rows"]:
            k = r["key"]
            label, f, higher, ref, need, unit = METRICS[k]
            metrics[k] = {"label": label, "fmt": f, "higher": higher, "ref": ref, "min": need, "unit": unit,
                          "value": r["value"], "n": r["n"], "conf": r["conf"], "score": r["score"],
                          "quality": metric_quality(k, r["value"]), "trend": r["trend"] and r["trend"][2]}
        window = len(fd["win"])
    else:
        window = 0
    ov = payload.get("overview")
    return {
        "api": API_VERSION, "app_version": APP_VERSION, "generated": payload.get("generated"),
        "live_version": payload.get("live_version"), "player": payload.get("player"), "steamid": payload.get("steamid"),
        "total": len(ms), "last": last,
        "form": [{k: v for k, v in app_match_row(m).items() if k in ("file", "date", "map", "result", "rounds_won",
                                                                     "rounds_lost", "rating")} for m in ms[-APP_FORM_N:]],
        "metrics": metrics, "metrics_window": window,
        "goals": payload.get("goals") or [],
        "overview": ov and {k: ov.get(k) for k in ("text", "created", "model", "matches", "until", "goal")},
        "matches": [app_match_row(m) for m in reversed(ms)],     # neueste zuerst
    }


def _js(obj) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def render_page(payload: dict | None, live: bool = False, remote: bool = False) -> str:
    """Vorlage mit Konstanten und (statisch) eingebetteten Daten. Live: Daten kommen über /api/data.
    remote = Live-Ansicht auf einem gekoppelten Gerät im LAN (nur lesend)."""
    html = TEMPLATE_PATH.read_text(encoding="utf-8").replace("/*__CONST__*/null", _js(page_consts()))
    if live:
        html = html.replace("/*__REMOTE__*/false", "true") if remote else html
        return html.replace("/*__LIVE__*/false", "true")
    return html.replace("/*__DATA__*/null", _js(payload))


def build_dashboard(con, me: str, payload: dict | None = None) -> Path:
    DASHBOARD_PATH.write_text(render_page(payload or dashboard_payload(con, me)), encoding="utf-8")
    return DASHBOARD_PATH


# --------------------------------------------------------------------------- KI-Coach
# Das Modell rechnet nichts: Python baut ein Fakten-Paket, das Modell gewichtet und formuliert nur.
# Danach wird jede Zahl der Antwort gegen das Fakten-Paket geprüft (kleine Modelle erfinden gern Zahlen).
COACH_URL = "http://127.0.0.1:11434/v1"
COACH_TIMEOUT_S = 300      # beim ersten Aufruf lädt der Server das Modell erst in den Grafikspeicher
COACH_BASE_N = 20          # Vergleich mit dem Schnitt der letzten so vielen Matches davor
COACH_MAP_MIN = 3          # ab so vielen Matches auf der Map zusätzlich der Map-Schnitt
COACH_ROUNDS = 12          # höchstens so viele auffällige Runden im Fakten-Paket
COACH_SMALL = 5            # ganze Zahlen bis hier prüft die Zahlenkontrolle nicht (Aufzählung, „1v2“, „3 Schwerpunkte“)
COACH_TEMPERATURE = 0.3
COACH_REASONING = "none"   # reasoning_effort: Denk-Modus aus (Ollama), "" = nicht mitschicken
MODE_NAMES = {"premier": "Premier", "competitive": "Competitive", "wingman": "Wingman", "faceit": "FACEIT"}
BUY_NAMES = {"pistol": "Pistolenrunden", "eco": "Eco-Runden", "half": "Halb-/Force-Buys", "full": "volle Käufe"}

COACH_SYSTEM = """Du bist ein erfahrener Counter-Strike-2-Coach und schreibst auf Deutsch eine kurze Analyse eines Matches.
Regeln:
- Nutze nur die Fakten aus der Nachricht. Erfinde keine Zahlen, Runden, Orte, Callouts oder Ereignisse.
- Jede Zahl in deiner Antwort muss genau so in den Fakten stehen. Rechne nichts selbst aus, bilde keine Summen oder Differenzen.
- Bewerte Werte im Vergleich zum Schnitt (steht in Klammern) und nicht für sich allein.
- Die Schwerpunkte sind Dinge, die der Spieler verbessern kann. Lob gehört nur in die „Gut“-Zeile am Ende.
- Verlorene Clutches gegen drei oder mehr Gegner sind normal und kein Schwerpunkt.
- Höchstens drei Schwerpunkte, das Wichtigste zuerst. Jeder Schwerpunkt beginnt mit einer Überschrift in **fett**,
  dann ein bis zwei Sätze zur Beobachtung mit Zahlen, dann eine konkrete Übung oder Verhaltensregel fürs nächste Match.
- Wenn du dich auf eine Runde beziehst, schreibe „Runde N“ mit der Nummer aus den Fakten.
- Zum Schluss eine Zeile, die mit „**Gut:**“ beginnt und sagt, was in diesem Match gut lief.
- Keine Einleitung, keine Tabellen, keine Überschriften mit #, höchstens 220 Wörter. Sprich den Spieler mit „du“ an."""


class CoachError(RuntimeError):
    pass


def _de(x: float, d: int = 2) -> str:
    t = f"{x:.{d}f}"
    if t.lstrip("-").strip("0.") == "":    # -0,0 -> 0,0
        t = t.lstrip("-")
    return t.replace(".", ",")


def _pc(x: float) -> str:
    return f"{round(x * 100)} %"


def _median(xs: list) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def coach_stats(ms: list[dict]) -> dict:
    """Kennzahlen über mehrere Matches, gleiche Formeln wie agg()/deathCtxAgg() im Dashboard. None = keine Daten."""
    s = lambda k: sum(m.get(k) or 0 for m in ms)
    q = lambda a, b: a / b if b else None
    r, k, d = s("rounds"), s("kills"), s("deaths")
    aim, fl = Counter(), Counter()
    for m in ms:
        aim.update(m.get("aim") or {})
        fl.update(m.get("flash") or {})
    ctx = [c for m in ms for c in m.get("death_ctx") or []]
    known = [c for c in ctx if c[2] is not None and c[2] >= 0]
    cp = [c for m in ms for c in m.get("cp") or []]
    ek, ed = s("entry_kills"), s("entry_deaths")
    fl_rounds = sum(m.get("rounds") or 0 for m in ms if m.get("flash"))
    count = {"rating": len(ms), "kd": d, "adr": r, "hs": k, "kast": r, "entry": ek + ed, "traded": d,
             "alone": len(known), "over": len(ctx), "first": aim["first_shots"], "moving": aim["speed_known"],
             "cp_v": len(cp), "cp_h": len(cp), "flash_eff": fl["thrown"], "flash_rate": fl_rounds}
    return {
        "_n": count, "flash_rate": q(fl["thrown"], fl_rounds),
        "n": len(ms), "rating": q(s("rating"), len(ms)), "kd": q(k, d) if d else (float(k) if ms else None),
        "adr": q(s("damage"), r), "hs": q(s("hs"), k), "kast": q(s("kast_rounds"), r), "udr": q(s("util_damage"), r),
        "entry": q(ek, ek + ed),
        "acc": q(aim["hits"], aim["shots"]), "first": q(aim["first_hits"], aim["first_shots"]),
        "moving": q(aim["moving_shots"], aim["speed_known"]),
        "alone": q(sum(1 for c in known if c[2] > ALONE_M), len(known)),
        "over": q(sum(1 for c in ctx if c[1] is not None), len(ctx)), "traded": q(s("traded_deaths"), d),
        "cp": _median([math.hypot(c[0], c[1]) for c in cp]), "cp_h": _median([abs(c[0]) for c in cp]),
        "cp_v": _median([c[1] for c in cp]), "flash_eff": q(fl["effective"], fl["thrown"]),
    }


def coach_facts(m: dict, history: list[dict]) -> str:
    """Fakten-Paket: Werte des Matches mit Schnitt davor (gesamt und auf der Map) und auffällige Runden."""
    map_name = m["map"].split("_", 1)[-1].capitalize()
    earlier = sorted((x for x in history if x["date"] < m["date"] and x.get("file") != m.get("file")),
                     key=lambda x: x["date"])
    base = coach_stats(earlier[-COACH_BASE_N:])
    on_map = [x for x in earlier if x["map"] == m["map"]][-COACH_BASE_N:]
    mp = coach_stats(on_map) if len(on_map) >= COACH_MAP_MIN else None
    me = coach_stats([m])

    def val(key: str, fmt) -> str:
        ref = []
        if base["n"] and base[key] is not None:
            ref.append(f"Schnitt {fmt(base[key])}")
        if mp and mp[key] is not None:
            ref.append(f"auf {map_name} {fmt(mp[key])}")
        return fmt(me[key]) + (f" ({', '.join(ref)})" if ref else "")

    f2, f0, f1 = (lambda x: _de(x, 2)), (lambda x: _de(x, 0)), (lambda x: _de(x, 1) + "°")
    res = {"W": "Sieg", "L": "Niederlage"}.get(m.get("result"), "Unentschieden")
    when = m["date"].replace("T", " ")
    try:
        when = datetime.fromisoformat(m["date"]).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        pass
    L = ["## Match", f"Map: {map_name}, Modus: {MODE_NAMES.get(m.get('mode'), 'unbekannt')}, gespielt am {when}",
         f"Ergebnis: {res} {m['rounds_won']}:{m['rounds_lost']} ({m['rounds']} Runden)"]
    cs = m.get("cs") or {}
    if cs.get("type") == RANK_PREMIER and cs.get("new"):
        L.append(f"CS Rating: {cs.get('old') or '?'} → {cs['new']}" + (f" ({int(cs['change']):+d})" if cs.get("old") else ""))

    head = f"## Deine Werte in diesem Match"
    if base["n"]:
        head += f" (in Klammern: Schnitt deiner {base['n']} Matches davor" + (
            f", davon {mp['n']} auf {map_name}" if mp else "") + ")"
    L += ["", head, f"Rating (1,00 = Durchschnitt aller Spieler): {val('rating', f2)}",
          f"Kills/Tode/Assists: {m['kills']}/{m['deaths']}/{m['assists']}", f"K/D: {val('kd', f2)}",
          f"ADR (Schaden pro Runde): {val('adr', f0)}"]
    if me["hs"] is not None:
        L.append(f"Headshot-Quote: {val('hs', _pc)}")
    if me["kast"] is not None:
        L.append(f"KAST (Runden mit Kill, Assist, Überleben oder Trade): {val('kast', _pc)}")
    ek, ed = m.get("entry_kills") or 0, m.get("entry_deaths") or 0
    if ek + ed:
        L.append(f"Opening-Duelle (erstes Duell der Runde): {ek} gewonnen, {ed} verloren, Quote {val('entry', _pc)}")
    for side, key in (("T", "t"), ("CT", "ct")):
        if m.get(f"{key}_rounds"):
            L.append(f"{side}-Seite: {m[f'{key}_won']} von {m[f'{key}_rounds']} Runden gewonnen, "
                     f"{m.get(f'{key}_kills', 0)} Kills, {m.get(f'{key}_deaths', 0)} Tode")
    if m.get("clutch_attempts"):
        det = m.get("clutch_detail") or {}
        kinds = ", ".join(f"{k} {'gewonnen' if det.get(k + '_won') else 'verloren'}"
                          for k in sorted(det) if not k.endswith("_won"))
        L.append(f"Clutches (allein gegen mehrere): {m.get('clutch_won', 0)} von {m['clutch_attempts']} gewonnen"
                 + (f" ({kinds})" if kinds else ""))
    multi = [f"{m[k]}× {k[1]}K" for k in ("k2", "k3", "k4", "k5") if m.get(k)]
    if multi:
        L.append("Multikills: " + ", ".join(multi))

    aim = m.get("aim") or {}
    if aim.get("shots"):
        L += ["", "## Aim",
              f"Schüsse: {aim['shots']}, Trefferquote {val('acc', _pc)}"]
        if me["first"] is not None:
            L.append(f"Erster Schuss nach einer Pause trifft: {val('first', _pc)}")
        if me["moving"] is not None:
            L.append(f"Anteil der Schüsse in Bewegung: {val('moving', _pc)}")
    if len(m.get("cp") or []) >= 5:
        v = me["cp_v"]
        L.append(f"Fadenkreuz beim ersten Sichtkontakt mit einem Gegner ({len(m['cp'])}×): im Median {val('cp', f1)} "
                 f"vom Kopf entfernt, davon {val('cp_h', f1)} seitlich und {_de(abs(v), 1)}° "
                 f"{'unter' if v > 0 else 'über'} dem Kopf" + (f" (Schnitt {_de(base['cp_v'], 1)}°, positiv = unter dem Kopf)"
                                                              if base["n"] and base["cp_v"] is not None else ""))
    sprays = [s for s in m.get("spray") or [] if len(s) >= 9]
    if sprays:
        bullets = sum(len(s[2]) for s in sprays)
        hits = sum(1 for s in sprays for b in s[2] if b[2])
        L.append(f"Salven (ab 3 Kugeln am Stück): {len(sprays)}, {hits} von {bullets} Kugeln getroffen, "
                 f"{sum(1 for s in sprays if 'k' in s[8])} mit Kill, {sum(1 for s in sprays if 'd' in s[8])} mit eigenem Tod")
    wd = sorted((m.get("wduels") or {}).items(), key=lambda x: -(x[1][0] + x[1][1]))[:4]
    if wd:
        L.append("Duelle nach deiner Waffe (gewonnen:verloren): " + ", ".join(f"{w} {v[0]}:{v[1]}" for w, v in wd))

    ctx = m.get("death_ctx") or []
    if m["deaths"]:
        L += ["", "## Tode", f"Tode: {m['deaths']}, davon getradet (Mitspieler tötet deinen Gegner kurz danach): "
                             f"{m.get('traded_deaths', 0)}, Trade-Quote {val('traded', _pc)}"]
        known = [c for c in ctx if c[2] is not None and c[2] >= 0]
        if known:
            alone = [c for c in known if c[2] > ALONE_M]
            L.append(f"Allein gestorben (über {ALONE_M} m vom nächsten lebenden Mitspieler): {len(alone)} von {len(known)}, "
                     f"Anteil {val('alone', _pc)}, davon getradet {sum(c[3] for c in alone)}")
        if ctx:
            over = [c for c in ctx if c[1] is not None]
            L.append(f"Gestorben bis {OVERPEEK_S} s nach deinem eigenen Kill (nachgesetzt statt zurückgezogen): "
                     f"{len(over)}, Anteil {val('over', _pc)}")
            last = sum(1 for c in ctx if c[2] == -1)
            if last:
                L.append(f"Als Letzter deines Teams gestorben: {last}")

    fl = m.get("flash") or {}
    L += ["", "## Utility"]
    if fl.get("thrown"):
        L.append(f"Flashes: {fl['thrown']} geworfen, {fl.get('effective', 0)} wirksam (Gegner mindestens 1 s geblendet), "
                 f"Wirkungsquote {val('flash_eff', _pc)}, Gegner {fl.get('enemies', 0)}× und Mitspieler "
                 f"{fl.get('team', 0)}× geblendet, {m.get('flash_assists', 0)} Flash-Assists")
    else:
        L.append("Flashes: keine geworfen")
    L.append(f"Schaden mit HE und Molotov pro Runde: {val('udr', lambda x: _de(x, 1))}, "
             f"insgesamt {m.get('util_damage', 0)} in diesem Match")

    econ = m.get("econ") or {}
    if econ.get("by"):
        L += ["", "## Wirtschaft (Kaufart deines Teams)"]
        L += [f"{BUY_NAMES[k]}: {v[1]} von {v[0]} gewonnen" for k, v in econ["by"].items() if k in BUY_NAMES]
        if econ.get("anti_eco", [0])[0]:
            L.append(f"Volle Ausrüstung gegen Eco der Gegner: {econ['anti_eco'][1]} von {econ['anti_eco'][0]} gewonnen")
        if econ.get("solo_buy") or econ.get("solo_save"):
            L.append(f"Anders gekauft als dein Team: {econ.get('solo_buy', 0)}× allein gekauft, "
                     f"{econ.get('solo_save', 0)}× allein gespart")

    rounds: dict[int, list[str]] = defaultdict(list)
    for h in m.get("highlights") or []:
        rounds[h["r"] + 1].append(f"Highlight: {h['title']}")
    for r, since, dist, traded in ctx:
        why = []
        if dist == -1:
            why.append("als Letzter deines Teams")
        elif dist is not None and dist > ALONE_M:
            why.append(f"allein, {_de(dist, 0)} m vom nächsten Mitspieler")
        if since is not None:
            why.append(f"{_de(since, 1)} s nach deinem Kill")
        if why:
            rounds[r].append("gestorben (" + ", ".join(why) + ("" if dist == -1 else
                                                               ", getradet" if traded else ", nicht getradet") + ")")
    for i, rd in enumerate(m.get("rounds_detail") or []):
        if rd.get("e") == -1:
            rounds[i + 1].append("Opening-Duell verloren")
        if rd.get("c") and not rd.get("w"):
            rounds[i + 1].append(f"Clutch {rd['c']} verloren")
    if rounds:
        pick = sorted(sorted(rounds, key=lambda r: -len(rounds[r]))[:COACH_ROUNDS])
        L += ["", "## Auffällige Runden"] + [f"Runde {r}: " + "; ".join(rounds[r]) for r in pick]
    return "\n".join(L)


_NUM = re.compile(r"(?<![\w.,])[-+−]?\d+(?:[.,]\d+)*")


def _numbers(text: str) -> list[tuple[float, int, str]]:
    """Zahlen als (Wert, Nachkommastellen, Original). „18.638“ = Tausenderpunkt, „0,84“/„0.84“ = Dezimalzahl."""
    out = []
    for mt in _NUM.finditer(text):
        raw = mt.group().replace("−", "-")
        s = raw.lstrip("+")
        if re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
            s = s.replace(".", "")
        s = s.replace(",", ".")
        if s.count(".") > 1:
            continue
        try:
            out.append((float(s), len(s.split(".")[1]) if "." in s else 0, mt.group()))
        except ValueError:
            pass
    return out


def coach_unchecked(answer: str, facts: str) -> list[str]:
    """Zahlen der Antwort, die (auch gerundet) nicht im Fakten-Paket stehen."""
    known = [v for v, _, _ in _numbers(facts)]
    bad = []
    for v, dec, raw in _numbers(answer):
        if dec == 0 and abs(v) <= COACH_SMALL:
            continue
        tol = 0.5 * 10 ** -dec + 1e-9
        if not any(abs(abs(f) - abs(v)) <= tol for f in known) and raw not in bad:
            bad.append(raw)
    return bad


def coach_clean(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)   # Denk-Teil mancher Modelle
    return text.strip()


def coach_chat(cfg: dict, messages: list[dict]) -> str:
    """Ein Aufruf an einen OpenAI-kompatiblen Server (Ollama, llama.cpp, LM Studio …)."""
    import urllib.error
    import urllib.request
    model = str(cfg.get("coach_model") or "").strip()
    if not model:
        raise CoachError("Kein Modell eingestellt (config.json: coach_model)")
    base = str(cfg.get("coach_url") or COACH_URL).rstrip("/")
    payload = {"model": model, "messages": messages, "temperature": COACH_TEMPERATURE, "stream": False}
    # Denk-Modelle (Gemma 4, Qwen 3 …) schreiben sonst erst seitenweise Überlegungen: "none" schaltet das ab
    reasoning = str(cfg.get("coach_reasoning", COACH_REASONING) or "")
    if reasoning:
        payload["reasoning_effort"] = reasoning
    host = urllib.parse.urlsplit(base).hostname or ""
    opener = (urllib.request.build_opener(urllib.request.ProxyHandler({}))      # lokal nie über einen Proxy
              if host in ("127.0.0.1", "localhost", "::1") else urllib.request.build_opener())
    timeout = float(cfg.get("coach_timeout") or COACH_TIMEOUT_S)
    while True:
        req = urllib.request.Request(base + "/chat/completions", data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        try:
            with opener.open(req, timeout=timeout) as r:
                data = json.loads(r.read())
            break
        except urllib.error.HTTPError as e:
            detail = e.read()[:300].decode("utf-8", "replace")
            if e.code == 400 and "reasoning_effort" in payload:
                del payload["reasoning_effort"]      # Server kennt die Einstellung nicht -> ohne nochmal
                continue
            if e.code == 404:
                raise CoachError(f"Modell „{model}“ nicht gefunden oder falsche coach_url ({detail})") from e
            raise CoachError(f"Der KI-Server meldet Fehler {e.code}: {detail}") from e
        except TimeoutError as e:
            raise CoachError(f"Das Modell hat nicht innerhalb von {timeout:.0f} s geantwortet "
                             "(zu groß für die Grafikkarte oder Denk-Modus an?)") from e
        except (urllib.error.URLError, OSError) as e:
            if isinstance(getattr(e, "reason", None), TimeoutError):
                raise CoachError(f"Der KI-Server unter {base} antwortet nicht (Zeitüberschreitung)") from e
            raise CoachError(f"Kein KI-Server unter {base} erreichbar. Läuft Ollama? ({getattr(e, 'reason', e)})") from e
        except ValueError as e:
            raise CoachError("Unverständliche Antwort vom KI-Server") from e
    try:
        text = coach_clean(data["choices"][0]["message"].get("content"))
    except (KeyError, IndexError, TypeError, AttributeError) as e:
        raise CoachError("Unerwartetes Antwortformat vom KI-Server") from e
    if not text:
        raise CoachError("Das Modell hat nichts geantwortet")
    return text


def coach_report(cfg: dict, m: dict, history: list[dict]) -> dict:
    """Bericht für ein Match."""
    return coach_generate(cfg, COACH_SYSTEM, "Fakten zu meinem Match", coach_facts(m, history))


def coach_generate(cfg: dict, system: str, intro: str, facts: str) -> dict:
    """Modell fragen. Stehen Zahlen in der Antwort, die es in den Fakten nicht gibt, wird einmal nachgefragt."""
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": f"{intro}:\n\n{facts}"}]
    t0 = time.time()
    text = coach_chat(cfg, msgs)
    bad = coach_unchecked(text, facts)
    if bad:
        msgs += [{"role": "assistant", "content": text},
                 {"role": "user", "content": f"Diese Zahlen stehen nicht in den Fakten: {', '.join(bad)}. "
                                             "Schreib die Analyse noch einmal und nutze nur Zahlen, die genau so in den Fakten stehen."}]
        text2 = coach_chat(cfg, msgs)
        bad2 = coach_unchecked(text2, facts)
        if len(bad2) <= len(bad):
            text, bad = text2, bad2
    return {"text": text, "unchecked": bad, "model": str(cfg.get("coach_model")), "facts": facts,
            "seconds": round(time.time() - t0, 1), "created": datetime.now().isoformat(timespec="minutes")}


def coach_match(con, cfg: dict, me: str, file: str | None = None) -> tuple[dict, dict]:
    """Bericht erzeugen und speichern. file None = neuestes Match. Gibt (Match, Bericht) zurück."""
    rows = con.execute("SELECT demo_key, file, data FROM matches WHERE steamid=?", (me,)).fetchall()
    ms = []
    for key, f, data in rows:
        m = json.loads(data)
        m["file"], m["_key"] = f, key
        ms.append(m)
    if not ms:
        raise CoachError("Noch keine Matches ausgewertet")
    ms.sort(key=lambda m: m["date"])
    m = next((x for x in ms if x["file"] == file), None) if file else ms[-1]
    if m is None:
        raise CoachError(f"Match {file} nicht gefunden")
    rep = coach_report(cfg, m, ms)
    con.execute("INSERT OR REPLACE INTO coach VALUES (?,?,?,?,?,?,?)",
                (m["_key"], me, rep["model"], rep["created"], rep["text"], json.dumps(rep["unchecked"]), rep["seconds"]))
    con.commit()
    return m, rep


# --------------------------------------------------------------------------- KI-Coach: Gesamtbild und Ziele
# Welche Schwächen wichtig sind, entscheidet Python (Abstand zum Richtwert × Datenmenge), nicht das Modell.
OVERVIEW_WINDOW = 30        # Gesamtbild über die letzten so vielen Matches
OVERVIEW_MIN = 10           # darunter kein Gesamtbild
OVERVIEW_SOLID = 20         # darunter weist das Fakten-Paket auf unsichere Aussagen hin
OVERVIEW_TREND_MIN = 5      # so viele Matches vor dem Zeitraum braucht ein Trend
OVERVIEW_EVERY = 5          # Live-Ansicht: nach so vielen neuen Matches automatisch neu
OVERVIEW_TOP = 4            # so viele Schwächen und Stärken kommen ins Fakten-Paket
OVERVIEW_STRONG = 0.15      # Stärke = so viel besser als der Richtwert (relativ)
OVERVIEW_JOB = "*gesamtbild*"   # Auftrag im Coach-Thread
GOAL_MATCHES = 10           # Standardlänge eines Ziels in Matches
SESSION_GAP_H, LATE_FROM = 3, 3   # Form am Abend: gleicher Abend bei weniger Abstand, „spät“ ab diesem Match
TREND_MIN = {"pct": 0.03, "num": 0.05, "int": 3, "deg": 0.5}   # kleinere Änderungen gelten als „gleich“

# Kennzahl: (Bezeichnung, Format, höher besser, Richtwert, Mindestmenge, Menge in Worten).
# Einzige Quelle: das Dashboard bekommt Richtwerte und Mindestmengen über page_consts() (auch für tips()).
METRICS = {
    "rating": ("Rating", "num", True, 1.0, 5, "Matches"),
    "kd": ("K/D", "num", True, 1.0, 50, "Toden"),
    "adr": ("ADR (Schaden pro Runde)", "int", True, 75, 100, "Runden"),
    "hs": ("Headshot-Quote", "pct", True, 0.40, 50, "Kills"),
    "kast": ("KAST", "pct", True, 0.70, 100, "Runden"),
    "entry": ("Opening-Duelle gewonnen", "pct", True, 0.45, 10, "Opening-Duellen"),
    "traded": ("Tode, die getradet werden", "pct", True, 0.20, 20, "Toden"),
    "alone": ("Tode allein (über 15 m vom Team)", "pct", False, 0.35, 20, "Toden"),
    "over": ("Tode bis 3 s nach eigenem Kill", "pct", False, 0.15, 20, "Toden"),
    "first": ("Treffer mit dem ersten Schuss", "pct", True, 0.25, 100, "ersten Schüssen"),
    "moving": ("Schüsse in Bewegung", "pct", False, 0.25, 200, "Schüssen"),
    "cp_v": ("Fadenkreuz unter Kopfhöhe (Median)", "deg", False, 1.5, 30, "Sichtkontakten"),
    "cp_h": ("Fadenkreuz seitlich vom Kopf (Median)", "deg", False, 6.0, 30, "Sichtkontakten"),
    "flash_eff": ("wirksame Flashes", "pct", True, 0.40, 15, "Flashes"),
    "flash_rate": ("Flashes pro Runde", "num", True, 0.30, 100, "Runden"),
}
QUAL_MEH = 0.08     # bis zu diesem relativen Abstand unter dem Richtwert gilt eine Kennzahl als „knapp“ (Farbe meh)


def metric_fmt(key: str, v: float | None) -> str:
    if v is None:
        return "–"
    f = METRICS[key][1]
    return _pc(v) if f == "pct" else _de(v, 0) if f == "int" else _de(v, 1) + "°" if f == "deg" else _de(v, 2)


def metric_values(ms: list[dict]) -> dict[str, tuple[float | None, int]]:
    """Wert und Datenmenge jeder Kennzahl über die Matches."""
    st = coach_stats(ms)
    n = st["_n"]
    return {k: (st[k] if n[k] else None, n[k]) for k in METRICS}


def metric_score(key: str, v: float) -> float:
    """Relativer Abstand zum Richtwert, positiv = besser."""
    _, _, higher, ref, *_ = METRICS[key]
    d = (v - ref) / abs(ref)
    return d if higher else -d


def metric_better(key: str, v: float, target: float) -> bool:
    return v >= target if METRICS[key][2] else v <= target


def suggest_goal(key: str, v: float) -> dict:
    """Ziel für die nächsten GOAL_MATCHES Matches: halber Weg zum Richtwert, bei kleinem Abstand der Richtwert."""
    _, f, higher, ref, *_ = METRICS[key]
    target = ref if metric_score(key, v) > -0.15 else (v + ref) / 2
    step = 0.01 if f == "pct" else 1 if f == "int" else 0.1 if f == "deg" else 0.01
    q = target / step
    target = (math.ceil(q) if higher else math.floor(q)) * step   # Richtung Richtwert runden
    return {"metric": key, "target": round(target, 4), "matches": GOAL_MATCHES}


def load_matches(con, me: str) -> list[dict]:
    ms = []
    for key, f, data in con.execute("SELECT demo_key, file, data FROM matches WHERE steamid=?", (me,)):
        m = json.loads(data)
        m["file"], m["_key"] = f, key
        ms.append(m)
    return sorted(ms, key=lambda m: m["date"])


def goal_progress(goal: dict, ms: list[dict]) -> dict:
    """Fortschritt: Matches nach dem Start, die ersten goal['matches'] davon. Status läuft/erreicht/verfehlt."""
    after = [m for m in ms if m["date"] > goal["start"]][:goal["matches"]]
    v, n = metric_values(after)[goal["metric"]] if after else (None, 0)
    done = len(after)
    ok = v is not None and metric_better(goal["metric"], v, goal["target"])
    status = "läuft" if done < goal["matches"] else "erreicht" if ok else "verfehlt"
    return dict(goal, done=done, value=v, n=n, status=status, on_track=ok)


def goals_list(con, me: str, ms: list[dict] | None = None) -> list[dict]:
    rows = con.execute("SELECT id, metric, target, matches, start, source, closed FROM goals WHERE steamid=? "
                       "ORDER BY id", (me,)).fetchall()
    ms = load_matches(con, me) if ms is None and rows else ms or []
    out = []
    for gid, metric, target, matches, start, source, closed in rows:
        if metric not in METRICS:
            continue
        out.append(goal_progress({"id": gid, "metric": metric, "target": target, "matches": matches,
                                  "start": start, "source": source, "closed": closed}, ms))
    return out


def add_goal(con, me: str, metric: str, target: float, matches: int, source: str = "manuell") -> int:
    if metric not in METRICS:
        raise ValueError(f"unbekannte Kennzahl {metric}")
    if not 1 <= int(matches) <= 50 or not math.isfinite(float(target)):
        raise ValueError("ungültiges Ziel")
    cur = con.execute("INSERT INTO goals (steamid, metric, target, matches, start, source) VALUES (?,?,?,?,?,?)",
                      (me, metric, float(target), int(matches), datetime.now().isoformat(timespec="minutes"), source))
    con.commit()
    return cur.lastrowid


def delete_goal(con, me: str, gid: int) -> None:
    con.execute("DELETE FROM goals WHERE id=? AND steamid=?", (int(gid), me))
    con.commit()


def overview_findings(ms: list[dict]) -> dict:
    """Zeitraum, Kennzahlen mit Trend, sortierte Schwächen und Stärken, Ziel-Vorschlag."""
    win = ms[-OVERVIEW_WINDOW:]
    prev, recent, mode = ms[:-OVERVIEW_WINDOW][-OVERVIEW_WINDOW:], win, "davor"
    if len(prev) < OVERVIEW_TREND_MIN and len(win) >= 2 * OVERVIEW_TREND_MIN:
        # Noch kein Zeitraum davor: Trend = neuere gegen ältere Hälfte des Zeitraums
        half = len(win) // 2
        prev, recent, mode = win[:half], win[half:], "hälfte"
    cur = metric_values(win)
    old = metric_values(prev) if len(prev) >= OVERVIEW_TREND_MIN else {}
    new = metric_values(recent) if old else {}
    rows = []
    for k, (v, n) in cur.items():
        if v is None:
            continue
        label, _, higher, ref, need, unit = METRICS[k]
        conf = min(1.0, n / need)
        trend = None
        if old and old[k][0] is not None and new[k][0] is not None and min(old[k][1], new[k][1]) >= need / 2:
            d = (new[k][0] - old[k][0]) * (1 if higher else -1)
            lim = TREND_MIN[METRICS[k][1]]
            trend = (old[k][0], new[k][0], "besser" if d >= lim else "schlechter" if d <= -lim else "gleich")
        rows.append({"key": k, "value": v, "n": n, "conf": conf, "score": metric_score(k, v), "trend": trend})
    weak = sorted((r for r in rows if r["score"] < 0 and r["conf"] >= 0.5), key=lambda r: r["score"] * r["conf"])
    strong = sorted((r for r in rows if r["score"] >= OVERVIEW_STRONG and r["conf"] >= 1),
                    key=lambda r: -r["score"])
    goal = suggest_goal(weak[0]["key"], weak[0]["value"]) if weak else None
    return {"win": win, "prev": prev if old else [], "recent": recent, "mode": mode, "rows": rows,
            "weak": weak[:OVERVIEW_TOP], "strong": strong[:OVERVIEW_TOP], "goal": goal}


def _metric_line(r: dict, mode: str = "davor") -> str:
    k = r["key"]
    label, _, higher, ref, need, unit = METRICS[k]
    s = (f"{label}: {metric_fmt(k, r['value'])} (Richtwert {'mindestens' if higher else 'höchstens'} "
         f"{metric_fmt(k, ref)}, aus {r['n']} {unit}")
    if r["trend"]:
        old, new, word = r["trend"]
        s += (f"; davor {metric_fmt(k, old)}, also {word}" if mode == "davor" else
              f"; ältere Hälfte {metric_fmt(k, old)}, neuere Hälfte {metric_fmt(k, new)}, also {word}")
    if r["conf"] < 1:
        s += "; wenige Daten"
    return s + ")"


def overview_facts(ms: list[dict], goals: list[dict] | None = None) -> tuple[str, dict]:
    """Fakten-Paket für das Gesamtbild und die Auswahl (für Tests und den Ziel-Vorschlag)."""
    fd = overview_findings(ms)
    win, prev = fd["win"], fd["prev"]
    day = lambda m: datetime.fromisoformat(m["date"]).strftime("%d.%m.%Y")
    trend = ("" if not prev else f", Trend: Vergleich mit den {len(prev)} Matches vor diesem Zeitraum"
             if fd["mode"] == "davor" else
             f", Trend: neuere {len(fd['recent'])} gegen ältere {len(prev)} Matches dieses Zeitraums")
    L = ["## Grundlage", f"Zeitraum: die letzten {len(win)} Matches vom {day(win[0])} bis {day(win[-1])}{trend}"]
    if len(win) < OVERVIEW_SOLID:
        L.append(f"Achtung: nur {len(win)} Matches, viele Werte schwanken noch stark. Aussagen vorsichtig formulieren.")
    st = coach_stats(win)
    wins = sum(1 for m in win if m.get("result") == "W")
    losses = sum(1 for m in win if m.get("result") == "L")
    L.append(f"Gesamt: {wins} Siege, {losses} Niederlagen, Rating {_de(st['rating'])}, K/D {_de(st['kd'])}, "
             f"ADR {_de(st['adr'], 0)}")

    L += ["", "## Größte Schwächen (vom Tracker nach Abstand zum Richtwert und Datenmenge ausgewählt, wichtigste zuerst)"]
    L += [f"{i}. {_metric_line(r, fd['mode'])}" for i, r in enumerate(fd["weak"], 1)] or ["keine deutlichen Schwächen"]
    L += ["", "## Stärken"]
    L += [f"- {_metric_line(r, fd['mode'])}" for r in fd["strong"]] or ["keine deutlich über dem Richtwert"]

    maps: dict[str, list] = defaultdict(list)
    for m in win:
        maps[m["map"]].append(m)
    mp = [(k.split("_", 1)[-1].capitalize(), v) for k, v in maps.items() if len(v) >= 3]
    if mp:
        L += ["", "## Maps (ab 3 Matches)"]
        for name, v in sorted(mp, key=lambda x: -len(x[1])):
            w = sum(1 for m in v if m.get("result") == "W")
            L.append(f"{name}: {len(v)} Matches, {w} gewonnen, Rating {_de(coach_stats(v)['rating'])}")
    tr, tw = sum(m.get("t_rounds") or 0 for m in win), sum(m.get("t_won") or 0 for m in win)
    cr, cw = sum(m.get("ct_rounds") or 0 for m in win), sum(m.get("ct_won") or 0 for m in win)
    if tr and cr:
        L += ["", "## Seiten", f"T: {tw} von {tr} Runden gewonnen ({_pc(tw / tr)}), "
                               f"CT: {cw} von {cr} Runden gewonnen ({_pc(cw / cr)})"]
    # Form am Abend (wie sessionAgg im Dashboard)
    early, late, prev_m, idx = [], [], None, 0
    for m in win:
        same = prev_m and (datetime.fromisoformat(m["date"]) - datetime.fromisoformat(prev_m["date"])).total_seconds() \
            < SESSION_GAP_H * 3600
        idx = idx + 1 if same else 1
        (late if idx >= LATE_FROM else early).append(m)
        prev_m = m
    if len(early) >= 3 and len(late) >= 3:
        L += ["", "## Form am Abend", f"Match 1 und 2 eines Abends: Rating {_de(coach_stats(early)['rating'])} "
                                       f"({len(early)} Matches), ab dem {LATE_FROM}. Match: Rating "
                                       f"{_de(coach_stats(late)['rating'])} ({len(late)} Matches)"]
    dist = [[0, 0] for _ in range(4)]
    for m in win:
        for i, b in enumerate((m.get("duels") or [])[:4]):
            dist[i][0] += b[0]
            dist[i][1] += b[1]
    names = ["unter 10 m", "10–20 m", "20–30 m", "ab 30 m"]
    parts = [f"{names[i]}: {_pc(w / (w + l))} gewonnen ({w + l} Duelle)" for i, (w, l) in enumerate(dist) if w + l >= 10]
    if parts:
        L += ["", "## Duelle nach Distanz", ", ".join(parts)]
    wd: dict[str, list] = defaultdict(lambda: [0, 0])
    for m in win:
        for w, v in (m.get("wduels") or {}).items():
            wd[w][0] += v[0]
            wd[w][1] += v[1]
    wl = [(w, a, b) for w, (a, b) in wd.items() if a + b >= 15 and w not in ("Granate/C4", "Messer")]
    if wl:
        L += ["", "## Duelle nach deiner Waffe (ab 15)"]
        L += [f"{w}: {_pc(a / (a + b))} gewonnen ({a + b} Duelle)" for w, a, b in sorted(wl, key=lambda x: -(x[1] + x[2]))]
    if fd["goal"]:
        g = fd["goal"]
        label, _, higher, *_ = METRICS[g["metric"]]
        cur = next(r for r in fd["rows"] if r["key"] == g["metric"])["value"]
        L += ["", "## Vorgeschlagenes Ziel",
              f"{label} in den nächsten {g['matches']} Matches auf {'mindestens' if higher else 'höchstens'} "
              f"{metric_fmt(g['metric'], g['target'])} (jetzt {metric_fmt(g['metric'], cur)})"]
    active = [g for g in goals or [] if g["status"] == "läuft"]
    if active:
        L += ["", "## Laufende Ziele"]
        for g in active:
            label, _, higher, *_ = METRICS[g["metric"]]
            L.append(f"{label} {'mindestens' if higher else 'höchstens'} {metric_fmt(g['metric'], g['target'])}: "
                     f"{g['done']} von {g['matches']} Matches gespielt, bisher {metric_fmt(g['metric'], g['value'])}")
    return "\n".join(L), fd


COACH_OVERVIEW_SYSTEM = """Du bist ein erfahrener Counter-Strike-2-Coach und schreibst auf Deutsch ein Gesamtbild über die letzten Matches eines Spielers.
Regeln:
- Nutze nur die Fakten aus der Nachricht. Erfinde keine Zahlen, Maps, Orte, Callouts oder Ereignisse.
- Jede Zahl in deiner Antwort muss genau so in den Fakten stehen. Rechne nichts selbst aus.
- Die Schwächen sind vom Tracker schon nach Wichtigkeit sortiert. Übernimm diese Reihenfolge.
- Beginne mit einer Zeile „**Hauptschwerpunkt:** …“ zur wichtigsten Schwäche. Erkläre, wie sie mit anderen Schwächen
  zusammenhängen kann (z. B. allein sterben und wenige Trades), und gib eine konkrete Übung oder Verhaltensregel.
- Danach höchstens zwei weitere Schwerpunkte, jeweils mit Überschrift in **fett**, Beobachtung mit Zahlen und Übung.
- Wenn es einen Trend gibt („besser“/„schlechter“ als davor), nenne ihn in einem Satz.
- Steht ein vorgeschlagenes Ziel in den Fakten, schreibe eine Zeile „**Ziel:** …“, die es mit den Zahlen aus den Fakten nennt.
- Zum Schluss eine Zeile „**Gut:** …“ mit den Stärken.
- Steht in den Fakten „Achtung: nur … Matches“ oder „wenige Daten“, formuliere vorsichtig.
- Keine Einleitung, keine Tabellen, keine Überschriften mit #, höchstens 260 Wörter. Sprich den Spieler mit „du“ an."""


def coach_overview(con, cfg: dict, me: str) -> dict:
    """Gesamtbild erzeugen und speichern (eins pro Spieler)."""
    ms = load_matches(con, me)
    if len(ms) < OVERVIEW_MIN:
        raise CoachError(f"Für ein Gesamtbild braucht es mindestens {OVERVIEW_MIN} Matches (bisher {len(ms)})")
    facts, fd = overview_facts(ms, goals_list(con, me, ms))
    rep = coach_generate(cfg, COACH_OVERVIEW_SYSTEM, "Fakten zu meinen letzten Matches", facts)
    rep.update(matches=len(fd["win"]), until=ms[-1]["date"], goal=fd["goal"], total=len(ms))
    con.execute("INSERT OR REPLACE INTO coach_overview VALUES (?,?,?,?,?,?,?,?,?)",
                (me, rep["model"], rep["created"], rep["text"], json.dumps(rep["unchecked"]), rep["matches"],
                 rep["until"], json.dumps(rep["goal"]), len(ms)))
    con.commit()
    return rep


def overview_due(con, me: str) -> bool:
    """Live-Ansicht: neues Gesamtbild nötig? (keins und genug Matches, oder OVERVIEW_EVERY neue seit dem letzten)"""
    n = con.execute("SELECT COUNT(*) FROM matches WHERE steamid=?", (me,)).fetchone()[0]
    row = con.execute("SELECT total FROM coach_overview WHERE steamid=?", (me,)).fetchone()
    return n >= OVERVIEW_MIN and (row is None or n - row[0] >= OVERVIEW_EVERY)


# --------------------------------------------------------------------------- Clips: echte Spielszenen (CS2 + OBS)
# CS2 spielt die Demo ab, gesteuert über die Netcon-Konsole (Startoption -netconport), OBS nimmt über eine
# Spielaufnahme auf, gesteuert über obs-websocket (seit OBS 28 eingebaut). Beides ohne Zusatzpaket.
CLIP_DIR = DATA_DIR / "clips"
OBS_PORT = 4455               # Standard von obs-websocket
OBS_NAME = "CS2-Tracker"      # eigenes OBS-Profil und eigene Szenensammlung, die des Nutzers bleiben unberührt
OBS_START_S = 40              # so lange auf die Fernsteuerung von OBS warten
NETCON_PORT = 29000           # VConsole von CS2 (nur mit -tools; hört auf allen Netzwerk-Schnittstellen!)
CS2_START_S = 240             # so lange auf CS2 warten (Start über Steam, Shader beim ersten Start)
CS2_LAUNCH_S = 45             # spätestens dann muss cs2.exe laufen, sonst hat Steam den Start verweigert
CS2_QUIT_S = 60               # so lange darf das selbst gestartete CS2 nach „quit“ zum Beenden brauchen (normal 3–5 s)
# (Steam startet CS2 nicht, solange ein Prozess lebt, der sich per steam_api als App 730 angemeldet hat – auch nach
# SteamAPI_Shutdown. Deshalb holt der Live-Server Matches nur in Unterprozessen, geprüft 01.12.2026.)
CLIP_WINDOW = "Counter-Strike 2:SDL_app:cs2.exe"   # Fenster für die Spielaufnahme (Titel:Klasse:Programm)
# Aufnahme-Encoder (erweiterter Modus von OBS): NVENC unter Windows, sonst x264 (läuft überall)
OBS_ENCODER = "obs_nvenc_h264_tex" if sys.platform == "win32" else "obs_x264"
OBS_VIDEO = {"baseWidth": 1920, "baseHeight": 1080, "outputWidth": 1920, "outputHeight": 1080,
             "fpsNumerator": 60, "fpsDenominator": 1}
# Linux: Die Workshop Tools (und damit die VConsole) gibt es nur für Windows (Steam-DLC 2279721 ohne Linux-Depot,
# Issue #6). Dort übernimmt CS Demo Manager (https://cs-demo-manager.com, CLI „csdm video“) Steuerung und Aufnahme:
# startet CS2 selbst mit eigenem Server-Plugin, nimmt mit startmovie + FFmpeg auf und schließt CS2 wieder.
CSDM_ENV = "CS2_CSDM"         # Pfad zur CS-Demo-Manager-Datei (AppImage), falls nicht im PATH
CSDM_TIMEOUT_S = 900          # Start von CS2 + Laden der Demo + Umwandeln; dazu kommt die Länge des Clips
# CS Demo Manager startet CS2 unter Linux direkt über die Steam Linux Runtime
# („_v2-entry-point --verb=waitforexitandrun -- …/cs2.sh <Startoptionen>“). Bei einem Nutzer stürzte CS2 so
# reproduzierbar nach ~1 s ab (Segmentation fault, Code 139, CS2 1.42.0.1, CachyOS), über den Steam-Client
# („steam -applaunch 730 …“) lief es stabil (Issue #6, 03.12.2026). CS Demo Manager erlaubt ein eigenes Runtime-Skript
# (Einstellungen playback.customCs2SteamRuntimeScriptLocationEnabled/cs2SteamRuntimeScriptPath): der Tracker setzt dort
# für die Dauer der Aufnahme CSDM_STEAM_SCRIPT ein, das CS2 über Steam startet und wartet, bis es wieder zu ist.
CSDM_STEAM_WAIT_S = 120       # so lange darf Steam brauchen, bis CS2 läuft


class ClipError(RuntimeError):
    pass


# Clip-Arten (kind): Runde als int (0-basiert, ganze Runde), "h<Runde>" (nur das Highlight der Runde, t0…t1 wie im
# 2D-Replay), "reel" (alle Highlights des Matches). Dateien: <Replay-ID>_r05.mp4 / _h05.mp4 (Runde 1-basiert) / _reel.mp4
CLIP_FILE = re.compile(r"([0-9a-f]{16})_([rh]\d{2}|reel)\.mp4")
CLIP_KIND = re.compile(r"h(\d{1,2})")
CLIP_CHUNK = 4 << 20       # Live-Server: so viele Bytes höchstens pro Video-Antwort (~3 s bei 10 Mbit/s)


def clip_kind_ok(kind) -> bool:
    if kind == "reel":
        return True
    if isinstance(kind, str):
        return bool(CLIP_KIND.fullmatch(kind))
    return isinstance(kind, int) and not isinstance(kind, bool) and 0 <= kind < 100


def clip_path(rid: str, kind) -> Path:
    if kind == "reel":
        return CLIP_DIR / f"{rid}_reel.mp4"
    if isinstance(kind, str):
        return CLIP_DIR / f"{rid}_h{int(kind[1:]) + 1:02d}.mp4"
    return CLIP_DIR / f"{rid}_r{int(kind) + 1:02d}.mp4"


def clip_label(kind) -> str:
    if kind == "reel":
        return "alle Highlights"
    if isinstance(kind, str):
        return f"Highlight Runde {int(kind[1:]) + 1}"
    return f"Runde {int(kind) + 1}"


def clip_index() -> dict[str, dict[str, str]]:
    """Vorhandene Clips: Replay-ID -> {"r4": Datei _r05 (Runde 0-basiert wie im Dashboard), "h4": Datei _h05,
    "reel": Datei}."""
    out: dict[str, dict[str, str]] = defaultdict(dict)
    try:
        files = sorted(CLIP_DIR.iterdir())
    except OSError:
        return {}
    for f in files:
        m = CLIP_FILE.fullmatch(f.name)
        if m:
            k = m.group(2)
            out[m.group(1)]["reel" if k == "reel" else f"{k[0]}{int(k[1:]) - 1}"] = f.name
    return dict(out)


class WebSocket:
    """Minimaler WebSocket-Client (RFC 6455) für obs-websocket: Text-Nachrichten, Ping/Pong, Fragmente."""
    GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

    def __init__(self, host: str, port: int, protocol: str | None = None, timeout: float = 10):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET / HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
               + (f"Sec-WebSocket-Protocol: {protocol}\r\n" if protocol else "") + "\r\n")
        self.sock.sendall(req.encode())
        self.buf = b""
        while b"\r\n\r\n" not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ClipError("OBS hat die Verbindung beim Aufbau geschlossen.")
            self.buf += chunk
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        hdr = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in lines[1:])}
        accept = base64.b64encode(hashlib.sha1((key + self.GUID).encode()).digest()).decode()
        if " 101 " not in lines[0] + " " or hdr.get("sec-websocket-accept") != accept:
            raise ClipError(f"Keine WebSocket-Antwort auf Port {port}: {lines[0]}")

    def _read(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ClipError("Verbindung zu OBS getrennt.")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def send(self, data: str | bytes, opcode: int = 1) -> None:
        data = data.encode() if isinstance(data, str) else data
        n, mask = len(data), os.urandom(4)
        head = bytes([0x80 | opcode])
        head += bytes([0x80 | n]) if n < 126 else bytes([0xFE]) + n.to_bytes(2, "big") if n < 65536 \
            else bytes([0xFF]) + n.to_bytes(8, "big")
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(data))   # Client-Rahmen müssen maskiert sein
        self.sock.sendall(head + mask + masked)

    def recv(self) -> str:
        msg = b""
        while True:
            b0, b1 = self._read(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = int.from_bytes(self._read(2), "big")
            elif n == 127:
                n = int.from_bytes(self._read(8), "big")
            mask = self._read(4) if b1 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
            if op == 8:   # Schließen: 2 Byte Code + Grund
                code = int.from_bytes(data[:2], "big") if len(data) >= 2 else 0
                raise ClipError(f"OBS hat die Verbindung geschlossen ({code} {data[2:].decode('utf-8', 'replace')})".strip())
            if op == 9:
                self.send(data, 10)
                continue
            if op == 10:
                continue
            msg += data
            if b0 & 0x80:
                return msg.decode("utf-8")

    def close(self) -> None:
        try:
            self.send(b"\x03\xe8", 8)
        except OSError:
            pass
        self.sock.close()


class Obs:
    """obs-websocket 5: Anmelden (Hello → Identify mit SHA-256-Antwort) und Anfragen (op 6 → op 7)."""

    def __init__(self, password: str, port: int = OBS_PORT, timeout: float = 15):
        self.ws = WebSocket("127.0.0.1", port, "obswebsocket.json", timeout)
        self.n = 0
        hello = json.loads(self.ws.recv()).get("d", {})
        ident = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth = hello.get("authentication")
        if auth:
            secret = base64.b64encode(hashlib.sha256((password + auth["salt"]).encode()).digest()).decode()
            ident["authentication"] = base64.b64encode(hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()
        self.ws.send(json.dumps({"op": 1, "d": ident}))
        try:
            ok = json.loads(self.ws.recv()).get("op") == 2
        except ClipError as e:
            raise ClipError(f"Anmeldung bei OBS fehlgeschlagen (Passwort?): {e}") from None
        if not ok:
            raise ClipError("Anmeldung bei OBS fehlgeschlagen.")

    def call(self, typ: str, **data) -> dict:
        self.n += 1
        rid = str(self.n)
        self.ws.send(json.dumps({"op": 6, "d": {"requestType": typ, "requestId": rid, "requestData": data}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("op") == 7 and msg["d"].get("requestId") == rid:
                break
        st = msg["d"].get("requestStatus", {})
        if not st.get("result"):
            raise ClipError(f"OBS: {typ} fehlgeschlagen ({st.get('code')}: {st.get('comment', '')})")
        return msg["d"].get("responseData") or {}

    def ready(self, timeout: float) -> bool:
        """Direkt nach dem Start antwortet OBS mit 207 (noch nicht bereit), bis Profil und Szenen geladen sind."""
        end = time.time() + timeout
        while True:
            try:
                self.call("GetVersion")
                return True
            except ClipError as e:
                if "(207:" not in str(e) or time.time() > end:
                    return False
            time.sleep(1)

    def close(self) -> None:
        self.ws.close()


def obs_exe() -> Path | None:
    if sys.platform == "win32":
        dirs = [Path(os.environ.get(env) or "-") / "obs-studio" for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")]
        try:        # Installer trägt den Ordner ein (auch bei Installation außerhalb von Program Files)
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\OBS Studio") as k:
                dirs.insert(0, Path(winreg.QueryValueEx(k, "")[0]))
        except (OSError, ValueError):
            pass
        for d in dirs:
            p = d / "bin" / "64bit" / "obs64.exe"
            if p.exists():
                return p
        return None
    w = shutil.which("obs")
    return Path(w) if w else None


def obs_config_dir() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home()) / "obs-studio"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "obs-studio"


def process_running(win_name: str, linux_name: str) -> bool:
    try:
        if sys.platform == "win32":
            r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {win_name}", "/NH"], capture_output=True)
            return win_name.encode() in r.stdout.lower()
        return subprocess.run(["pgrep", "-x", linux_name], capture_output=True).returncode == 0
    except OSError:
        return False


def obs_websocket_settings() -> tuple[int, str]:
    """Schaltet den Fernsteuerungs-Server von OBS ein (nur 127.0.0.1 nutzt ihn, mit zufälligem Passwort) und gibt
    Port und Passwort zurück. OBS liest die Datei nur beim Start -> Änderung nur, solange OBS nicht läuft."""
    path = obs_config_dir() / "plugin_config" / "obs-websocket" / "config.json"
    try:
        cur = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cur = {}
    want = {**cur, "server_enabled": True, "auth_required": True, "alerts_enabled": False, "first_load": False,
            "server_port": cur.get("server_port") or OBS_PORT,
            "server_password": cur.get("server_password") or secrets.token_urlsafe(18)}
    if want != cur:
        if process_running("obs64.exe", "obs"):
            raise ClipError("OBS läuft ohne Fernsteuerung: bitte OBS einmal schließen, der Tracker schaltet sie dann ein "
                            "(oder in OBS: Werkzeuge → WebSocket-Server-Einstellungen → aktivieren).")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(want, indent=4), encoding="utf-8")
    return int(want["server_port"]), str(want["server_password"])


def obs_connect() -> tuple[Obs, subprocess.Popen | None]:
    """Verbindet sich mit OBS, startet es bei Bedarf minimiert. Gibt (Verbindung, Prozess falls selbst gestartet)."""
    port, pw = obs_websocket_settings()
    try:
        return Obs(pw, port), None
    except OSError:
        pass
    exe = obs_exe()
    if not exe:
        raise ClipError("OBS Studio ist nicht installiert (https://obsproject.com"
                        + (", oder: winget install OBSProject.OBSStudio)." if sys.platform == "win32" else ")."))
    if process_running("obs64.exe", "obs"):
        raise ClipError(f"OBS läuft, antwortet aber nicht auf Port {port} (Werkzeuge → WebSocket-Server-Einstellungen).")
    # Wurde OBS zuletzt nicht sauber beendet, fragt es beim Start nach dem abgesicherten Modus (ohne Fernsteuerung)
    # und wartet auf einen Klick; --disable-shutdown-check hilft in OBS 33 nicht. Erkannt wird das an Marker-
    # dateien, die laufende OBS-Instanzen anlegen. OBS läuft gerade nicht -> alle Marker sind alt.
    for f in (obs_config_dir() / ".sentinel").glob("run_*"):
        try:
            f.unlink()
        except OSError:
            pass
    proc = subprocess.Popen([str(exe), "--minimize-to-tray", "--disable-shutdown-check", "--disable-updater"],
                            cwd=str(exe.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + OBS_START_S
    while time.time() < end:
        time.sleep(1)
        try:
            obs = Obs(pw, port)
        except (OSError, ClipError):
            if proc.poll() is not None:
                raise ClipError("OBS wurde direkt wieder beendet.")
            continue
        if obs.ready(max(5, end - time.time())):
            return obs, proc
        obs.close()
        break
    obs_close(proc)
    raise ClipError(f"OBS ist nach {OBS_START_S} s nicht bereit (Einrichtungs-Assistent offen?).")


def obs_close(proc: subprocess.Popen | None) -> None:
    """Selbst gestartetes OBS wieder schließen: erst freundlich, dann hart."""
    if not proc or proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(proc.pid)], capture_output=True)
    else:
        proc.terminate()
    try:
        proc.wait(15)
    except subprocess.TimeoutExpired:
        proc.kill()


def obs_prepare(obs: Obs) -> dict:
    """Eigenes Profil und eigene Szenensammlung „CS2-Tracker“: Spielaufnahme von CS2 mit Spielton, Aufnahme als MP4
    nach clips/. Gibt Profil und Szenensammlung von vorher zurück (zum Zurückschalten)."""
    prof, coll = obs.call("GetProfileList"), obs.call("GetSceneCollectionList")
    prev = {"profile": prof.get("currentProfileName"), "coll": coll.get("currentSceneCollectionName")}
    obs_switch(obs, "profile", OBS_NAME, OBS_NAME in prof.get("profiles", []))
    # OBS_VIDEO: Aufnahme in 1080p mit 60 Bildern/s, Standard wäre 720p mit 30
    obs.call("SetVideoSettings", **OBS_VIDEO)
    # Erweiterter Ausgabemodus mit eigenem Aufnahme-Encoder (NVENC, Standard 10 Mbit/s CBR), nur so lässt sich die
    # Aufnahme pausieren (für „Alle Highlights“). Geprüft 01.12.2026, OBS 33.0.3: im einfachen Modus startet die
    # Aufnahme mit eigenem Encoder („Small“/„HQ“, auch x264) gar nicht, mit „wie Stream“ geht Pausieren nicht.
    # Ausgabemodus und Encoder übernimmt OBS erst beim Laden des Profils -> bei Änderung einmal neu laden.
    changed = False
    for cat, name, val in (("Output", "Mode", "Advanced"), ("AdvOut", "RecType", "Standard"),
                           ("AdvOut", "RecEncoder", OBS_ENCODER), ("AdvOut", "RecFormat2", "mp4"),
                           ("AdvOut", "RecTracks", "1"), ("AdvOut", "RecFilePath", str(CLIP_DIR))):
        if obs.call("GetProfileParameter", parameterCategory=cat, parameterName=name).get("parameterValue") != val:
            obs.call("SetProfileParameter", parameterCategory=cat, parameterName=name, parameterValue=val)
            changed = True
    if changed:
        other = next((p for p in [prev["profile"]] + obs.call("GetProfileList").get("profiles", []) if p != OBS_NAME), None)
        if other:
            obs_switch(obs, "profile", other)
            obs_switch(obs, "profile", OBS_NAME)
            obs.call("SetVideoSettings", **OBS_VIDEO)
    CLIP_DIR.mkdir(exist_ok=True)
    obs.call("SetRecordDirectory", recordDirectory=str(CLIP_DIR))
    obs_switch(obs, "coll", OBS_NAME, OBS_NAME in coll.get("sceneCollections", []))
    cur = obs.call("GetCurrentProgramScene")
    scene = cur.get("sceneName") or cur.get("currentProgramSceneName")
    names = {i.get("inputName") for i in obs.call("GetInputList").get("inputs", [])}
    kind, settings = obs_capture_input(obs)
    if "CS2" not in names:
        obs.call("CreateInput", sceneName=scene, inputName="CS2", inputKind=kind, inputSettings=settings)
    else:
        # overlay: übrige Einstellungen bleiben (bei PipeWire das RestoreToken der einmal getroffenen Auswahl)
        obs.call("SetInputSettings", inputName="CS2", inputSettings=settings, overlay=True)
    # nur der Spielton: Desktop-Audio und Mikrofon der Szenensammlung stumm. Unter Linux nimmt keine OBS-Quelle den
    # Ton eines einzelnen Programms auf -> dort bleibt das Desktop-Audio an (sonst wären die Clips stumm).
    for k, v in obs.call("GetSpecialInputs").items():
        if v and (sys.platform == "win32" or k.startswith("mic")):
            obs.call("SetInputMute", inputName=v, inputMuted=True)
    return prev


def wayland_session() -> bool:
    return sys.platform != "win32" and bool(os.environ.get("WAYLAND_DISPLAY")
                                            or os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland")


def obs_capture_input(obs: Obs) -> tuple[str, dict]:
    """OBS-Quelle für das Bild von CS2. Windows: Spielaufnahme. Linux: X11-Fensteraufnahme, unter Wayland (oder wenn
    OBS das X11-Modul nicht mitbringt) PipeWire. PipeWire fragt beim ersten Mal über den Desktop-Dialog, was
    aufgenommen wird; OBS merkt sich die Auswahl in der Szenensammlung „CS2-Tracker“. Bildschirm statt Fenster: das
    CS2-Fenster ist bei jeder Aufnahme neu, der Bildschirm bleibt (OBS 33.0.3 bringt unter KDE Wayland nur
    pipewire-screen-capture-source und pipewire-window-capture-source mit, Issue #6)."""
    if sys.platform == "win32":    # Mauszeiger nicht mit aufnehmen (sonst steht er mitten im Spielbild)
        return "game_capture", {"capture_mode": "window", "window": CLIP_WINDOW, "capture_audio": True,
                                "capture_cursor": False}
    try:
        kinds = set(obs.call("GetInputKindList", unversioned=True).get("inputKinds") or [])
    except ClipError:
        kinds = set()
    if "xcomposite_input" in kinds and not wayland_session():
        return "xcomposite_input", {"capture_window": "cs2", "show_cursor": False}
    for k in ("pipewire-screen-capture-source", "pipewire-desktop-capture-source", "pipewire-window-capture-source"):
        if k in kinds:
            return k, {"ShowCursor": False}
    if kinds:
        raise ClipError("OBS hat keine passende Quelle für die Bildschirmaufnahme (unter Wayland: PipeWire).")
    if wayland_session():          # Liste nicht abfragbar: nach Sitzungsart raten
        return "pipewire-screen-capture-source", {"ShowCursor": False}
    return "xcomposite_input", {"capture_window": "cs2", "show_cursor": False}


def obs_switch(obs: Obs, what: str, name: str, exists: bool = True) -> None:
    """Profil bzw. Szenensammlung umschalten (oder anlegen) und warten, bis OBS umgeschaltet hat: OBS erledigt das
    verzögert, Einstellungen direkt danach landen sonst noch im alten Profil."""
    if what == "profile":
        get, key = "GetProfileList", "currentProfileName"
        obs.call("SetCurrentProfile" if exists else "CreateProfile", profileName=name)
    else:
        get, key = "GetSceneCollectionList", "currentSceneCollectionName"
        obs.call("SetCurrentSceneCollection" if exists else "CreateSceneCollection", sceneCollectionName=name)
    end = time.time() + 15
    while obs.call(get).get(key) != name:
        if time.time() > end:
            raise ClipError(f"OBS hat nicht auf „{name}“ umgeschaltet.")
        time.sleep(0.2)


def _user32():
    import ctypes
    u = ctypes.windll.user32
    u.FindWindowW.restype = ctypes.c_void_p        # Fenster-Handles sind 64 Bit, Standard wäre int
    u.GetForegroundWindow.restype = ctypes.c_void_p
    return u


def foreground_get() -> int | None:
    return _user32().GetForegroundWindow() if sys.platform == "win32" else None


def foreground_set(h) -> bool:
    """Fenster in den Vordergrund. Windows erlaubt das fremden Programmen nur direkt nach einer Eingabe ->
    einmal Alt drücken und loslassen (übliches Vorgehen, löst nichts im Spiel aus)."""
    if sys.platform != "win32" or not h:
        return False
    import ctypes
    u = _user32()
    if u.GetForegroundWindow() == h:
        return True
    u.keybd_event(0x12, 0, 0, 0)          # Alt
    u.keybd_event(0x12, 0, 2, 0)          # Alt los
    u.SetForegroundWindow(ctypes.c_void_p(h))
    return u.GetForegroundWindow() == h


def cs2_window() -> tuple[int, int] | None:
    """Holt CS2 in den Vordergrund und gibt die Innengröße des Fensters zurück. Im Tools-Modus zeichnet CS2 nur mit
    Fokus (ohne Fokus, minimiert oder verdeckt bleibt die Spielaufnahme auf dem letzten Bild stehen, auch mit
    engine_no_focus_sleep 0 und „immer im Vordergrund“, geprüft 01.12.2026)."""
    if sys.platform != "win32":
        return None
    import ctypes
    import ctypes.wintypes as wt
    u = _user32()
    h = u.FindWindowW("SDL_app", "Counter-Strike 2")
    if not h:
        return None
    hw = ctypes.c_void_p(h)
    if u.IsIconic(hw):
        u.ShowWindow(hw, 9)                # SW_RESTORE
    foreground_set(h)
    r = wt.RECT()
    u.GetClientRect(hw, ctypes.byref(r))
    return (r.right - r.left, r.bottom - r.top) if r.right > 0 and r.bottom > 0 else None


def obs_fit(obs: Obs, size: tuple[int, int] | None) -> None:
    """Aufnahme-Fläche = Fenstergröße von CS2 (gerade Zahlen), Spielbild füllt sie (im Tools-Modus 1280x720)."""
    w, h = (size[0] // 2 * 2, size[1] // 2 * 2) if size else (OBS_VIDEO["baseWidth"], OBS_VIDEO["baseHeight"])
    cur = obs.call("GetVideoSettings")
    if (cur.get("baseWidth"), cur.get("baseHeight"), cur.get("outputWidth"), cur.get("outputHeight")) != (w, h, w, h):
        obs.call("SetVideoSettings", **dict(OBS_VIDEO, baseWidth=w, baseHeight=h, outputWidth=w, outputHeight=h))
    scene = obs.call("GetCurrentProgramScene")
    scene = scene.get("sceneName") or scene.get("currentProgramSceneName")
    item = obs.call("GetSceneItemId", sceneName=scene, sourceName="CS2")["sceneItemId"]
    obs.call("SetSceneItemTransform", sceneName=scene, sceneItemId=item, sceneItemTransform={
        "positionX": 0, "positionY": 0, "alignment": 5, "boundsType": "OBS_BOUNDS_SCALE_INNER",
        "boundsWidth": w, "boundsHeight": h, "boundsAlignment": 0})


def obs_recording(obs: Obs, timeout: float = 3, active: bool = True) -> bool:
    """Wartet, bis die Aufnahme läuft (bzw. mit active=False: beendet ist). Start/StopRecord antworten auch dann
    mit Erfolg, wenn OBS danach scheitert -> Status abfragen."""
    end = time.time() + timeout
    while True:
        if bool(obs.call("GetRecordStatus").get("outputActive")) == active:
            return True
        if time.time() > end:
            return False
        time.sleep(0.2)


def obs_restore(obs: Obs, prev: dict) -> None:
    try:
        if prev.get("coll") and prev["coll"] != OBS_NAME:
            obs_switch(obs, "coll", prev["coll"])
        if prev.get("profile") and prev["profile"] != OBS_NAME:
            obs_switch(obs, "profile", prev["profile"])
    except ClipError:
        pass


def vcon_chunk(typ: bytes, body: bytes, version: int = 0x00D4) -> bytes:
    """VConsole-Paket: 4 Byte Typ, 2 Byte Version, 4 Byte Gesamtlänge (mit Kopf), 2 Byte Handle, big-endian.
    (Geprüft 01.12.2026: das CVRB-Paket mit allen Konsolenvariablen ist ~750 KB groß, passt also nicht in 2 Byte.)"""
    return typ + struct.pack(">HIH", version, 12 + len(body), 0) + body


def vcon_text(typ: str, body: bytes) -> str | None:
    """Text eines PRNT-Pakets: Kanal (4 Byte) + 24 Byte Kopf, danach nullterminierter Text."""
    if typ != "PRNT" or len(body) < 28:
        return None
    return body[28:].split(b"\0", 1)[0].decode("utf-8", "replace")


class Netcon:
    """Konsole von CS2 über VConsole (Port 29000, nur im Tools-Modus -tools; die alte Netcon-Option -netconport
    öffnet in CS2 keinen Port mehr). Befehle als CMND-Pakete senden, Ausgabe aus PRNT-Paketen mitlesen."""

    def __init__(self, port: int | None = None, timeout: float = 5, log: Path | None = None):
        self.sock = socket.create_connection(("127.0.0.1", port or NETCON_PORT), timeout=timeout)
        self.sock.settimeout(None)
        self.lines: list[str] = []
        self.cond = threading.Condition()
        self.log = log.open("a", encoding="utf-8") if log else None
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self) -> None:
        buf = b""
        while True:
            try:
                chunk = self.sock.recv(65536)
            except OSError:
                chunk = b""
            if not chunk:
                with self.cond:
                    self.lines.append("\0closed")
                    self.cond.notify_all()
                return
            buf += chunk
            texts = []
            while len(buf) >= 12:
                n = struct.unpack(">I", buf[6:10])[0]
                if n < 12:        # kaputtes Paket: Rest verwerfen statt hängen zu bleiben
                    buf = b""
                    break
                if len(buf) < n:
                    break
                t = vcon_text(buf[:4].decode("latin-1"), buf[12:n])
                buf = buf[n:]
                if t is not None:
                    texts += t.splitlines() or [""]
            if not texts:
                continue
            with self.cond:
                for s in texts:
                    self.lines.append(s)
                    if self.log:
                        self.log.write(f"{time.time():.2f} {s}\n")
                if self.log:
                    self.log.flush()
                self.cond.notify_all()

    def send(self, cmd: str) -> None:
        if self.log:
            self.log.write(f"{time.time():.2f} >>> {cmd}\n")
        self.sock.sendall(vcon_chunk(b"CMND", cmd.encode("utf-8")[:65000] + b"\0"))

    def mark(self) -> int:
        with self.cond:
            return len(self.lines)

    def wait_for(self, pattern: str, start: int, timeout: float) -> str | None:
        """Wartet auf eine Ausgabezeile (Regex) ab Zeile start."""
        rx, end = re.compile(pattern), time.time() + timeout
        with self.cond:
            i = start
            while True:
                while i < len(self.lines):
                    if self.lines[i] == "\0closed":
                        raise ClipError("CS2 wurde beendet.")
                    if rx.search(self.lines[i]):
                        return self.lines[i]
                    i += 1
                left = end - time.time()
                if left <= 0:
                    return None
                self.cond.wait(left)

    def ping(self, timeout: float = 5) -> bool:
        tag = f"cs2tracker_{secrets.token_hex(4)}"
        m = self.mark()
        self.send(f"echo {tag}")
        return self.wait_for(re.escape(tag), m, timeout) is not None

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass
        if self.log:
            self.log.close()


def steam_exe() -> str | None:
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                p = winreg.QueryValueEx(k, "SteamExe")[0]
                return p if p and Path(p).exists() else None
        except OSError:
            return None
    return shutil.which("steam")


def cs2_tools_installed() -> bool:
    """Workshop Tools (kostenloses Steam-DLC) vorhanden? Ohne sie beendet sich CS2 im Tools-Modus gleich wieder."""
    for replays in find_cs2_replay_folders():
        b = replays.parent.parent / "bin" / ("win64" if sys.platform == "win32" else "linuxsteamrt64") / "tools"
        if any((b / n).exists() for n in ("hammer.dll", "libhammer.so")):   # geprüft 01.12.2026: tools/hammer.dll
            return True
    return False


def clip_backend() -> str:
    """Weg für Clips: "vconsole" (CS2 im Tools-Modus, gesteuert über die VConsole, OBS nimmt auf) oder "csdm"
    (CS Demo Manager steuert und nimmt auf). Unter Linux lassen sich die Workshop Tools nicht installieren."""
    return "vconsole" if sys.platform == "win32" or cs2_tools_installed() else "csdm"


def csdm_cmd() -> list[str] | None:
    """Aufruf der CLI von CS Demo Manager: Umgebungsvariable CS2_CSDM, Befehl im PATH, entpacktes AppImage
    (``csdm-<version>/csdm``) oder AppImage an üblichen Orten. Nur die entpackte Variante bzw. der Launcher im PATH
    ist die CLI: Die AppImage direkt gestartet ignoriert die Argumente und öffnet die GUI."""
    env = os.environ.get(CSDM_ENV)
    if env:
        return [env] if Path(env).is_file() else None
    for name in ("csdm", "cs-demo-manager"):
        w = shutil.which(name)
        if w:
            return [w]
    home = Path.home()
    # Entpacktes AppImage: csdm-3.21.1/csdm ist ein Shell-Launcher auf resources/app.asar/cli.js.
    for d in (home / "Applications", home / ".local" / "bin", home / ".local" / "share", home / "Downloads", home):
        try:
            hits = sorted((f for f in d.glob("csdm*/csdm") if f.is_file() and os.access(f, os.X_OK)),
                          key=lambda f: f.stat().st_mtime, reverse=True)
        except OSError:
            continue
        if hits:
            return [str(hits[0])]
    for d in (home / "Applications", home / ".local" / "bin", home / "Downloads", home / "AppImages", home):
        try:
            hits = sorted((f for f in d.glob("*.AppImage") if re.search(r"cs.?demo.?manager|^csdm", f.name, re.I)
                           and os.access(f, os.X_OK)), key=lambda f: f.stat().st_mtime, reverse=True)
        except OSError:
            continue
        if hits:
            return [str(hits[0])]
    return None


def clip_requirements() -> list[dict]:
    """Vorabprüfung vor einer Clip-Aufnahme: was muss installiert sein? Liste für das Einrichtungsfenster im
    Dashboard, je Punkt {id, name, ok, hint, links}. Steam nur, wenn es fehlt (sonst immer da)."""
    if clip_backend() == "csdm":
        return csdm_requirements()
    win = sys.platform == "win32"
    obs_ok = bool(obs_exe()) or process_running("obs64.exe", "obs")   # läuft = da (z. B. portable Version)
    cs2_found = bool(find_cs2_replay_folders())
    tools_ok = cs2_found and cs2_tools_installed()
    items = [
        {"id": "obs", "name": "OBS Studio", "ok": obs_ok,
         "hint": "Nimmt das Bild von CS2 auf. Kostenlos; Einstellungen nimmt der Tracker selbst vor (eigenes Profil, "
                 "deine Szenen bleiben unverändert)."
                 + (" Installieren per Download oder in PowerShell: winget install OBSProject.OBSStudio" if win else
                    " Installieren über die Paketverwaltung (Paket „obs-studio“), der Befehl obs muss im PATH liegen."),
         "links": [["obsproject.com", "https://obsproject.com/download"]]},
        {"id": "tools", "name": "Counter-Strike 2 Workshop Tools", "ok": tools_ok,
         "hint": ("Kostenloses DLC von CS2: nur damit lässt sich CS2 von außen steuern (Demo abspielen, springen, "
                  "Kamera). In Steam: Bibliothek → Counter-Strike 2 → Seite „DLC“ → „Counter-Strike 2 Workshop Tools“ "
                  "installieren.") if cs2_found else
                 "Counter-Strike 2 wurde in keiner Steam-Bibliothek gefunden.",
         "links": [["CS2 in Steam öffnen", "steam://nav/games/details/730"]]},
    ]
    if not steam_exe():
        items.append({"id": "steam", "name": "Steam", "ok": False,
                      "hint": "Steam wurde nicht gefunden; der Tracker startet CS2 über Steam im Tools-Modus.",
                      "links": [["store.steampowered.com", "https://store.steampowered.com/about/"]]})
    return items


def csdm_requirements() -> list[dict]:
    """Vorabprüfung für den Linux-Weg über CS Demo Manager (OBS und Workshop Tools braucht er nicht)."""
    cs2_found = bool(find_cs2_replay_folders())
    items = [{"id": "csdm", "name": "CS Demo Manager", "ok": bool(csdm_cmd()),
              "hint": "Unter Linux gibt es die „Counter-Strike 2 Workshop Tools“ nicht, ohne sie lässt sich CS2 nicht "
                      "von außen steuern. CS Demo Manager (kostenlos) übernimmt das: es startet CS2, spielt die Demo "
                      "ab und nimmt mit FFmpeg auf. Die AppImage herunterladen, ausführbar machen (chmod +x) und "
                      "einmal öffnen (richtet die Datenbank ein). Der Tracker sucht sie im PATH (csdm), in "
                      f"~/Applications und ~/Downloads, sonst den Pfad in der Umgebungsvariable {CSDM_ENV} angeben. "
                      "Hinweis: CS Demo Manager lädt für die Aufnahme ein eigenes Plugin in CS2 (startet CS2 mit "
                      "-insecure, ändert gameinfo.gi vorübergehend); nach einem CS2-Update braucht es eventuell erst "
                      "eine neue Version von CS Demo Manager.",
              "links": [["cs-demo-manager.com", "https://cs-demo-manager.com/download"]]}]
    if not cs2_found:
        items.append({"id": "cs2", "name": "Counter-Strike 2", "ok": False,
                      "hint": "Counter-Strike 2 wurde in keiner Steam-Bibliothek gefunden.",
                      "links": [["CS2 in Steam öffnen", "steam://nav/games/details/730"]]})
    if not steam_exe() or not process_running("steam.exe", "steam"):
        items.append({"id": "steam", "name": "Steam", "ok": False,
                      "hint": ("Steam läuft nicht. Bitte Steam starten: CS Demo Manager startet CS2 nur bei laufendem "
                               "Steam.") if steam_exe() else
                              "Steam wurde nicht gefunden; CS Demo Manager startet CS2 über Steam (Steam muss laufen).",
                      "links": [["store.steampowered.com", "https://store.steampowered.com/about/"]]})
    return items


def cs2_netcon(log: Path | None = None) -> tuple[Netcon, bool]:
    """Verbindung zur Konsole von CS2; startet CS2 über Steam im Tools-Modus, falls es nicht läuft.
    Gibt (Verbindung, selbst gestartet) zurück."""
    try:
        return Netcon(log=log), False
    except OSError:
        pass
    if cs2_running():
        raise ClipError("CS2 läuft gerade normal: bitte schließen, für Clips startet der Tracker es im Tools-Modus.")
    if not cs2_tools_installed():
        raise ClipError("Für Clips braucht CS2 die kostenlosen „Counter-Strike 2 Workshop Tools“ "
                        "(Steam: Bibliothek → Counter-Strike 2 → DLC).")
    steam = steam_exe()
    if not steam:
        raise ClipError("Steam wurde nicht gefunden.")
    subprocess.Popen([steam, "-applaunch", "730", "-tools", "-novid"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    start = time.time()
    end = start + CS2_START_S
    while time.time() < end:
        time.sleep(2)
        if time.time() - start > CS2_LAUNCH_S and not cs2_running():
            raise ClipError(f"Steam hat CS2 nach {CS2_LAUNCH_S} s nicht gestartet. Hält ein anderes Programm eine "
                            "Steam-Sitzung als CS2 offen (z. B. ein älterer Tracker-Prozess)? Dann dieses schließen.")
        try:
            nc = Netcon(log=log)
        except OSError:
            continue
        while time.time() < end:   # Port ist früh offen, Befehle laufen aber erst, wenn die Konsole bereit ist
            if nc.ping(5):
                return nc, True
        nc.close()
    raise ClipError(f"CS2 hat sich nach {CS2_START_S} s nicht gemeldet.")


CLIP_SETTLE_S = 4          # so viel früher hinspringen: Zeit für Sprung, Kamera-Suche und Bildaufbau vor dem Start-Tick
CLIP_TAIL_S = 2            # Runden-Clip: so lange nach dem Rundenende weiter
DEMO_LOAD_S = 150          # so lange darf das Laden einer Demo dauern
# Demo fertig geladen (echte Ausgabe, geprüft 01.12.2026). Nicht „playing demo from“ (kommt sofort) oder
# „SIGNONSTATE_FULL“ (gehört zum Verlassen des Hauptmenüs).
DEMO_READY = r"ChangeGameUIState: \w*LOADINGSCREEN -> \w*INGAME"
DEMO_SKIPPED = r"Demo Skipping finished at tick"
# Geprüft 01.12.2026 im Tools-Modus: cl_draw_only_deathnotices = nur Killfeed, demoui blendet die Demo-Steuerleiste
# aus (schaltet um, nach dem Laden ist sie sichtbar), spec_mode 2 = Egoperspektive (4 = freie Kamera).
# Nach jedem Sprung wählt CS2 selbst einen Spieler. spec_player (Name, mit/ohne Anführungszeichen, oder Nummer)
# wirkte nur manchmal und nach bis zu 11 s, spec_lock_to_accountid gar nicht. Zuverlässig: spec_next, bis die
# Konsole „TrueView prediction for player slot N (<Name, HTML-maskiert>)“ mit dem eigenen Namen meldet (~0,3 s).
CLIP_SETUP = ["demo_timescale 1", "cl_draw_only_deathnotices 1", "demoui"]
CLIP_TARGET = r"TrueView prediction for player slot \d+ \((.*)\)"
CLIP_SPEC_TRIES = 12           # mehr als Spieler im Match: einmal komplett durchschalten
CLIP_CLEANUP = ["cl_draw_only_deathnotices 0", "disconnect"]


def clip_sleep(seconds: float) -> None:
    """Warten und CS2 dabei im Vordergrund halten (ohne Fokus zeichnet es im Tools-Modus nicht)."""
    end = time.time() + seconds
    while (left := end - time.time()) > 0:
        time.sleep(min(0.5, left))
        if left > 0.5:
            clip_window()


clip_wait = clip_sleep    # austauschbar für Tests (Clips dauern sonst so lange wie im Spiel)
clip_window = cs2_window  # dito: CS2 in den Vordergrund, Fenstergröße


def load_replay(rel: str) -> dict | None:
    """Replay-Datei (JSONP) als Dict, z. B. für die Runden-Grenzen eines Clips."""
    try:
        txt = (REPLAY_DIR.parent / rel).read_text(encoding="utf-8")
        return json.loads(txt[txt.index("=", txt.index("]")) + 1:].rstrip().rstrip(";").replace("<\\/", "</"))
    except (OSError, ValueError):
        return None


def clip_segments(m: dict, kind) -> list[tuple[int, int]]:
    """Abschnitte (Start-, End-Tick) eines Clips: eine Runde (kind = Index), das Highlight einer Runde ("h<Index>",
    t0…t1 wie im 2D-Replay: 4 s vor dem ersten bis 2 s nach dem letzten Kill) oder alle Highlights ("reel")."""
    hs = [h for h in m.get("highlights") or [] if h.get("t0") and h.get("t1")]
    if kind == "reel":
        return [(h["t0"], h["t1"]) for h in sorted(hs, key=lambda h: h["t0"])]
    if isinstance(kind, str):
        r = int(kind[1:])
        best = max((h for h in hs if h["r"] == r), key=lambda h: h["score"], default=None)
        return [(best["t0"], best["t1"])] if best else []
    rp = load_replay(m.get("replay") or "")
    rounds = (rp or {}).get("rounds") or []
    if not 0 <= int(kind) < len(rounds):
        return []
    R = rounds[int(kind)]
    return [(R["s"], R["e"] + CLIP_TAIL_S * TICKRATE)]


def clip_camera(nc: Netcon, name: str, since: int) -> bool:
    """Ego-Sicht auf den eigenen Spieler: spec_next, bis CS2 den Namen als Kamera-Ziel meldet. since = Zeile vor
    demo_resume: zuerst die eigene Wahl von CS2 abwarten, sonst vergleicht man jeweils eine Antwort zu früh."""
    import html
    want = {html.escape(name, quote=False), html.escape(name), name}

    def last(mk: int) -> str | None:     # zuletzt gemeldetes Kamera-Ziel ab Zeile mk
        with nc.cond:
            lines = nc.lines[mk:]
        for ln in reversed(lines):
            m = re.search(CLIP_TARGET, ln)
            if m:
                return m.group(1)
        return None

    nc.wait_for(CLIP_TARGET, since, 3)
    nc.send("spec_mode 2")
    if last(since) in want:
        return True
    for _ in range(CLIP_SPEC_TRIES):
        mk = nc.mark()
        nc.send("spec_next")
        nc.wait_for(CLIP_TARGET, mk, 1.5)
        time.sleep(0.15)                  # späte Meldungen mitnehmen, zählt die letzte
        if last(mk) in want:
            return True
    return False


def clip_record(nc: Netcon, obs: Obs, m: dict, kind, me: str, say=print) -> Path:
    """Spielt die Demo in CS2 ab und nimmt die Abschnitte mit OBS als ein Video auf (Pause zwischen den Abschnitten)."""
    segs = clip_segments(m, kind)
    if not segs:
        raise ClipError("Keine Highlights in diesem Match." if kind == "reel" else "Kein Highlight in dieser Runde."
                        if isinstance(kind, str) else "Runde nicht im Replay.")
    if not m.get("playdemo"):
        raise ClipError("Die Demo ist gepackt (.gz/.bz2) oder fehlt, CS2 kann sie nicht abspielen.")
    rid = Path(m.get("replay") or "").stem
    if not rid:
        raise ClipError("Für dieses Match gibt es kein Replay.")
    name = str(m.get("player_name") or "").replace('"', "")
    if not name:
        raise ClipError("Dein Spielername fehlt in den Daten (Kamera kann dir nicht folgen).")
    say(f"lade Demo ({m['map']}) …")
    # CS2 liefert gepufferte ältere Ausgabe oft erst nach dem nächsten Befehl -> erst per Echo abgleichen
    if not nc.ping(15):
        raise ClipError("CS2 antwortet nicht auf der Konsole.")
    mark = nc.mark()
    nc.send(m["playdemo"])
    if nc.wait_for(DEMO_READY, mark, DEMO_LOAD_S) is None:
        raise ClipError(f"CS2 hat die Demo nach {DEMO_LOAD_S} s nicht geladen.")
    clip_wait(3)
    for c in CLIP_SETUP:
        nc.send(c)
    obs_fit(obs, clip_window())
    started = False
    lead = int(CLIP_SETTLE_S * TICKRATE)
    try:
        for i, (a, b) in enumerate(segs):
            say(f"Abschnitt {i + 1}/{len(segs)} …")
            nc.send("demo_pause")
            mk = nc.mark()
            # etwas früher hinspringen: die Kamera lässt sich erst bei laufender Demo setzen und braucht einen Moment
            nc.send(f"demo_gototick {max(0, int(a) - lead)}")
            nc.wait_for(DEMO_SKIPPED, mk, 30)     # Sprung dauert je nach Abstand bis zu einigen Sekunden
            since = nc.mark()
            nc.send("demo_resume")
            resumed = time.time()
            clip_window()                         # Fokus zurück, falls er inzwischen woanders liegt
            if not clip_camera(nc, name, since):
                raise ClipError(f"Die Kamera findet dich ({name}) in der Demo nicht.")
            # bis zum Start-Tick weiterlaufen lassen (der Sprung lag CLIP_SETTLE_S davor)
            clip_wait(max(0.0, CLIP_SETTLE_S - (time.time() - resumed)))
            obs.call("ResumeRecord" if started else "StartRecord")
            if not started and not obs_recording(obs):
                raise ClipError("OBS konnte die Aufnahme nicht starten (Encoder? In OBS ist ein Fehlerdialog offen).")
            started = True
            clip_wait(max(1.0, (b - a) / TICKRATE))
            if i < len(segs) - 1:
                # Nach dem letzten Abschnitt nicht pausieren: StopRecord auf eine pausierte Aufnahme hebt in OBS nur
                # die Pause auf, die Ausgabe hängt danach (geprüft 01.12.2026, OBS 33.0.3).
                obs.call("PauseRecord")
        out = Path(obs.call("StopRecord").get("outputPath") or "")
        started = False
        if not obs_recording(obs, 15, active=False):
            raise ClipError("OBS beendet die Aufnahme nicht (Ausgabe hängt, OBS bitte neu starten).")
    finally:
        if started:      # abgebrochen: erst fortsetzen (Stopp im Pausenzustand lässt OBS hängen), dann verwerfen
            try:
                if obs.call("GetRecordStatus").get("outputPaused"):
                    obs.call("ResumeRecord")
                bad = Path(obs.call("StopRecord").get("outputPath") or "")
                obs_recording(obs, 15, active=False)
                for _ in range(20):
                    try:
                        bad.unlink(missing_ok=True)
                        break
                    except PermissionError:
                        clip_wait(0.5)
            except (ClipError, OSError):
                pass
        nc.send("demo_pause")
        for c in CLIP_CLEANUP:
            nc.send(c)
    last = -1
    for _ in range(30):            # OBS schreibt die MP4 nach dem Stopp noch zu Ende
        try:
            size = out.stat().st_size
        except OSError:
            size = -1
        if size > 0 and size == last:
            break
        last = size
        clip_wait(0.5)
    if last <= 0:
        raise ClipError(f"OBS hat keine Datei geschrieben ({out}).")
    target = clip_path(rid, kind)
    for i in range(40):            # OBS (erweiterter Modus) gibt die Datei erst kurz nach dem Stopp frei
        try:
            os.replace(out, target)
            return target
        except PermissionError:
            if i == 39:
                raise ClipError(f"OBS gibt die Aufnahme nicht frei ({out.name}).") from None
            clip_wait(0.5)
    return target


CSDM_STEAM_SCRIPT = """#!/usr/bin/env bash
# Vom CS2-Tracker erzeugt (Clips unter Linux, docs/clips.md), wird bei jeder Aufnahme neu geschrieben.
# CS Demo Manager ruft das statt der Steam Linux Runtime auf: <dieses Skript> --verb=… -- <cs2.sh> <Startoptionen>.
# Startet CS2 stattdessen über den Steam-Client und wartet, bis es wieder beendet ist (CS Demo Manager wartet auf uns).
while [ $# -gt 0 ]; do a="$1"; shift; if [ "$a" = "--" ]; then shift; break; fi; done
cs2_running() {   # pgrep fehlt unter Umständen (Steam Runtime) -> /proc
  local f c
  for f in /proc/[0-9]*/comm; do
    IFS= read -r c < "$f" 2>/dev/null || continue
    [ "$c" = "cs2" ] && return 0
  done
  return 1
}
{steam} -applaunch 730 "$@" >/dev/null 2>&1 &
for i in $(seq 1 {wait}); do cs2_running && break; sleep 1; done
cs2_running || exit 1
while cs2_running; do sleep 1; done
exit 0
"""


def csdm_settings_path() -> Path:
    """settings.json von CS Demo Manager (Linux: $XDG_CONFIG_HOME/csdm bzw. ~/.config/csdm, sonst ~/.csdm)."""
    if sys.platform.startswith("linux"):
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "csdm"
    else:
        base = Path.home() / ".csdm"
    return base / "settings.json"


def csdm_steam_script() -> Path:
    """Schreibt das Startskript (CS2 über den Steam-Client) in den Datenordner und gibt den Pfad zurück."""
    steam = steam_exe()
    if not steam:
        raise ClipError("Steam wurde nicht gefunden (CS2 soll über Steam starten).")
    path = DATA_DIR / "csdm" / "cs2-ueber-steam.sh"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = CSDM_STEAM_SCRIPT.replace("{steam}", shlex.quote(steam)).replace("{wait}", str(CSDM_STEAM_WAIT_S))
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8", newline="\n")
    path.chmod(0o755)
    return path


CSDM_SCRIPT_KEYS = ("customCs2SteamRuntimeScriptLocationEnabled", "cs2SteamRuntimeScriptPath")


def csdm_settings_write(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".cs2tracker.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


@contextmanager
def csdm_steam_start(enabled: bool = True):
    """Für die Dauer einer Aufnahme: CS Demo Manager startet CS2 über CSDM_STEAM_SCRIPT (Steam-Client) statt über
    die Steam Linux Runtime. Danach die beiden Einstellungen wie vorher (fehlten sie, wieder entfernt). Hat der Nutzer
    selbst ein eigenes Runtime-Skript eingetragen, bleibt das unangetastet. CS Demo Manager liest settings.json bei
    jedem Start von CS2 neu (getSettings()), läuft es gerade, greift die Änderung trotzdem."""
    path = csdm_settings_path()
    if not enabled or not sys.platform.startswith("linux") or not path.is_file():
        yield None
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        pb = data.get("playback")
    except (OSError, ValueError):
        pb = None
    if not isinstance(pb, dict) or (pb.get(CSDM_SCRIPT_KEYS[0]) and pb.get(CSDM_SCRIPT_KEYS[1])
                                    and Path(str(pb[CSDM_SCRIPT_KEYS[1]])).name != "cs2-ueber-steam.sh"):
        yield None
        return
    script = csdm_steam_script()
    before = {k: pb[k] for k in CSDM_SCRIPT_KEYS if k in pb}
    pb.update({CSDM_SCRIPT_KEYS[0]: True, CSDM_SCRIPT_KEYS[1]: str(script)})
    csdm_settings_write(path, data)
    try:
        yield script
    finally:
        try:            # neu lesen: CS Demo Manager kann inzwischen selbst etwas gespeichert haben
            data = json.loads(path.read_text(encoding="utf-8"))
            pb = data.get("playback")
            if isinstance(pb, dict) and pb.get(CSDM_SCRIPT_KEYS[1]) == str(script):
                for k in CSDM_SCRIPT_KEYS:
                    pb.pop(k, None)
                pb.update(before)
                csdm_settings_write(path, data)
        except (OSError, ValueError):
            pass


def csdm_log() -> Path:
    return csdm_settings_path().parent / "logs" / "csdm.log"


def csdm_log_size() -> int:
    try:
        return csdm_log().stat().st_size
    except OSError:
        return 0


def csdm_crash_hint(since: int, steam_start: bool) -> str:
    """Ist CS2 während dieser Aufnahme abgestürzt (Code 139 = Segmentation fault)? Steht im Log von CS Demo Manager,
    gelesen ab der Größe vor der Aufnahme (ältere Abstürze zählen nicht)."""
    try:
        with csdm_log().open("rb") as f:
            f.seek(max(since, csdm_log().stat().st_size - 256_000))
            new = f.read().decode("utf-8", "replace")
    except OSError:
        return ""
    if not re.search(r"exited with code 139|Segmentation fault", new):
        return ""
    if steam_start:
        return " CS2 ist abgestürzt (Code 139, Segmentation fault; Log: ~/.config/csdm/logs/csdm.log)."
    return (" CS2 ist beim Start abgestürzt (Code 139). Hilft meist: CS2 über den Steam-Client starten lassen "
            "(„csdm_steam_start“: true in der config.json, Steam muss laufen).")


def clip_demo_path(m: dict) -> Path | None:
    """Pfad der Demo aus dem playdemo-Befehl des Matches (CS2-Ordner replays/ oder absoluter Pfad)."""
    cmd = str(m.get("playdemo") or "")
    q = re.fullmatch(r'playdemo "(.+)"', cmd)
    if q:
        p = Path(q.group(1))
        return p if p.is_file() else None
    r = re.fullmatch(r"playdemo replays/(.+)", cmd)
    if r:
        for folder in find_cs2_replay_folders():
            p = folder / f"{r.group(1)}.dem"
            if p.is_file():
                return p
    return None


def csdm_config(demo: Path, segs: list[tuple[int, int]], me: str, name: str, out: Path) -> dict:
    """Auftrag für „csdm video --config-file“ (Format VideoCommandConfig von CS Demo Manager 3.21.1): Abschnitte
    aus eigener Sicht (Kamera auf die eigene SteamID ab dem Start-Tick), nur Killfeed, mit Spielton, ein MP4."""
    seqs = [{"number": i + 1, "startTick": int(a), "endTick": int(b),
             "showXRay": False, "showAssists": True, "showOnlyDeathNotices": True, "deathNoticesDuration": 5,
             "playersOptions": [], "cameras": [], "recordAudio": True, "playerVoicesEnabled": False,
             "playerCameras": [{"tick": int(a), "playerSteamId": str(me), "playerName": name}]}
            for i, (a, b) in enumerate(segs)]
    return {"demoPath": str(demo), "recordingSystem": "CS", "recordingOutput": "video", "encoderSoftware": "FFmpeg",
            "framerate": OBS_VIDEO["fpsNumerator"], "width": OBS_VIDEO["outputWidth"],
            "height": OBS_VIDEO["outputHeight"], "closeGameAfterRecording": True, "keepRawFilesOnGameError": False,
            "trueView": True, "concatenateSequences": True, "outputFileName": "clip", "outputFolderPath": str(out),
            "ffmpegSettings": {"customLocationEnabled": False, "customExecutableLocation": "", "audioBitrate": 256,
                               "constantRateFactor": 20, "videoCodec": "libx264", "audioCodec": "aac",
                               "videoContainer": "mp4", "inputParameters": "", "outputParameters": ""},
            "sequences": seqs}


CSDM_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def clip_record_csdm(m: dict, kind, me: str, say=print, steam_start: bool = True) -> Path:
    """Linux ohne Workshop Tools: CS Demo Manager spielt die Abschnitte in CS2 ab und erzeugt daraus ein Video."""
    segs = clip_segments(m, kind)
    if not segs:
        raise ClipError("Keine Highlights in diesem Match." if kind == "reel" else "Kein Highlight in dieser Runde."
                        if isinstance(kind, str) else "Runde nicht im Replay.")
    if not m.get("playdemo"):
        raise ClipError("Die Demo ist gepackt (.gz/.bz2) oder fehlt, CS2 kann sie nicht abspielen.")
    rid = Path(m.get("replay") or "").stem
    if not rid:
        raise ClipError("Für dieses Match gibt es kein Replay.")
    demo = clip_demo_path(m)
    if not demo:
        raise ClipError("Die Demo-Datei wurde nicht gefunden.")
    cmd = csdm_cmd()
    if not cmd:
        raise ClipError("CS Demo Manager wurde nicht gefunden (für Clips unter Linux nötig).")
    csdm_analyze(cmd, demo, say)
    if cs2_running():
        raise ClipError("CS2 läuft gerade: bitte schließen, CS Demo Manager startet es für die Aufnahme selbst.")
    CLIP_DIR.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".csdm-", dir=CLIP_DIR))
    try:
        with csdm_steam_start(steam_start) as script:
            return _csdm_run(cmd, demo, segs, rid, kind, m, me, work, say, bool(script))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def csdm_analyze(cmd: list[str], demo: Path, say=print) -> None:
    """Die Demo vor der Aufnahme in die Datenbank von CS Demo Manager aufnehmen.

    „csdm video“ setzt die Spieler-POV über die Spielerliste (CS2: spec_player, CS:GO: spec_player_by_accountid); die
    Liste (Steam-ID, Slot, Seite) holt es aus seiner Datenbank. Fehlt die Demo dort, rendert CS:DM ohne feste
    Perspektive. „analyze“ ist idempotent und dauert bei einer bereits eingelesenen Demo nur Sekunden."""
    say("CS Demo Manager liest die Demo ein …")
    try:
        proc = subprocess.run(cmd + ["analyze", str(demo), "--json"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=600)
    except subprocess.TimeoutExpired:
        raise ClipError("CS Demo Manager: Demo-Analyse hat nach 10 min nicht geantwortet.") from None
    if proc.returncode:
        tail = [ln.strip() for ln in (proc.stdout + "\n" + proc.stderr).splitlines() if ln.strip()][-3:]
        raise ClipError("CS Demo Manager konnte die Demo nicht einlesen (analyze): "
                        + (" | ".join(tail) or f"Fehler {proc.returncode}"))


def _csdm_run(cmd: list[str], demo: Path, segs: list, rid: str, kind, m: dict, me: str, work: Path, say,
              via_steam: bool) -> Path:
    log_at = csdm_log_size()
    name = str(m.get("player_name") or "")
    cfg = work / "auftrag.json"
    cfg.write_text(json.dumps(csdm_config(demo, segs, me, name, work), ensure_ascii=False, indent=1),
                   encoding="utf-8")
    say("CS Demo Manager startet CS2 über Steam …" if via_steam else "CS Demo Manager startet CS2 …")
    limit = CSDM_TIMEOUT_S + sum(b - a for a, b in segs) / TICKRATE * 3
    proc = subprocess.Popen(cmd + ["video", "--config-file", str(cfg)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                            errors="replace")
    killed = []
    timer = threading.Timer(limit, lambda: (killed.append(1), proc.kill()))
    timer.start()
    tail: list[str] = []
    try:
        for raw in proc.stdout:
            for ln in CSDM_ANSI.sub("", raw).replace("\r", "\n").splitlines():
                ln = ln.strip()
                if ln:
                    tail = (tail + [ln])[-8:]
                    if re.match(r"(Recording|Converting|Concatenating|Moving|Installing|Waiting)", ln):
                        say(re.sub(r"\s+\d+(:\d+)+$|\s+\d+(\.\d+)?\s*m?s$", "", ln))
        code = proc.wait()
    finally:
        timer.cancel()
        proc.stdout.close()
    if killed:
        raise ClipError(f"CS Demo Manager hat nach {limit / 60:.0f} min nicht fertig aufgenommen (abgebrochen).")
    if code:
        raise ClipError("CS Demo Manager: " + (" | ".join(tail[-3:]) or f"Fehler {code}") + csdm_crash_hint(log_at, via_steam))
    vids = sorted(work.rglob("*.mp4"), key=lambda f: f.stat().st_mtime)
    # mehrere Abschnitte: CS Demo Manager hängt sie zu clip.mp4 zusammen, die Einzelteile heißen sequence-N-…
    out = next((f for f in reversed(vids) if not f.name.startswith("sequence-")), None) if len(segs) > 1 else None
    out = out or (vids[-1] if vids else None)
    if not out or out.stat().st_size <= 0:
        raise ClipError("CS Demo Manager hat kein Video erzeugt." + csdm_crash_hint(log_at, via_steam))
    target = clip_path(rid, kind)
    os.replace(out, target)
    return target


class ClipSession:
    """Hält OBS und CS2 über mehrere Clips offen; was der Tracker selbst gestartet hat, schließt er am Ende wieder.
    Unter Linux ohne Workshop Tools (backend "csdm") hält sie nichts offen: CS Demo Manager startet CS2 je Clip."""

    def __init__(self, log: Path | None = None):
        self.obs = self.nc = self.prev = None
        self.obs_proc = None
        self.cs2_started = False
        self.log = log
        self.focus = None           # Fenster, das vorher den Fokus hatte (bekommt ihn am Ende zurück)
        self.backend = clip_backend()

    def record(self, m: dict, kind, me: str, say=print, cfg: dict | None = None) -> Path:
        if self.backend == "csdm":
            return clip_record_csdm(m, kind, me, say, bool((cfg or {}).get("csdm_steam_start", True)))
        self.open(say)
        return clip_record(self.nc, self.obs, m, kind, me, say)

    def open(self, say=print) -> None:
        if self.focus is None:
            self.focus = foreground_get() or 0
        if not self.obs:
            say("verbinde mit OBS …")
            self.obs, self.obs_proc = obs_connect()
            self.prev = obs_prepare(self.obs)
        if not self.nc:
            say("starte CS2 im Tools-Modus …" if not cs2_running() else "verbinde mit CS2 …")
            self.nc, self.cs2_started = cs2_netcon(self.log)

    def close(self) -> None:
        # Erst OBS: zurückschalten löst die Spielaufnahme aus CS2. Mit noch eingehängter Aufnahme brauchte CS2 zum
        # Beenden bis zu 2 min oder hing, ohne nur 3 s (geprüft 01.12.2026).
        if self.obs:
            obs_restore(self.obs, self.prev or {})
            self.obs.close()
        obs_close(self.obs_proc)
        if self.nc:
            if self.cs2_started:
                # Ohne Fokus verarbeitet CS2 im Tools-Modus keine Befehle -> vorne halten, bis es zu ist
                self.nc.send("quit")
                end = time.time() + CS2_QUIT_S
                while time.time() < end and cs2_running():
                    clip_window()
                    time.sleep(1)
                if cs2_running():   # hängt trotzdem: unser Tools-CS2 hart beenden und warten, bis es weg ist
                    subprocess.run(["taskkill", "/F", "/IM", "cs2.exe"] if sys.platform == "win32"
                                   else ["pkill", "-9", "-x", "cs2"], capture_output=True)
                    end = time.time() + 15
                    while time.time() < end and cs2_running():
                        time.sleep(0.5)
            self.nc.close()
        self.obs = self.nc = self.obs_proc = None
        if self.focus:
            foreground_set(self.focus)
        self.focus = None


# --------------------------------------------------------------------------- Updates (GitHub-Releases)
UPDATE_REPO = "DanielSaam/cs2-tracker"
UPDATE_API = f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest"
UPDATE_CHECK_S = 6 * 3600       # so oft fragt die Live-Ansicht nach einer neuen Version
UPDATE_FIRST_S = 5              # erste Abfrage kurz nach dem Start (nicht mitten in den Start hinein)
UPDATE_SUMS = "SHA256SUMS.txt"  # Prüfsummen im Release (vom Workflow erzeugt)
UPDATE_SETUP = re.compile(r"CS2-Tracker-Setup-\d+\.\d+\.\d+\.exe")


class UpdateError(RuntimeError):
    pass


def version_tuple(v: str) -> tuple[int, int, int] | None:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(v or "").strip())
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def install_kind() -> str:
    """Wie läuft der Tracker? installer (Windows-Setup), portable (Windows-ZIP), linux (Archiv), source (Skripte).
    Nur die Setup-Variante kann sich selbst aktualisieren, die anderen bekommen den Link zum Release."""
    if not FROZEN:
        return "source"
    if sys.platform == "win32":
        return "installer" if any(BASE.glob("unins*.exe")) else "portable"
    return "linux"


def _http_get(url: str, timeout: float = 10):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": f"CS2-Tracker/{APP_VERSION}",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)   # noqa: S310 – feste https-Adressen von GitHub


def fetch_release() -> dict:
    """Neuestes Release von GitHub (ohne Vorabversionen und Entwürfe)."""
    try:
        with _http_get(UPDATE_API) as r:
            rel = json.loads(r.read())
    except (OSError, ValueError) as e:
        raise UpdateError(f"GitHub nicht erreichbar ({e})") from None
    if not isinstance(rel, dict) or not version_tuple(rel.get("tag_name", "")):
        raise UpdateError("Unerwartete Antwort von GitHub")
    return rel


def release_notes(body) -> str:
    """Release-Text als schlichter Text: Markdown-Zeichen weg (Überschriften, Fett, Listenpunkte als •)."""
    txt = str(body or "").replace("\r\n", "\n")
    txt = re.sub(r"^#{1,6}\s*", "", txt, flags=re.M)
    txt = re.sub(r"^\s*[-*]\s+", "• ", txt, flags=re.M)
    txt = re.sub(r"\*\*(.+?)\*\*|__(.+?)__|`([^`]+)`", lambda m: next(g for g in m.groups() if g), txt)
    return txt.strip()[:4000]


def update_info(rel: dict) -> dict:
    """Was das Dashboard zum Release zeigt. Schlüssel mit _ bleiben im Server (Download-Adressen)."""
    latest = str(rel["tag_name"]).lstrip("v")
    assets = {a.get("name"): a.get("browser_download_url") for a in rel.get("assets") or [] if isinstance(a, dict)}
    setup = next((n for n in assets if n and UPDATE_SETUP.fullmatch(n)), None)
    newer = (version_tuple(latest) or (0, 0, 0)) > (version_tuple(APP_VERSION) or (0, 0, 0))
    kind = install_kind()
    return {"current": APP_VERSION, "latest": latest, "newer": newer, "kind": kind,
            "notes": release_notes(rel.get("body")), "url": str(rel.get("html_url") or ""),
            "can_install": bool(newer and kind == "installer" and setup and assets.get(UPDATE_SUMS)),
            "_setup": setup, "_setup_url": assets.get(setup), "_sums_url": assets.get(UPDATE_SUMS)}


def download_update(info: dict, progress=lambda done, total: None) -> Path:
    """Lädt den Installer nach updates/ im Datenordner und prüft ihn gegen SHA256SUMS.txt aus demselben Release."""
    name = info["_setup"]
    try:
        with _http_get(info["_sums_url"]) as r:
            sums = r.read().decode("utf-8", "replace")
    except OSError as e:
        raise UpdateError(f"Prüfsummen nicht ladbar ({e})") from None
    want = next((ln.split()[0].lower() for ln in sums.splitlines()
                 if len(ln.split()) == 2 and ln.split()[1].lstrip("*") == name), "")
    if not re.fullmatch(r"[0-9a-f]{64}", want):
        raise UpdateError(f"Keine Prüfsumme für {name} im Release")
    folder = DATA_DIR / "updates"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("CS2-Tracker-Setup-*"):   # ältere Installer weg, die braucht keiner mehr
        old.unlink(missing_ok=True)
    dest, part = folder / name, folder / (name + ".part")
    h = hashlib.sha256()
    try:
        with _http_get(info["_setup_url"], timeout=30) as r, part.open("wb") as f:
            total, done = int(r.headers.get("Content-Length") or 0), 0
            while chunk := r.read(1 << 20):
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                progress(done, total)
    except OSError as e:
        part.unlink(missing_ok=True)
        raise UpdateError(f"Download abgebrochen ({e})") from None
    if h.hexdigest() != want:
        part.unlink(missing_ok=True)
        raise UpdateError("Prüfsumme stimmt nicht, der Download war fehlerhaft. Bitte noch einmal versuchen.")
    part.replace(dest)
    return dest


def launch_installer(path: Path) -> None:
    """Installer ohne Rückfragen starten, unabhängig von diesem Prozess. /relaunch=1 startet den Tracker danach neu
    (siehe installer.iss), /CLOSEAPPLICATIONS schließt ihn, falls er bis dahin noch läuft."""
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/relaunch=1"],
                     creationflags=flags, close_fds=True)


# --------------------------------------------------------------------------- Live-Ansicht (--serve)
LIVE_PORT = 8730           # Standard, falls in config.json kein live_port steht
LIVE_PORTS = 10              # ist der Port belegt, werden so viele weitere probiert
LIVE_SCAN_S = 10             # so oft wird nach neuen Demos geschaut
LIVE_SETTLE_S = 5            # so lange muss eine Demo unverändert sein (Download im Spiel schreibt sonst noch)
LIVE_DOWNLOAD_S = 20 * 60    # so oft wird bei geschlossenem CS2 bei Steam nachgefragt
LIVE_AFTER_CS2_S = (15, 5 * 60)   # nach dem Schließen von CS2: Abfragen nach so vielen Sekunden
                                  # (Steam braucht kurz, Valve stellt die Demo erst nach ein paar Minuten bereit)
LIVE_PING_S = 15             # Lebenszeichen an den Browser, damit tote Verbindungen auffallen
LIVE_HEADER = "X-CS2-Tracker"   # Pflicht bei POST: fremde Webseiten können ihn nicht ohne Rückfrage setzen
LIVE_FILE = re.compile(r"/(replays|maps)/([A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.(js|png))")
LIVE_TYPES = {"js": "text/javascript; charset=utf-8", "png": "image/png"}
# Handy-Zugriff im WLAN (lan_access): Kopplung per PIN, danach Token im Cookie, nur lesend
LAN_COOKIE = "cs2tracker_token"
LAN_PIN_S = 5 * 60           # so lange gilt eine PIN
LAN_PIN_TRIES = 5            # so viele Fehlversuche, dann ist die PIN verbraucht
LAN_COOKIE_S = 365 * 86400   # Gültigkeit des Cookies auf dem Handy (entzogen wird über die Geräteliste)
LAN_HOST_SUFFIXES = (".local", ".ts.net")   # Namen im LAN/Tailscale; sonst nur IP-Adressen oder Namen ohne Punkt


# --------------------------------------------------------------------------- QR-Code (Kopplung des Handys)
# Byte-Modus, Fehlerkorrektur M, Version 1–10 (bis 213 Byte). Nach ISO/IEC 18004, ohne Paket.
QR_M_BLOCKS = {   # Version: (EC-Bytes pro Block, [(Anzahl Blöcke, Datenbytes pro Block), …])
    1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
    6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}
QR_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
            9: [6, 26, 46], 10: [6, 28, 50]}


def _rs_ec(data: list[int], n: int) -> list[int]:
    """Reed-Solomon-Prüfbytes über GF(256) mit Polynom 0x11D."""
    exp, log = [0] * 512, [0] * 256
    x = 1
    for i in range(255):
        exp[i], log[x] = x, i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    gen = [1]
    for i in range(n):          # (x - a^0)(x - a^1)…
        nxt = [0] * (len(gen) + 1)
        for j, g in enumerate(gen):
            nxt[j] ^= g
            if g:
                nxt[j + 1] ^= exp[log[g] + i]
        gen = nxt
    rem = [0] * n
    for b in data:
        f = b ^ rem[0]
        rem = rem[1:] + [0]
        if f:
            for j in range(n):
                if gen[j + 1]:
                    rem[j] ^= exp[log[gen[j + 1]] + log[f]]
    return rem


def qr_matrix(text: str) -> list[list[bool]]:
    """QR-Code als Matrix (True = dunkel), ohne Ruhezone."""
    raw = text.encode("utf-8")
    for ver in range(1, 11):
        ec_n, groups = QR_M_BLOCKS[ver]
        cap = sum(c * d for c, d in groups)
        if 4 + (8 if ver < 10 else 16) + 8 * len(raw) <= cap * 8:
            break
    else:
        raise ValueError("Text zu lang für einen QR-Code")
    bits: list[int] = []
    put = lambda v, n: bits.extend((v >> i) & 1 for i in range(n - 1, -1, -1))
    put(0b0100, 4)
    put(len(raw), 8 if ver < 10 else 16)
    for b in raw:
        put(b, 8)
    put(0, min(4, cap * 8 - len(bits)))
    put(0, -len(bits) % 8)
    data = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    data += [0xEC, 0x11] * ((cap - len(data)) // 2) + [0xEC] * ((cap - len(data)) % 2)
    blocks, pos = [], 0
    for count, size in groups:
        for _ in range(count):
            blocks.append(data[pos:pos + size])
            pos += size
    ecs = [_rs_ec(b, ec_n) for b in blocks]
    words = [b[i] for i in range(max(map(len, blocks))) for b in blocks if i < len(b)]
    words += [e[i] for i in range(ec_n) for e in ecs]

    size = 17 + 4 * ver
    mod = [[False] * size for _ in range(size)]
    fn = [[False] * size for _ in range(size)]

    def setf(x: int, y: int, dark: bool) -> None:
        mod[y][x], fn[y][x] = dark, True

    for i in range(size):                        # Taktlinien
        setf(6, i, i % 2 == 0)
        setf(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):      # Suchmuster mit Rand
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                if 0 <= cx + dx < size and 0 <= cy + dy < size:
                    setf(cx + dx, cy + dy, max(abs(dx), abs(dy)) not in (2, 4))
    al = QR_ALIGN[ver]
    for i, ax in enumerate(al):                  # Ausrichtungsmuster (nicht über den Suchmustern)
        for j, ay in enumerate(al):
            if (i, j) in ((0, 0), (0, len(al) - 1), (len(al) - 1, 0)):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    setf(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)

    def format_bits(mask: int) -> None:          # Fehlerkorrektur M = 00
        rem = mask
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        b = ((mask << 10) | rem) ^ 0x5412
        bit = lambda i: (b >> i) & 1 == 1
        for i in range(6):
            setf(8, i, bit(i))
        setf(8, 7, bit(6)); setf(8, 8, bit(7)); setf(7, 8, bit(8))
        for i in range(9, 15):
            setf(14 - i, 8, bit(i))
        for i in range(8):
            setf(size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            setf(8, size - 15 + i, bit(i))
        setf(8, size - 8, True)                  # immer dunkles Modul

    format_bits(0)                               # Platz reservieren
    if ver >= 7:
        rem = ver
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        vb = (ver << 12) | rem
        for i in range(18):
            d = (vb >> i) & 1 == 1
            setf(size - 11 + i % 3, i // 3, d)
            setf(i // 3, size - 11 + i % 3, d)

    i, right = 0, size - 1                      # Daten im Zickzack von unten rechts
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                y = size - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not fn[y][x] and i < len(words) * 8:
                    mod[y][x] = (words[i >> 3] >> (7 - (i & 7))) & 1 == 1
                    i += 1
        right -= 2

    masks = [lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0,
             lambda x, y: (x + y) % 3 == 0, lambda x, y: (x // 3 + y // 2) % 2 == 0,
             lambda x, y: x * y % 2 + x * y % 3 == 0, lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
             lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0]
    base = [row[:] for row in mod]

    def penalty(m: list[list[bool]]) -> int:
        p = 0
        lines = m + [list(c) for c in zip(*m)]
        for ln in lines:
            run = 1
            for a, b in zip(ln, ln[1:] + [None]):
                if a == b:
                    run += 1
                else:
                    p += run - 2 if run >= 5 else 0
                    run = 1
            s = "0000" + "".join("1" if v else "0" for v in ln) + "0000"
            p += 40 * sum(s.startswith(pat, k) for pat in ("10111010000", "00001011101") for k in range(len(s)))
        for y in range(size - 1):
            for x in range(size - 1):
                if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                    p += 3
        dark, total = sum(map(sum, m)), size * size
        return p + ((abs(dark * 20 - total * 10) + total - 1) // total - 1) * 10

    best = None
    for k, f in enumerate(masks):
        for y in range(size):
            mod[y] = [base[y][x] ^ (not fn[y][x] and f(x, y)) for x in range(size)]
        format_bits(k)
        score = penalty(mod)
        if best is None or score < best[0]:
            best = (score, [row[:] for row in mod])
    return best[1]


def qr_svg(text: str) -> str:
    """QR-Code als SVG (schwarz auf weiß, 4 Module Ruhezone)."""
    m = qr_matrix(text)
    n = len(m) + 8
    path = "".join(f"M{x + 4} {y + 4}h1v1h-1z" for y, row in enumerate(m) for x, v in enumerate(row) if v)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
            f'<rect width="{n}" height="{n}" fill="#fff"/><path d="{path}" fill="#000"/></svg>')


# --------------------------------------------------------------------------- Handy-Zugriff (LAN)
def lan_ips() -> list[str]:
    """IPv4-Adressen dieses PCs im Netz (erst die der Standardroute), ohne Loopback/Link-Local."""
    found: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))          # verschickt nichts, wählt nur die Route
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        found += [i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    out: list[str] = []
    for ip in found:
        if ip not in out and not ip.startswith(("127.", "169.254.", "0.")):
            out.append(ip)
    return out


def lan_host_ok(host: str | None, port: int) -> bool:
    """Host-Kopfzeile bei Zugriff übers Netz: IP-Adresse oder lokaler Name, nie eine fremde Domain
    (DNS-Rebinding: eine Webseite im Internet, deren Name auf die PC-Adresse zeigt)."""
    import ipaddress
    name, _, p = (host or "").lower().rpartition(":")
    if not name or p != str(port):
        return False
    if name.startswith("[") and name.endswith("]"):
        name = name[1:-1]
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return bool(re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*", name)) and ("." not in name or name.endswith(LAN_HOST_SUFFIXES))


def lan_cookie(token: str) -> str:
    """Cookie für ein gekoppeltes Gerät. SameSite=Lax statt Strict: Strict-Cookies schickt der Browser nicht mit, wenn
    die Seite aus einer anderen App geöffnet wird (QR-Scanner, Kamera, Messenger) – das Handy landete dann trotz
    Kopplung auf /pair. Lax ist hier sicher: Geräte im LAN dürfen nur lesen, und POST braucht ohnehin LIVE_HEADER."""
    return f"{LAN_COOKIE}={token}; Path=/; Max-Age={LAN_COOKIE_S}; HttpOnly; SameSite=Lax"


def lan_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def lan_device_name(ua: str) -> str:
    """Vorschlag für den Gerätenamen aus dem User-Agent."""
    for key, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows-PC"),
                      ("Mac OS", "Mac"), ("Linux", "Linux")):
        if key in ua:
            return name
    return "Gerät"


PAIR_PAGE = """<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>CS2-Tracker koppeln</title>
<style>:root{--bg:#0e1013;--panel:#16191e;--line:#2b3038;--text:#ece9e1;--muted:#8f8c82;--accent:#e8b23a;--bad:#e5534b}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:var(--bg);color:var(--text);
font:15px/1.5 system-ui,sans-serif}.b{background:var(--panel);border:1px solid var(--line);border-top:3px solid var(--accent);
padding:22px;width:min(340px,90vw)}h1{font-size:19px;margin:0 0 6px}h1 span{color:var(--accent)}
p{color:var(--muted);font-size:13px;margin:0 0 14px}label{display:block;font-size:12px;color:var(--muted);margin:10px 0 4px}
input{width:100%;box-sizing:border-box;background:var(--bg);color:var(--text);border:1px solid var(--line);padding:10px;font:inherit;
font-size:17px}#pin{letter-spacing:6px;text-align:center;font-size:22px}button{margin-top:16px;width:100%;padding:12px;
background:var(--accent);color:var(--bg);border:0;font:inherit;font-weight:700;cursor:pointer}button:disabled{opacity:.5}
#msg{min-height:20px;margin-top:10px;font-size:13px;color:var(--bad)}</style></head><body>
<form class="b" id="f" style="visibility:hidden"><h1>CS2 <span>Tracker</span></h1>
<p>Dieses Gerät mit dem Tracker auf deinem PC koppeln. Die PIN steht am PC unter „Handy verbinden“.</p>
<label for="pin">PIN</label><input id="pin" inputmode="numeric" autocomplete="one-time-code" maxlength="6" required>
<label for="name">Name dieses Geräts</label><input id="name" maxlength="40">
<button id="go">Koppeln</button><div id="msg"></div></form>
<script>
const q = new URLSearchParams(location.search), f = document.getElementById("f");
const pin = document.getElementById("pin"), nm = document.getElementById("name"), go = document.getElementById("go");
nm.value = /*__NAME__*/"";
if (q.get("pin")) { pin.value = q.get("pin"); history.replaceState(null, "", location.pathname); }
f.onsubmit = async e => {
  e.preventDefault(); go.disabled = true; document.getElementById("msg").textContent = "";
  try {
    const r = await fetch("api/pair", { method: "POST", headers: { "X-CS2-Tracker": "1", "Content-Type": "application/json" },
      body: JSON.stringify({ pin: pin.value.trim(), name: nm.value.trim() }) });
    const d = await r.json().catch(() => ({}));
    if (r.ok && d.ok) return location.replace("./");
    document.getElementById("msg").textContent = d.msg || "Koppeln fehlgeschlagen.";
  } catch (err) { document.getElementById("msg").textContent = "Der Tracker antwortet nicht."; }
  go.disabled = false;
};
// Schon gekoppelt? Aus einer anderen App geöffnet (QR-Scanner) fehlte bei alten Cookies (SameSite=Strict) das Cookie
// in der Seitenanfrage; eine Anfrage von dieser Seite aus schickt es immer mit -> direkt ins Dashboard.
(async () => {
  try {
    if ((await fetch("api/status", { cache: "no-store" })).ok) return location.replace("./");
  } catch (err) { /* Tracker nicht erreichbar: Formular zeigen */ }
  f.style.visibility = "";
  if (pin.value.length === 6) f.requestSubmit();
})();
</script></body></html>"""


def download_subprocess() -> None:
    """Steam-Download in einem eigenen Prozess: die Sitzung als CS2 endet sicher mit dem Prozess."""
    try:
        me = [sys.executable] if FROZEN else [sys.executable, str(Path(__file__).resolve())]
        subprocess.run(me + ["--download-only"],
                       stdin=subprocess.DEVNULL, timeout=30 * 60)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"  ! Download-Prozess fehlgeschlagen: {e}")


def startup_download(cfg: dict, serve: bool) -> None:
    """Matches beim Start holen. Live-Server nur im eigenen Prozess: meldet er sich selbst als CS2 (App 730) bei
    Steam an, hält Steam CS2 für gestartet, solange er läuft, und startet es für Clips nicht (geprüft 01.12.2026)."""
    if serve:
        download_subprocess()
    else:
        download_new_matches(cfg)


def _stamp() -> str:
    return datetime.now().strftime("%H:%M:%S")


def own_console() -> bool:
    """Windows: Konsole gehört nur diesem Prozess (Doppelklick auf die Exe) – sie schließt sich mit dem Ende."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        # 1 = nur wir; 0 = gar keine Konsole (CI, Dienst): dann nicht warten
        return ctypes.windll.kernel32.GetConsoleProcessList((ctypes.c_uint * 2)(), 2) == 1 and sys.stdin.isatty()
    except Exception:
        return False


def self_test() -> int:
    """Prüft das verpackte Programm (CI): Abhängigkeiten importierbar, Vorlage mitgeliefert."""
    problems = []
    for mod in ("demoparser2", "pandas", "pyarrow", "polars", "sqlite3", "zipfile", "ctypes"):
        try:
            __import__(mod)
        except Exception as e:   # noqa: BLE001 – jede Art von Importfehler melden
            problems.append(f"{mod}: {e}")
    try:   # derselbe Weg wie in demoparser2: Arrow-Daten -> polars -> pandas
        import polars
        import pyarrow
        df = polars.from_arrow(pyarrow.table({"tick": [1, 2]})).to_pandas()
        if list(df["tick"]) != [1, 2]:
            problems.append(f"Umwandlung Arrow -> pandas falsch: {df}")
    except Exception as e:   # noqa: BLE001
        problems.append(f"Umwandlung Arrow -> pandas: {e}")
    if "/*__DATA__*/null" not in TEMPLATE_PATH.read_text(encoding="utf-8"):
        problems.append(f"Vorlage unvollständig: {TEMPLATE_PATH}")
    print(f"{APP_NAME} {APP_VERSION} ({'verpackt' if FROZEN else 'Skript'}), Datenordner {DATA_DIR}")
    for x in problems:
        print("  ! " + x)
    print("Selbsttest: " + ("FEHLER" if problems else "in Ordnung"))
    return 1 if problems else 0


def console_title(text: str) -> None:
    """Titel des Konsolenfensters (Taskleiste, Tab) setzen, damit man den Live-Server sofort erkennt."""
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW(text)
        elif sys.stdout.isatty():
            sys.stdout.write(f"\033]0;{text}\007")
            sys.stdout.flush()
    except Exception:
        pass


def console_color() -> bool:
    """Farbige Ausgabe möglich? Unter Windows wird dafür die ANSI-Verarbeitung der Konsole eingeschaltet."""
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return False
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-11)                 # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if not k.GetConsoleMode(h, ctypes.byref(mode)):
            return False
        return bool(mode.value & 4 or k.SetConsoleMode(h, mode.value | 4))   # ENABLE_VIRTUAL_TERMINAL_PROCESSING
    except Exception:
        return False


def paint(text: str, code: str, on: bool) -> str:
    return f"\033[{code}m{text}\033[0m" if on else text


# --------------------------------------------------------------------------- Game State Integration (GSI)
# CS2 schickt während des Spiels den Spielstand per HTTP-POST an die Adresse aus einer Datei in game/csgo/cfg/ (von
# Valve dafür vorgesehen, kein Eingriff ins Spiel). Als Spieler bekommt man nur die eigenen Daten, keine Gegner.
GSI_FILE = "gamestate_integration_cs2tracker.cfg"
GSI_PATH = "/api/gsi"
GSI_TIMEOUT, GSI_BUFFER, GSI_THROTTLE, GSI_HEARTBEAT = 5.0, 0.1, 0.5, 10.0   # Sekunden (Werte in der cfg-Datei)
GSI_DATA = ("provider", "map", "round", "player_id", "player_state", "player_weapons", "player_match_stats",
            "map_round_wins", "phase_countdowns")
GSI_MAX_BYTES = 64 << 10      # ein Paket hat ~2 KB; größere werden abgewiesen
GSI_STALE_S = 30              # so lange ohne Paket (Heartbeat alle 10 s) gilt CS2 als geschlossen
GSI_TIPS = 3                  # so viele Hinweise aus den eigenen Schwächen in der Ingame-Ansicht
GSI_DEATHS_MATCHES = 20       # Todesorte im Reiter Ingame: aus so vielen letzten Matches auf der Map
GSI_DEATH_CELL = 128          # Rasterzelle für die Todesorte in Spieleinheiten (~3 m)
BOMB_TIMER_S = 40             # Zeit vom Legen bis zur Explosion (mp_c4timer in CS2)
DEFUSE_S = {"kit": 5, "nokit": 10}   # Entschärfen mit / ohne Defuse-Kit
# Rundenuhr im Reiter Ingame: Rundenzeit und Kaufzeit pro Modus (Standardwerte von Valve, ungeprüft). Die Kaufzeit
# misst der Tracker selbst, sobald er eine ganze gesehen hat; Modi ohne Eintrag (Deathmatch, Arms Race) ohne Uhr
ROUND_TIME_S = {"competitive": 115, "premier": 115, "scrimcomp2v2": 90, "casual": 135}
FREEZE_S = {"competitive": 15, "premier": 15, "scrimcomp2v2": 10, "casual": 15}
# Kauf-Tipp im Dashboard (buyTip()): Preise und Regeln nur hier pflegen, die Seite bekommt sie über page_consts()
BUY_RULES = {
    # voller Kauf: Gewehr (AK 2700 / M4 2900) + Weste mit Helm (1000) + Granaten (~600), CT dazu Defuse-Kit (400)
    "full": {"T": 4300, "CT": 4900},
    "force_min": 2000,                                        # darunter lohnt auch kein Force-Buy
    "loss_base": 1400, "loss_step": 500, "loss_max": 3400,    # Verlustbonus nach 1, 2, … Niederlagen in Folge
    "half": {"default": 12, "scrimcomp2v2": 8},               # Runden pro Halbzeit (MR12, Wingman 8)
    "ot_half": 3,                                             # Verlängerung: Geld wird nach je 3 Runden zurückgesetzt
    "modes": ["competitive", "premier", "scrimcomp2v2"],      # nur dort lohnt sich ein Kauf-Tipp
}
# Gegner-Wirtschaft im Reiter Ingame (enemy_econ()): Geld pro Spieler nach den Standardwerten von Valve (ungeprüft wie
# die Rundenzeit). Kills, Überlebende und gerettete Waffen der Gegner sieht man als Spieler nicht -> nur eine Schätzung
ECON = {
    "start": 800, "ot_start": 12500, "max": 16000,   # Startgeld je Halbzeit / Verlängerungs-Hälfte, Höchstbetrag
    "win": 3250, "win_bomb": 3500,       # Sieg durch Eliminierung/Zeit bzw. durch Explosion/Entschärfen
    "plant": 800,                        # T verlieren nach gelegter (entschärfter) Bombe: jeder T bekommt 800 extra
    "start_losses": 1,                   # Verlustzähler zu Beginn jeder Hälfte: Verlierer der Pistolenrunde bekommen 1900
    "win_lowers": 1,                     # CS2: ein Sieg senkt den Verlustzähler um 1 (statt auf 0 wie in CS:GO)
    "kills_win": 500, "kills_loss": 150,  # geschätzte Kill-Prämien pro Spieler und Runde (Sieger / Verlierer)
    "eco_spend": 200, "refill": 1000,    # Ausgaben in einer Eco / Nachkaufen mit behaltenen Waffen (Weste, Granaten)
    "rifle": {"T": 3700, "CT": 4000},    # Gewehr + Weste mit Helm: ab hier kauft ein Team meist (ohne Kit/Granaten)
}
ANTI_ECO_MIN = {"rounds": 8, "rate": 0.8}   # Schwäche „Anti-Eco“: ab so vielen Runden, unter dieser Siegquote
# Kurze Hinweise für die Ingame-Ansicht zu den schwächsten Kennzahlen (METRICS); Ergebniswerte (Rating, K/D) fehlen
# bewusst: daran kann man in der nächsten Runde nichts direkt ändern
GSI_TIP_TEXT = {
    "adr": "Mehr Schaden machen: Granaten auf bekannte Positionen, Gegner anschießen statt nur auf den Kill warten.",
    "hs": "Fadenkreuz auf Kopfhöhe halten, auf Distanz tappen statt sprayen.",
    "kast": "Jede Runde etwas beitragen: traden, Assist, Utility oder überleben.",
    "entry": "Opening-Duelle nicht ohne Flash nehmen, lieber als Zweiter den Trade spielen.",
    "traded": "Näher am Team bleiben, damit du getradet wirst.",
    "alone": f"Nicht allein sterben: höchstens {ALONE_M} m Abstand zum nächsten Mitspieler.",
    "over": "Nach einem Kill nicht nachsetzen: zurück in Deckung, nachladen, Position wechseln.",
    "first": "Vor dem Peek das Fadenkreuz an die Kante setzen, der erste Schuss muss sitzen.",
    "moving": "Vor dem Schuss stehen bleiben (Counter-Strafe).",
    "cp_v": "Fadenkreuz höher: Kopf statt Brust.",
    "cp_h": "Fadenkreuz vorab an die Kante ziehen, an der der Gegner auftaucht.",
    "flash_eff": "Flashes über Kopf oder hinter Ecken platzen lassen (Popflash).",
    "flash_rate": "Mehr Flashes werfen: vor Peeks und für Mitspieler.",
}


def gsi_config_text(port: int, token: str) -> str:
    """Inhalt der GSI-Datei für CS2 (KeyValues). Nur 127.0.0.1: CS2 und Tracker laufen auf demselben PC."""
    data = "\n".join(f'        "{k}" "1"' for k in GSI_DATA)
    return (f'"CS2-Tracker"\n{{\n    "uri" "http://127.0.0.1:{port}{GSI_PATH}"\n'
            f'    "timeout" "{GSI_TIMEOUT}"\n    "buffer" "{GSI_BUFFER}"\n    "throttle" "{GSI_THROTTLE}"\n'
            f'    "heartbeat" "{GSI_HEARTBEAT}"\n    "auth"\n    {{\n        "token" "{token}"\n    }}\n'
            f'    "data"\n    {{\n{data}\n    }}\n}}\n')


def gsi_files() -> list[Path]:
    return [d / "cfg" / GSI_FILE for d in cs2_game_dirs()]


def gsi_file_ok(path: Path, port: int, token: str) -> bool:
    """Stimmt die Datei (Port, Token, Datenblöcke)? Sonst muss sie neu geschrieben werden."""
    try:
        return bool(token) and path.read_text(encoding="utf-8") == gsi_config_text(port, token)
    except OSError:
        return False


def gsi_setup_state(cfg: dict, port: int) -> dict:
    """Für die Ingame-Ansicht am PC: Wo liegt die Datei, ist sie aktuell?"""
    token = str(cfg.get("gsi_token") or "")
    files = [{"path": str(f), "exists": f.exists(), "ok": gsi_file_ok(f, port, token)} for f in gsi_files()]
    return {"found": bool(files), "files": files, "ok": bool(files) and all(f["ok"] for f in files)}


def gsi_install(cfg: dict, port: int) -> tuple[dict, str]:
    """GSI-Datei in alle gefundenen CS2-Ordner schreiben (Token einmal erzeugen). (Zustand, Meldung)."""
    files = gsi_files()
    if not files:
        return gsi_setup_state(cfg, port), "CS2 wurde nicht gefunden (alle Steam-Bibliotheken durchsucht)."
    if not cfg.get("gsi_token"):
        cfg["gsi_token"] = secrets.token_urlsafe(24)
        save_config(cfg)
    try:
        for f in files:
            f.parent.mkdir(exist_ok=True)
            f.write_text(gsi_config_text(port, cfg["gsi_token"]), encoding="utf-8")
    except OSError as e:
        return gsi_setup_state(cfg, port), f"Konnte die Datei nicht schreiben: {e}"
    return gsi_setup_state(cfg, port), "Ingame-Daten eingerichtet. CS2 einmal neu starten, dann kommen die Daten."


def gsi_sync(cfg: dict, port: int) -> str:
    """Beim Start der Live-Ansicht: schon eingerichtete Datei an einen anderen Port anpassen. Meldung oder ""."""
    token = str(cfg.get("gsi_token") or "")
    stale = [f for f in gsi_files() if token and f.exists() and not gsi_file_ok(f, port, token)]
    if not stale:
        return ""
    try:
        for f in stale:
            f.write_text(gsi_config_text(port, token), encoding="utf-8")
    except OSError as e:
        return f"Ingame-Daten: Datei konnte nicht angepasst werden ({e})."
    return f"Ingame-Daten: Datei auf Port {port} angepasst. Läuft CS2 schon, einmal neu starten."


def death_spots(ms: list[dict]) -> dict:
    """Eigene Tode aus den letzten GSI_DEATHS_MATCHES Matches (positions.d: [x, y, Ebene, Seite 2=T/3=CT, Runde]) pro
    Seite zu Rasterzellen verdichtet: [x, y (Zellmitte), Ebene, Anzahl], häufigste zuerst."""
    C, used = GSI_DEATH_CELL, [m for m in ms if isinstance(m.get("positions"), dict)][-GSI_DEATHS_MATCHES:]
    cells: dict[str, Counter] = {"T": Counter(), "CT": Counter()}
    for m in used:
        for p in m["positions"].get("d") or []:
            side = {2: "T", 3: "CT"}.get(p[3] if len(p) > 3 else None)
            if side:
                cells[side][(int(p[0]) // C, int(p[1]) // C, int(p[2] or 0))] += 1
    return {"matches": len(used), **{side: {"n": sum(c.values()), "cells": [[x * C + C // 2, y * C + C // 2, lvl, k]
            for (x, y, lvl), k in c.most_common()]} for side, c in cells.items()}}


def gsi_tips(con, me: str, map_name: str) -> dict:
    """Map-Bilanz und die schwächsten Kennzahlen (Abstand zum Richtwert) auf dieser Map. Reicht die Datenmenge der
    Map nicht (Mindestmenge aus METRICS), zählt der Wert über alle Maps."""
    ms = load_matches(con, me)
    here = [m for m in ms if m.get("map") == map_name]
    v_here, v_all = metric_values(here) if here else {}, metric_values(ms) if ms else {}
    weak = []
    for k, text in GSI_TIP_TEXT.items():
        mn = METRICS[k][4]
        for vals, on_map in ((v_here, True), (v_all, False)):
            v, n = vals.get(k, (None, 0))
            if v is not None and n >= mn:
                sc = metric_score(k, v)
                if sc < 0:
                    weak.append((sc, k, v, on_map))
                break
    weak.sort(key=lambda x: x[0])
    st = coach_stats(here) if here else None
    st_all = coach_stats(ms) if ms else None
    econ = [m["econ"]["anti_eco"] for m in ms if isinstance(m.get("econ"), dict) and m["econ"].get("anti_eco")]
    return {
        "map": {"n": len(here), "won": sum(1 for m in here if m.get("result") == "W"),
                "rating": st and st["rating"], "adr": st and st["adr"]},
        # Volle Ausrüstung gegen Eco der Gegner über alle Maps: [Runden, gewonnen] (Hinweis bei geschätzter Gegner-Eco)
        "anti_eco": [sum(a[0] for a in econ), sum(a[1] for a in econ)],
        # Schwäche „Anti-Eco“ wie antiEcoWeak() im Dashboard (Grenzen ANTI_ECO_MIN), fertig für die App
        "anti_eco_weak": _anti_eco_weak(sum(a[0] for a in econ), sum(a[1] for a in econ)),
        "all": {"n": len(ms), "rating": st_all and st_all["rating"], "adr": st_all and st_all["adr"]},
        "deaths": death_spots(here),
        # Laufende Ziele (Gesamtbild/Coach): Stand über die Matches seit dem Start, live verglichen in der Seite
        "goals": [{"metric": g["metric"], "label": METRICS[g["metric"]][0], "target": g["target"],
                   "target_fmt": metric_fmt(g["metric"], g["target"]), "higher": METRICS[g["metric"]][2],
                   "done": g["done"], "matches": g["matches"], "value_fmt": metric_fmt(g["metric"], g["value"])}
                  for g in goals_list(con, me, ms) if g["status"] == "läuft" and not g.get("closed")],
        "tips": [{"key": k, "label": METRICS[k][0], "value": metric_fmt(k, v), "ref": metric_fmt(k, METRICS[k][3]),
                  "map": on_map, "text": GSI_TIP_TEXT[k]} for _, k, v, on_map in weak[:GSI_TIPS]],
    }


def _anti_eco_weak(rounds: int, won: int) -> bool:
    return rounds >= ANTI_ECO_MIN["rounds"] and won / rounds < ANTI_ECO_MIN["rate"]


def econ_segment(mode: str, r: int) -> tuple[int, int, bool, int]:
    """Runde r (0-basiert) im Geld-Abschnitt: (erste Runde des Abschnitts, Startgeld, letzte Runde vor dem Reset,
    Siege zum Matchgewinn). Reset zur Halbzeit, am Ende der regulären Zeit und in der Verlängerung alle ot_half Runden."""
    B = BUY_RULES
    H, oh = B["half"].get(mode, B["half"]["default"]), B["ot_half"]
    if r < 2 * H:
        s0 = 0 if r < H else H
        return s0, ECON["start"], r in (H - 1, 2 * H - 1), H + 1
    k = (r - 2 * H) // oh
    return 2 * H + k * oh, ECON["ot_start"], (r - 2 * H) % oh == oh - 1, H + ((r - 2 * H) // (2 * oh) + 1) * oh + 1


def _usd(n: int) -> str:
    """Geldbetrag wie im Dashboard (igMoney): $1.900"""
    return "$" + f"{int(n):,}".replace(",", ".")


def loss_bonus(c: int) -> int:
    """Verlustbonus bei Verlustzähler c (nach der Niederlage, ab 1)."""
    B = BUY_RULES
    return min(B["loss_base"] + B["loss_step"] * max(c - 1, 0), B["loss_max"])


def enemy_econ(mode: str, r: int, wins: dict, my_side: str, my_score: int, loss_gsi: int | None = None) -> dict | None:
    """Grobe Schätzung, was die Gegner in Runde r (0-basiert) kaufen: Geld pro Spieler aus den Rundenergebnissen seit
    dem letzten Geld-Reset nachgerechnet (Sieg-/Verlustprämie, Bombenbonus, geschätzte Kill-Prämien, angenommene
    Käufe). wins = {Runde 1-basiert: "ct_win_elimination", …} wie map.round_wins von CS2. None = keine Schätzung."""
    B, E = BUY_RULES, ECON
    if mode not in B["modes"] or my_side not in ("T", "CT") or r < 0:
        return None
    side = "CT" if my_side == "T" else "T"
    s0, start, last, need = econ_segment(mode, r)
    pistol = start == E["start"]
    full, cmax = E["rifle"][side], (B["loss_max"] - B["loss_base"]) // B["loss_step"] + 1
    money, c, kept = start, E["start_losses"] if pistol else 0, ""
    won_pistol, lost_last = None, False

    def buy(i: int, money: int, c: int, kept: str, last_i: bool) -> tuple[str, int, str]:
        """(Kaufart, Ausgabe, Grund) der Gegner in Runde i bei Geld money (pro Spieler)."""
        if i == s0 and pistol:
            return "pistol", money, f"Pistolenrunde: alle starten mit {_usd(start)}."
        if last_i:
            lv = "full" if money >= full else "force" if money >= B["force_min"] else "eco"
            return lv, money, "Letzte Runde vor dem Geld-Reset: Sparen bringt ihnen nichts mehr."
        if kept == "full":
            return "full", min(money, E["refill"]), "Letzte Runde gewonnen: Sie behalten ihre Gewehre."
        if money >= full:
            return "full", full, "Genug Geld für Gewehre und Weste."
        if i == s0 + 1 and won_pistol:
            return "force", money, "Pistolenrunde gewonnen: meist SMGs und Weste, dazu die Kill-Prämien."
        if kept == "force":
            return "force", min(money, E["refill"]), "Letzte Runde gewonnen: Sie behalten ihre Waffen vom Force-Buy."
        if money + loss_bonus(min(c + 1, cmax)) >= full:
            return "eco", E["eco_spend"], (f"Zu wenig für Gewehr und Weste ({_usd(full)}). Nach einer Eco reicht es: "
                                           "wahrscheinlich sparen sie.")
        if money >= B["force_min"]:
            # Beides kommt vor; weitergerechnet wird mit Eco (die vorsichtigere Annahme für ihr Geld)
            return "eco_force", E["eco_spend"], "Auch nach einer Eco reicht es nicht sicher für Gewehre: Force-Buy oder Eco."
        return "eco", min(money, E["eco_spend"]), "Kaum Geld: höchstens Pistolen."

    for i in range(s0, r):
        lv, spend, _ = buy(i, money, c, kept, False)
        money -= spend
        w = str(wins.get(i + 1) or wins.get(str(i + 1)) or "")
        if not w:
            return {"side": side, "round": r + 1, "level": "unknown", "money": None, "why": [], "loss": None,
                    "loss_gsi": loss_gsi}
        won = w.startswith(side.lower() + "_")
        lost_last = not won
        if i == s0 and pistol:
            won_pistol = won
        if won:
            money += (E["win_bomb"] if w.endswith(("_bomb", "_defuse")) else E["win"]) + E["kills_win"]
            c = max(c - E["win_lowers"], 0)
            kept = "full" if lv == "full" else "force" if lv in ("force", "pistol") and i > s0 else ""
        else:
            c = min(c + 1, cmax)
            money += loss_bonus(c) + E["kills_loss"] + (E["plant"] if side == "T" and w == "ct_win_defuse" else 0)
            kept = ""
        money = min(max(money, 0), E["max"])
    lv, _, why = buy(r, money, c, kept, last or my_score == need - 1)
    whys = [why]
    if my_score == need - 1 and not last:
        whys = ["Ihr habt Matchpunkt: Sie müssen kaufen, was geht.", why]
    if lost_last and lv in ("eco", "eco_force", "force"):
        whys.append(f"Verlustbonus zuletzt {_usd(loss_bonus(c))}, nach der nächsten Niederlage {_usd(loss_bonus(min(c + 1, cmax)))}.")
    return {"side": side, "round": r + 1, "level": lv, "money": int(round(money / 50) * 50), "why": whys,
            "loss": c, "loss_gsi": loss_gsi}


def _int(v, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def gsi_name(v) -> str:
    """Spielername aus GSI: CS2 schickt ihn HTML-kodiert („->danzn<-“ kam als „-&gt;danzn&lt;-“, vom Nutzer
    gesehen 01.12.2026). Die Seite kodiert selbst (esc()), sonst stünde „&gt;“ im Namen."""
    return html_unescape(str(v or ""))


def gsi_nades(pl: dict) -> dict:
    """Granaten im Inventar: {Name ohne weapon_: Anzahl} (Blendgranaten bis 2 Stück, ammo_reserve)."""
    out: dict[str, int] = {}
    for w in _obj(pl.get("weapons")).values():
        w = _obj(w)
        if w.get("type") == "Grenade":
            name = str(w.get("name") or "").replace("weapon_", "")
            out[name] = out.get(name, 0) + max(_int(w.get("ammo_reserve"), 1), 1)
    return out


def gsi_clock(s: dict) -> dict | None:
    """Rundenuhr: Restzeit der Kauf- oder Rundenzeit beim Paket ({"left", "phase"}), Seite und App zählen selbst weiter.
    Restzeit von CS2 (phase_countdowns) hat Vorrang, sonst ab dem gesehenen Phasenbeginn mit gemessener Kaufzeit
    (sonst FREEZE_S) bzw. ROUND_TIME_S. Mit gelegter Bombe aus, wie im Spiel; Modi ohne Eintrag ohne Uhr."""
    m, rd = s.get("map") or {}, s.get("round") or {}
    if m.get("phase") != "live" or rd.get("bomb") == "planted" or rd.get("phase") not in ("freezetime", "live"):
        return None
    left = rd.get("left")
    if left is None:
        mode = m.get("mode") or ""
        total = ROUND_TIME_S.get(mode) and (ROUND_TIME_S[mode] if rd["phase"] == "live"
                                             else rd.get("freeze_len") or FREEZE_S.get(mode))
        if not total or rd.get("since") is None:
            return None
        left = total - rd["since"]
    return {"left": round(left, 2), "phase": rd["phase"]}


def gsi_bomb(s: dict) -> dict | None:
    """Bombentimer: Sekunden bis zur Explosion beim Paket plus die Grenzen fürs Entschärfen (Kit/ohne)."""
    rd = s.get("round") or {}
    if rd.get("bomb") != "planted" or rd.get("planted") is None:
        return None
    return {"left": round(BOMB_TIMER_S - rd["planted"], 2), "timer": BOMB_TIMER_S, **DEFUSE_S}


def buy_tip(s: dict) -> dict | None:
    """Kauf-Tipp aus Geld, Seite, Runde und Verlustbonus ({"k", "h", "t"}), nur in Kaufzeit und Rundenende (dann für die
    nächste Runde) und in BUY_RULES["modes"]. Für Dashboard und App gleich."""
    B, m, me, rd = BUY_RULES, s.get("map") or {}, s.get("me") or {}, s.get("round") or {}
    if not me or not m or m.get("mode") not in B["modes"] or m.get("phase") in ("warmup", "gameover"):
        return None
    side = me.get("team")
    if side not in ("T", "CT") or rd.get("phase") not in ("freezetime", "over"):
        return None
    over = rd["phase"] == "over"
    r = (rd.get("n") or m.get("round", 0) + 1) if over else m.get("round", 0)   # gespielte Runden vor der Runde
    h, full = B["half"].get(m["mode"], B["half"]["default"]), B["full"][side]
    pistol = last = False
    if r < 2 * h:
        pistol, last = r in (0, h), r in (h - 1, 2 * h - 1)
    else:
        last = (r - 2 * h) % B["ot_half"] == B["ot_half"] - 1
    money = _int(me.get("money"))
    bonus = min(B["loss_base"] + B["loss_step"] * _int(m.get("ct_loss" if side == "CT" else "t_loss")), B["loss_max"])
    nxt, when = money + bonus, "Nächste Runde: " if over else ""
    if pistol:
        return {"k": "pistol", "h": "Pistolenrunde", "t": when + (
            "Weste oder Defuse-Kit plus eine Granate, oder eine bessere Pistole." if side == "CT"
            else "Weste oder bessere Pistole plus Flash oder Smoke.")}
    if last:
        return {"k": "all", "h": "Alles ausgeben", "t": when + "Danach wird das Geld zurückgesetzt, Sparen bringt nichts mehr."}
    if money >= full:
        return {"k": "full", "h": "Voll kaufen", "t": when + (
            "Gewehr, Weste mit Helm, Defuse-Kit und Granaten." if side == "CT" else "Gewehr, Weste mit Helm und Granaten.")
            + f" Ab {_usd(full)} reicht es."}
    if nxt >= full:
        return {"k": "eco", "h": "Sparen", "t": when + f"Verlierst du die Runde, hast du danach mindestens {_usd(nxt)} "
                f"(Verlustbonus {_usd(bonus)}): genug für einen vollen Kauf."}
    if money >= B["force_min"]:
        return {"k": "force", "h": "Force-Buy oder sparen", "t": when + f"Auch nach einer Eco reicht es nicht sicher für "
                f"einen vollen Kauf ({_usd(full)}). Mit dem Team absprechen: zusammen forcen oder zusammen sparen."}
    return {"k": "eco", "h": "Sparen", "t": when + f"Unter {_usd(B['force_min'])} lohnt sich höchstens eine Pistole oder eine Granate."}


def gsi_clock(s: dict) -> dict | None:
    """Rundenuhr: Restzeit der Kauf- oder Rundenzeit beim Paket ({"left", "phase"}), Seite und App zählen selbst weiter.
    Restzeit von CS2 (phase_countdowns) hat Vorrang, sonst ab dem gesehenen Phasenbeginn mit gemessener Kaufzeit
    (sonst FREEZE_S) bzw. ROUND_TIME_S. Mit gelegter Bombe aus, wie im Spiel; Modi ohne Eintrag ohne Uhr."""
    m, rd = s.get("map") or {}, s.get("round") or {}
    if m.get("phase") != "live" or rd.get("bomb") == "planted" or rd.get("phase") not in ("freezetime", "live"):
        return None
    left = rd.get("left")
    if left is None:
        mode = m.get("mode") or ""
        total = ROUND_TIME_S.get(mode) and (ROUND_TIME_S[mode] if rd["phase"] == "live"
                                             else rd.get("freeze_len") or FREEZE_S.get(mode))
        if not total or rd.get("since") is None:
            return None
        left = total - rd["since"]
    return {"left": round(left, 2), "phase": rd["phase"]}


def gsi_bomb(s: dict) -> dict | None:
    """Bombentimer: Sekunden bis zur Explosion beim Paket plus die Grenzen fürs Entschärfen (Kit/ohne)."""
    rd = s.get("round") or {}
    if rd.get("bomb") != "planted" or rd.get("planted") is None:
        return None
    return {"left": round(BOMB_TIMER_S - rd["planted"], 2), "timer": BOMB_TIMER_S, **DEFUSE_S}


def buy_tip(s: dict) -> dict | None:
    """Kauf-Tipp aus Geld, Seite, Runde und Verlustbonus ({"k", "h", "t"}), nur in Kaufzeit und Rundenende (dann für die
    nächste Runde) und in BUY_RULES["modes"]. Für Dashboard und App gleich."""
    B, m, me, rd = BUY_RULES, s.get("map") or {}, s.get("me") or {}, s.get("round") or {}
    if not me or not m or m.get("mode") not in B["modes"] or m.get("phase") in ("warmup", "gameover"):
        return None
    side = me.get("team")
    if side not in ("T", "CT") or rd.get("phase") not in ("freezetime", "over"):
        return None
    over = rd["phase"] == "over"
    r = (rd.get("n") or m.get("round", 0) + 1) if over else m.get("round", 0)   # gespielte Runden vor der Runde
    h, full = B["half"].get(m["mode"], B["half"]["default"]), B["full"][side]
    pistol = last = False
    if r < 2 * h:
        pistol, last = r in (0, h), r in (h - 1, 2 * h - 1)
    else:
        last = (r - 2 * h) % B["ot_half"] == B["ot_half"] - 1
    money = _int(me.get("money"))
    bonus = min(B["loss_base"] + B["loss_step"] * _int(m.get("ct_loss" if side == "CT" else "t_loss")), B["loss_max"])
    nxt, when = money + bonus, "Nächste Runde: " if over else ""
    if pistol:
        return {"k": "pistol", "h": "Pistolenrunde", "t": when + (
            "Weste oder Defuse-Kit plus eine Granate, oder eine bessere Pistole." if side == "CT"
            else "Weste oder bessere Pistole plus Flash oder Smoke.")}
    if last:
        return {"k": "all", "h": "Alles ausgeben", "t": when + "Danach wird das Geld zurückgesetzt, Sparen bringt nichts mehr."}
    if money >= full:
        return {"k": "full", "h": "Voll kaufen", "t": when + (
            "Gewehr, Weste mit Helm, Defuse-Kit und Granaten." if side == "CT" else "Gewehr, Weste mit Helm und Granaten.")
            + f" Ab {_usd(full)} reicht es."}
    if nxt >= full:
        return {"k": "eco", "h": "Sparen", "t": when + f"Verlierst du die Runde, hast du danach mindestens {_usd(nxt)} "
                f"(Verlustbonus {_usd(bonus)}): genug für einen vollen Kauf."}
    if money >= B["force_min"]:
        return {"k": "force", "h": "Force-Buy oder sparen", "t": when + f"Auch nach einer Eco reicht es nicht sicher für "
                f"einen vollen Kauf ({_usd(full)}). Mit dem Team absprechen: zusammen forcen oder zusammen sparen."}
    return {"k": "eco", "h": "Sparen", "t": when + f"Unter {_usd(B['force_min'])} lohnt sich höchstens eine Pistole oder eine Granate."}


def _float(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _obj(x) -> dict:
    return x if isinstance(x, dict) else {}


class GameState:
    """Letzter Spielstand aus CS2 plus selbst mitgezählte Werte pro Runde: CS2 schickt Schaden und Kills nur für die
    laufende Runde, ADR über das Match gibt es also nur über die Runden, die der Tracker mitbekommen hat."""

    def __init__(self, tips=None):
        self.lock = threading.Lock()
        self.tips_for = tips          # Map -> gsi_tips() (None = ohne Datenbank)
        self.tips_cache: dict[str, dict] = {}
        self.match_id = 0
        self.map_name = ""
        self.rounds: dict[int, dict] = {}   # Runde (1-basiert) -> {"dmg", "k", "hs"}
        self.rn = 0                   # laufende Runde (1-basiert), 0 = unbekannt
        self.me_state: dict | None = None   # letzter eigener Stand (tot zeigt CS2 den beobachteten Spieler)
        self.snap: dict | None = None
        self.at = 0.0
        self.packets = 0
        self.planted_at: float | None = None   # Zeitpunkt des Legens (Empfangszeit beim Tracker)
        self.rphase = ""                  # letzte Runden-Phase (freezetime/live/over)
        self.phase_at: float | None = None   # Beginn dieser Phase (None = Beginn nicht gesehen)
        self.freeze_len: float | None = None   # gemessene Länge der Kaufzeit

    def tips(self, name: str) -> dict | None:
        if not self.tips_for or not name:
            return None
        with self.lock:
            hit = self.tips_cache.get(name)
        if hit is None:
            try:
                hit = self.tips_for(name)
            except Exception as e:    # Hinweise sind Beiwerk, das Paket selbst soll nie scheitern
                if os.environ.get("CS2_DEBUG"):
                    traceback.print_exc()
                hit = {"error": str(e)}
            with self.lock:
                self.tips_cache[name] = hit
        return hit

    def forget_tips(self) -> None:
        """Neue Matches ausgewertet: Hinweise beim nächsten Paket neu berechnen."""
        with self.lock:
            self.tips_cache.clear()

    def update(self, d: dict, now: float | None = None) -> tuple[dict, bool]:
        """Paket übernehmen. (Snapshot, neues Match erkannt)."""
        prov, mp, rd, pl = _obj(d.get("provider")), _obj(d.get("map")), _obj(d.get("round")), _obj(d.get("player"))
        me = str(prov.get("steamid") or "")
        mine = bool(pl and me and str(pl.get("steamid") or "") == me)
        new = False
        with self.lock:
            self.packets += 1
            self.at = now or time.time()
            if mp:
                name, r, phase = str(mp.get("name") or ""), _int(mp.get("round")), str(mp.get("phase") or "")
                rphase = str(rd.get("phase") or "")
                # Neues Match: andere Map, Aufwärmen nach gezählten Runden oder der Rundenzähler springt zurück
                if name != self.map_name or (phase == "warmup" and self.rounds) or (self.rn and r + 1 < self.rn):
                    self.match_id += 1
                    self.map_name, self.rounds, self.rn, self.me_state = name, {}, 0, None
                    self.planted_at = None
                    new = True
                if phase != "warmup" and rphase in ("freezetime", "live"):
                    self.rn = r + 1          # in „over“ bleibt die Runde, egal wann CS2 den Zähler erhöht
                # Phasenwechsel für die Rundenuhr: Beginn nur, wenn der Wechsel selbst zu sehen war
                if rphase != self.rphase:
                    if self.rphase == "freezetime" and rphase == "live" and self.phase_at is not None:
                        n = self.at - self.phase_at
                        if 3 <= n <= 60:
                            self.freeze_len = round(n, 1)
                    self.phase_at = self.at if self.rphase else None
                    self.rphase = rphase
                # Bombe: Zeitpunkt selbst merken (ob Spieler den Countdown von CS2 bekommen, ist ungeprüft). Meldet
                # CS2 die Phase „bomb“ mit Restzeit, gilt die: sie stammt aus dem Spiel statt aus dem Empfang
                if rd.get("bomb") == "planted":
                    cd = _obj(d.get("phase_countdowns"))
                    left = _float(cd.get("phase_ends_in")) if cd.get("phase") == "bomb" else None
                    if left is not None and 0 <= left <= BOMB_TIMER_S:
                        self.planted_at = self.at - (BOMB_TIMER_S - left)
                    elif self.planted_at is None:
                        self.planted_at = self.at
                else:
                    self.planted_at = None
                st = _obj(pl.get("state"))
                # Nur in „live“/„over“ mitzählen: zu Beginn der Kaufzeit stehen eventuell noch Werte der letzten Runde
                if mine and st and phase != "warmup" and self.rn and rphase in ("live", "over"):
                    e = self.rounds.setdefault(self.rn, {"dmg": 0, "k": 0, "hs": 0})
                    e["dmg"] = max(e["dmg"], _int(st.get("round_totaldmg")))
                    e["k"] = max(e["k"], _int(st.get("round_kills")))
                    e["hs"] = max(e["hs"], _int(st.get("round_killhs")))
                    # Ungenutzte Granaten: erstes Paket im Rundenende, nur lebend (tot sind sie ohnehin weg)
                    if rphase == "over" and "nade" not in e:
                        e["nade"] = gsi_nades(pl) if _int(st.get("health")) > 0 else None
            if mine:
                self.me_state = self._me(pl)
            snap = self.snap = self._snapshot(prov, mp, rd, pl, mine, _obj(d.get("phase_countdowns")))
        if snap["map"]:
            snap = dict(snap, here=self.tips(snap["map"]["name"]))
        return snap, new

    @staticmethod
    def _me(pl: dict) -> dict:
        st, ms = _obj(pl.get("state")), _obj(pl.get("match_stats"))
        weapons = []
        for _, w in sorted(_obj(pl.get("weapons")).items(), key=lambda kv: _int(kv[0].rsplit("_", 1)[-1])):
            w = _obj(w)
            weapons.append({"name": str(w.get("name") or "").replace("weapon_", ""), "type": str(w.get("type") or ""),
                            "clip": w.get("ammo_clip"), "clip_max": w.get("ammo_clip_max"),
                            "reserve": w.get("ammo_reserve"), "active": w.get("state") == "active"})
        return {
            "name": gsi_name(pl.get("name")), "team": str(pl.get("team") or ""),
            "health": _int(st.get("health")), "armor": _int(st.get("armor")), "helmet": bool(st.get("helmet")),
            "kit": bool(st.get("defusekit")), "money": _int(st.get("money")), "equip": _int(st.get("equip_value")),
            "flashed": _int(st.get("flashed")), "rk": _int(st.get("round_kills")), "rhs": _int(st.get("round_killhs")),
            "rdmg": _int(st.get("round_totaldmg")), "weapons": weapons,
            "stats": {"k": _int(ms.get("kills")), "a": _int(ms.get("assists")), "d": _int(ms.get("deaths")),
                      "mvps": _int(ms.get("mvps")), "score": _int(ms.get("score"))},
        }

    def _enemy(self, mp: dict, rd: dict, wins: dict, ct: dict, tt: dict) -> dict | None:
        """Gegner-Wirtschaft für die laufende Runde, im Rundenende und zur Halbzeit für die nächste."""
        side = (self.me_state or {}).get("team")
        if not mp or side not in ("T", "CT") or mp.get("phase") not in ("live", "intermission"):
            return None
        nxt = rd.get("phase") == "over" or mp.get("phase") == "intermission"
        r = (self.rn if nxt else self.rn - 1) if self.rn else _int(mp.get("round"))
        w = {_int(k): str(v) for k, v in wins.items()}
        win = str(rd.get("win_team") or "")
        if nxt and r not in w and win in ("CT", "T"):
            # Rundenende, CS2 hat round_wins noch nicht ergänzt: Ergebnis aus round.win_team und round.bomb
            bomb = str(rd.get("bomb") or "")
            w[r] = f"{win.lower()}_win_" + ("bomb" if bomb == "exploded" else "defuse" if bomb == "defused" else "elimination")
        enemy_team = tt if side == "CT" else ct
        return enemy_econ(str(mp.get("mode") or ""), r, w, side, _int((ct if side == "CT" else tt).get("score")),
                          _int(enemy_team.get("consecutive_round_losses"), None) if enemy_team else None)

    def _snapshot(self, prov: dict, mp: dict, rd: dict, pl: dict, mine: bool, cd: dict) -> dict:
        # Abgeschlossene Runden: vor der laufenden, die laufende selbst ab Rundenende
        done = [r for r in sorted(self.rounds) if r < self.rn or (r == self.rn and rd.get("phase") == "over")
                or mp.get("phase") == "gameover"]
        dmg, k = sum(self.rounds[r]["dmg"] for r in done), sum(self.rounds[r]["k"] for r in done)
        wins, ct, tt = _obj(mp.get("round_wins")), _obj(mp.get("team_ct")), _obj(mp.get("team_t"))
        nr = [self.rounds[r]["nade"] for r in done if self.rounds[r].get("nade") is not None]
        s = {
            "enemy": self._enemy(mp, rd, wins, ct, tt),
            "match": self.match_id,
            "steamid": str(prov.get("steamid") or ""),
            "map": {"name": str(mp.get("name") or ""), "mode": str(mp.get("mode") or ""), "phase": str(mp.get("phase") or ""),
                    "round": _int(mp.get("round")), "ct": _int(ct.get("score")), "t": _int(tt.get("score")),
                    "ct_loss": _int(ct.get("consecutive_round_losses")), "t_loss": _int(tt.get("consecutive_round_losses")),
                    "wins": [str(wins[r]) for r in sorted(wins, key=_int)]} if mp else None,
            "round": {"n": self.rn, "phase": str(rd.get("phase") or ""), "bomb": str(rd.get("bomb") or ""),
                      # Sekunden seit dem Legen, bezogen auf dieses Paket (die Seite zählt selbst weiter)
                      "planted": round(self.at - self.planted_at, 2) if self.planted_at is not None else None,
                      # Rundenuhr: Sekunden seit Beginn der Phase (wie „planted“), Restzeit von CS2 falls vorhanden
                      "since": round(self.at - self.phase_at, 2) if self.phase_at is not None else None,
                      "left": _float(cd.get("phase_ends_in")) if cd.get("phase") in ("freezetime", "live")
                      and cd.get("phase") == rd.get("phase") else None,
                      "freeze_len": self.freeze_len,
                      "win": str(rd.get("win_team") or "")} if mp else None,
            "countdown": {"phase": str(cd.get("phase") or ""), "s": cd.get("phase_ends_in")} if cd else None,
            "activity": str(pl.get("activity") or ""),
            "me": self.me_state,
            "spec": "" if mine or not pl else gsi_name(pl.get("name")),   # tot: CS2 zeigt den beobachteten Spieler
            "rounds": [[r, self.rounds[r]["dmg"], self.rounds[r]["k"], self.rounds[r]["hs"]] for r in sorted(self.rounds)],
            "adr": round(dmg / len(done), 1) if done else None, "adr_n": len(done),
            "hs": round(sum(self.rounds[r]["hs"] for r in done) / k, 3) if k else None,
            **self._rating(mp, rd, wins),
            # Ungenutzte Granaten: Runden, an deren Ende du gelebt hast, und was dabei noch im Inventar war
            "nades": {"rounds": len(nr),
                      "left": sum(sum(n.values()) for n in nr), "with": sum(1 for n in nr if n),
                      "now": self.rounds[self.rn].get("nade") if rd.get("phase") == "over" and self.rn in self.rounds
                      else None},
        }
        # Fertig gerechnet für Dashboard und App (die App rechnet nichts selbst): Uhr, Bombe, Kauf-Tipp
        s.update(clock=gsi_clock(s), bomb_timer=gsi_bomb(s), buy=buy_tip(s))
        return s

    def _rating(self, mp: dict, rd: dict, wins: dict) -> dict:
        """Rating-Schätzung (hltv_rating() wie bei den Demos): Kills/Tode aus match_stats von CS2 (ganzes Match),
        Mehrfach-Kills aus den mitgezählten Runden; Kills aus nicht mitbekommenen Runden zählen als einzelne.
        Gespielte Runden = beendete, die laufende zählt mit (wie ein Live-Scoreboard)."""
        st = (self.me_state or {}).get("stats")
        if not mp or not st or mp.get("phase") == "warmup":
            return {"rating": None, "rating_n": 0, "rating_full": False}
        rph, fin = str(rd.get("phase") or ""), len(wins)
        if self.rn:
            fin = max(fin, self.rn if rph == "over" or mp.get("phase") == "gameover" else self.rn - 1)
        n = fin + (1 if rph == "live" and mp.get("phase") == "live" else 0)
        if not n:
            return {"rating": None, "rating_n": 0, "rating_full": False}
        mk = Counter(min(e["k"], 5) for r, e in self.rounds.items() if e["k"] and r <= n)
        mk[1] += max(st["k"] - sum(k * c for k, c in mk.items()), 0)
        return {"rating": round(hltv_rating(st["k"], st["d"], n, mk), 2), "rating_n": n,
                "rating_full": all(r in self.rounds for r in range(1, n + 1))}

    def get(self) -> tuple[dict | None, float | None]:
        """(letzter Snapshot, Alter in Sekunden; None = noch kein Paket)."""
        with self.lock:
            snap, at = self.snap, self.at
        if snap and snap["map"]:
            snap = dict(snap, here=self.tips(snap["map"]["name"]))
        return snap, (time.time() - at) if at else None


class Live:
    """Zustand der Live-Ansicht: Hintergrund-Thread (Download, Auswertung), Daten für das Dashboard,
    Push an alle offenen Browser-Tabs (Server-Sent Events)."""

    def __init__(self, cfg: dict, me: str):
        self.cfg, self.me = cfg, me
        self.lock = threading.Lock()
        self.clients: list[queue.Queue] = []
        self.jobs: queue.Queue = queue.Queue()
        self.stop = threading.Event()
        self.version = 0
        self.payload = b"null"
        self.app_summary, self.app_summary_gz, self.app_matches = b"null", b"", {}
        # ETag der Zusammenfassung: Start-Kennung + Datenstand (version beginnt nach jedem Start wieder bei 1)
        self.boot = secrets.token_hex(4)
        self.payload_gz = b""
        self.known: set[str] = set()    # ausgewertete oder übersprungene Demos (aktuelle Datenversion)
        self.failed: set[str] = set()   # mit Fehler abgebrochen -> erst nach Neustart oder geänderter Datei wieder
        self.download = download_subprocess   # austauschbar für Tests
        self.cs2_running = cs2_running
        self.last_dl = time.time()      # main() hat beim Start schon geladen
        self.dl_at: list[float] = []
        self.cs2: bool | None = None
        self.coach_jobs: queue.Queue = queue.Queue()   # (Datei, von Hand angefordert)
        self.coach_wait: list[str] = []                # automatische Berichte, die auf das Schließen von CS2 warten
        self.clip_jobs: queue.Queue = queue.Queue()    # (Datei, Runde 0-basiert oder "reel")
        self.clip_pending: set[tuple] = set()           # angefordert oder in Arbeit (doppelte Klicks ignorieren)
        self.clip_session = ClipSession                 # austauschbar für Tests
        # Clip-Aufnahme läuft (CS2 im Tools-Modus gehört dem Tracker): kein Steam-Abruf, Start/Ende von CS2 zählt nicht
        # als Spielen. Ein laufender Abruf meldet sich bei Steam als CS2 an, dann startet Steam CS2 nicht -> dl_lock.
        self.clip_active = False
        self.dl_lock = threading.Lock()
        self.build_lock = threading.Lock()             # dashboard.html schreiben zwei Threads
        self.title = ""                  # Fenstertitel (nur serve()), zeigt zusätzlich, was gerade läuft
        self.color = False               # farbige Konsolenausgabe
        # Handy-Zugriff: Port, ob der Server im LAN erreichbar ist (0.0.0.0 beim Start oder Zusatz-Server), PIN
        self.port = 0
        self.lan_bound = False
        self.lan_srv: ThreadingHTTPServer | None = None
        self.handler_cls: type | None = None
        self.pair: dict | None = None        # {"pin", "until", "tries"}
        self.lan_seen: dict[str, str] = {}   # Geräte-ID -> zuletzt gesehen (nur im Speicher)
        self.game = GameState(self.gsi_tips)  # Spielstand aus CS2 (Game State Integration)
        self.gsi_note = ""                    # Meldung von gsi_sync() beim Start
        self.update: dict = {}                # letztes Ergebnis von update_info() (mit _-Schlüsseln)
        self.update_state: dict = {}          # Installation: {"state": download|installing|error, "pct", "msg"}
        self.update_wake = threading.Event()  # „Nach Updates suchen“ im Dashboard
        self.fetch_release = fetch_release    # austauschbar für Tests
        self.download_update = download_update
        self.launch_installer = launch_installer
        self.quit = lambda: os._exit(0)       # nach dem Start des Installers: Port und Dateien freigeben
        self.status = {"app": "cs2-tracker", "app_version": APP_VERSION, "api": API_VERSION, "busy": "", "msg": "", "checked": "", "cs2": False,
                       "auto_download": bool(cfg.get("auto_download")), "version": 0,
                       "coach_model": str(cfg.get("coach_model") or ""), "coach": "", "clip": ""}

    # --- Push an die Browser
    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self.lock:
            self.clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)

    def publish(self, event: str, data: dict) -> None:
        with self.lock:
            for q in self.clients:
                q.put((event, data))

    def set_status(self, **kw) -> None:
        with self.lock:
            self.status.update(kw)
            snap = dict(self.status)
        if self.title and ("busy" in kw or "coach" in kw or "clip" in kw):
            doing = snap["busy"] or ("KI-Coach schreibt …" if snap["coach"] else "") or snap.get("clip", "")
            console_title(f"{self.title} · {doing}" if doing else self.title)
        self.publish("status", snap)

    def snapshot(self) -> dict:
        with self.lock:
            return dict(self.status)

    def log(self, msg: str) -> None:
        print(f"{paint(f'[{_stamp()}]', '36', self.color)} {msg}", flush=True)
        self.set_status(msg=msg)

    # --- Handy-Zugriff (LAN)
    def lan_state(self) -> dict:
        """Für den Dialog „Handy verbinden“ am PC (nie an Geräte im LAN)."""
        with self.lock:
            devs = [{"id": d["id"], "name": d["name"], "added": d.get("added", ""), "seen": self.lan_seen.get(d["id"], ""),
                     "client": d.get("client", "browser")}
                    for d in self.cfg.get("lan_devices") or []]
            pin = dict(self.pair) if self.pair and self.pair["until"] > time.time() else None
        ips = lan_ips()
        return {"enabled": bool(self.cfg.get("lan_access")), "reachable": self.lan_bound, "port": self.port,
                "urls": [f"http://{ip}:{self.port}/" for ip in ips], "devices": devs,
                "pin": pin and pin["pin"], "pin_s": pin and int(pin["until"] - time.time()),
                "qr": pin and ips and qr_svg(f"http://{ips[0]}:{self.port}/pair?pin={pin['pin']}"),
                # Adresse als QR-Code, auch ohne PIN: gekoppelte Handys landen direkt im Dashboard, neue auf /pair
                "qr_url": ips and qr_svg(f"http://{ips[0]}:{self.port}/") or None,
                "firewall": sys.platform == "win32"}

    def lan_open(self) -> bool:
        """Server zusätzlich im LAN erreichbar machen (ohne Neustart). False = geht nur nach Neustart."""
        if self.lan_bound:
            return True
        if not self.handler_cls or not self.port:
            return False
        # Windows erlaubt 0.0.0.0 neben 127.0.0.1 auf demselben Port, Linux nicht: dort die LAN-Adressen einzeln
        for host in ["0.0.0.0"] + lan_ips():
            try:
                srv = LiveServer((host, self.port), self.handler_cls)
            except OSError:
                continue
            self.lan_srv, self.lan_bound = srv, True
            threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.5}, name="live-lan", daemon=True).start()
            return True
        return False

    def lan_close(self) -> None:
        srv, self.lan_srv = self.lan_srv, None
        if srv:
            srv.shutdown()
            srv.server_close()
            self.lan_bound = False

    def lan_set(self, on: bool) -> dict:
        self.cfg["lan_access"] = on
        save_config(self.cfg)
        if on:
            ok = self.lan_open()
            live_cmd = "live.bat" if sys.platform == "win32" else "./live.sh"
            self.log("Handy-Zugriff im WLAN an." + ("" if ok else f" Erreichbar erst nach Neustart der Live-Ansicht ({live_cmd})."))
        else:
            self.lan_close()          # lief der Server von Anfang an auf 0.0.0.0, weist LiveHandler das LAN ab
            with self.lock:
                self.pair = None
            self.log("Handy-Zugriff im WLAN aus.")
        return self.lan_state()

    def lan_pair_start(self) -> dict:
        with self.lock:
            self.pair = {"pin": f"{secrets.randbelow(1_000_000):06d}", "until": time.time() + LAN_PIN_S, "tries": 0}
        return self.lan_state()

    def lan_pair(self, pin: str, name: str, client: str = "browser") -> tuple[str | None, str]:
        """PIN gegen ein Token tauschen. (Token, "") oder (None, Fehlermeldung). client: "browser" oder "app"."""
        import hmac
        with self.lock:
            p = self.pair
            if not p or p["until"] <= time.time():
                self.pair = None
                return None, "Keine gültige PIN. Am PC unter „Handy verbinden“ eine neue erzeugen."
            if not hmac.compare_digest(str(pin), p["pin"]):
                p["tries"] += 1
                if p["tries"] >= LAN_PIN_TRIES:
                    self.pair = None
                    return None, "Zu viele Fehlversuche, die PIN ist verbraucht. Am PC eine neue erzeugen."
                return None, "Falsche PIN."
            self.pair = None
            token = secrets.token_urlsafe(32)
            dev = {"id": secrets.token_hex(4), "name": (name or "Gerät").strip()[:40] or "Gerät",
                   "added": datetime.now().isoformat(timespec="minutes"), "hash": lan_hash(token),
                   "client": "app" if client == "app" else "browser"}
            self.cfg["lan_devices"] = list(self.cfg.get("lan_devices") or []) + [dev]
            save_config(self.cfg)
        self.log(f"Gerät gekoppelt: {dev['name']}")
        self.publish("lan", {"paired": dev["name"]})
        return token, ""

    def lan_auth(self, token: str | None) -> dict | None:
        """Gekoppeltes Gerät zum Token (oder None)."""
        import hmac
        if not token:
            return None
        h = lan_hash(token)
        with self.lock:
            for d in self.cfg.get("lan_devices") or []:
                if hmac.compare_digest(h, str(d.get("hash", ""))):
                    self.lan_seen[d["id"]] = datetime.now().isoformat(timespec="minutes")
                    return d
        return None

    def lan_remove(self, dev_id: str) -> dict:
        with self.lock:
            devs = self.cfg.get("lan_devices") or []
            gone = [d["name"] for d in devs if d["id"] == dev_id]
            self.cfg["lan_devices"] = [d for d in devs if d["id"] != dev_id]
            save_config(self.cfg)
        if gone:
            self.log(f"Gerät entfernt: {gone[0]}")
        return self.lan_state()

    # --- Ingame-Daten aus CS2 (GSI)
    def gsi_tips(self, map_name: str) -> dict:
        con = db()
        try:
            return gsi_tips(con, self.me, map_name)
        finally:
            con.close()

    def gsi(self, data: dict) -> None:
        first = not self.game.packets
        snap, new = self.game.update(data)
        if first:
            self.log("CS2 sendet Ingame-Daten.")
        if new and snap["map"] and snap["map"]["name"]:
            self.log(f"Ingame: Match auf {snap['map']['name']} erkannt.")
        self.publish("gsi", {"state": snap, "age": 0})

    # --- Daten
    def refresh(self, con, new: list[dict] | None = None, static: bool = True) -> None:
        """Daten einmal bauen: dashboard.html schreiben (static), /api/data bereitstellen, Browser benachrichtigen."""
        import gzip as _gzip
        payload = dashboard_payload(con, self.me)
        if static:
            with self.build_lock:
                build_dashboard(con, self.me, payload)
        if any(not str(r.get("img", "maps/")).startswith("maps/") for r in payload["radar"].values()):
            payload = dashboard_payload(con, self.me, "maps")   # Bilder liegen nicht neben dashboard.html
        known = known_keys(con, self.me)
        with self.lock:
            self.version += 1
            payload["live_version"] = self.version
            self.payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.payload_gz = _gzip.compress(self.payload, 5)
            # Android-App: fertige Startseite und Matches einzeln (statt der ganzen Daten auf einmal)
            self.app_summary = json.dumps(app_summary(payload), ensure_ascii=False).encode("utf-8")
            self.app_summary_gz = _gzip.compress(self.app_summary, 5)
            self.app_matches = {m["file"]: m for m in payload["matches"]}
            self.known = known
            self.status["version"] = self.version
            version = self.version
        self.game.forget_tips()      # Schwächen auf der Map können sich mit neuen Matches ändern
        self.publish("data", {"version": version, "new": new or []})

    # --- Hintergrund-Thread
    def run(self) -> None:
        con = db()
        try:
            while not self.stop.is_set():
                try:
                    job = self.jobs.get(timeout=LIVE_SCAN_S)
                except queue.Empty:
                    job = None
                if self.stop.is_set():   # während des Wartens beendet: nicht noch einmal Ordner durchsuchen
                    break
                try:
                    self.tick(con, job)
                except Exception as e:   # der Server läuft weiter, egal was schiefgeht
                    self.log(f"Fehler im Hintergrund: {e}")
                    if os.environ.get("CS2_DEBUG"):
                        traceback.print_exc()
                finally:
                    if self.status["busy"]:
                        self.set_status(busy="")
        finally:
            con.close()

    def tick(self, con, job: str | None) -> None:
        now = time.time()
        clip = self.clip_active    # CS2 läuft für eine Clip-Aufnahme: weder Download noch „CS2 geschlossen“
        running = self.cs2 if clip else self.cs2_running()
        if self.cs2 and not running:
            self.dl_at = [now + s for s in LIVE_AFTER_CS2_S]
            while self.coach_wait:
                self.coach_jobs.put((self.coach_wait.pop(0), False))
            if self.cfg.get("auto_download"):
                self.log("CS2 wurde geschlossen, gleich wird bei Steam nach dem Match gefragt.")
        if running != self.cs2:
            self.cs2 = running
            self.set_status(cs2=running)

        if job == "backup":
            self.set_status(busy="Sichere Datenbank und Replays …")
            path = make_backup(con)
            self.log(f"Gesichert: {path.name}")
            return

        auto = bool(self.cfg.get("auto_download"))
        due = auto and (any(t <= now for t in self.dl_at) or now - self.last_dl >= LIVE_DOWNLOAD_S)
        if job == "check" or due:
            if clip:
                if job == "check":
                    self.log("Gerade läuft eine Clip-Aufnahme, bei Steam wird danach gefragt.")
            elif running:
                if job == "check":
                    self.log("CS2 läuft gerade. Steam lässt den Download erst nach dem Schließen zu.")
            else:
                self.dl_at = [t for t in self.dl_at if t > now]
                self.last_dl = now
                self.set_status(busy="Frage bei Steam nach neuen Matches …")
                print(f"[{_stamp()}] ", end="", flush=True)
                with self.dl_lock:
                    self.download()
        self.scan(con, rebuild=job == "rebuild", manual=job in ("check", "rebuild"))

    def scan(self, con, rebuild: bool = False, manual: bool = False) -> None:
        now = time.time()
        ready, keys = [], set()
        for d in collect_demos(self.cfg):
            try:
                st = d.stat()
            except OSError:
                continue
            if now - st.st_mtime >= LIVE_SETTLE_S:   # wird die Datei noch geschrieben, beim nächsten Mal
                ready.append(d)
                keys.add(f"{d.name}|{st.st_size}")
        with self.lock:
            todo = keys - self.known - self.failed
        self.set_status(checked=_stamp())
        if not todo and not rebuild:
            if manual:
                self.log("Keine neuen Demos.")
            return
        try:
            import demoparser2  # noqa: F401
        except ImportError:
            self.log(f"demoparser2 fehlt. Bitte den Tracker über {START_CMD} starten.")
            return
        self.set_status(busy="Werte alle Demos neu aus …" if rebuild else
                        f"Werte {len(todo)} neue Demo{'s' if len(todo) > 1 else ''} aus …")
        print(f"[{_stamp()}] ", end="", flush=True)
        failed = len(self.failed)
        new = analyze_new(con, self.me, ready, rebuild=rebuild, skip=self.failed, quiet=True)
        self.refresh(con, new)
        if self.cfg.get("coach_model") and self.cfg.get("coach_auto", True) and not rebuild:
            for n in new:
                self.coach_jobs.put((n["file"], False))
            if new and overview_due(con, self.me):
                self.coach_jobs.put((OVERVIEW_JOB, False))
        bad = len(self.failed) - failed
        self.log(f"{len(new)} Match{'es' if len(new) != 1 else ''} ausgewertet"
                 + (f", {bad} mit Fehler (siehe Konsole)" if bad else "") + ".")


    # --- KI-Coach (eigener Thread: ein Bericht dauert 10–60 s, die Demo-Suche läuft währenddessen weiter)
    # --- Updates
    def update_public(self) -> dict:
        with self.lock:
            out = {k: v for k, v in self.update.items() if not k.startswith("_")}
            out.update(self.update_state)
        out.setdefault("current", APP_VERSION)
        out.setdefault("kind", install_kind())
        return out

    def update_check(self, manual: bool = False) -> None:
        try:
            info = update_info(self.fetch_release())
        except UpdateError as e:
            if manual:
                with self.lock:
                    self.update_state = {"msg": str(e)}
                self.publish("update", self.update_public())
            return
        with self.lock:
            was = self.update.get("latest")
            self.update, self.update_state = info, {}
        if info["newer"] and was != info["latest"]:
            self.log(f"Neue Version {info['latest']} verfügbar (installiert: {APP_VERSION}). "
                     "Im Dashboard oben auf „Update“ klicken.")
        self.publish("update", self.update_public())

    def update_run(self) -> None:
        """Hintergrund: kurz nach dem Start und dann alle paar Stunden nach einer neuen Version fragen."""
        wait = UPDATE_FIRST_S
        while not self.stop.is_set():
            manual = self.update_wake.wait(wait)
            self.update_wake.clear()
            if self.stop.is_set():
                break
            if manual or self.cfg.get("update_check", True):
                self.update_check(manual)
            wait = UPDATE_CHECK_S

    def update_install(self) -> tuple[bool, str]:
        """Vom Dashboard: Sicherung, Installer laden und prüfen, starten, Tracker beenden (läuft im eigenen Thread)."""
        with self.lock:
            info, state = dict(self.update), self.update_state.get("state")
        if not info.get("can_install"):
            return False, "Diese Installation kann sich nicht selbst aktualisieren."
        if state in ("download", "installing"):
            return False, "Das Update läuft schon."
        if self.status["busy"] or self.clip_active:
            return False, "Gerade läuft noch etwas (Auswertung oder Clip). Bitte danach noch einmal."

        def step(**st):
            with self.lock:
                self.update_state = st
            self.publish("update", self.update_public())

        def work():
            try:
                step(state="download", pct=0, msg="Sichere Datenbank und Replays …")
                con = db()
                try:
                    make_backup(con, "update")
                finally:
                    con.close()
                last = [-1]

                def progress(done, total):
                    pct = int(done * 100 / total) if total else 0
                    if pct != last[0]:
                        last[0] = pct
                        step(state="download", pct=pct, msg=f"Lade Version {info['latest']} …")
                path = self.download_update(info, progress)
                step(state="installing", pct=100, msg="Installiere, der Tracker startet gleich neu …")
                self.log(f"Update auf {info['latest']}: Installer gestartet, der Tracker beendet sich.")
                self.launch_installer(path)
                time.sleep(1.5)     # Antwort und Ereignis noch an den Browser schicken
                self.quit()
            except (UpdateError, OSError, sqlite3.Error) as e:
                step(state="error", msg=f"Update fehlgeschlagen: {e}")
                self.log(f"Update fehlgeschlagen: {e}")

        threading.Thread(target=work, name="live-update", daemon=True).start()
        return True, ""

    def coach_run(self) -> None:
        con = db()
        try:
            while not self.stop.is_set():
                try:
                    file, manual = self.coach_jobs.get(timeout=1)
                except queue.Empty:
                    continue
                if self.cs2_running():
                    if manual:
                        self.publish("coach", {"file": file, "state": "error",
                                               "msg": "CS2 läuft gerade. Der Coach startet erst nach dem Schließen, "
                                                      "damit das Modell dem Spiel keinen Grafikspeicher wegnimmt."})
                    elif file not in self.coach_wait:
                        self.coach_wait.append(file)
                    continue
                self.coach_task(con, file)
        finally:
            con.close()

    def coach_task(self, con, file: str) -> None:
        """Ein Bericht (Match) oder das Gesamtbild (OVERVIEW_JOB): erzeugen, Daten neu, Browser benachrichtigen."""
        what = "Gesamtbild" if file == OVERVIEW_JOB else file
        self.set_status(coach=file)
        self.publish("coach", {"file": file, "state": "running"})
        print(f"[{_stamp()}] KI-Coach: {what} ...", flush=True)
        try:
            rep = (coach_overview(con, self.cfg, self.me) if file == OVERVIEW_JOB
                   else coach_match(con, self.cfg, self.me, file)[1])
            self.refresh(con)
        except Exception as e:        # CoachError = erwartbar (Server aus, Modell fehlt), alles andere auch abfangen
            msg = str(e) if isinstance(e, CoachError) else f"Fehler: {e}"
            if os.environ.get("CS2_DEBUG") and not isinstance(e, CoachError):
                traceback.print_exc()
            self.log(f"KI-Coach: {msg}")
            self.publish("coach", {"file": file, "state": "error", "msg": msg})
        else:
            self.log(f"KI-Coach: {what} fertig ({rep['seconds']} s" + (
                f", {len(rep['unchecked'])} ungeprüfte Zahlen" if rep["unchecked"] else "") + ").")
            self.publish("coach", {"file": file, "state": "done"})
        finally:
            self.set_status(coach="")

    # --- Clips (eigener Thread: CS2 und OBS bleiben offen, solange Aufträge warten)
    def clip_request(self, file: str, kind) -> bool:
        key = (file, kind)
        with self.lock:
            if key in self.clip_pending:
                return False
            self.clip_pending.add(key)
        self.clip_jobs.put(key)
        self.publish("clip", {"file": file, "kind": kind, "state": "queued"})
        return True

    def clip_run(self) -> None:
        con = db()
        try:
            while not self.stop.is_set():
                try:
                    job = self.clip_jobs.get(timeout=1)
                except queue.Empty:
                    continue
                self.clip_active = True
                if self.dl_lock.locked():
                    self.set_status(clip="Clip wartet, bis die Abfrage bei Steam fertig ist …")
                with self.dl_lock:       # laufenden Steam-Abruf abwarten (sonst startet Steam CS2 nicht)
                    pass
                session = self.clip_session()
                try:
                    while job:
                        self.clip_task(con, session, *job)
                        try:
                            job = self.clip_jobs.get_nowait()
                        except queue.Empty:
                            job = None
                finally:
                    if session.cs2_started:
                        self.set_status(clip="Clips fertig, OBS und CS2 werden beendet …")
                    session.close()
                    self.cs2 = self.cs2_running()   # das Tools-CS2 war kein Spielen: Zustand still übernehmen
                    if not self.cs2:                # Coach-Berichte, die auf das Schließen von CS2 gewartet haben
                        while self.coach_wait:
                            self.coach_jobs.put((self.coach_wait.pop(0), False))
                    self.clip_active = False
                    self.set_status(clip="", cs2=bool(self.cs2))
        finally:
            con.close()

    def clip_task(self, con, session, file: str, kind) -> None:
        what = clip_label(kind)
        say = lambda s: self.set_status(clip=f"Clip {what}: {s}")
        self.publish("clip", {"file": file, "kind": kind, "state": "running"})
        t0 = time.time()
        try:
            row = con.execute("SELECT data FROM matches WHERE file=? AND steamid=?", (file, self.me)).fetchone()
            if not row:
                raise ClipError("Match nicht gefunden.")
            m = json.loads(row[0])
            out = session.record(m, kind, self.me, say, self.cfg)
            self.refresh(con)
        except Exception as e:
            msg = str(e) if isinstance(e, ClipError) else f"Fehler: {e}"
            if os.environ.get("CS2_DEBUG") and not isinstance(e, ClipError):
                traceback.print_exc()
            self.log(f"Clip ({what}): {msg}")
            self.publish("clip", {"file": file, "kind": kind, "state": "error", "msg": msg})
            if isinstance(e, (ClipError, OSError)):   # Verbindung kaputt -> beim nächsten Auftrag neu aufbauen
                session.close()
        else:
            self.log(f"Clip ({what}) fertig: {out.name} ({out.stat().st_size // 1_000_000} MB, {time.time() - t0:.0f} s).")
            self.publish("clip", {"file": file, "kind": kind, "state": "done"})
        finally:
            with self.lock:
                self.clip_pending.discard((file, kind))

    def goals_changed(self) -> None:
        """Ziel angelegt/gelöscht (aus einem HTTP-Thread): Daten neu und an alle Browser."""
        con = db()
        try:
            self.refresh(con)
        finally:
            con.close()


class LiveHandler(BaseHTTPRequestHandler):
    live: Live      # wird in serve() über eine Unterklasse gesetzt
    server_version = "cs2-tracker"

    def log_message(self, fmt, *args) -> None:
        if os.environ.get("CS2_DEBUG"):
            super().log_message(fmt, *args)

    def _host_ok(self) -> bool:
        """Nur Aufrufe an 127.0.0.1/localhost (schützt gegen DNS-Rebinding fremder Webseiten)."""
        port = self.server.server_address[1]
        return (self.headers.get("Host") or "").lower() in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _who(self) -> str:
        """"local" (dieser PC, darf alles), "lan" (anderes Gerät, nur bei lan_access) oder "" (abweisen)."""
        ip = self.client_address[0]
        if ip in ("127.0.0.1", "::1") or ip.startswith("::ffff:127."):
            return "local" if self._host_ok() else ""
        if self.live.cfg.get("lan_access") and lan_host_ok(self.headers.get("Host"), self.server.server_address[1]):
            return "lan"
        return ""

    def _token(self) -> str | None:
        """Token des Geräts: von der App als „Authorization: Bearer …“, vom Browser als Cookie."""
        from http.cookies import CookieError, SimpleCookie
        auth = (self.headers.get("Authorization") or "").strip()
        if auth[:7].lower() == "bearer ":
            return auth[7:].strip() or None
        try:
            c = SimpleCookie(self.headers.get("Cookie") or "")
        except CookieError:
            return None
        return c[LAN_COOKIE].value if LAN_COOKIE in c else None

    def _device(self) -> dict | None:
        return self.live.lan_auth(self._token())

    def _pair_page(self) -> None:
        name = lan_device_name(self.headers.get("User-Agent") or "")
        self._send(200, PAIR_PAGE.replace('/*__NAME__*/""', _js(name)).encode("utf-8"), "text/html; charset=utf-8")

    def _send(self, code: int, body: bytes, ctype: str = "text/plain; charset=utf-8", extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        who = self._who()
        if not who:
            return self._send(403, b"Nur lokal erreichbar")
        path = urllib.parse.urlsplit(self.path).path
        if who == "lan":
            if path == "/pair":
                return self._pair_page()
            if self._device() is None:      # nicht (mehr) gekoppelt
                if path in ("/", "/index.html"):
                    return self._send(302, b"", extra={"Location": "/pair"})
                return self._send(401, b"Nicht gekoppelt")
            if path in ("/api/lan", "/api/clip-check"):
                return self._send(403, b"Nur am PC")
        elif path == "/api/lan":
            return self._json(self.live.lan_state())
        elif path == "/pair":
            return self._send(302, b"", extra={"Location": "/"})
        if path in ("/", "/index.html"):
            page = render_page(None, live=True, remote=who == "lan")
            # Gerät im LAN: Cookie bei jedem Öffnen erneuern (läuft so nie ab, alte Strict-Cookies werden zu Lax)
            extra = {"Set-Cookie": lan_cookie(self._token())} if who == "lan" else None
            return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8", extra)
        if path == "/api/data":
            with self.live.lock:
                raw, gz = self.live.payload, self.live.payload_gz
            if gz and "gzip" in (self.headers.get("Accept-Encoding") or ""):
                return self._send(200, gz, "application/json; charset=utf-8", {"Content-Encoding": "gzip"})
            return self._send(200, raw, "application/json; charset=utf-8")
        if path == "/api/status":
            return self._json(self.live.snapshot())
        if path.startswith("/api/v1/"):
            return self._app_api(path[8:])
        if path == "/api/update":
            if who != "local":
                return self._send(403, b"Nur am PC")
            return self._json(self.live.update_public())
        if path == "/ingame":
            return self._send(302, b"", extra={"Location": "/#ingame"})
        if path == GSI_PATH:
            snap, age = self.live.game.get()
            out = {"state": snap, "age": age, "stale_s": GSI_STALE_S}   # stale_s: ab wann die App „CS2 zu“ zeigt
            if who == "local":       # Pfade auf dem PC gehen das Handy nichts an
                out["setup"] = gsi_setup_state(self.live.cfg, self.live.port)
            return self._json(out)
        if path == "/api/clip-check":
            items = clip_requirements()
            return self._json({"ok": all(i["ok"] for i in items), "items": items, "backend": clip_backend()})
        if path == "/api/events":
            return self._events()
        m = LIVE_FILE.fullmatch(path)
        if m:
            f = (REPLAY_DIR if m.group(1) == "replays" else RADAR_DIR) / m.group(2)
            if f.is_file():
                return self._send(200, f.read_bytes(), LIVE_TYPES[m.group(3)])
        if path.startswith("/clips/") and CLIP_FILE.fullmatch(path[7:]):
            return self._video(CLIP_DIR / path[7:])
        self._send(404, b"Nicht gefunden")

    def _app_api(self, name: str) -> None:
        """Schnittstelle für die Android-App (Version API_VERSION, nur lesend). Zugriff wie /api/data."""
        if name == "summary":
            with self.live.lock:
                raw, gz = self.live.app_summary, self.live.app_summary_gz
                etag = f'"{self.live.boot}-{self.live.version}"'
            # Hintergrundabfrage der App: unverändert → 304 ohne Inhalt (spart Akku und Datenvolumen)
            if etag in [t.strip() for t in (self.headers.get("If-None-Match") or "").split(",")]:
                return self._send(304, b"", "application/json; charset=utf-8", {"ETag": etag})
            if gz and "gzip" in (self.headers.get("Accept-Encoding") or ""):
                return self._send(200, gz, "application/json; charset=utf-8", {"Content-Encoding": "gzip", "ETag": etag})
            return self._send(200, raw, "application/json; charset=utf-8", {"ETag": etag})
        if name == "match":
            file = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("file", [""])[0]
            with self.live.lock:
                m = self.live.app_matches.get(file)
            if m is None:
                return self._json({"ok": False, "msg": "Match nicht gefunden"}, 404)
            return self._json(m)
        self._send(404, b"Nicht gefunden")

    def _video(self, f: Path) -> None:
        """Clip mit Range-Anfragen (zum Spulen im Video-Player), in Stücken statt komplett in den Speicher."""
        try:
            size = f.stat().st_size
        except OSError:
            return self._send(404, b"Nicht gefunden")
        start, end, code = 0, size - 1, 200
        rng = re.fullmatch(r"bytes=(\d*)-(\d*)", (self.headers.get("Range") or "").strip())
        if rng and (rng.group(1) or rng.group(2)):
            if rng.group(1):
                start = int(rng.group(1))
                end = min(int(rng.group(2)), size - 1) if rng.group(2) else size - 1
            else:
                start = max(0, size - int(rng.group(2)))
            if start > end or start >= size:
                return self._send(416, b"", extra={"Content-Range": f"bytes */{size}"})
            # Höchstens CLIP_CHUNK pro Antwort: Firefox pausiert Video-Downloads, sobald genug gepuffert ist (Vorschau
            # mit preload=metadata gleich nach dem Anfang), und hält die Verbindung dabei offen. Mit „bytes=0-“ = ganze
            # Datei blieb so jede Kachel an einer Verbindung hängen; bei 6 pro Server (alle Tabs zusammen, dazu die
            # SSE-Verbindungen) luden Clips dann gar nicht mehr. Kurze Antwort = Verbindung zu, Player fragt weiter.
            end = min(end, start + CLIP_CHUNK - 1)
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with f.open("rb") as fh:
                fh.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = fh.read(min(left, 1 << 20))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except OSError:      # Browser bricht beim Spulen Anfragen ab
            pass

    do_HEAD = do_GET

    def do_POST(self) -> None:
        if urllib.parse.urlsplit(self.path).path == GSI_PATH:
            return self._gsi()
        who = self._who()
        if not who or self.headers.get(LIVE_HEADER) != "1":
            return self._send(403, b"Nicht erlaubt")
        path = urllib.parse.urlsplit(self.path).path
        if who == "lan" and path != "/api/pair":
            return self._send(403, b"Am Handy nur lesend")
        if path in ("/api/check", "/api/backup", "/api/rebuild"):
            self.live.jobs.put(path.rsplit("/", 1)[1])
            return self._json({"ok": True})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) if 0 < n <= 4096 else b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, OSError):
            return self._json({"ok": False}, 400)
        if path == "/api/pair":
            if who != "lan":
                return self._json({"ok": False, "msg": "Am PC ist keine Kopplung nötig."}, 400)
            app = body.get("client") == "app"
            token, msg = self.live.lan_pair(str(body.get("pin") or ""), str(body.get("name") or ""),
                                            "app" if app else "browser")
            if not token:
                return self._json({"ok": False, "msg": msg}, 403)
            # Die App braucht das Token selbst (Kopfzeile Authorization); der Browser bekommt es nur als HttpOnly-Cookie.
            # Das Cookie geht auch an die App: damit läuft das eingebettete Dashboard (WebView) ohne zweite Kopplung.
            body_ok = json.dumps({"ok": True, "token": token, "api": API_VERSION} if app else {"ok": True}).encode("utf-8")
            return self._send(200, body_ok, "application/json; charset=utf-8", {"Set-Cookie": lan_cookie(token)})
        if path == "/api/update":
            if body.get("check"):
                self.live.update_wake.set()
                return self._json({"ok": True})
            if body.get("install"):
                ok, msg = self.live.update_install()
                return self._json({"ok": ok, "msg": msg}, 200 if ok else 409)
            return self._json({"ok": False}, 400)
        if path == "/api/lan":
            if isinstance(body.get("enabled"), bool):
                return self._json(self.live.lan_set(body["enabled"]))
            if body.get("pair"):
                return self._json(self.live.lan_pair_start())
            if isinstance(body.get("remove"), str):
                return self._json(self.live.lan_remove(body["remove"]))
            return self._json({"ok": False}, 400)
        if path == "/api/goal":
            con = db()
            try:
                if "delete" in body:
                    delete_goal(con, self.live.me, int(body["delete"]))
                else:
                    add_goal(con, self.live.me, str(body.get("metric")), float(body.get("target")),
                             int(body.get("matches") or GOAL_MATCHES), "coach" if body.get("coach") else "manuell")
            except (TypeError, ValueError) as e:
                return self._json({"ok": False, "msg": str(e)}, 400)
            finally:
                con.close()
            self.live.goals_changed()
            return self._json({"ok": True})
        if path == "/api/overview":
            if not self.live.cfg.get("coach_model"):
                return self._json({"ok": False, "msg": "Kein Modell eingestellt (config.json: coach_model)"}, 400)
            self.live.coach_jobs.put((OVERVIEW_JOB, True))
            return self._json({"ok": True})
        if path == "/api/coach":
            file = body.get("file")
            if not self.live.cfg.get("coach_model"):
                return self._json({"ok": False, "msg": "Kein Modell eingestellt (config.json: coach_model)"}, 400)
            if not isinstance(file, str) or not 0 < len(file) <= 300:
                return self._json({"ok": False}, 400)
            self.live.coach_jobs.put((file, True))
            return self._json({"ok": True})
        if path == "/api/clip":
            file, kind = body.get("file"), body.get("kind")
            if not isinstance(file, str) or not 0 < len(file) <= 300 or not clip_kind_ok(kind):
                return self._json({"ok": False}, 400)
            items = clip_requirements()     # fehlt etwas: nichts starten, Dashboard zeigt das Einrichtungsfenster
            if not all(i["ok"] for i in items):
                return self._json({"ok": False, "setup": items, "backend": clip_backend()}, 409)
            return self._json({"ok": True, "queued": self.live.clip_request(file, kind), "backend": clip_backend()})
        if path == "/api/gsi-setup":
            st, msg = gsi_install(self.live.cfg, self.live.port)
            self.live.log(msg)
            return self._json({"ok": st["ok"], "msg": msg, "setup": st})
        if path == "/api/config":
            if isinstance(body.get("auto_download"), bool):
                cfg = self.live.cfg
                cfg["auto_download"] = body["auto_download"]
                save_config(cfg)
                self.live.log(f"Automatischer Download {'an' if cfg['auto_download'] else 'aus'}.")
                self.live.set_status(auto_download=cfg["auto_download"])
            return self._json({"ok": True})
        self._send(404, b"Nicht gefunden")

    def _gsi(self) -> None:
        """Paket von CS2. CS2 schickt weder die Kopfzeile X-CS2-Tracker noch Cookies, darum hier eine Ausnahme von den
        POST-Regeln: nur Absender dieser PC, dazu das Token aus der GSI-Datei (zufällig, steht nur in config.json und
        in der cfg-Datei). Die Host-Zeile wird nicht geprüft: eine fremde Webseite (auch per DNS-Rebinding) kennt das
        Token nicht, und welchen Host CS2 schickt, legt Valve fest."""
        import hmac
        ip = self.client_address[0]
        if not (ip in ("127.0.0.1", "::1") or ip.startswith("::ffff:127.")):
            return self._send(403, b"Nur vom PC selbst")
        n = _int(self.headers.get("Content-Length"), -1)
        if n > GSI_MAX_BYTES:
            return self._send(413, b"Zu gross")
        try:
            body = json.loads(self.rfile.read(n)) if n > 0 else None
        except (ValueError, OSError):
            body = None
        if not isinstance(body, dict):
            return self._send(400, b"Kein JSON")
        token, got = str(self.live.cfg.get("gsi_token") or ""), _obj(body.get("auth")).get("token")
        if not token or not isinstance(got, str) or not hmac.compare_digest(got.encode("utf-8"), token.encode("utf-8")):
            return self._send(403, b"Falsches Token")
        self.live.gsi(body)
        self._send(200, b"")

    def _sse(self, event: str, data: dict) -> None:
        self.wfile.write(f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8"))
        self.wfile.flush()

    def _events(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        q = self.live.subscribe()
        lan = self._who() == "lan"
        try:
            self._sse("status", self.live.snapshot())
            while not self.live.stop.is_set():
                # Gerät entfernt oder Handy-Zugriff ausgeschaltet: offene Verbindung beenden
                if lan and (not self.live.cfg.get("lan_access") or self._device() is None):
                    break
                try:
                    event, data = q.get(timeout=LIVE_PING_S)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                self._sse(event, data)
        except OSError:      # Tab geschlossen (BrokenPipe, ConnectionReset/Aborted unter Windows)
            pass
        finally:
            self.live.unsubscribe(q)


class LiveServer(ThreadingHTTPServer):
    daemon_threads = True
    # Unter Windows erlaubt SO_REUSEADDR einen zweiten Server auf demselben Port -> dort aus
    allow_reuse_address = sys.platform != "win32"


def live_running(port: int) -> bool:
    """Läuft auf dem Port schon eine Live-Ansicht des Trackers?"""
    import urllib.request
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # nie über einen Proxy
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/status", timeout=2) as r:
            return json.loads(r.read()).get("app") == "cs2-tracker"
    except (OSError, ValueError):
        return False


def start_live(con, cfg: dict, me: str, port: int | None = None) -> tuple[LiveServer | None, Live, int]:
    """Baut die Daten, öffnet den Port und startet den Hintergrund-Thread. Server None = läuft schon (Port)."""
    live = Live(cfg, me)
    live.refresh(con)
    base = int(port if port is not None else cfg.get("live_port") or LIVE_PORT)
    handler = live.handler_cls = type("Handler", (LiveHandler,), {"live": live})
    # Handy-Zugriff an: gleich auf allen Adressen (LiveHandler lässt das LAN nur mit lan_access und Token herein)
    host = "0.0.0.0" if cfg.get("lan_access") else "127.0.0.1"
    for p in ([base] if base == 0 else range(base, base + LIVE_PORTS)):
        try:
            srv = LiveServer((host, p), handler)
        except OSError:
            if live_running(p):
                return None, live, p
            continue
        live.port, live.lan_bound = srv.server_address[1], host == "0.0.0.0"
        live.gsi_note = gsi_sync(cfg, live.port)   # Ingame-Daten: eingerichtete Datei zeigt sonst auf den alten Port
        threading.Thread(target=live.run, name="live-worker", daemon=True).start()
        threading.Thread(target=live.coach_run, name="live-coach", daemon=True).start()
        threading.Thread(target=live.clip_run, name="live-clip", daemon=True).start()
        threading.Thread(target=live.update_run, name="live-update-check", daemon=True).start()
        return srv, live, srv.server_address[1]
    raise OSError(f"Kein freier Port zwischen {base} und {base + LIVE_PORTS - 1}")


def serve(con, cfg: dict, me: str, open_browser: bool = True) -> None:
    try:
        srv, live, port = start_live(con, cfg, me)
    except OSError as e:
        sys.exit(f"Live-Ansicht nicht möglich: {e}. Anderen Port in config.json unter live_port eintragen.")
    url = f"http://127.0.0.1:{port}/"
    if srv is None:
        print(f"\nDie Live-Ansicht läuft schon: {url}")
        if open_browser:
            webbrowser.open(url)
        return
    live.color = c = console_color()
    live.title = f"CS2-Tracker LIVE-SERVER · 127.0.0.1:{port}"
    console_title(live.title)
    dl = "an" if cfg.get("auto_download") else "aus (im Dashboard einschaltbar)"
    print("\n" + paint(f"  CS2-TRACKER LIVE-SERVER  ·  {url}  ", "1;97;42", c) + "\n"
          f"  Neue Demos werden alle {LIVE_SCAN_S} s gesucht und sofort ausgewertet.\n"
          f"  Download von Steam: {dl}. Steam lässt ihn nur bei geschlossenem CS2 zu.\n"
          f"  {paint('Dieses Fenster offen lassen.', '1;32', c)} Beenden mit Strg+C.\n")
    if cfg.get("lan_access"):
        ips = lan_ips()
        print(f"  Handy-Zugriff im WLAN an: {', '.join(f'http://{ip}:{port}/' for ip in ips) or 'keine Netzwerkadresse gefunden'}\n"
              f"  Koppeln im Dashboard über „Handy“."
              + (" Fragt Windows nach der Firewall: nur „Private Netzwerke“ erlauben." if sys.platform == "win32" else "")
              + "\n")
    if live.gsi_note:
        print(f"  {live.gsi_note}\n")
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\n" + paint("Live-Ansicht beendet.", "1;31", c))
    finally:
        live.title = ""
        console_title("CS2-Tracker · Live-Server beendet")
        live.stop.set()
        live.lan_close()
        srv.server_close()


# --------------------------------------------------------------------------- main
def guess_steamid(demos: list[Path]) -> str:
    """Der Spieler, der in den meisten Demos vorkommt, bist vermutlich du."""
    from demoparser2 import DemoParser

    seen, names = Counter(), {}
    for path in demos[-10:]:
        real, tmp = open_demo(path)
        try:
            players = detect_players(DemoParser(str(real)))
            seen.update(players.keys())
            names.update(players)
        except Exception:
            pass
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)
    if not seen:
        return ""
    # Wer in allen Demos vorkommt, ist ein Kandidat. Bei mehreren Kandidaten wird gefragt.
    ranked = seen.most_common(10)
    top = ranked[0][1]
    if sum(1 for _, n in ranked if n == top) == 1 and top >= 5:
        s = ranked[0][0]
        print(f"\n  Erkannt: {names.get(s, s)} ({s})")
        return s
    print("\n  Wer von diesen Spielern bist du?")
    for i, (s, n) in enumerate(ranked, 1):
        print(f"    {i:>2}) {names.get(s, '?'):<24} {s}   in {n} Demos")
    while True:
        try:
            choice = input("  Nummer eingeben (oder direkt deine SteamID64): ").strip()
        except EOFError:
            return ""
        if choice.isdigit() and 1 <= int(choice) <= len(ranked):
            return ranked[int(choice) - 1][0]
        if choice.isdigit() and len(choice) == 17:
            return choice
        print("  Ungültige Eingabe.")


def main() -> None:
    ap = argparse.ArgumentParser(description="CS2 Match Tracker")
    ap.add_argument("--rebuild", action="store_true", help="alle Demos neu einlesen")
    ap.add_argument("--only-dashboard", action="store_true", help="nur Dashboard neu bauen")
    ap.add_argument("--reset", action="store_true",
                    help="Datenbank komplett leeren und alle vorhandenen Demos neu einlesen")
    ap.add_argument("--choose-player", action="store_true", help="Spieler (SteamID) neu auswählen")
    ap.add_argument("--no-open", action="store_true", help="Dashboard nicht im Browser öffnen")
    ap.add_argument("--no-download", action="store_true", help="diesmal keine neuen Matches von Steam laden")
    ap.add_argument("--backup", action="store_true", help="Datenbank und Replays nach backups/ sichern")
    ap.add_argument("--restore", nargs="?", const="", metavar="ZIP",
                    help="Sicherung zurückspielen (ohne Angabe: Auswahl aus backups/)")
    ap.add_argument("--serve", action="store_true",
                    help="danach als Live-Ansicht weiterlaufen: neue Demos automatisch laden und auswerten")
    ap.add_argument("--download-only", action="store_true", help=argparse.SUPPRESS)   # vom Live-Server genutzt
    ap.add_argument("--coach-overview", action="store_true",
                    help="KI-Coach: Gesamtbild über die letzten Matches erzeugen und ausgeben")
    ap.add_argument("--coach", nargs="?", const="", metavar="DEMO",
                    help="KI-Coach: Bericht zum neuesten Match (oder zur angegebenen Demo-Datei) erzeugen und ausgeben")
    ap.add_argument("--data-dir", action="store_true", help="Datenordner anzeigen und öffnen")
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {APP_VERSION}")
    ap.add_argument("--selftest", action="store_true", help=argparse.SUPPRESS)   # Prüfung des verpackten Programms
    argv = sys.argv[1:]
    if FROZEN and not argv:
        argv = ["--serve"]   # Doppelklick auf das Programm: Live-Ansicht, läuft bis zum Schließen des Fensters
    args = ap.parse_args(argv)
    if args.selftest:
        sys.exit(self_test())
    migrate_legacy_data()
    if args.data_dir:
        print(f"Datenordner: {DATA_DIR}")
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        open_folder(DATA_DIR)
        return
    if args.serve:
        console_title("CS2-Tracker LIVE-SERVER · startet …")

    cfg = load_config()
    if args.download_only:
        # Eigener Prozess: die Steam-Sitzung als CS2 endet sicher mit dem Prozess (Live-Server bleibt sauber)
        download_new_matches(cfg)
        return
    con = db()

    if args.coach_overview:
        me = str(cfg.get("steamid64") or "").strip()
        print(f"KI-Coach (Gesamtbild) mit {cfg.get('coach_model') or '?'} ...")
        try:
            rep = coach_overview(con, cfg, me)
        except CoachError as e:
            sys.exit(f"KI-Coach: {e}")
        if os.environ.get("CS2_DEBUG"):
            print("\n--- Fakten ---\n" + rep["facts"] + "\n")
        print(f"\nGesamtbild über {rep['matches']} Matches · {rep['model']}, {rep['seconds']} s\n\n{rep['text']}")
        if rep["unchecked"]:
            print(f"\n! Diese Zahlen stehen nicht in den Daten: {', '.join(rep['unchecked'])}")
        build_dashboard(con, me)
        return
    if args.coach is not None:
        me = str(cfg.get("steamid64") or "").strip()
        print(f"KI-Coach mit {cfg.get('coach_model') or '?'} über {cfg.get('coach_url') or COACH_URL} ...")
        try:
            m, rep = coach_match(con, cfg, me, args.coach or None)
        except CoachError as e:
            sys.exit(f"KI-Coach: {e}")
        if os.environ.get("CS2_DEBUG"):
            print("\n--- Fakten ---\n" + rep["facts"] + "\n")
        print(f"\n{m['map']} {m['rounds_won']}:{m['rounds_lost']} · {m['date'].replace('T', ' ')} · "
              f"{rep['model']}, {rep['seconds']} s\n\n{rep['text']}")
        if rep["unchecked"]:
            print(f"\n! Diese Zahlen stehen nicht in den Daten: {', '.join(rep['unchecked'])}")
        build_dashboard(con, me)
        return

    if args.backup:
        path = make_backup(con)
        n = backup_info(path).get("matches", 0)
        print(f"Gesichert: {n} Matches in {path}")
        return
    if args.restore is not None:
        if choose_and_restore(con, args.restore):
            me = str(cfg.get("steamid64") or "").strip()
            out = build_dashboard(con, me)
            print(f"Dashboard: {out}")
            if cfg.get("open_dashboard", True) and not args.no_open:
                webbrowser.open(out.as_uri())
        return

    if not args.only_dashboard:
        try:
            import demoparser2  # noqa: F401
        except ImportError:
            sys.exit(f"demoparser2 fehlt. Bitte den Tracker über {START_CMD} starten.")

        if not args.no_download and want_download(cfg):
            startup_download(cfg, args.serve)
        demos = collect_demos(cfg)
        print(f"{len(demos)} Demo-Dateien gefunden.")
        if not demos:
            print("Tipp: In CS2 unter 'Deine Matches' Demos herunterladen oder in config.json "
                  "unter demo_folders weitere Ordner eintragen.")

        me = "" if args.choose_player else str(cfg.get("steamid64") or "").strip()
        if not me and demos:
            me = guess_steamid(demos)
            if me:
                cfg["steamid64"] = me
                save_config(cfg)
                print(f"  -> Gespeichert in config.json. Ändern mit:  {START_CMD} --choose-player\n")
        if not me:
            sys.exit("Keine SteamID64 gesetzt. Bitte in config.json eintragen.")

        if args.reset and not reset_database(con, demos):
            return
        analyze_new(con, me, demos, rebuild=args.rebuild)
    else:
        me = str(cfg.get("steamid64") or "").strip()

    out = build_dashboard(con, me)
    print(f"\nDashboard: {out}")
    show = cfg.get("open_dashboard", True) and not args.no_open
    if args.serve:
        if not me:
            sys.exit("Keine SteamID64 gesetzt. Bitte einmal ohne --serve starten oder in config.json eintragen.")
        serve(con, cfg, me, open_browser=show)
    elif show:
        webbrowser.open(out.as_uri())


def run() -> None:
    """Einstieg mit Fehlerausgabe: Bei einem Doppelklick unter Windows bleibt das Fenster offen, bis Enter kommt
    (wie das pause in start.bat), damit Meldungen lesbar bleiben."""
    code = 0
    try:
        main()
    except KeyboardInterrupt:
        code = 130
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        if e.code is not None and not isinstance(e.code, int):
            print(e.code, file=sys.stderr)
    except Exception:   # noqa: BLE001 – unerwarteter Fehler: anzeigen statt Fenster schließen
        traceback.print_exc()
        code = 1
    if FROZEN and own_console() and code != 130:
        try:
            input("\nEnter drücken zum Schließen …")
        except (EOFError, KeyboardInterrupt):
            pass
    sys.exit(code)


if __name__ == "__main__":
    run()
