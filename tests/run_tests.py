"""
Regressionstest mit der Attrappe
--------------------------------
Erzeugt simulierte Demos, lässt den kompletten Tracker darüber laufen und prüft die Ergebnisse gegen
die Rohdaten und gegen Summen, die immer aufgehen müssen (z. B. Duelle = Kills + Tode, Kaufarten = alle Runden).
Der echte Datenordner (config.json, cs2stats.db, dashboard.html, replays/) wird nicht angefasst.

Aufruf:  test.bat (Windows) / ./test.sh (Linux)   oder   python tests/run_tests.py [Anzahl Demos, Standard 8]
"""
from __future__ import annotations

import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
from contextlib import redirect_stdout
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
sys.path.insert(0, str(TESTS))      # Attrappe statt echtem demoparser2
sys.path.insert(0, str(ROOT))
# Eigener Datenordner, damit beim Import nie der echte (%LOCALAPPDATA%\CS2-Tracker bzw. ~/.local/share) gemeint ist
DATA_TMP = Path(tempfile.mkdtemp(prefix="cs2-test-data-")).resolve()   # Windows: Kurznamen (RUNNER~1) auflösen
os.environ["CS2_DATA_DIR"] = str(DATA_TMP)
import cs2tracker as t  # noqa: E402


def _no_github():
    raise t.UpdateError("Test: kein Zugriff auf GitHub")


t.fetch_release = _no_github   # die Live-Ansicht fragt sonst im Test echt bei GitHub nach

ME = "76561198000000001"
COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 8
failures: list[str] = []
checks = 0


def check(cond: bool, msg: str) -> None:
    global checks
    checks += 1
    if not cond:
        failures.append(msg)


def unit_tests() -> None:
    import importlib.util
    if importlib.util.find_spec("polars") and importlib.util.find_spec("pyarrow"):   # kommen mit dem echten demoparser2
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = t.self_test()   # wie das verpackte Programm im CI: Abhängigkeiten, Arrow -> pandas, Vorlage
        check(rc == 0 and "in Ordnung" in buf.getvalue(), "Selbsttest:\n" + buf.getvalue())
    else:
        print("Hinweis: polars/pyarrow fehlen (echter demoparser2 nicht installiert), Selbsttest übersprungen")
    check(re.fullmatch(r"\d+\.\d+\.\d+", t.APP_VERSION) is not None, f"APP_VERSION {t.APP_VERSION}")
    ver = subprocess.run([sys.executable, str(ROOT / "packaging" / "version.py")], capture_output=True, text=True)
    check(ver.stdout.strip() == t.APP_VERSION, f"packaging/version.py: {ver.stdout!r} {ver.stderr!r}")
    check(t.sid("76561198000000001.0") == "76561198000000001" and t.sid(76561198000000001) == "76561198000000001",
          "sid() vereinheitlicht SteamIDs nicht")
    check(t.sid(float("nan")) == "", "sid(NaN) sollte leer sein")
    # Deagle-Headshots: jeder zählt, Körpertreffer und andere Pistolen nicht
    dk = lambda r, tick, w, hs: {"_r": r, "_att": "me", "_vic": "e", "tick": tick, "weapon": w, "headshot": hs}
    hl = t.find_highlights([dk(0, 100, "deagle", True), dk(0, 300, "deagle", True), dk(1, 500, "deagle", False),
                            dk(2, 700, "usp_silencer", True), dk(3, 900, "revolver", True)],
                           "me", 4, [False] * 4, [None] * 4, lambda p, r: "T" if p == "me" else "CT")
    got = {h["r"]: (h["title"], h["score"]) for h in hl}
    check(got == {0: ("2× Deagle-Headshot", 40), 3: ("R8-Headshot", 20)}, f"find_highlights(): Deagle-Headshots {got}")
    line = [(i * 10.0, 0.0) for i in range(10)] + [(90.0, i * 10.0) for i in range(1, 6)]
    check(t.simplify_path(line, 4) == [0, 9, 14] and t.simplify_path([(0, 0), (0, 0)], 4) == [0, 1],
          f"simplify_path(): {t.simplify_path(line, 4)}")
    # entityids werden in echten Demos über Runden wiederverwendet -> Lücke in den Ticks = neuer Wurf
    rows = [{"_ent": 7, "_k": "he", "_t": tk} for tk in (100, 101, 102, 900, 901)] + [{"_ent": 7, "_k": "smoke", "_t": 101}]
    segs = t.nade_segments(rows)
    check(sorted([len(s) for s in segs]) == [1, 2, 3], f"nade_segments(): {[len(s) for s in segs]}")
    check(t.norm_team("CT") == 3 and t.norm_team("T") == 2 and t.norm_team(3) == 3, "norm_team()")
    check(t.weapon_group("Butterfly Knife") == "Messer" and t.weapon_group("knife_t") == "Messer", "weapon_group: Messer")
    check(t.weapon_group("Flashbang") == "Granate/C4" and t.weapon_group("C4 Explosive") == "Granate/C4", "weapon_group: Granaten")
    check(t.weapon_group("AK-47") == "AK-47" and t.weapon_group(float("nan")) is None, "weapon_group: Waffe/NaN")
    check([t.buy_kind(v, False) for v in (500, 1999, 2000, 3999, 4000)] == ["eco", "eco", "half", "half", "full"], "buy_kind()-Schwellen")
    check(t.buy_kind(5000, True) == "pistol", "buy_kind(): Pistolenrunde")
    v = "Valve Counter-Strike 2 eu_west Server (srcds1)"
    check([t.match_mode(v, 11, 10, 24), t.match_mode(v, 12, 10, 24), t.match_mode(v, 7, 4, 16),
           t.match_mode(v, None, 4, None), t.match_mode(v, None, 10, 24)] ==
          ["premier", "competitive", "wingman", "wingman", "valve"], "match_mode(): Valve-Modi")
    check(t.match_mode("FACEIT.com register to play", None, 10, 24) == "faceit"
          and t.match_mode("", None, 10, 24, "C:/Demos/faceit/match.dem.gz") == "faceit", "match_mode(): FACEIT")
    check(t.match_mode("Mein Community Server", None, 10, 24) == "community", "match_mode(): Community-Server")
    m = 1 / t.UNIT_M   # 1 Meter in Units
    near = {"attacker_X": 0, "attacker_Y": 0, "attacker_Z": 0, "user_X": 5 * m, "user_Y": 0, "user_Z": 0}
    far = dict(near, user_X=35 * m)
    check(t.duel_bucket(near) == 0 and t.duel_bucket(far) == 3 and t.duel_bucket({}) is None, "duel_bucket()")
    url = "http://replay273.valve.net/730/003856832573271441731_0700354145.dem.bz2"
    check(t.cs2_demo_name(url) == "match730_003856832573271441731_0700354145_273.dem"
          and t.cs2_demo_name("http://example.com/x.dem") is None, "cs2_demo_name()")
    check(t.demo_base("a.dem.bz2") == t.demo_base("a.dem.gz") == t.demo_base("a.dem") == "a.dem", "demo_base()")
    check(t.pb_decode(t.pb_field_varint(1, 300) + t.pb_field_bytes(2, t.pb_field_varint(3, 5)) + t.pb_field_bytes(4, b"hi"))
          == {1: [300], 2: [{3: [5]}], 4: ["hi"]}, "pb_decode()")
    # Ergebnis einer Salve: Kill nur durch eine eigene Kugel (bis SPRAY_KILL_TICKS nach der letzten), eigener Tod bis
    # SPRAY_RESULT_S danach, aber nicht mehr während der nächsten Salve. Echter Fall: Salve ohne Treffer bekam den
    # Kill einer kurz darauf folgenden Salve gegen denselben Gegner.
    sp = ["AK-47", 20.0, [[0, 0, 1, 0], [0.5, 0.2, 0, 6]], 5000, "T1"]
    dd = lambda tick, a, v: {"tick": tick, "_att": a, "_vic": v}
    late = 5006 + int(t.SPRAY_RESULT_S * t.TICKRATE)
    res = [t.spray_context(sp, deaths, {"T1": "Kiwi"}, ME, lambda x: 3, nxt)[7] for deaths, nxt in (
        ([dd(5006, ME, "T1")], None), ([dd(5008, ME, "T1")], None), ([dd(5009, ME, "T1")], None),
        ([dd(5020, "T1", ME)], None), ([dd(5006, ME, "T1"), dd(5030, "X", ME)], None), ([dd(late + 1, "T1", ME)], None),
        ([dd(5006, ME, "T2")], None), ([dd(4990, "T1", ME)], None), ([dd(5070, "T1", ME)], 5060))]
    check(res == ["k", "k", "", "d", "kd", "", "", "", ""], f"spray_context(): Ergebnis {res}")
    # Die tödliche Kugel gehört zur Salve, obwohl das Ziel im Todes-Tick schon 0 HP hat; danach endet die Salve
    head = lambda tick, hp: {"T1": {"X": 1000, "Y": 0, "Z": 0, "health": hp, "team_num": 2, "duck_amount": 0},
                             ME: {"X": 0, "Y": 0, "Z": 0, "health": 100, "team_num": 3, "duck_amount": 0}}
    state = {0: head(0, 100), 6: head(6, 100), 12: head(12, 0), 18: head(18, 0)}
    run = [(tk, ME, "AK-47", {"angles_x": 0.0, "angles_y": 0.0, "origin_x": 0, "origin_y": 0, "origin_z": t.EYE_STAND,
                              "recoil_index": float(i)}) for i, tk in enumerate((0, 6, 12, 18))]
    one = t._my_spray(run, state, ME, {}, {"T1": {12}})
    check(one is not None and [b[3] for b in one[2]] == [0, 6, 12], f"_my_spray(): tödliche Kugel {one and one[2]}")
    check(t.spray_context(sp, [], {"T1": "Kiwi"}, ME, lambda x: 3)[3:7] == [4, 5000, "T1", "Kiwi"], "spray_context(): Felder")
    kv = t.parse_kv('"m" { "a" "1" // Kommentar\n "Sub" { "B" "x y" } bare 2 }')
    check(kv == {"m": {"a": "1", "sub": {"b": "x y"}, "bare": "2"}}, f"parse_kv(): {kv}")
    check(t.lz4_block(bytes([0x32]) + b"abc" + bytes([3, 0]) + bytes([0x10]) + b"!", 100) == b"abcabcabc!",
          "lz4_block(): Rückverweis")
    check(t.lz4_block(lz4_literals(bytes(range(200))), 200) == bytes(range(200)), "lz4_block(): lange Literale")
    ms = t.parse_match_list(t.pb_field_bytes(4, fake_match(42, 1795975566, url, (6, 13))))
    check(len(ms) == 1 and (ms[0]["matchid"], ms[0]["score"], ms[0]["name"]) == (42, "13:6", t.cs2_demo_name(url)),
          "parse_match_list()")


def migration_tests(work: Path) -> None:
    """Umzug der Daten aus dem Programmordner in den Datenordner (erster Start nach dem Update)."""
    saved = (t.DATA_DIR, t.CONFIG_PATH)
    check(t.DATA_DIR == DATA_TMP and t.DB_PATH.parent == DATA_TMP and t.BACKUP_DIR.parent == DATA_TMP
          and t.TEMPLATE_PATH.is_file(), f"Datenordner: {t.DATA_DIR} / Vorlage {t.TEMPLATE_PATH}")
    old, new = work / "alt", work / "neu"
    (old / "replays").mkdir(parents=True)
    (old / "config.json").write_text('{"steamid64": "1"}', encoding="utf-8")
    (old / "cs2stats.db").write_bytes(b"db")
    (old / "replays" / "a.js").write_text("x", encoding="utf-8")
    (old / "maps").mkdir()
    (old / "cs2tracker.py").write_text("# Programm", encoding="utf-8")
    (new / "maps").mkdir(parents=True)            # liegt schon im Datenordner: nie überschreiben
    (new / "maps" / "neu.png").write_bytes(b"n")
    t.DATA_DIR, t.CONFIG_PATH = new, new / "config.json"
    try:
        moved = t.migrate_legacy_data(old)
        check(sorted(moved) == ["config.json", "cs2stats.db", "replays"], f"Umzug: {moved}")
        check((new / "config.json").read_text(encoding="utf-8") == '{"steamid64": "1"}'
              and (new / "replays" / "a.js").is_file() and (new / "maps" / "neu.png").is_file()
              and (old / "maps").is_dir() and (old / "cs2tracker.py").is_file()
              and not (old / "config.json").exists() and (old / "DATEN_UMGEZOGEN.txt").is_file(),
              "Umzug: Dateien falsch verschoben")
        (old / "config.json").write_text("{}", encoding="utf-8")
        check(t.migrate_legacy_data(old) == [], "Umzug: zweiter Start darf nichts mehr verschieben")
        t.CONFIG_PATH = work / "anders" / "config.json"   # Pfade umgebogen (wie in run_tracker): nie umziehen
        check(t.migrate_legacy_data(old) == [], "Umzug trotz umgebogener Pfade")
    finally:
        t.DATA_DIR, t.CONFIG_PATH = saved


def run_tracker(work: Path) -> str:
    """Tracker mit Ausgabeordner im Temp-Verzeichnis laufen lassen, Konsolenausgabe zurückgeben."""
    t.CONFIG_PATH, t.DB_PATH = work / "config.json", work / "cs2stats.db"
    t.DASHBOARD_PATH, t.REPLAY_DIR = work / "dashboard.html", work / "replays"
    t.BACKUP_DIR, t.CLIP_DIR = work / "backups", work / "clips"
    t.CONFIG_PATH.write_text(json.dumps({"auto_detect_cs2_replays": False, "demo_folders": [str(work / "demos")],
                                         "steamid64": ME, "open_dashboard": False, "auto_download": False}),
                            encoding="utf-8")
    sys.argv = ["cs2tracker.py", "--no-open"]
    buf = io.StringIO()
    with redirect_stdout(buf):
        t.main()
    return buf.getvalue()


def raw(path: Path) -> dict:
    import gzip
    opener = gzip.open if path.name.endswith(".gz") else open
    with opener(path, "rb") as f:
        return json.loads(f.read())


def fake_match(match_id: int, when: int, url: str, score=(13, 9)) -> bytes:
    """MatchInfo wie vom Game Coordinator: Rundenstände in Feld 5, der letzte mit Link (Feld 3) und Stand (Feld 12)."""
    first = t.pb_field_varint(1, 111) + t.pb_field_varint(4, 1)
    last = t.pb_field_varint(1, 111) + t.pb_field_bytes(3, url.encode()) + t.pb_field_varint(4, 22)
    last += t.pb_field_varint(12, score[0]) + t.pb_field_varint(12, score[1])
    return (t.pb_field_varint(1, match_id) + t.pb_field_varint(2, when) + t.pb_field_bytes(3, t.pb_field_varint(1, 7))
            + t.pb_field_bytes(5, first) + t.pb_field_bytes(5, last))


def lz4_literals(data: bytes) -> bytes:
    """Gültiger LZ4-Block nur aus Literalen (reicht als Testeingabe für den Entpacker)."""
    n = len(data)
    if n < 15:
        return bytes([n << 4]) + data
    rest, ext = n - 15, bytearray()
    while rest >= 255:
        ext.append(255)
        rest -= 255
    ext.append(rest)
    return bytes([0xF0]) + bytes(ext) + data


def fake_vtex(w: int, h: int, bgra: bytes, packed: bool) -> bytes:
    """Source-2-Textur wie im CS2-Archiv: Kopf, ein DATA-Block (Format 28 = BGRA8888), dahinter die Pixel."""
    import struct
    head_len, data_off = 80, 40
    data = struct.pack("<HH", 1, 0) + bytes(16) + struct.pack("<HHHBB", w, h, 1, t.VTEX_BGRA8888, 1) + bytes(4)
    head = struct.pack("<IHHII", head_len, 12, 0, 8, 1) + b"DATA" + struct.pack("<II", data_off - 20, len(data))
    head = head.ljust(data_off, b"\0") + data
    return head.ljust(head_len, b"\0") + (lz4_literals(bgra) if packed else bgra)


def fake_vpk(path: Path, files: dict[str, tuple[bytes, bool]]) -> None:
    """VPK v2 (pak01_dir.vpk + pak01_000.vpk). files: Pfad -> (Inhalt, in der _dir.vpk statt in _000.vpk)."""
    import struct
    tree: dict[str, dict[str, dict[str, tuple[bytes, bool]]]] = {}
    for full, val in files.items():
        folder, _, fname = full.rpartition("/")
        name, _, ext = fname.rpartition(".")
        tree.setdefault(ext, {}).setdefault(folder or " ", {})[name] = val
    out, inline, arch = bytearray(), bytearray(), bytearray()
    for ext, folders in tree.items():
        out += ext.encode() + b"\0"
        for folder, names in folders.items():
            out += folder.encode() + b"\0"
            for name, (content, in_dir) in names.items():
                target = inline if in_dir else arch
                out += name.encode() + b"\0" + struct.pack("<IHHIIH", 0, 0, t.VPK_SAME_FILE if in_dir else 0,
                                                           len(target), len(content), 0xFFFF)
                target += content
            out += b"\0"
        out += b"\0"
    out += b"\0"
    path.write_bytes(struct.pack("<IIIIIII", t.VPK_SIGNATURE, 2, len(out), len(inline), 0, 0, 0) + out + inline)
    path.with_name("pak01_000.vpk").write_bytes(bytes(arch))


def png_pixels(png: bytes) -> tuple[int, int, bytes]:
    import struct
    import zlib
    w, h = struct.unpack_from(">II", png, 16)
    raw = zlib.decompress(png[png.index(b"IDAT") + 4:png.index(b"IEND") - 8])
    return w, h, b"".join(raw[y * (w * 4 + 1) + 1:(y + 1) * (w * 4 + 1)] for y in range(h))


MIRAGE_TXT = '''// Übersicht
"de_mirage"
{
	"material"	"overviews/de_mirage"	// texture file
	"pos_x"		"-3230"
	"pos_y"		"1713"
	"scale"		"5.00"
}
'''
NUKE_TXT = '''"de_nuke"
{
	"pos_x"		"-3453"
	"pos_y"		"2887"
	"scale"		"7"
	"verticalsections"
	{
		"default" { "AltitudeMax" "10000" "AltitudeMin" "-400" }
		"lower"
		{
			"AltitudeMax" "-400"
			"AltitudeMin" "-10000"
		}
	}
}
'''


def setup_radar(work: Path) -> bytes:
    """Künstliche CS2-Installation mit Radar für Mirage (LZ4) und Nuke (ungepackt, zwei Ebenen)."""
    w = h = 8
    bgra = bytearray(w * h * 4)                    # durchsichtig, nur ein Rechteck x 2..5 / y 1..6 deckend
    for y in range(1, 7):
        for x in range(2, 6):
            bgra[(y * w + x) * 4:(y * w + x + 1) * 4] = bytes([10, 20, 30, 255])
    bgra[0:4] = bytes([0, 0, 0, 40])               # fast durchsichtiger Pixel (Hilfsraster) zählt nicht
    vpk = work / "pak01_dir.vpk"
    fake_vpk(vpk, {
        "resource/overviews/de_mirage.txt": (MIRAGE_TXT.encode(), True),
        "panorama/images/overheadmaps/de_mirage_radar_psd.vtex_c": (fake_vtex(w, h, bytes(bgra), True), False),
        "resource/overviews/de_nuke.txt": (NUKE_TXT.encode(), False),
        "panorama/images/overheadmaps/de_nuke_radar_psd.vtex_c": (fake_vtex(w, h, bytes(bgra), False), True),
        "panorama/images/overheadmaps/de_nuke_lower_radar_psd.vtex_c": (fake_vtex(w, h, bytes(bgra), True), False),
    })
    t.find_cs2_vpk = lambda: vpk
    t.RADAR_DIR = work / "maps"
    t._radar_cache = None
    return bytes(bgra)


def radar_checks(work: Path, html: str, bgra: bytes) -> None:
    start = html.index("let DATA = ") + len("let DATA = ")
    data = json.JSONDecoder().raw_decode(html.replace("<\\/", "</"), start)[0]
    radar = data.get("radar") or {}
    mi, nu = radar.get("de_mirage") or {}, radar.get("de_nuke") or {}
    check((mi.get("x"), mi.get("y"), mi.get("scale"), mi.get("size")) == (-3230, 1713, 5, 8), f"Radar Mirage: {mi}")
    check(mi.get("img") == "maps/de_mirage.png" and (work / mi.get("img", "-")).is_file(), "Radar: Bildpfad falsch")
    check(mi.get("box") == [2, 1, 6, 7], f"Radar: sichtbarer Ausschnitt {mi.get('box')} statt [2, 1, 6, 7]")
    check(nu.get("split") == -400 and nu.get("lower") == "maps/de_nuke_lower.png", f"Radar Nuke: {nu}")
    check(t.LEVELS.get("de_nuke") == -400, "Ebenengrenze aus der Übersichtsdatei nicht übernommen")
    check(data.get("levels", {}).get("de_nuke") and "de_dust2" not in radar, "Dashboard: Ebenen/Radar falsch")
    w, h, px = png_pixels((work / "maps" / "de_mirage.png").read_bytes())
    i = (1 * w + 2) * 4
    check((w, h) == (8, 8) and px[i:i + 4] == bytes([30, 20, 10, 255]) and px[4:8] == bytes(4),
          "Radar-PNG: Farben (BGRA -> RGBA) oder Größe falsch")
    check(png_pixels((work / "maps" / "de_nuke.png").read_bytes())[2] == png_pixels(
        (work / "maps" / "de_nuke_lower.png").read_bytes())[2], "Radar: ungepacktes und LZ4-Bild unterschiedlich")
    cache = json.loads((work / "maps" / "radar.json").read_text(encoding="utf-8"))
    check("de_dust2" in cache and cache["de_dust2"] is None, "radar.json merkt sich Maps ohne Radar nicht")


def download_tests(work: Path) -> None:
    """Download über eine Steam-Attrappe und einen lokalen Server, der über http_proxy die Valve-Server spielt."""
    import bz2
    import os
    import random
    import threading
    import urllib.request
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    payload = random.Random(1).randbytes(3_000_000)         # kaum packbar -> mehrere Blöcke beim Download
    packed = bz2.compress(payload)
    hits: list[str] = []

    class Valve(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            if "_0000000001." in self.path:                 # neu
                body, length = packed, len(packed)
            elif "_0000000004." in self.path:               # bricht mitten im Download ab
                body, length = packed[:len(packed) // 2], len(packed)
            else:                                           # abgelaufen
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(length))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Valve)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    old_env = {k: os.environ.get(k) for k in ("http_proxy", "HTTP_PROXY", "no_proxy", "NO_PROXY")}
    os.environ["http_proxy"] = os.environ["HTTP_PROXY"] = f"http://127.0.0.1:{srv.server_address[1]}"
    os.environ.pop("no_proxy", None)
    os.environ.pop("NO_PROXY", None)
    urllib.request.install_opener(urllib.request.build_opener())   # Proxy aus der Umgebung übernehmen
    orig = t.recent_steam_matches
    when = 1795975566
    urls = [f"http://replay{100 + i}.valve.net/730/0038568{i}_000000000{i}.dem.bz2" for i in range(1, 5)]
    body = t.pb_field_varint(1, 9141) + b"".join(t.pb_field_bytes(4, fake_match(1000 + i, when + i, u))
                                                  for i, u in enumerate(urls))
    dl = work / "dl"
    dl.mkdir()
    (dl / (t.cs2_demo_name(urls[1]) + ".bz2")).write_bytes(b"x")   # Match 2 liegt schon (gepackt) da
    cfg = {"steamid64": ME, "auto_detect_cs2_replays": False, "demo_folders": [], "download_folder": str(dl),
           "auto_download": True}
    try:
        t.recent_steam_matches = lambda: (ME, body)
        buf = io.StringIO()
        with redirect_stdout(buf):
            n = t.download_new_matches(cfg)
        out = buf.getvalue()
        new = dl / t.cs2_demo_name(urls[0])
        check(n == 1 and new.is_file() and new.read_bytes() == payload, "Download: Demo fehlt oder falsch entpackt")
        info = new.with_name(new.name + ".info")
        check(info.is_file() and info.read_bytes() == t.dem_info(fake_match(1000, when, urls[0])),
              "Download: .dem.info fehlt oder falsch")
        check(urls[0].encode() not in info.read_bytes() and t.info_matchtime(new) == when,
              ".dem.info: Link nicht entfernt oder Spieldatum unlesbar")
        check(not any("_0000000002." in h for h in hits), "Download: vorhandenes Match wurde erneut geladen")
        check("nicht mehr verfügbar" in out and not (dl / t.cs2_demo_name(urls[2])).exists(),
              "Download: abgelaufener Link nicht erkannt")
        check(not list(dl.glob("*.part")) and not (dl / t.cs2_demo_name(urls[3])).exists(),
              "Download: abgebrochener Download hat Dateien hinterlassen")
        check("4 Matches bei Steam, 3 noch nicht vorhanden" in out, "Download: Zählung falsch\n" + out)
        check(new in t.collect_demos(cfg), "Download-Ordner wird nicht nach Demos durchsucht")

        hits.clear()
        with redirect_stdout(io.StringIO()):
            check(t.download_new_matches(dict(cfg, steamid64="76561198000000099")) == 0 and not hits,
                  "Download trotz anderem Steam-Account")
            check(t.download_new_matches(cfg) == 0 and not any("_0000000001." in h for h in hits),
                  "Download: bereits geladenes Match erneut geladen")

        def no_steam():
            raise t.SteamError("Steam läuft nicht")
        t.recent_steam_matches = no_steam
        with redirect_stdout(io.StringIO()):
            check(t.download_new_matches(cfg) == 0, "Download: Steam-Fehler nicht abgefangen")
        check(t.want_download({"auto_download": False}) is False, "want_download(): auto_download aus")
    finally:
        t.recent_steam_matches = orig
        srv.shutdown()
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        urllib.request.install_opener(None)


def death_ctx_checks(p: str, m: dict, demo: dict, start: int) -> None:
    """Kontext meiner Tode unabhängig aus den Rohdaten: Nachsetzen nach eigenem Kill, keiner mehr am Leben, Trades."""
    ev = demo["events"]
    ends = sorted({e["tick"] for e in ev["round_officially_ended"]})
    rnd = lambda tick: sum(b < tick for b in ends)
    team = lambda s, tick: demo["players"][s]["team_first"] if tick < demo["half_tick"] else 5 - demo["players"][s]["team_first"]
    deaths = [d for d in ev["player_death"] if d["tick"] >= start]
    mine = [d for d in deaths if str(d["user_steamid"]) == ME]
    kills = [d["tick"] for d in deaths if str(d["attacker_steamid"]) == ME and str(d["user_steamid"]) != ME]
    ctx = m.get("death_ctx") or []
    check(len(ctx) == len(mine), p + f"death_ctx hat {len(ctx)} statt {len(mine)} Einträge")
    exp_over, exp_last = [], []
    for d in mine:
        t0, r = d["tick"], rnd(d["tick"])
        exp_over.append(any(0 < t0 - k <= t.OVERPEEK_S * t.TICKRATE and rnd(k) == r for k in kills))
        mates = [s for s in demo["players"] if s != ME and team(s, t0) == team(ME, t0)]
        dead = {str(x["user_steamid"]) for x in deaths if rnd(x["tick"]) == r and x["tick"] <= t0}
        exp_last.append(all(s in dead for s in mates))
    check([c[1] is not None for c in ctx] == exp_over, p + "Nachsetzen nach eigenem Kill falsch erkannt")
    check([c[2] == -1 for c in ctx] == exp_last, p + "'keiner mehr am Leben' falsch erkannt")
    check(all(c[2] is not None and (c[2] == -1 or c[2] >= 0) for c in ctx), p + "Abstand zum Mitspieler fehlt")
    check(sum(c[3] for c in ctx) == m["traded_deaths"], p + "getradete Tode in death_ctx passen nicht")
    check(all(c[1] is None or 0 < c[1] <= t.OVERPEEK_S for c in ctx), p + "Sekunden seit eigenem Kill außerhalb")


def spray_checks(p: str, m: dict, demo: dict) -> None:
    """Spray gegen die Attrappe: Originalmuster = deren Rückstoß, meine Kugeln = (1 - SPRAY_COMP) * Rückstoß am Kopf."""
    import demoparser2 as mock
    names = {k: t.SPRAY_WEAPONS[k] for k in (7, 60, 16)}
    fb = sorted(demo["events"].get("fire_bullets", []), key=lambda e: e["tick"])
    runs, cur = [], {}
    for e in fb:
        s = str(e["user_steamid"])
        if s in cur and e["tick"] - cur[s][-1]["tick"] <= t.SPRAY_GAP and cur[s][-1]["item_def_index"] == e["item_def_index"]:
            cur[s].append(e)
        else:
            cur[s] = [e]
            runs.append(cur[s])
    ref = m.get("recoil_ref") or {}
    exp_n0 = {}
    for run in runs:
        if run[0]["recoil_index"] == 0:
            exp_n0[names[run[0]["item_def_index"]]] = exp_n0.get(names[run[0]["item_def_index"]], 0) + 1
    check({w: acc[0][0] for w, acc in ref.items()} == exp_n0, p + "Originalmuster: falsche Salven gezählt (Pausen?)")
    bad = [(w, i) for w, acc in ref.items() for i, (n, sx, sy) in enumerate(acc)
           if n and (abs(sx / n + mock.punch(next(k for k, v in names.items() if v == w), i)[1]) > 0.01
                     or abs(sy / n + mock.punch(next(k for k, v in names.items() if v == w), i)[0]) > 0.01)]
    check(not bad, p + f"Originalmuster weicht vom Rückstoß ab: {bad[:3]}")
    c = 1 - mock.SPRAY_COMP
    expected = [[names[r[0]["item_def_index"]], [[-c * mock.punch(e["item_def_index"], e["recoil_index"])[1],
                                                  -c * mock.punch(e["item_def_index"], e["recoil_index"])[0],
                                                  int(e["recoil_index"] % 3 == 1)] for e in r]]
                for r in runs if r[0].get("_target")]
    got = m.get("spray") or []
    check(len(got) == len(expected), p + f"{len(got)} statt {len(expected)} eigene Salven")
    ok = all(g[0] == e[0] and len(g[2]) == len(e[1]) and g[1] > 0 and all(
        abs(a[0] - b[0]) <= 0.02 and abs(a[1] - b[1]) <= 0.02 and a[2] == b[2] for a, b in zip(g[2], e[1]))
        for g, e in zip(got, expected))
    check(ok, p + "eigene Salven: Abstand zum Kopf oder Treffer falsch")
    # Kontext für Liste und Replay: Runde, Start-Tick, Ziel, Zeit jeder Kugel seit der ersten
    ends = sorted({e["tick"] for e in demo["events"]["round_officially_ended"]})
    mine = [r for r in runs if r[0].get("_target")]
    ctx_ok = all(len(g) == 8 and g[3] == sum(b < r[0]["tick"] for b in ends) + 1 and g[4] == r[0]["tick"]
                 and g[5] == str(r[0]["_target"]) and g[6] == demo["players"][str(r[0]["_target"])]["name"]
                 and [b[3] for b in g[2]] == [e["tick"] - r[0]["tick"] for e in r] for g, r in zip(got, mine))
    check(ctx_ok, p + "Salven: Runde, Tick, Ziel oder Kugel-Zeiten falsch")
    # Schusslinien im Replay: jede Kugel aller Spieler genau einmal, mit Richtung
    rp = t.REPLAY_DIR.parent / m["replay"] if m.get("replay") else None
    if rp and rp.is_file():
        txt = rp.read_text(encoding="utf-8")
        data = json.loads(txt[txt.index("=", txt.index("]")) + 1:].rstrip(";").replace("<\\/", "</"))
        shots = [s for r in data["rounds"] for s in r.get("shots", [])]
        check(len(shots) == len(fb) and all(0 <= s[1] < len(data["players"]) and s[2] is not None for s in shots),
              p + f"Replay: {len(shots)} Schüsse statt {len(fb)}")
    else:
        check(False, p + "Replay-Datei fehlt")


def replay_hit_checks(p: str, m: dict, demo: dict, start: int) -> None:
    """Treffer und Blendungen im Replay gegen die Rohdaten: Anzahl, Schaden aus dem Rest-Leben (health),
    nur lebende Geblendete."""
    rp = t.REPLAY_DIR.parent / m["replay"] if m.get("replay") else None
    if not (rp and rp.is_file()):
        return check(False, p + "Replay-Datei fehlt")
    txt = rp.read_text(encoding="utf-8")
    data = json.loads(txt[txt.index("=", txt.index("]")) + 1:].rstrip(";").replace("<\\/", "</"))
    ev, n = demo["events"], len(data["rounds"])
    bounds = sorted({e["tick"] for e in ev["round_officially_ended"]})
    rnd = lambda tick: sum(b < tick for b in bounds)
    ids = [pl["id"] for pl in data["players"]]
    hp, want = {}, []
    for h in sorted((h for h in ev["player_hurt"] if h["tick"] >= start), key=lambda h: h["tick"]):
        r, v = rnd(h["tick"]), str(h["user_steamid"])
        if r >= n or v not in ids:
            continue
        d = hp.get((r, v), 100) - h["health"]   # Rest-Leben statt dmg_health (das ist manchmal um 1 zu klein)
        hp[(r, v)] = h["health"]
        if d > 0:
            want.append((h["tick"], ids.index(v), d, 1 if h["hitgroup"] == "head" else 0))
    got = [(h[0], h[1], h[3], h[4]) for R in data["rounds"] for h in R.get("hits", [])]
    check(sorted(got) == sorted(want), p + f"Replay: {len(got)} Treffer statt {len(want)} oder Schaden falsch")
    died = {(rnd(d["tick"]), str(d["user_steamid"])): d["tick"] for d in ev["player_death"] if d["tick"] >= start}
    wb = sorted((b["tick"], ids.index(str(b["user_steamid"])), round(b["blind_duration"] * 64)) for b in ev.get("player_blind", [])
                if b["tick"] >= start and rnd(b["tick"]) < n and str(b["user_steamid"]) in ids and b["blind_duration"] >= 0.1
                and died.get((rnd(b["tick"]), str(b["user_steamid"])), 1 << 40) > b["tick"])
    gb = sorted(tuple(b) for R in data["rounds"] for b in R.get("blind", []))
    diff = sorted(set(gb) ^ set(wb))[:3]
    check(gb == wb and len(gb) > 0, p + f"Replay: {len(gb)} Blendungen statt {len(wb)}, z. B. {diff}")
    # Das Leben in den Bildern kennt die Attrappe nicht (nur 100/0) -> mit echten Demos prüfen


def nade_checks(p: str, m: dict, demo: dict, path: Path, start: int) -> None:
    """Granaten unabhängig aus den Rohdaten nachrechnen: Anzahl je Art, Flugbahn-Ende = Detonation, Start =
    Position des Werfers, Runde und Rundenzeit, Schaden mit 100-HP-Deckel pro Runde, Flash-Summen."""
    import demoparser2 as mock
    ev, ht = demo["events"], demo["half_tick"]
    kinds = {"smokegrenade_detonate": "smoke", "flashbang_detonate": "flash", "hegrenade_detonate": "he",
             "inferno_startburn": "fire"}
    bounds = sorted({e["tick"] for e in ev["round_officially_ended"]})
    rnd = lambda tick: sum(b < tick for b in bounds)
    team = lambda s, tick: demo["players"][s]["team_first"] if tick < ht else 5 - demo["players"][s]["team_first"]
    freeze = {}
    for e in ev["round_freeze_end"]:
        freeze.setdefault(rnd(e["tick"]), e["tick"])
    # Schaden pro Treffer = Rest-Leben vorher − health (dmg_health ist manchmal um 1 zu klein)
    hp, real = {}, []
    for h in sorted((h for h in ev["player_hurt"] if h["tick"] >= start), key=lambda h: h["tick"]):
        key = (rnd(h["tick"]), str(h["user_steamid"]))
        d = hp.get(key, 100) - h["health"]
        hp[key] = h["health"]
        if str(h["attacker_steamid"]) == ME:
            real.append((h["tick"], h["weapon"], d, team(str(h["user_steamid"]), h["tick"]) != team(ME, h["tick"]), key[0]))
    # Gesamtschaden an Gegnern (ADR) unabhängig nachgerechnet
    want_dmg = sum(x[2] for x in real if x[3] and x[4] < m["rounds"])
    check(m.get("damage") == want_dmg, p + f"Schaden {m.get('damage')} statt {want_dmg} (aus health)")
    expire = {}   # entityid -> Ende-Ticks (IDs kommen in späteren Runden wieder)
    for e in ev.get("inferno_expire", []):
        expire.setdefault(e["entityid"], []).append(e["tick"])
    parser = mock.DemoParser(str(path)) if not path.name.endswith(".gz") else None
    exp = []
    for evn, k in kinds.items():
        for e in ev.get(evn, []):
            if str(e["user_steamid"]) != ME or e["tick"] < start:
                continue
            t0 = e["tick"] - mock.GRENADE_SIM[evn][1]
            dmg = None
            if k == "he":
                hs = [h for h in real if t0 <= h[0] <= e["tick"] + 2 and h[1] == "hegrenade"]
            elif k == "fire":
                end = min((x for x in expire.get(e["entityid"], []) if x > e["tick"]), default=0)
                hs = [h for h in real if e["tick"] <= h[0] <= end and h[1] == "inferno"]
            if k in ("he", "fire"):
                dmg = [sum(h[2] for h in hs if h[3]), sum(h[2] for h in hs if not h[3])]
            exp.append((t0, k, round(e["x"]), round(e["y"]), dmg))
    exp.sort()
    got = sorted(m.get("nades") or [], key=lambda n: (n["r"], n["t"]))
    check(len(got) == len(exp), p + f"{len(got)} statt {len(exp)} eigene Granaten")
    check(any(n["k"] in ("he", "fire") for n in got) or not exp, p + "keine HE/Molotov im Test")
    ok_path = ok_round = ok_dmg = ok_stand = True
    for n, (t0, k, x, y, dmg) in zip(got, exp):
        r = rnd(t0)
        ok_path &= n["k"] == k and n["p"][-2:] == [x, y] and len(n["p"]) == 6 and not n.get("x")
        ok_round &= n["r"] == r and n["tk"] == t0 and abs(n["t"] - round((t0 - freeze[r]) / t.TICKRATE, 1)) < 0.01 and n["s"] == team(ME, t0)
        ok_dmg &= n.get("e") == dmg if dmg is not None else True
        if parser is not None:
            st = parser._state(int(ME), t0 - 1, True)
            ok_stand &= n["p"][:2] == [round(st["x"]), round(st["y"])] and abs(n["o"][0] - st["x"]) < 0.1 and n["m"] in ("", "j", "r", "c")
    check(ok_path, p + "Granaten: Art, Flugbahn oder Detonationspunkt falsch")
    check(ok_round, p + "Granaten: Runde, Rundenzeit oder Seite falsch")
    check(ok_dmg, p + "Granaten: Schaden pro HE/Molotov falsch")
    check(ok_stand, p + "Granaten: Wurfposition falsch")
    fl = [n for n in got if n["k"] == "flash"]
    check(sum(n["e"][0] for n in fl) == m["flash"]["enemies"] and sum(n["e"][0] > 0 for n in fl) == m["flash"]["effective"],
          p + "Granaten: Flash-Wirkung passt nicht zu den Flash-Summen")
    check(sum(n["e"][0] for n in got if n["k"] in ("he", "fire")) <= m["util_damage"], p + "Granaten-Schaden über Utility-Schaden")

    # Replay: Flugbahnen aller Spieler (Werfer, Wurf-Tick, Landung = Detonation, Tempo) und Restzeit der Smokes
    rp = t.REPLAY_DIR.parent / m["replay"] if m.get("replay") else None
    if not (rp and rp.is_file()):
        check(False, p + "Replay-Datei fehlt")
        return
    txt = rp.read_text(encoding="utf-8")
    data = json.loads(txt[txt.index("=", txt.index("]")) + 1:].rstrip(";").replace("<\\/", "</"))
    pidx = {pl["id"]: i for i, pl in enumerate(data["players"])}
    fly = sorted((f["t"], f["k"], f["p"], tuple(f["q"]), r) for r, R in enumerate(data["rounds"]) for f in R.get("fly", []))
    want = sorted(((e["tick"] - mock.GRENADE_SIM[evn][1], k, pidx.get(str(e["user_steamid"]), -1), e)
                   for evn, k in kinds.items() for e in ev.get(evn, []) if e["tick"] >= start),
                  key=lambda w: w[:3])
    check(len(fly) == len(want), p + f"Replay: {len(fly)} Flugbahnen statt {len(want)}")
    ok_fly = ok_pos = True
    flight_rows = {}
    if parser is not None:   # Original-Flugpunkte der Attrappe pro (Wurf-Tick, Werfer)
        gdf = parser.parse_grenades()
        for row in gdf[gdf["grenade_type"].str.endswith("Projectile")].to_dict("records"):
            flight_rows.setdefault(str(row["steamid"]), []).append(row)
    for (t0, k, pi, q, r), (wt0, wk, wpi, e) in zip(fly, want):
        ok_fly &= (t0, k, pi) == (wt0, wk, wpi) and q[0] == 0 and q[-3] == e["tick"] - t0 \
            and list(q[-2:]) == [round(e["x"]), round(e["y"])] and r == rnd(e["tick"])
        if parser is not None:   # zeitlich vereinfacht: jede Original-Position höchstens NADE_FLY_EPS (+ Rundung) daneben
            st = parser._state(int(e["user_steamid"]), t0 - 1, True)
            ok_pos &= [q[1], q[2]] == [round(st["x"]), round(st["y"])]
            for row in flight_rows.get(str(e["user_steamid"]), []):
                dt = row["tick"] - t0
                if not 0 <= dt < q[-3]:
                    continue
                j = next(j for j in range(3, len(q), 3) if q[j] >= dt)
                f = (dt - q[j - 3]) / max(1, q[j] - q[j - 3])
                ix, iy = q[j - 2] + (q[j + 1] - q[j - 2]) * f, q[j - 1] + (q[j + 2] - q[j - 1]) * f
                if row["grenade_entity_id"] == e["entityid"] + mock.GRENADE_SIM[
                        next(n for n, kk in kinds.items() if kk == k)][3]:
                    ok_pos &= math.hypot(ix - row["x"], iy - row["y"]) <= t.NADE_FLY_EPS + 1.5
    check(ok_fly, p + "Replay: Flugbahn mit falschem Werfer, Wurf-Tick oder Landepunkt")
    check(ok_pos, p + "Replay: Flugbahn weicht von den Flugpunkten der Demo ab")
    exp_end = {}
    for e in ev.get("smokegrenade_expired", []):
        exp_end.setdefault(e["entityid"], []).append(e["tick"])
    smokes = [n for R in data["rounds"] for n in R["nades"] if n["k"] == "smoke"]
    ok_sm = all(n["e"] == min((x for x in exp_end.get(e["entityid"], []) if x > e["tick"]), default=e["tick"] + 22 * t.TICKRATE)
                for n, e in zip(sorted(smokes, key=lambda n: n["t"]),
                                sorted((e for e in ev["smokegrenade_detonate"] if e["tick"] >= start), key=lambda e: e["tick"])))
    check(ok_sm and smokes, p + "Replay: Smoke-Ende passt nicht zu smokegrenade_expired")


def live_tests(work: Path) -> None:
    """Live-Ansicht (--serve): Auslieferung, Schutz gegen fremde Seiten, neue Demo im Hintergrund, Download-Steuerung."""
    import http.client
    import threading

    def wait(cond, timeout=30.0) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.05)
        return False

    def req(method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, body=body, headers={"Host": f"127.0.0.1:{port}", **(headers or {})})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    old = (t.LIVE_SCAN_S, t.LIVE_SETTLE_S, t.cs2_running, t.download_subprocess)
    downloads, cs2 = [], [False]
    t.LIVE_SCAN_S, t.LIVE_SETTLE_S = 0.2, 0
    t.cs2_running = lambda: cs2[0]
    t.download_subprocess = lambda: downloads.append(time.time())
    cfg = t.load_config()
    con = t.db()
    copy = work / "demos" / "live_neu.dem"
    broken = work / "demos" / "kaputt.dem"
    buf = io.StringIO()
    srv = None
    try:
        with redirect_stdout(buf):
            srv, live, port = t.start_live(con, cfg, ME, port=0)
            threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
            q = live.subscribe()

            code, html = req("GET", "/")
            check(b"/*__CONST__*/null" not in html and b'"ALONE_M": 15' in html, "Live: Konstanten fehlen in der Seite")
            check(code == 200 and b"const LIVE = true" in html and b"/*__DATA__*/null" in html,
                  "Live: Seite ohne Live-Kennung oder mit eingebetteten Daten")
            # gepackt, wenn der Browser es annimmt, sonst roh
            import gzip as _gz
            cz = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            cz.request("GET", "/api/data", headers={"Host": f"127.0.0.1:{port}", "Accept-Encoding": "gzip"})
            rz = cz.getresponse()
            packed = rz.read()
            cz.close()
            code, body = req("GET", "/api/data")
            check(rz.getheader("Content-Encoding") == "gzip" and _gz.decompress(packed) == body and len(packed) < len(body),
                  "Live: /api/data nicht gepackt oder Inhalt anders")
            data = json.loads(body)
            check(code == 200 and len(data["matches"]) == COUNT and data["live_version"] == 1,
                  f"Live: /api/data {code}, {len(data.get('matches', []))} Matches")
            mi = (data.get("radar") or {}).get("de_mirage") or {}
            code, png = req("GET", "/" + mi.get("img", "maps/-.png"))
            check(code == 200 and png.startswith(b"\x89PNG"), f"Live: Radar-Bild {mi.get('img')} nicht erreichbar ({code})")
            rp = next(m["replay"] for m in data["matches"] if m.get("replay"))
            check(req("GET", "/" + rp)[0] == 200, "Live: Replay nicht erreichbar")
            check(req("GET", "/replays/../cs2stats.db")[0] == 404 and req("GET", "/replays/x.db")[0] == 404,
                  "Live: Dateien außerhalb von replays/ und maps/ erreichbar")
            check(req("GET", "/api/data", {"Host": "evil.example:80"})[0] == 403, "Live: fremder Host nicht abgewiesen")
            check(req("POST", "/api/check")[0] == 403, "Live: POST ohne Kopfzeile nicht abgewiesen")

            # Server-Sent Events: erste Nachricht ist der Status
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            c.request("GET", "/api/events", headers={"Host": f"localhost:{port}"})
            r = c.getresponse()
            lines = [r.fp.readline().decode().strip() for _ in range(2)]
            c.close()
            check(r.status == 200 and lines[0] == "event: status" and json.loads(lines[1][6:]).get("app") == "cs2-tracker",
                  f"Live: Event-Stream {r.status} {lines}")

            # Neue Demo im Ordner -> automatisch ausgewertet, Browser bekommt "data" mit dem neuen Match
            src = next(d for d in sorted((work / "demos").iterdir()) if d.name.endswith(".dem"))
            shutil.copy(src, copy)
            got = []
            def data_event():
                try:
                    while True:
                        ev, d = q.get_nowait()
                        if ev == "data":
                            got.append(d)
                except Exception:
                    pass
                return bool(got)
            check(wait(data_event), "Live: neue Demo wurde nicht ausgewertet")
            check(got and got[0]["version"] == 2 and [n["file"] for n in got[0]["new"]] == [copy.name],
                  f"Live: Update-Nachricht {got[:1]}")
            check(len(json.loads(req("GET", "/api/data")[1])["matches"]) == COUNT + 1, "Live: /api/data ohne neues Match")
            check(copy.name in t.DASHBOARD_PATH.read_text(encoding="utf-8"), "Live: dashboard.html nicht aktualisiert")

            # Kaputte Demo: einmal versuchen, dann nicht alle paar Sekunden erneut
            broken.write_bytes(b"kein JSON")
            check(wait(lambda: any(k.startswith(broken.name + "|") for k in live.failed)), "Live: kaputte Demo nicht gemerkt")
            time.sleep(0.6)
            check(buf.getvalue().count(broken.name) == 1, "Live: kaputte Demo wird wiederholt ausgewertet")

            # Download: nur auf Anfrage oder mit auto_download, nie bei laufendem CS2
            cs2[0] = True
            check(req("POST", "/api/check", {t.LIVE_HEADER: "1"})[0] == 200, "Live: /api/check abgewiesen")
            check(wait(lambda: "CS2 läuft" in live.snapshot()["msg"]) and not downloads,
                  "Live: Download trotz laufendem CS2")
            cs2[0] = False
            req("POST", "/api/check", {t.LIVE_HEADER: "1"})
            check(wait(lambda: len(downloads) == 1), "Live: Download auf Anfrage fehlt")
            body = json.dumps({"auto_download": True}).encode()
            req("POST", "/api/config", {t.LIVE_HEADER: "1", "Content-Type": "application/json"}, body)
            check(json.loads(t.CONFIG_PATH.read_text(encoding="utf-8")).get("auto_download") is True
                  and live.snapshot()["auto_download"], "Live: auto_download nicht gespeichert")
            # CS2 läuft und wird geschlossen -> Abfrage kurz danach (Wartezeit hier auf 0 gesetzt)
            t.LIVE_AFTER_CS2_S, after = (0,), t.LIVE_AFTER_CS2_S
            try:
                cs2[0] = True
                wait(lambda: live.snapshot()["cs2"])
                n = len(downloads)
                cs2[0] = False
                check(wait(lambda: len(downloads) > n), "Live: kein Download nach dem Schließen von CS2")
            finally:
                t.LIVE_AFTER_CS2_S = after
    finally:
        if srv:
            live.stop.set()
            srv.shutdown()
            srv.server_close()
        t.LIVE_SCAN_S, t.LIVE_SETTLE_S, t.cs2_running, t.download_subprocess = old
        time.sleep(0.5)    # Hintergrund-Thread beendet seine Runde
        copy.unlink(missing_ok=True)
        broken.unlink(missing_ok=True)
        con.execute("DELETE FROM matches WHERE file=?", (copy.name,))
        con.execute("DELETE FROM walk WHERE demo_key LIKE ?", (copy.name + "|%",))
        con.commit()
        con.close()
        cfg["auto_download"] = False
        t.save_config(cfg)
    check("Fehler im Hintergrund" not in buf.getvalue(), "Live: Fehler im Hintergrund-Thread\n" + buf.getvalue()[-800:])



class FakeResponse(io.BytesIO):
    """Antwort von urlopen für die Update-Tests."""
    def __init__(self, data: bytes):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}


def update_tests(work: Path) -> None:
    """Updates: Versionsvergleich, Download mit Prüfsumme, Live-Ansicht (Abfrage, Installation, Schutz)."""
    import hashlib
    import http.client
    import threading

    notes = t.release_notes("## Neu\r\n- **Update**-Knopf\n* `--version`\nText")
    check(notes == "Neu\n• Update-Knopf\n• --version\nText", f"release_notes(): {notes!r}")
    check(t.version_tuple("v1.2.10") == (1, 2, 10) and t.version_tuple("1.2") is None
          and t.version_tuple("1.10.0") > t.version_tuple("1.9.9"), "version_tuple()")
    setup = b"MZ-Installer" * 1000
    name = "CS2-Tracker-Setup-9.0.0.exe"
    sums = f"{hashlib.sha256(setup).hexdigest()}  {name}\n{'0' * 64}  CS2-Tracker-9.0.0-linux-x64.tar.gz\n".encode()
    files = {"https://x/setup": setup, "https://x/sums": sums}
    rel = {"tag_name": "v9.0.0", "body": "Neu: <b>Update-Knopf</b>", "html_url": "https://x/rel",
           "assets": [{"name": name, "browser_download_url": "https://x/setup"},
                      {"name": "SHA256SUMS.txt", "browser_download_url": "https://x/sums"},
                      {"name": "CS2-Tracker-9.0.0-windows-x64-portable.zip", "browser_download_url": "https://x/zip"}]}
    old = (t._http_get, t.install_kind, t.UPDATE_FIRST_S)
    t._http_get = lambda url, timeout=10: FakeResponse(files[url])
    try:
        info = t.update_info(rel)
        check(info["newer"] and info["latest"] == "9.0.0" and info["kind"] == "source" and not info["can_install"]
              and info["_setup"] == name, f"update_info() Quellcode: {info}")
        same = t.update_info({**rel, "tag_name": f"v{t.APP_VERSION}"})
        check(not same["newer"] and not same["can_install"], "update_info(): gleiche Version gilt als neu")
        t.install_kind = lambda: "installer"
        info = t.update_info(rel)
        check(info["can_install"], f"update_info() Setup: {info}")
        check(not t.update_info({**rel, "assets": rel["assets"][:1]})["can_install"], "Installation ohne Prüfsummen erlaubt")
        seen = []
        path = t.download_update(info, lambda d, n: seen.append((d, n)))
        check(path.read_bytes() == setup and path.parent == t.DATA_DIR / "updates" and seen[-1] == (len(setup), len(setup))
              and not list(path.parent.glob("*.part")), f"download_update(): {path} {seen[-1:]}")
        files["https://x/setup"] = setup[:-1] + b"X"     # beschädigter Download
        try:
            t.download_update(info)
            check(False, "download_update(): falsche Prüfsumme nicht erkannt")
        except t.UpdateError as e:
            check("Prüfsumme" in str(e) and not (t.DATA_DIR / "updates" / name).exists(), f"Prüfsumme: {e}")
        files["https://x/sums"] = b"abc  anderes.exe\n"
        try:
            t.download_update(info)
            check(False, "download_update(): fehlende Prüfsumme nicht erkannt")
        except t.UpdateError:
            pass
        files["https://x/setup"], files["https://x/sums"] = setup, sums

        # Live-Ansicht
        t.UPDATE_FIRST_S = 3600     # keine automatische Abfrage im Test
        cfg = t.load_config()
        con = t.db()
        buf = io.StringIO()
        srv = None
        launched, quit_ = [], []

        def req(method, path, headers=None, body=None):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            c.request(method, path, body=body, headers={"Host": f"127.0.0.1:{port}", **(headers or {})})
            r = c.getresponse()
            data = r.read()
            c.close()
            return r.status, json.loads(data) if data[:1] in (b"{", b"[") else data

        def wait(cond, timeout=10.0) -> bool:
            end = time.time() + timeout
            while time.time() < end:
                if cond():
                    return True
                time.sleep(0.05)
            return False

        post = {"X-CS2-Tracker": "1", "Content-Type": "application/json"}
        try:
            with redirect_stdout(buf):
                srv, live, port = t.start_live(con, cfg, ME, port=0)
                threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
                live.fetch_release = lambda: rel
                live.launch_installer = launched.append
                live.quit = lambda: quit_.append(1)
                code, u = req("GET", "/api/update")
                check(code == 200 and u["current"] == t.APP_VERSION and "newer" not in u, f"Update: Anfangszustand {u}")
                check(live.snapshot().get("app_version") == t.APP_VERSION, "Update: app_version fehlt im Status")
                check(req("POST", "/api/update", {"Content-Type": "application/json"}, b'{"check": true}')[0] == 403,
                      "Update: POST ohne Kopfzeile erlaubt")
                check(req("POST", "/api/update", post, b'{"install": true}')[0] == 409, "Update: Installation ohne Release")
                q = live.subscribe()
                check(req("POST", "/api/update", post, b'{"check": true}')[0] == 200, "Update: Suche abgelehnt")
                check(wait(lambda: live.update.get("newer")), "Update: Suche läuft nicht")
                code, u = req("GET", "/api/update")
                check(u.get("latest") == "9.0.0" and u.get("can_install") and not any(k.startswith("_") for k in u),
                      f"Update: Antwort {u}")
                ev = []
                while not q.empty():
                    ev.append(q.get())
                check(any(e == "update" and d.get("newer") for e, d in ev), f"Update: kein Ereignis {ev}")
                check("Neue Version 9.0.0" in buf.getvalue(), "Update: Hinweis in der Konsole fehlt")
                live.download_update = lambda info, progress: (progress(5, 10), t.download_update(info, progress))[1]
                code, d = req("POST", "/api/update", post, b'{"install": true}')
                check(code == 200 and d.get("ok"), f"Update: Installation abgelehnt {d}")
                check(wait(lambda: quit_), "Update: Tracker beendet sich nicht")
                check(launched and Path(launched[0]).read_bytes() == setup, f"Update: Installer nicht gestartet {launched}")
                check(any("_update" in f.name for f in t.BACKUP_DIR.glob("*.zip")), "Update: keine Sicherung vorher")
                check(live.update_public().get("state") == "installing", f"Update: Zustand {live.update_public()}")
                check(req("POST", "/api/update", post, b'{"install": true}')[0] == 409, "Update: doppelt gestartet")
        finally:
            if srv:
                live.stop.set()
                live.update_wake.set()
                srv.shutdown()
                srv.server_close()
            con.close()
        check("Fehler" not in buf.getvalue(), "Update: Fehler\n" + buf.getvalue()[-800:])
    finally:
        t._http_get, t.install_kind, t.UPDATE_FIRST_S = old


def app_summary_checks(sm: dict, data: dict, get_match) -> None:
    """/api/v1/summary gegen die Rohdaten aus /api/data nachgerechnet (unabhängig von coach_stats)."""
    ms = sorted(data["matches"], key=lambda m: m["date"])
    check(len(ms) >= 2, f"App: zu wenige Test-Matches ({len(ms)})")
    check(sm["api"] == t.API_VERSION and sm["total"] == len(ms) and sm["live_version"] == data["live_version"],
          f"App: Kopf der Zusammenfassung {sm['api']} {sm['total']} {sm['live_version']}")
    check([r["file"] for r in sm["matches"]] == [m["file"] for m in reversed(ms)], "App: Match-Liste nicht neueste zuerst")
    by = {m["file"]: m for m in ms}
    for r in sm["matches"]:
        m = by[r["file"]]
        adr = m["damage"] / m["rounds"] if m["rounds"] else None
        hs = m["hs"] / m["kills"] if m["kills"] else None
        check((r["kills"], r["deaths"], r["rounds_won"], r["rounds_lost"], r["result"]) ==
              (m["kills"], m["deaths"], m["rounds_won"], m["rounds_lost"], m["result"])
              and (adr is None) == (r["adr"] is None) and abs((r["adr"] or 0) - (adr or 0)) < 1e-9
              and abs((r["hs"] or 0) - (hs or 0)) < 1e-9 and r["coach"] == bool(m.get("coach")), f"App: Zeile {r['file']}")
        check("rounds_list" not in r and "highlights" not in r and len(json.dumps(r)) < 1000, f"App: Zeile nicht schlank {r['file']}")
    last, prev = sm["last"], ms[-11:-1]
    check(last["file"] == ms[-1]["file"] and last["prev_n"] == len(prev), f"App: letztes Match {last['file']}")
    check(abs(last["prev_rating"] - sum(m["rating"] for m in prev) / len(prev)) < 1e-9, "App: Rating-Schnitt davor")
    hl = sorted((h["score"] for h in ms[-1].get("highlights") or []), reverse=True)[:3]
    check([h["score"] for h in last["highlights"]] == hl, f"App: beste Highlights {last['highlights']}")
    check([f["file"] for f in sm["form"]] == [m["file"] for m in ms[-10:]], "App: Formkurve")
    # Kennzahlen über die letzten OVERVIEW_WINDOW Matches, Summen selbst gebildet
    win = ms[-t.OVERVIEW_WINDOW:]
    S = lambda k: sum(m.get(k) or 0 for m in win)
    want = {"rating": sum(m["rating"] for m in win) / len(win), "adr": S("damage") / S("rounds"), "hs": S("hs") / S("kills"),
            "kd": S("kills") / S("deaths")}
    check(sm["metrics_window"] == len(win), f"App: Zeitraum {sm['metrics_window']}")
    for k, v in want.items():
        got = sm["metrics"][k]
        check(abs(got["value"] - v) < 1e-9 and got["ref"] == t.METRICS[k][3], f"App: Kennzahl {k} {got['value']} != {v}")
        sc = (v - got["ref"]) / got["ref"] * (1 if got["higher"] else -1)
        q = "good" if sc >= 0 else "meh" if sc >= -t.QUAL_MEH else "bad"
        check(got["quality"] == q, f"App: Bewertung {k} {got['quality']} != {q}")
    check(sm["goals"] == data["goals"], "App: Ziele weichen von /api/data ab")
    # Einzelnes Match: vollständig wie in /api/data
    code, body, _ = get_match(ms[0]["file"])
    check(code == 200 and json.loads(body) == ms[0], f"App: Match einzeln {code}")
    check(get_match("gibt-es-nicht.dem")[0] == 404, "App: unbekanntes Match nicht 404")


def lan_tests(work: Path) -> None:
    """Handy-Zugriff im WLAN: Host-Prüfung, QR-Code, Kopplung per PIN (Fehlversuche, einmalig), Token im Cookie,
    nur lesend, Entfernen beendet offene Verbindungen. Das „Handy“ ist ein zweiter Server auf 127.0.0.1, dessen
    Handler eine LAN-Adresse als Absender meldet (der echte Server unterscheidet nach Absender-Adresse)."""
    import hashlib
    import http.client
    import threading

    # Host-Kopfzeile übers Netz: IP-Adressen und lokale Namen ja, fremde Domains (DNS-Rebinding) nein
    ok = [("192.168.1.20:8730", True), ("[fe80::1]:8730", True), ("mein-pc:8730", True), ("mein-pc.local:8730", True),
          ("pc.tail1234.ts.net:8730", True), ("evil.example:8730", False), ("192.168.1.20:80", False),
          ("192.168.1.20", False), ("", False), ("a b:8730", False)]
    for host, want in ok:
        check(t.lan_host_ok(host, 8730) == want, f"lan_host_ok({host!r}) != {want}")
    # QR-Code: Größe und Inhalt fest (mit unabhängigem Decoder geprüft, siehe docs/download-live.md)
    fp = lambda m: hashlib.sha256("".join("1" if v else "0" for r in m for v in r).encode()).hexdigest()[:16]
    m1, m2 = t.qr_matrix("http://192.168.178.23:8730/pair?pin=123456"), t.qr_matrix("x" * 150)
    check(len(m1) == 29 and fp(m1) == "dd996d7bd310a8dc", f"QR-Code v3 verändert ({len(m1)}, {fp(m1)})")
    check(len(m2) == 49 and fp(m2) == "1336208e16162851", f"QR-Code v8 verändert ({len(m2)}, {fp(m2)})")
    check(t.qr_svg("A").startswith("<svg") and 'viewBox="0 0 29 29"' in t.qr_svg("A"), "QR-SVG falsch")
    try:
        t.qr_matrix("x" * 300)
        check(False, "QR-Code: zu langer Text nicht abgewiesen")
    except ValueError:
        pass

    def req(p, method, path, headers=None, body=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", p, timeout=10)
        c.request(method, path, body=body, headers={"Host": host or f"127.0.0.1:{p}", **(headers or {})})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data, r

    cfg = t.load_config()
    cfg["lan_access"], cfg["lan_devices"] = False, []
    t.save_config(cfg)
    con = t.db()
    buf = io.StringIO()
    srv = lan = None
    try:
        with redirect_stdout(buf):
            srv, live, port = t.start_live(con, cfg, ME, port=0)
            threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()

            class Phone(live.handler_cls):
                def __init__(self, request, client_address, server):
                    super().__init__(request, ("192.168.1.50", client_address[1]), server)

            lan = t.LiveServer(("127.0.0.1", 0), Phone)
            threading.Thread(target=lan.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
            lp = lan.server_address[1]
            L = lambda method, path, headers=None, body=None, host=None: req(lp, method, path, headers, body, host or f"192.168.1.20:{lp}")
            P = lambda method, path, body=None: req(port, method, path, {t.LIVE_HEADER: "1", "Content-Type": "application/json"},
                                                    json.dumps(body or {}).encode())
            H = {t.LIVE_HEADER: "1", "Content-Type": "application/json"}

            check(L("GET", "/")[0] == 403 and L("GET", "/pair")[0] == 403, "LAN: Zugriff trotz lan_access aus")
            code, _, _ = req(port, "GET", "/")
            check(code == 200 and b"const REMOTE = true" not in req(port, "GET", "/")[1], "LAN: PC-Seite als Handy markiert")

            code, body, _ = P("POST", "/api/lan", {"enabled": True})
            st = json.loads(body)
            check(code == 200 and st["enabled"] and json.loads(t.CONFIG_PATH.read_text(encoding="utf-8"))["lan_access"] is True,
                  f"LAN: Einschalten {code} {st}")
            check(st["pin"] is None and st["devices"] == [], f"LAN: Zustand nach dem Einschalten {st}")
            # Adresse als QR-Code auch ohne PIN (gekoppelte Handys öffnen damit direkt das Dashboard)
            check(not st["urls"] or (st["qr_url"] or "").startswith("<svg"), "LAN: QR-Code der Adresse fehlt")
            check(not st["urls"] or st["qr_url"] == t.qr_svg(st["urls"][0]), "LAN: QR-Code enthält nicht die Adresse")

            code, _, r = L("GET", "/")
            check(code == 302 and r.getheader("Location") == "/pair", f"LAN: ungekoppelt nicht zur Kopplung ({code})")
            check(L("GET", "/api/data")[0] == 401 and L("GET", "/api/events")[0] == 401 and L("GET", "/api/status")[0] == 401,
                  "LAN: Daten ohne Kopplung erreichbar")
            code, page, _ = L("GET", "/pair", {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0)"})
            check(code == 200 and b'nm.value = "iPhone"' in page, "LAN: Kopplungsseite fehlt oder ohne Gerätenamen")
            # Schon gekoppelt (Cookie kam nur bei der Seitenanfrage nicht mit): Seite fragt selbst nach und springt weiter
            check(b'fetch("api/status"' in page and b'location.replace("./")' in page, "LAN: Kopplungsseite prüft Kopplung nicht")
            check(L("GET", "/api/data", host=f"evil.example:{lp}")[0] == 403, "LAN: fremder Host nicht abgewiesen")
            check(L("POST", "/api/pair", H, json.dumps({"pin": "000000"}).encode())[0] == 403, "LAN: Kopplung ohne PIN am PC")
            check(L("POST", "/api/pair", {"Content-Type": "application/json"}, b"{}")[0] == 403, "LAN: POST ohne Kopfzeile")

            # PIN: 5 Fehlversuche verbrauchen sie, danach hilft auch die richtige nicht
            st = json.loads(P("POST", "/api/lan", {"pair": True})[1])
            pin = st["pin"]
            check(isinstance(pin, str) and len(pin) == 6 and pin.isdigit() and 0 < st["pin_s"] <= t.LAN_PIN_S,
                  f"LAN: PIN {st.get('pin')} {st.get('pin_s')}")
            check(not st["urls"] or (st["qr"] or "").startswith("<svg"), "LAN: QR-Code fehlt")
            wrong = f"{(int(pin) + 1) % 1_000_000:06d}"
            codes = [L("POST", "/api/pair", H, json.dumps({"pin": wrong}).encode())[0] for _ in range(t.LAN_PIN_TRIES)]
            code, body, _ = L("POST", "/api/pair", H, json.dumps({"pin": pin}).encode())
            check(codes == [403] * t.LAN_PIN_TRIES and code == 403 and "verbraucht" not in body.decode() and live.pair is None,
                  f"LAN: Fehlversuche {codes}, danach {code}")

            # Richtige PIN: Cookie mit Token, Gerät gespeichert (nur Prüfsumme), PIN nur einmal gültig
            pin = json.loads(P("POST", "/api/lan", {"pair": True})[1])["pin"]
            code, body, r = L("POST", "/api/pair", H, json.dumps({"pin": pin, "name": "Testhandy"}).encode())
            ck = r.getheader("Set-Cookie") or ""
            token = ck.split(";")[0].split("=", 1)[1] if "=" in ck else ""
            # Lax, nicht Strict: Strict-Cookies fehlen, wenn die Seite aus dem QR-Scanner geöffnet wird
            check(code == 200 and len(token) > 30 and "HttpOnly" in ck and "SameSite=Lax" in ck, f"LAN: Kopplung {code} {ck}")
            saved = t.CONFIG_PATH.read_text(encoding="utf-8")
            devs = json.loads(saved)["lan_devices"]
            check(len(devs) == 1 and devs[0]["name"] == "Testhandy" and devs[0]["hash"] == t.lan_hash(token) and token not in saved,
                  f"LAN: Gerät falsch gespeichert {devs}")
            check(L("POST", "/api/pair", H, json.dumps({"pin": pin}).encode())[0] == 403, "LAN: PIN zweimal gültig")
            check("Gerät gekoppelt: Testhandy" in buf.getvalue(), "LAN: Kopplung nicht gemeldet")

            C = {"Cookie": f"{t.LAN_COOKIE}={token}"}
            code, page, r = L("GET", "/", C)
            check(code == 200 and b"const REMOTE = true" in page and b"const LIVE = true" in page, "LAN: Handy-Seite falsch")
            check((r.getheader("Set-Cookie") or "").startswith(f"{t.LAN_COOKIE}={token};") and "SameSite=Lax" in r.getheader("Set-Cookie"),
                  "LAN: Cookie wird beim Öffnen nicht erneuert")
            check(req(port, "GET", "/")[2].getheader("Set-Cookie") is None, "LAN: PC bekommt ein Geräte-Cookie")
            check(L("GET", "/api/data", C)[0] == 200 and L("GET", "/api/status", C)[0] == 200, "LAN: Daten mit Token nicht erreichbar")
            check(L("GET", "/api/data", {"Cookie": f"{t.LAN_COOKIE}=falsch"})[0] == 401, "LAN: falsches Token angenommen")
            check(L("GET", "/api/lan", C)[0] == 403 and L("GET", "/api/clip-check", C)[0] == 403, "LAN: PC-Bereiche am Handy")
            for path, b in (("/api/check", {}), ("/api/rebuild", {}), ("/api/backup", {}), ("/api/lan", {"enabled": False}),
                            ("/api/goal", {"metric": "kd", "target": 1}), ("/api/config", {"auto_download": True}),
                            ("/api/clip", {"file": "x.dem", "kind": 0}), ("/api/coach", {"file": "x.dem"})):
                check(L("POST", path, {**H, **C}, json.dumps(b).encode())[0] == 403, f"LAN: {path} am Handy erlaubt")
            check(json.loads(t.CONFIG_PATH.read_text(encoding="utf-8"))["lan_access"] is True, "LAN: Handy konnte Zugriff ändern")
            check(P("POST", "/api/pair", {"pin": "123456"})[0] == 400, "LAN: Kopplung am PC")
            st = json.loads(req(port, "GET", "/api/lan")[1])
            check([d["name"] for d in st["devices"]] == ["Testhandy"] and st["devices"][0]["seen"] and "hash" not in st["devices"][0]
                  and st["devices"][0]["client"] == "browser",
                  f"LAN: Geräteliste {st['devices']}")

            # Offene Ereignis-Verbindung des Handys endet, sobald das Gerät entfernt wird
            c = http.client.HTTPConnection("127.0.0.1", lp, timeout=10)
            c.request("GET", "/api/events", headers={"Host": f"192.168.1.20:{lp}", **C})
            r = c.getresponse()
            first = r.fp.readline().decode().strip()
            st = json.loads(P("POST", "/api/lan", {"remove": st["devices"][0]["id"]})[1])
            t0 = time.time()
            while r.fp.readline():
                pass
            c.close()
            check(r.status == 200 and first == "event: status" and time.time() - t0 < 5, "LAN: Verbindung nach Entfernen offen")
            check(st["devices"] == [] and L("GET", "/api/data", C)[0] == 401, "LAN: entferntes Gerät hat noch Zugriff")

            # Android-App: Token im JSON statt nur im Cookie, danach per „Authorization: Bearer“
            pin = json.loads(P("POST", "/api/lan", {"pair": True})[1])["pin"]
            code, body, r = L("POST", "/api/pair", H, json.dumps({"pin": pin, "name": "Pixel", "client": "app"}).encode())
            res = json.loads(body)
            app_tok = res.get("token") or ""
            check(code == 200 and len(app_tok) > 30 and res.get("api") == t.API_VERSION
                  and (r.getheader("Set-Cookie") or "").startswith(f"{t.LAN_COOKIE}={app_tok};"), f"App: Kopplung {code} {res}")
            st = json.loads(req(port, "GET", "/api/lan")[1])
            check({d["name"]: d["client"] for d in st["devices"]} == {"Pixel": "app"},
                  f"App: Art der Geräte {st['devices']}")
            check("token" not in json.loads(L("POST", "/api/pair", H, json.dumps({"pin": "1"}).encode())[1]), "App: Token ohne PIN")
            B = {"Authorization": f"Bearer {app_tok}"}
            check(L("GET", "/api/data", B)[0] == 200 and L("GET", "/api/v1/summary", B)[0] == 200, "App: Bearer nicht angenommen")
            check(L("GET", "/api/v1/summary", {"Authorization": "Bearer falsch"})[0] == 401
                  and L("GET", "/api/v1/summary")[0] == 401, "App: Zusammenfassung ohne gültiges Token")
            check(L("POST", "/api/check", {**H, **B}, b"{}")[0] == 403, "App: Bearer darf Aktionen auslösen")
            st_lan = json.loads(L("GET", "/api/status", B)[1])
            check(st_lan.get("api") == t.API_VERSION, f"App: API-Version fehlt im Status {st_lan}")
            # WebView: Seite mit Bearer setzt das Cookie (eingebettetes Dashboard ohne zweite Kopplung)
            code, _, r = L("GET", "/", B)
            check(code == 200 and (r.getheader("Set-Cookie") or "").startswith(f"{t.LAN_COOKIE}={app_tok};"), "App: kein Cookie für die WebView")
            app_summary_checks(json.loads(L("GET", "/api/v1/summary", B)[1]), json.loads(L("GET", "/api/data", B)[1]),
                               lambda f: L("GET", "/api/v1/match?" + urllib.parse.urlencode({"file": f}), B))
            code, _, r = L("GET", "/api/v1/summary", {**B, "Accept-Encoding": "gzip"})
            check(code == 200 and r.getheader("Content-Encoding") == "gzip", "App: Zusammenfassung nicht komprimiert")
            # Hintergrundabfrage: ETag (Start-Kennung + Datenstand), unverändert → 304 ohne Inhalt
            etag = r.getheader("ETag") or ""
            code, body, r = L("GET", "/api/v1/summary", {**B, "If-None-Match": etag})
            check(re.fullmatch(r'"[0-9a-f]{8}-\d+"', etag) and code == 304 and not body and r.getheader("ETag") == etag,
                  f"App: 304 bei gleichem ETag ({etag!r}, {code})")
            check(L("GET", "/api/v1/summary", {**B, "If-None-Match": '"alt-0"'})[0] == 200, "App: 304 trotz anderem ETag")
            check(L("GET", "/api/v1/summary", {"Authorization": "Bearer falsch", "If-None-Match": etag})[0] == 401,
                  "App: 304 ohne gültiges Token")
            check(L("GET", "/api/v1/gibtsnicht", B)[0] == 404, "App: unbekannter Endpunkt")
            check(req(port, "GET", "/api/v1/summary")[0] == 200, "App: Zusammenfassung am PC nicht erreichbar")

            # Ausschalten sperrt das LAN sofort
            pin = json.loads(P("POST", "/api/lan", {"pair": True})[1])["pin"]
            token = L("POST", "/api/pair", H, json.dumps({"pin": pin}).encode())[2].getheader("Set-Cookie").split(";")[0].split("=", 1)[1]
            C = {"Cookie": f"{t.LAN_COOKIE}={token}"}
            check(L("GET", "/api/data", C)[0] == 200, "LAN: zweite Kopplung fehlgeschlagen")
            st = json.loads(P("POST", "/api/lan", {"enabled": False})[1])
            check(not st["enabled"] and L("GET", "/api/data", C)[0] == 403, "LAN: Zugriff nach dem Ausschalten")
            check(req(port, "GET", "/api/data")[0] == 200, "LAN: PC nach dem Ausschalten gesperrt")
    finally:
        if lan:
            lan.shutdown()
            lan.server_close()
        if srv:
            live.stop.set()
            live.lan_close()
            srv.shutdown()
            srv.server_close()
        con.close()
        cfg = t.load_config()
        cfg["lan_access"], cfg["lan_devices"] = False, []
        t.save_config(cfg)
    check("Fehler im Hintergrund" not in buf.getvalue(), "LAN: Fehler im Hintergrund-Thread\n" + buf.getvalue()[-800:])


def gsi_packet(token: str | None, map_phase="live", round_phase="live", rnd=0, dmg=0, kills=0, hs=0, mine=True,
               map_name="de_mirage", health=100, money=3250, bomb=None, wins=None) -> dict:
    """GSI-Paket wie von CS2 (Aufbau aus echten Paketen: provider, map, round, player mit state/match_stats/weapons)."""
    p = {
        "provider": {"name": "Counter-Strike: Global Offensive", "appid": 730, "version": 14070, "steamid": ME,
                     "timestamp": 1764600000},
        "map": {"mode": "competitive", "name": map_name, "phase": map_phase, "round": rnd,
                "team_ct": {"score": 2, "consecutive_round_losses": 0, "timeouts_remaining": 1},
                "team_t": {"score": 1, "consecutive_round_losses": 2, "timeouts_remaining": 1},
                "round_wins": wins or {"1": "ct_win_elimination", "2": "t_win_bomb", "3": "ct_win_defuse"}},
        "round": {"phase": round_phase, **({"bomb": bomb} if bomb else {})},
        "player": {"steamid": ME if mine else "76561198000000099", "name": "Ich" if mine else "Mitspieler",
                   "observer_slot": 1, "team": "T", "activity": "playing",
                   "match_stats": {"kills": 7, "assists": 2, "deaths": 3, "mvps": 1, "score": 18},
                   "state": {"health": health, "armor": 100, "helmet": True, "flashed": 0, "smoked": 0, "burning": 0,
                             "money": money, "round_kills": kills, "round_killhs": hs, "round_totaldmg": dmg,
                             "equip_value": 4700},
                   "weapons": {"weapon_0": {"name": "weapon_knife_t", "type": "Knife", "state": "holstered"},
                               "weapon_2": {"name": "weapon_ak47", "type": "Rifle", "ammo_clip": 25, "ammo_clip_max": 30,
                                            "ammo_reserve": 90, "state": "active"},
                               "weapon_1": {"name": "weapon_glock", "type": "Pistol", "ammo_clip": 20,
                                            "ammo_clip_max": 20, "ammo_reserve": 120, "state": "holstered"},
                               "weapon_3": {"name": "weapon_flashbang", "type": "Grenade", "ammo_reserve": 2,
                                            "state": "holstered"}}},
        "phase_countdowns": {"phase": round_phase, "phase_ends_in": "12.4"},
    }
    if token is not None:
        p["auth"] = {"token": token}
    return p


def gsi_tests(work: Path) -> None:
    """Game State Integration: Konfigdatei, Empfang nur vom PC mit Token, Ereignis an die Browser, Zustand und
    selbst gezählte Runden (ADR), Hinweise aus den eigenen Schwächen auf der Map."""
    import http.client
    import threading

    # --- GameState direkt: Rundenwechsel, Tod (CS2 zeigt dann den beobachteten Spieler), neues Match
    g = t.GameState()
    seq = [  # (Map-Phase, Runden-Phase, Rundenzähler, Schaden, Kills, HS, eigener Spieler)
        ("warmup", "live", 0, 55, 1, 0, True),        # Aufwärmen zählt nicht
        ("live", "freezetime", 0, 0, 0, 0, True),
        ("live", "live", 0, 80, 1, 1, True),
        ("live", "over", 0, 120, 2, 1, True),
        ("live", "over", 1, 120, 2, 1, True),          # CS2 erhöht den Zähler noch im Rundenende
        ("live", "freezetime", 1, 120, 2, 1, True),    # Kaufzeit: alte Werte stehen noch da, zählen nicht
        ("live", "live", 1, 30, 0, 0, True),
        ("live", "live", 1, 0, 0, 0, False),           # tot: Werte eines Mitspielers dürfen nicht zählen
        ("live", "over", 1, 260, 3, 3, False),
        ("live", "freezetime", 2, 0, 0, 0, True),
    ]
    snaps = [g.update(gsi_packet(None, a, b, r, d, k, h, mine))[0] for a, b, r, d, k, h, mine in seq]
    s = snaps[-1]
    check(s["rounds"] == [[1, 120, 2, 1], [2, 30, 0, 0]], f"GSI: Runden falsch mitgezählt {s['rounds']}")
    check(s["adr"] == 75.0 and s["adr_n"] == 2 and s["hs"] == 0.5 and s["round"]["n"] == 3,
          f"GSI: ADR {s['adr']} über {s['adr_n']}, HS {s['hs']}, Runde {s['round']['n']}")
    check(snaps[3]["adr"] == 120.0 and snaps[3]["adr_n"] == 1 and snaps[2]["adr"] is None,
          "GSI: laufende Runde zählt erst ab Rundenende")
    check(snaps[7]["spec"] == "Mitspieler" and snaps[7]["me"]["name"] == "Ich" and snaps[7]["me"]["rdmg"] == 30,
          "GSI: beobachteter Spieler statt eigener Werte")
    me = s["me"]
    check([w["name"] for w in me["weapons"]] == ["knife_t", "glock", "ak47", "flashbang"]
          and me["weapons"][2]["active"] and me["weapons"][2]["clip"] == 25 and me["weapons"][3]["reserve"] == 2,
          f"GSI: Waffen {me['weapons']}")
    check(me["money"] == 3250 and me["equip"] == 4700 and me["helmet"] and me["team"] == "T"
          and me["stats"] == {"k": 7, "a": 2, "d": 3, "mvps": 1, "score": 18}, f"GSI: eigener Stand {me}")
    m = s["map"]
    check(m["name"] == "de_mirage" and m["ct"] == 2 and m["t"] == 1 and m["t_loss"] == 2
          and m["wins"] == ["ct_win_elimination", "t_win_bomb", "ct_win_defuse"], f"GSI: Map {m}")
    # Ungenutzte Granaten: erstes Rundenende-Paket lebend (Runde 1: Flash ×2), Runde 2 tot/zugeschaut -> nicht gezählt
    check(snaps[3]["nades"]["now"] == {"flashbang": 2} and snaps[2]["nades"]["now"] is None
          and s["nades"] == {"rounds": 1, "left": 2, "with": 1, "now": None}, f"GSI: Granaten {snaps[3]['nades']} {s['nades']}")
    g2 = t.GameState()
    for pk in (gsi_packet(None, "live", "live", 0), gsi_packet(None, "live", "over", 0, health=0),
               gsi_packet(None, "live", "over", 0)):    # tot im Rundenende; späteres Paket zählt nicht mehr
        n2 = g2.update(pk)[0]["nades"]
    check(n2["rounds"] == 0 and n2["now"] is None, f"GSI: Granaten tot gezählt {n2}")
    # Spielende: die letzte Runde zählt mit, auch wenn CS2 den Rundenzähler schon erhöht hat
    g3 = t.GameState()
    for pk in (gsi_packet(None, "live", "live", 5, 90, 1, 0), gsi_packet(None, "live", "over", 5, 150, 2, 1),
               gsi_packet(None, "gameover", "over", 6, 150, 2, 1)):
        s3 = g3.update(pk)[0]
    check(s3["adr"] == 150.0 and s3["adr_n"] == 1 and s3["map"]["phase"] == "gameover" and s3["rating"] is not None
          and s3["enemy"] is None, f"GSI: Spielende {s3['adr']} {s3['adr_n']} {s3['enemy']}")
    # Rating-Schätzung: K/D aus match_stats, Mehrfach-Kill aus Runde 1 (2 Kills), Rest einzeln; 3 Runden beendet
    want = round(t.hltv_rating(7, 3, 3, t.Counter({2: 1, 1: 5})), 2)
    check(s["rating"] == want and s["rating_n"] == 3 and not s["rating_full"], f"GSI: Rating {s['rating']} statt {want}")
    check(snaps[0]["rating"] is None, "GSI: Rating im Aufwärmen")
    mid = s["match"]
    s2, new = g.update(gsi_packet(None, "warmup", "live", 0))          # nächstes Match auf derselben Map
    check(new and s2["match"] == mid + 1 and s2["rounds"] == [] and s2["adr"] is None, "GSI: neues Match nicht erkannt")
    s3, new = g.update(gsi_packet(None, "live", "live", 4, map_name="de_inferno"))
    check(new and s3["map"]["name"] == "de_inferno", "GSI: Mapwechsel nicht erkannt")
    s4, new = g.update({"provider": {"steamid": ME}, "player": {"steamid": ME, "activity": "menu"}})
    check(not new and s4["map"] is None and s4["activity"] == "menu", "GSI: Menü ohne Map falsch")
    g.update({"map": "kaputt", "player": [1, 2], "round": None})      # Unsinn darf nicht abstürzen

    # Bombentimer: Zeitpunkt des Legens selbst gemerkt, Restzeit von CS2 (Phase „bomb“) hat Vorrang
    g = t.GameState()
    def bomb(bomb_state, now, cd=None):
        p = gsi_packet(None, "live", "live", 5, bomb=bomb_state)
        p["phase_countdowns"] = {"phase": "bomb", "phase_ends_in": cd} if cd is not None else {"phase": "live", "phase_ends_in": "60.0"}
        s = g.update(p, now=now)[0]
        bt.append(s["bomb_timer"] and s["bomb_timer"]["left"])
        return s["round"]["planted"]
    bt = []
    pl = [bomb(None, 100), bomb("planted", 110), bomb("planted", 115), bomb("planted", 116, "30.0"), bomb("planted", 117),
          bomb("planted", 118, "kaputt"), bomb("defused", 120), bomb("planted", 130)]
    check(pl == [None, 0.0, 5.0, 10.0, 11.0, 12.0, None, 0.0], f"GSI: Bombentimer {pl}")
    # Restzeit für Dashboard und App fertig gerechnet (BOMB_TIMER_S minus Zeit seit dem Legen)
    check(bt == [None] + [t.BOMB_TIMER_S - x if x is not None else None for x in pl[1:]], f"GSI: Bomben-Restzeit {bt}")
    check(t.gsi_bomb({"round": {"bomb": "planted", "planted": 31.5}}) == {"left": 8.5, "timer": t.BOMB_TIMER_S, "kit": 5, "nokit": 10},
          "GSI: Bomben-Grenzen fehlen")
    # Rundenuhr: Phasenbeginn nur, wenn der Wechsel zu sehen war; Kaufzeit wird gemessen; Restzeit von CS2 hat Vorrang
    g = t.GameState()
    def clock(rphase, now, cd=None):
        p = gsi_packet(None, "live", rphase, 5)
        p["phase_countdowns"] = {"phase": rphase, "phase_ends_in": cd} if cd is not None else {}
        s = g.update(p, now=now)[0]
        cl.append(s["clock"] and s["clock"]["left"])
        r = s["round"]
        return r["since"], r["left"], r["freeze_len"]
    cl = []
    ck = [clock("live", 90), clock("over", 95), clock("freezetime", 100), clock("freezetime", 105), clock("live", 117),
          clock("live", 127), clock("live", 128, "80.5"), clock("over", 130, "5")]
    check(ck == [(None, None, None), (0.0, None, None), (0.0, None, None), (5.0, None, None), (0.0, None, 17.0),
                 (10.0, None, 17.0), (11.0, 80.5, 17.0), (0.0, None, 17.0)], f"GSI: Rundenuhr {ck}")
    # Restzeit: ohne gesehenen Beginn keine Uhr, Kaufzeit 15 s (FREEZE_S), danach gemessene Kaufzeit/Rundenzeit,
    # Restzeit von CS2 hat Vorrang, im Rundenende keine Uhr
    R, F = t.ROUND_TIME_S["competitive"], t.FREEZE_S["competitive"]
    check(cl == [None, None, F - 0.0, F - 5.0, R - 0.0, R - 10.0, 80.5, None], f"GSI: Rundenuhr-Restzeit {cl}")
    check(set(t.ROUND_TIME_S) == set(t.FREEZE_S), "GSI: Rundenzeit/Kaufzeit-Modi verschieden")
    clk = lambda **kw: t.gsi_clock({"map": {"phase": "live", "mode": kw.pop("mode", "competitive")},
                                    "round": {"phase": "live", "since": 5.0, "left": None, **kw}})
    check(clk(bomb="planted") is None and clk(mode="deathmatch") is None and clk(phase="freezetime", freeze_len=20.0)["left"] == 15.0,
          "GSI: Rundenuhr mit Bombe/Deathmatch/gemessener Kaufzeit falsch")
    # Kauf-Tipp (buy_tip(), wie zuvor buyTip() im Dashboard): Preise aus BUY_RULES
    B = t.BUY_RULES
    def tip(money, rnd=5, rphase="freezetime", side="T", loss=0, mode="premier", phase="live", n=None):
        m = {"mode": mode, "phase": phase, "round": rnd, "ct_loss": loss, "t_loss": loss}
        b = t.buy_tip({"map": m, "me": {"team": side, "money": money}, "round": {"phase": rphase, "n": n}})
        return b and b["k"]
    full, bonus2 = B["full"]["T"], min(B["loss_base"] + 2 * B["loss_step"], B["loss_max"])
    tk = [tip(800, 0), tip(800, 12), tip(9000, 11), tip(9000, 23), tip(full), tip(full - 1, side="CT", loss=4),
          tip(full - bonus2, loss=2), tip(B["force_min"]), tip(B["force_min"] - 1), tip(9000, 26), tip(9000, 27),
          tip(800, 11, "over", n=12), tip(9000, rphase="live"), tip(9000, phase="warmup"), tip(9000, mode="deathmatch"),
          tip(9000, side=""), tip(800, 12, mode="scrimcomp2v2")]
    # Wingman (8 Runden pro Hälfte): Runde 12 ist weder Pistolenrunde noch letzte vor dem Reset
    check(tk == ["pistol", "pistol", "all", "all", "full", "eco", "eco", "force", "eco", "all", "full",
                 "pistol", None, None, None, None, "eco"], f"GSI: Kauf-Tipp {tk}")
    b = t.buy_tip({"map": {"mode": "premier", "phase": "live", "round": 5, "t_loss": 1}, "me": {"team": "T", "money": 2800},
                   "round": {"phase": "over", "n": 6}})
    check(b["t"].startswith("Nächste Runde: ") and "$4.700" in b["t"] and "$1.900" in b["t"], f"GSI: Kauf-Tipp-Text {b}")
    # Namen schickt CS2 HTML-kodiert (vom Nutzer im echten Spiel gesehen), die Seite kodiert selbst
    p = gsi_packet(None)
    p["player"]["name"] = "-&gt;danzn&lt;- &amp; Co"
    me_name = g.update(p)[0]["me"]["name"]
    p = gsi_packet(None, mine=False)
    p["player"]["name"] = "Ul&quot;ric"
    check(me_name == "->danzn<- & Co" and g.update(p)[0]["spec"] == 'Ul"ric', f"GSI: Name nicht dekodiert {me_name!r}")

    # Gegner-Wirtschaft: Geld pro Spieler aus den Rundenergebnissen nachgerechnet (Werte aus ECON/BUY_RULES)
    E, B = t.ECON, t.BUY_RULES
    ee = lambda r, w, side="T", sc=0, mode="premier": t.enemy_econ(mode, r, w, side, sc)
    T_, CT_ = "t_win_elimination", "ct_win_elimination"
    e = ee(0, {})
    check(e["level"] == "pistol" and e["money"] == E["start"] and e["side"] == "CT", f"GSI Gegner: Pistolenrunde {e}")
    e = ee(1, {1: T_})                                     # Gegner (CT) verlieren die Pistolenrunde
    lost1 = t.loss_bonus(E["start_losses"] + 1) + E["kills_loss"]
    check(e["level"] == "eco" and e["money"] == lost1 and t.loss_bonus(E["start_losses"] + 1) == 1900,
          f"GSI Gegner: Eco nach verlorener Pistolenrunde {e}")
    e = ee(2, {1: T_, 2: "t_win_bomb"})
    check(e["level"] == "full" and e["money"] == lost1 - E["eco_spend"] + 2400 + E["kills_loss"], f"GSI Gegner: Kauf in Runde 3 {e}")
    e = ee(1, {1: CT_})                                    # Gegner gewinnen die Pistolenrunde
    check(e["level"] == "force" and e["money"] == E["win"] + E["kills_win"], f"GSI Gegner: nach gewonnener Pistole {e}")
    e = ee(1, {1: "ct_win_defuse"}, side="CT")             # Gegner (T) verlieren nach gelegter Bombe: Bombenbonus
    check(e["side"] == "T" and e["money"] == 1900 + E["kills_loss"] + E["plant"], f"GSI Gegner: Bombenbonus {e}")
    e = ee(4, {1: T_, 2: T_, 3: CT_, 4: T_})               # Sieg senkt den Zähler um 1 (CS2), nicht auf 0
    check(e["loss"] == E["start_losses"] + 2 and E["win_lowers"] == 1, f"GSI Gegner: Verlustzähler nach Sieg {e}")
    e = ee(11, {i: "ct_win_time" for i in range(1, 12)})
    check(e["level"] == "full" and e["money"] == E["max"] and "Geld-Reset" in e["why"][0], f"GSI Gegner: letzte Runde vor Halbzeit {e}")
    H2 = B["half"]["scrimcomp2v2"]
    check(ee(B["half"]["default"], {i: CT_ for i in range(1, 13)})["level"] == "pistol"
          and ee(H2, {i: CT_ for i in range(1, H2 + 1)}, mode="scrimcomp2v2")["level"] == "pistol"
          and ee(H2, {}, mode="premier")["level"] == "unknown", "GSI Gegner: Halbzeit (MR12, Wingman)")
    e = ee(24, {})
    check(e["level"] == "full" and e["money"] == E["ot_start"], f"GSI Gegner: Verlängerung {e}")
    e = ee(5, {i: T_ for i in range(1, 6)}, sc=12)
    check("Matchpunkt" in e["why"][0], f"GSI Gegner: Matchpunkt {e}")
    check(ee(3, {1: T_, 2: CT_})["level"] == "unknown" and ee(3, {}, side="")is None
          and ee(3, {}, mode="casual") is None, "GSI Gegner: fehlende Runde/Seite/Modus")
    check(t.page_consts()["ANTI_ECO"] == t.ANTI_ECO_MIN, "GSI: Anti-Eco-Grenzen fehlen")
    # Im Snapshot: laufende Runde, im Rundenende die nächste (round_wins von CS2 evtl. noch ohne die letzte Runde)
    g = t.GameState()
    s = g.update(gsi_packet(None, "live", "freezetime", 1, wins={"1": CT_}))[0]
    check(s["enemy"] == t.enemy_econ("competitive", 1, {1: CT_}, "T", 1, 0) and s["enemy"]["level"] == "force",
          f"GSI Gegner: Snapshot Kaufzeit {s['enemy']}")
    p = gsi_packet(None, "live", "over", 1, wins={"1": CT_})
    p["round"]["win_team"] = "T"
    s = g.update(p)[0]
    check(s["enemy"]["round"] == 3 and s["enemy"]["money"] == 1400 + E["kills_loss"] and s["enemy"]["level"] == "eco",
          f"GSI Gegner: Snapshot Rundenende {s['enemy']}")

    # --- Konfigdatei (KeyValues) mit Port, Token und allen Datenblöcken
    kv = t.parse_kv(t.gsi_config_text(8733, "geheim"))["cs2-tracker"]
    check(kv["uri"] == "http://127.0.0.1:8733/api/gsi" and kv["auth"] == {"token": "geheim"}
          and set(kv["data"]) == set(t.GSI_DATA) and all(v == "1" for v in kv["data"].values())
          and float(kv["throttle"]) == t.GSI_THROTTLE and float(kv["heartbeat"]) == t.GSI_HEARTBEAT
          and float(kv["buffer"]) == t.GSI_BUFFER, f"GSI: Konfigdatei {kv}")
    check(not any(k.startswith("allplayers") for k in kv["data"]), "GSI: Zuschauer-Blöcke in der Konfigdatei")

    game = work / "cs2" / "game" / "csgo"
    f = game / "cfg" / t.GSI_FILE
    cfg = t.load_config()
    cfg["gsi_token"] = ""
    t.save_config(cfg)
    con = t.db()
    buf = io.StringIO()
    srv = lan = None

    def req(p, method, path, headers=None, body=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", p, timeout=10)
        c.request(method, path, body=body, headers={"Host": host or f"127.0.0.1:{p}", **(headers or {})})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    try:
        with redirect_stdout(buf):
            srv, live, port = t.start_live(con, cfg, ME, port=0)
            threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
            post = lambda pkt, host=None, raw=None: req(port, "POST", t.GSI_PATH, {"Content-Type": "application/json"},
                                                        raw if raw is not None else json.dumps(pkt).encode(), host)

            code, body = req(port, "GET", t.GSI_PATH)
            st = json.loads(body)
            check(code == 200 and st["state"] is None and st["age"] is None and not st["setup"]["ok"]
                  and st["setup"]["files"] == [{"path": str(f), "exists": False, "ok": False}], f"GSI: Zustand vor Einrichtung {st}")
            check(post(gsi_packet(""))[0] == 403 and post(gsi_packet(None))[0] == 403, "GSI: Paket ohne eingerichtetes Token angenommen")

            # Einrichten nur vom PC mit Kopfzeile (wie alle Aktionen); Token landet in config.json und in der Datei
            check(req(port, "POST", "/api/gsi-setup", {"Content-Type": "application/json"}, b"{}")[0] == 403,
                  "GSI: Einrichtung ohne X-CS2-Tracker")
            code, body = req(port, "POST", "/api/gsi-setup", {t.LIVE_HEADER: "1", "Content-Type": "application/json"}, b"{}")
            st = json.loads(body)
            token = json.loads(t.CONFIG_PATH.read_text(encoding="utf-8")).get("gsi_token") or ""
            check(code == 200 and st["ok"] and st["setup"]["ok"] and len(token) >= 24 and f.is_file()
                  and f.read_text(encoding="utf-8") == t.gsi_config_text(port, token), f"GSI: Einrichtung {code} {st}")
            check("neu starten" in st["msg"], "GSI: Hinweis auf Neustart von CS2 fehlt")

            # Empfang: falsches/fehlendes Token, kaputtes JSON, zu groß, fremder Absender
            q = live.subscribe()
            check(post(gsi_packet("falsch"))[0] == 403 and post(gsi_packet(None))[0] == 403
                  and post(gsi_packet(token[:-1]))[0] == 403, "GSI: falsches Token angenommen")
            check(post(None, raw=b"{kaputt")[0] == 400 and post(None, raw=b"[1]")[0] == 400, "GSI: kaputtes JSON angenommen")
            big = json.dumps(dict(gsi_packet(token), pad="x" * t.GSI_MAX_BYTES)).encode()
            check(post(None, raw=big)[0] == 413, "GSI: zu großes Paket angenommen")
            check(q.empty() and live.game.packets == 0, "GSI: abgewiesenes Paket verarbeitet")
            # CS2 schickt keinen X-CS2-Tracker: angenommen nur mit Token; der Host spielt keine Rolle (siehe _gsi())
            check(post(gsi_packet(token, "live", "freezetime", 3), host="localhost")[0] == 200, "GSI: gültiges Paket abgewiesen")
            ev, data = q.get(timeout=5)
            while ev != "gsi":          # davor kommt die Statusmeldung „CS2 sendet Ingame-Daten.“
                ev, data = q.get(timeout=5)
            check(ev == "gsi" and data["age"] == 0 and data["state"]["map"]["name"] == "de_mirage"
                  and data["state"]["round"]["phase"] == "freezetime", f"GSI: Ereignis {ev} {data}")
            for pkt in (gsi_packet(token, "live", "live", 3, 50, 1, 1), gsi_packet(token, "live", "over", 3, 101, 1, 1, bomb="planted")):
                check(post(pkt)[0] == 200, "GSI: Paket abgewiesen")
            code, body = req(port, "GET", t.GSI_PATH)
            st = json.loads(body)
            s = st["state"]
            check(s["rounds"] == [[4, 101, 1, 1]] and s["adr"] == 101.0 and s["round"]["bomb"] == "planted"
                  and s["round"]["planted"] == 0.0
                  and 0 <= st["age"] < 5 and st["setup"]["ok"] and st["stale_s"] == t.GSI_STALE_S
                  # gelegt im Rundenende: Bombentimer läuft, keine Rundenuhr, Kauf-Tipp für die nächste Runde
                  and s["bomb_timer"]["left"] == t.BOMB_TIMER_S and s["clock"] is None
                  and s["buy"]["t"].startswith("Nächste Runde: "), f"GSI: Zustand über HTTP {st}")
            check("CS2 sendet Ingame-Daten." in buf.getvalue() and "Match auf de_mirage erkannt" in buf.getvalue(),
                  "GSI: Konsolenmeldung fehlt")

            # Hinweise aus den eigenen Schwächen auf der Map (Testdaten aus der Datenbank)
            ms = t.load_matches(con, ME)
            name = ms[0]["map"]
            check(post(gsi_packet(token, "live", "live", 0, map_name=name))[0] == 200, "GSI: Paket abgewiesen")
            here = json.loads(req(port, "GET", t.GSI_PATH)[1])["state"]["here"]
            on = [m for m in ms if m["map"] == name]
            check(here["map"]["n"] == len(on) and here["map"]["won"] == sum(m["result"] == "W" for m in on)
                  and abs(here["map"]["adr"] - sum(m["damage"] for m in on) / sum(m["rounds"] for m in on)) < 1e-9,
                  f"GSI: Map-Bilanz {here['map']}")
            vals = t.metric_values(on)
            allv = t.metric_values(ms)
            for tip in here["tips"]:
                k = tip["key"]
                v, n = vals[k] if tip["map"] else allv[k]
                check(k in t.GSI_TIP_TEXT and n >= t.METRICS[k][4] and t.metric_score(k, v) < 0
                      and tip["value"] == t.metric_fmt(k, v), f"GSI: Hinweis {tip}")
            check(len(here["tips"]) <= t.GSI_TIPS, "GSI: zu viele Hinweise")
            check(abs(here["all"]["rating"] - t.coach_stats(ms)["rating"]) < 1e-9 and here["all"]["n"] == len(ms)
                  and here["goals"] == [], f"GSI: Gesamtschnitt/Ziele {here['all']} {here['goals']}")
            # Todesorte: Summe je Seite = eigene Tode aus positions.d der letzten Matches auf der Map, Zellen sortiert
            dd, used = here["deaths"], [m for m in on if m.get("positions")][-t.GSI_DEATHS_MATCHES:]
            for side, team in (("T", 2), ("CT", 3)):
                raw = [p for m in used for p in m["positions"]["d"] if p[3] == team]
                cl = dd[side]["cells"]
                check(dd[side]["n"] == len(raw) == sum(c[3] for c in cl) and cl == sorted(cl, key=lambda c: -c[3])
                      and all(c[0] % t.GSI_DEATH_CELL == t.GSI_DEATH_CELL // 2 for c in cl), f"GSI: Todesorte {side} {dd[side]}")
            check(dd["matches"] == len(used) and dd["T"]["n"] + dd["CT"]["n"] > 0, f"GSI: Todesorte {dd['matches']}")
            # Laufendes Ziel erscheint, ein abgelaufenes nicht
            g_run = t.add_goal(con, ME, "adr", 80, 5)
            g_old = t.add_goal(con, ME, "hs", 0.5, 1)
            con.execute("UPDATE goals SET start='2000-01-01T00:00' WHERE id=?", (g_old,))
            con.commit()
            live.game.forget_tips()
            gl = json.loads(req(port, "GET", t.GSI_PATH)[1])["state"]["here"]["goals"]
            check(len(gl) == 1 and gl[0]["metric"] == "adr" and gl[0]["target"] == 80 and gl[0]["done"] == 0
                  and gl[0]["matches"] == 5 and gl[0]["higher"] and gl[0]["target_fmt"] == "80", f"GSI: Ziele {gl}")
            t.delete_goal(con, ME, g_run)
            t.delete_goal(con, ME, g_old)
            live.game.forget_tips()
            ae = [m["econ"]["anti_eco"] for m in ms if m.get("econ")]
            check(here["anti_eco"] == [sum(a[0] for a in ae), sum(a[1] for a in ae)] and here["anti_eco"][0] > 0,
                  f"GSI: Anti-Eco-Bilanz {here['anti_eco']}")
            A = t.ANTI_ECO_MIN
            weak = here["anti_eco"][0] >= A["rounds"] and here["anti_eco"][1] / here["anti_eco"][0] < A["rate"]
            check(here["anti_eco_weak"] is weak and t._anti_eco_weak(A["rounds"], 0) and not t._anti_eco_weak(A["rounds"] - 1, 0)
                  and not t._anti_eco_weak(10, 10), f"GSI: Anti-Eco-Schwäche {here['anti_eco']} {here['anti_eco_weak']}")

            # Handy im LAN: Pakete von dort abgewiesen, Zustand lesbar, aber ohne Pfade und ohne Einrichtung
            class Phone(live.handler_cls):
                def __init__(self, request, client_address, server):
                    super().__init__(request, ("192.168.1.50", client_address[1]), server)

            lan = t.LiveServer(("127.0.0.1", 0), Phone)
            threading.Thread(target=lan.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
            lp = lan.server_address[1]
            live.cfg["lan_access"] = True
            live.lan_pair_start()
            dev_token, _ = live.lan_pair(live.pair["pin"], "Testhandy")
            C = {"Cookie": f"{t.LAN_COOKIE}={dev_token}", t.LIVE_HEADER: "1", "Content-Type": "application/json"}
            lan_host = f"192.168.1.20:{lp}"
            n = live.game.packets
            check(req(lp, "POST", t.GSI_PATH, C, json.dumps(gsi_packet(token)).encode(), lan_host)[0] == 403
                  and live.game.packets == n, "GSI: Paket aus dem LAN angenommen")
            code, body = req(lp, "GET", t.GSI_PATH, C, host=lan_host)
            st = json.loads(body)
            check(code == 200 and st["state"]["map"]["name"] == name and "setup" not in st, f"GSI: Handy-Zustand {code}")
            check(req(lp, "POST", "/api/gsi-setup", C, b"{}", lan_host)[0] == 403, "GSI: Einrichtung vom Handy")
            code = req(lp, "GET", "/ingame", {"Cookie": C["Cookie"]}, host=lan_host)[0]
            check(code == 302, f"GSI: /ingame am Handy {code}")

            # Anderer Port beim nächsten Start: Datei wird angepasst, danach nichts mehr zu tun
            msg = t.gsi_sync(live.cfg, port + 1)
            check("angepasst" in msg and f.read_text(encoding="utf-8") == t.gsi_config_text(port + 1, token)
                  and t.gsi_sync(live.cfg, port + 1) == "", f"GSI: Anpassung an neuen Port {msg!r}")
    finally:
        if lan:
            lan.shutdown()
            lan.server_close()
        if srv:
            live.stop.set()
            srv.shutdown()
            srv.server_close()
        con.close()
        cfg = t.load_config()
        cfg["gsi_token"], cfg["lan_access"], cfg["lan_devices"] = "", False, []
        t.save_config(cfg)
    check("Fehler im Hintergrund" not in buf.getvalue(), "GSI: Fehler im Hintergrund-Thread\n" + buf.getvalue()[-800:])


def coach_tests(work: Path) -> None:
    """KI-Coach mit einem OpenAI-kompatiblen Attrappen-Server: Fakten, Zahlenprüfung mit Nachfrage, Speicherung,
    Fehler, Live-Server (von Hand, automatisch für neue Matches, nicht bei laufendem CS2)."""
    import http.client
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    # Zahlen erkennen und prüfen
    nums = [(v, d) for v, d, _ in t._numbers("Rating 1,35 und 0.84, CS 18.638, 65 %, 1v3, Runde 14, -2,5°")]
    check(nums == [(1.35, 2), (0.84, 2), (18638.0, 0), (65.0, 0), (1.0, 0), (14.0, 0), (-2.5, 1)], f"_numbers(): {nums}")
    facts = "Rating: 1,353 (Schnitt 0,94)\nADR: 101\nRunde 14: gestorben\nCS Rating: 18638"
    check(t.coach_unchecked("**Rating 1,35** statt 0,94, ADR 101, Runde 14, 18.638, 3 Punkte, 1v2", facts) == [],
          "coach_unchecked(): gültige Zahlen beanstandet")
    bad = t.coach_unchecked("Rating 1,36, ADR 120, Runde 15", facts)
    check(bad == ["1,36", "120", "15"], f"coach_unchecked(): {bad}")

    # Fakten-Paket aus den Testdaten
    con = t.db()
    ms = []
    for f, d in con.execute("SELECT file, data FROM matches"):
        m = json.loads(d)
        m["file"] = f
        ms.append(m)
    ms.sort(key=lambda m: m["date"])
    last = ms[-1]
    fx = t.coach_facts(last, ms)
    check("None" not in fx and "nan" not in fx.lower() and f"{last['rounds_won']}:{last['rounds_lost']}" in fx
          and f"Schnitt deiner {min(len(ms) - 1, t.COACH_BASE_N)} Matches davor" in fx and "## Auffällige Runden" in fx,
          "coach_facts(): Fakten unvollständig\n" + fx[:400])
    check(f"Kills/Tode/Assists: {last['kills']}/{last['deaths']}/{last['assists']}" in fx, "coach_facts(): K/D/A falsch")
    check("Schnitt" not in t.coach_facts(ms[0], ms), "coach_facts(): erstes Match darf keinen Schnitt haben")

    # Attrappe eines KI-Servers: erste Antwort mit erfundener Zahl, nach der Nachfrage korrekt
    calls: list[dict] = []
    mode = {"bad_first": True, "always_bad": False, "status": 200}

    class Ai(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(body)
            if mode["status"] != 200:
                self.send_response(mode["status"])
                self.end_headers()
                self.wfile.write(b'{"error":"model not found"}')
                return
            user = body["messages"][1]["content"]
            k = re.search(r"Kills/Tode/Assists: (\d+)/", user).group(1)
            retry = len(body["messages"]) > 2
            if mode["always_bad"]:
                text = "Rating 9,99"
            else:
                text = (f"<think>intern</think>**Allein gestorben**\nDu hast {k} Kills.\n- Übung: näher am Team, Runde 1"
                        + ("" if retry or not mode["bad_first"] else "\nRating 9,99 war schwach.") + "\n**Gut:** Aim")
            out = json.dumps({"choices": [{"message": {"role": "assistant", "content": text}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    ai = ThreadingHTTPServer(("127.0.0.1", 0), Ai)
    threading.Thread(target=ai.serve_forever, daemon=True).start()
    cfg = dict(t.load_config(), coach_model="test-modell", coach_url=f"http://127.0.0.1:{ai.server_address[1]}/v1")
    try:
        m, rep = t.coach_match(con, cfg, ME)
        check(m["file"] == last["file"] and len(calls) == 2 and rep["unchecked"] == [] and "9,99" not in rep["text"]
              and "<think>" not in rep["text"] and calls[0]["model"] == "test-modell"
              and calls[0]["messages"][0]["role"] == "system" and "9,99" in calls[1]["messages"][3]["content"],
              f"coach_match(): Nachfrage bei erfundener Zahl ({len(calls)} Aufrufe, {rep['unchecked']})")
        row = con.execute("SELECT model, text FROM coach WHERE demo_key=(SELECT demo_key FROM matches WHERE file=?)",
                          (last["file"],)).fetchone()
        check(row and row[0] == "test-modell" and row[1] == rep["text"], "coach_match(): Bericht nicht gespeichert")
        pay = t.dashboard_payload(con, ME)
        mc = next(x for x in pay["matches"] if x["file"] == last["file"]).get("coach") or {}
        check(mc.get("text") == rep["text"] and sum(1 for x in pay["matches"] if x.get("coach")) == 1,
              "dashboard_payload(): Coach-Bericht fehlt")
        # Bleibt die erfundene Zahl auch nach der Nachfrage, wird sie gemeldet
        calls.clear()
        mode["always_bad"] = True
        _, rep = t.coach_match(con, cfg, ME, ms[0]["file"])
        mode["always_bad"] = False
        check(len(calls) == 2 and rep["unchecked"] == ["9,99"], f"coach_match(): ungeprüfte Zahl {rep['unchecked']}")
        # Fehler: Modell fehlt (404), kein Server, kein Modell eingestellt
        mode["status"] = 404
        for c, want in ((cfg, "nicht gefunden"), (dict(cfg, coach_url="http://127.0.0.1:9/v1"), "Kein KI-Server"),
                        (dict(cfg, coach_model=""), "Kein Modell")):
            try:
                t.coach_match(con, c, ME)
                check(False, f"coach_match(): Fehler „{want}“ erwartet")
            except t.CoachError as e:
                check(want in str(e), f"coach_match(): Fehlertext „{e}“ statt „{want}“")
        mode["status"] = 200
        con.execute("DELETE FROM coach")
        con.commit()

        # Live-Server: von Hand, bei laufendem CS2, automatisch für ein neues Match
        old = (t.LIVE_SCAN_S, t.LIVE_SETTLE_S, t.cs2_running, t.download_subprocess)
        cs2 = [False]
        t.LIVE_SCAN_S, t.LIVE_SETTLE_S = 0.2, 0
        t.cs2_running = lambda: cs2[0]
        t.download_subprocess = lambda: None
        copy = work / "demos" / "coach_neu.dem"
        srv = None
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                srv, live, port = t.start_live(con, cfg, ME, port=0)
                threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
                q = live.subscribe()
                events: list = []

                def got(state, file):
                    end = time.time() + 30
                    while time.time() < end:
                        try:
                            ev, d = q.get(timeout=0.2)
                        except Exception:
                            continue
                        events.append((ev, d))
                        if ev == "coach" and d.get("state") == state and d.get("file") == file:
                            return True
                    return False

                def post(path, obj):
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                    c.request("POST", path, body=json.dumps(obj).encode(),
                              headers={"Host": f"127.0.0.1:{port}", t.LIVE_HEADER: "1", "Content-Type": "application/json"})
                    r = c.getresponse()
                    r.read()
                    c.close()
                    return r.status

                check(live.snapshot()["coach_model"] == "test-modell", "Live: Status ohne coach_model")
                check(post("/api/coach", {"file": last["file"]}) == 200 and got("done", last["file"]),
                      "Live: Coach von Hand nicht fertig geworden")
                d = json.loads(live.payload)
                check((next(x for x in d["matches"] if x["file"] == last["file"]).get("coach") or {}).get("text"),
                      "Live: /api/data ohne Coach-Bericht")
                cs2[0] = True
                check(post("/api/coach", {"file": last["file"]}) == 200 and got("error", last["file"])
                      and "CS2 läuft" in events[-1][1]["msg"], "Live: Coach trotz laufendem CS2")
                check(post("/api/coach", {"file": 5}) == 400, "Live: ungültige Coach-Anfrage angenommen")
                # Neues Match bei laufendem CS2 -> Bericht wartet und kommt nach dem Schließen
                n = len(calls)
                src = next(x for x in sorted((work / "demos").iterdir()) if x.name.endswith(".dem"))
                shutil.copy(src, copy)
                end = time.time() + 30
                while time.time() < end and copy.name not in live.coach_wait:
                    time.sleep(0.05)
                check(copy.name in live.coach_wait and len(calls) == n, "Live: Coach für neues Match lief trotz CS2")
                cs2[0] = False
                check(got("done", copy.name), "Live: Coach nach dem Schließen von CS2 nicht nachgeholt")
        finally:
            if srv:
                live.stop.set()
                srv.shutdown()
                srv.server_close()
            t.LIVE_SCAN_S, t.LIVE_SETTLE_S, t.cs2_running, t.download_subprocess = old
            time.sleep(1.2)     # Hintergrund-Threads beenden ihre Runde
            copy.unlink(missing_ok=True)
            con.execute("DELETE FROM matches WHERE file=?", (copy.name,))
            con.execute("DELETE FROM walk WHERE demo_key LIKE ?", (copy.name + "|%",))
            con.execute("DELETE FROM coach")
            con.commit()
        check("Fehler im Hintergrund" not in buf.getvalue() and "KI-Coach: Fehler" not in buf.getvalue(),
              "Live-Coach: Fehler im Hintergrund\n" + buf.getvalue()[-800:])
    finally:
        ai.shutdown()
        ai.server_close()
        con.close()



def overview_tests(work: Path) -> None:
    """Gesamtbild und Ziele: Kennzahlen gegen Rohsummen, Auswahl der Schwächen, Ziel-Vorschlag, Fortschritt,
    Speicherung, Live-API (Ziel anlegen/löschen, Gesamtbild erzeugen)."""
    import http.client
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    con = t.db()
    ms = t.load_matches(con, ME)
    mv = t.metric_values(ms)
    s = lambda k: sum(m.get(k) or 0 for m in ms)
    check(abs(mv["hs"][0] - s("hs") / s("kills")) < 1e-9 and mv["hs"][1] == s("kills"), f"metric_values(): hs {mv['hs']}")
    check(abs(mv["kast"][0] - s("kast_rounds") / s("rounds")) < 1e-9 and mv["rating"][1] == len(ms), "metric_values(): kast/rating")
    ctx = [c for m in ms for c in m.get("death_ctx") or []]
    known = [c for c in ctx if c[2] is not None and c[2] >= 0]
    check(mv["alone"] == (sum(1 for c in known if c[2] > t.ALONE_M) / len(known), len(known)), f"metric_values(): alone {mv['alone']}")
    thrown = sum((m.get("flash") or {}).get("thrown", 0) for m in ms)
    check(abs(mv["flash_rate"][0] - thrown / sum(m["rounds"] for m in ms if m.get("flash"))) < 1e-9, "metric_values(): flash_rate")
    check(all(k in mv for k in t.METRICS), "metric_values(): Kennzahl fehlt")

    # Ziel-Vorschlag: halber Weg zum Richtwert, Richtung Richtwert gerundet; nah dran = Richtwert
    check(t.suggest_goal("alone", 0.50)["target"] == 0.42, f"suggest_goal(alone): {t.suggest_goal('alone', 0.50)}")
    check(t.suggest_goal("first", 0.105)["target"] == 0.18, f"suggest_goal(first): {t.suggest_goal('first', 0.105)}")
    check(t.suggest_goal("kast", 0.66)["target"] == 0.70 and t.suggest_goal("cp_v", 4.0)["target"] == 2.7,
          f"suggest_goal(): {t.suggest_goal('kast', 0.66)} {t.suggest_goal('cp_v', 4.0)}")
    check(t._de(-0.04, 1) == "0,0" and t._de(-0.4, 1) == "-0,4", "_de(): -0,0")

    fd = t.overview_findings(ms)
    check(all(r["score"] < 0 for r in fd["weak"]) and all(r["score"] >= t.OVERVIEW_STRONG for r in fd["strong"])
          and [r["score"] * r["conf"] for r in fd["weak"]] == sorted(r["score"] * r["conf"] for r in fd["weak"]),
          "overview_findings(): Auswahl/Reihenfolge falsch")
    check(not fd["weak"] or fd["goal"]["metric"] == fd["weak"][0]["key"], "overview_findings(): Ziel nicht zur größten Schwäche")
    if len(ms) >= 2 * t.OVERVIEW_TREND_MIN:   # Trend = neuere gegen ältere Hälfte
        check(fd["mode"] == "hälfte" and len(fd["prev"]) == len(ms) // 2 and any(r["trend"] for r in fd["rows"]),
              f"overview_findings(): Trend {fd['mode']} {len(fd['prev'])}")
    else:
        check(fd["prev"] == [] and not any(r["trend"] for r in fd["rows"]), "overview_findings(): Trend ohne genug Matches")
    half = t.overview_findings(ms + [dict(m, date=m["date"] + "x") for m in ms])   # doppelt -> genug für Hälften
    check(half["mode"] == "hälfte" and any(r["trend"] for r in half["rows"]), "overview_findings(): Hälften-Trend fehlt")
    facts, _ = t.overview_facts(ms)
    check("## Größte Schwächen" in facts and "## Stärken" in facts and f"die letzten {len(ms)} Matches" in facts
          and "Achtung: nur" in facts and "None" not in facts, "overview_facts(): Abschnitte fehlen\n" + facts[:300])

    # Ziele: Fortschritt über die Matches nach dem Start
    start = ms[3]["date"]
    g = t.goal_progress({"metric": "hs", "target": 0.0, "matches": 2, "start": start}, ms)
    after = [m for m in ms if m["date"] > start][:2]
    check(g["done"] == 2 and abs(g["value"] - t.metric_values(after)["hs"][0]) < 1e-9 and g["status"] == "erreicht",
          f"goal_progress(): {g}")
    g = t.goal_progress({"metric": "alone", "target": -1.0, "matches": 50, "start": start}, ms)
    check(g["status"] == "läuft" and not g["on_track"], f"goal_progress(): läuft {g['status']}")
    check(t.goal_progress({"metric": "hs", "target": 2.0, "matches": 1, "start": ms[-2]["date"]}, ms)["status"] == "verfehlt",
          "goal_progress(): verfehlt")
    for bad in (("xyz", 1, 10), ("hs", float("nan"), 10), ("hs", 0.5, 0), ("hs", 0.5, 99)):
        try:
            t.add_goal(con, ME, *bad)
            check(False, f"add_goal(): {bad} angenommen")
        except ValueError:
            pass
    gid = t.add_goal(con, ME, "first", 0.3, 5)
    gl = t.goals_list(con, ME)
    check(len(gl) == 1 and gl[0]["id"] == gid and gl[0]["status"] == "läuft" and gl[0]["done"] == 0, f"goals_list(): {gl}")
    t.delete_goal(con, ME, gid)
    check(t.goals_list(con, ME) == [], "delete_goal()")

    # Gesamtbild mit Attrappe eines KI-Servers
    seen: list[str] = []

    class Ai(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            user = body["messages"][1]["content"]
            seen.append(user)
            first = re.search(r"^1\. (.+?): ([\d,]+ ?%?)", user, re.M)
            text = (f"**Hauptschwerpunkt:** {first.group(1)} liegt bei {first.group(2)}." if first else "**Gut:** alles gut")
            out = json.dumps({"choices": [{"message": {"content": text}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    ai = ThreadingHTTPServer(("127.0.0.1", 0), Ai)
    threading.Thread(target=ai.serve_forever, daemon=True).start()
    cfg = dict(t.load_config(), coach_model="test-modell", coach_url=f"http://127.0.0.1:{ai.server_address[1]}/v1")
    old_min = t.OVERVIEW_MIN
    try:
        try:
            t.coach_overview(con, cfg, ME)
            check(len(ms) >= t.OVERVIEW_MIN, "coach_overview(): zu wenige Matches nicht abgewiesen")
        except t.CoachError as e:
            check("mindestens" in str(e), f"coach_overview(): {e}")
        t.OVERVIEW_MIN = 4
        check(t.overview_due(con, ME), "overview_due(): ohne Gesamtbild nicht fällig")
        rep = t.coach_overview(con, cfg, ME)
        check(rep["unchecked"] == [] and rep["matches"] == len(ms) and rep["total"] == len(ms)
              and "Hauptschwerpunkt" in rep["text"], f"coach_overview(): {rep['unchecked']} {rep['text'][:80]}")
        check(not t.overview_due(con, ME), "overview_due(): direkt danach schon wieder fällig")
        pay = t.dashboard_payload(con, ME)
        ov = pay.get("overview") or {}
        check(ov.get("text") == rep["text"] and ov.get("goal") == rep["goal"] and pay["goals"] == []
              and "metrics" not in pay, "dashboard_payload(): Gesamtbild/Ziele fehlen")

        # Live: Ziel anlegen und löschen, Gesamtbild auf Anfrage
        old = (t.LIVE_SCAN_S, t.cs2_running, t.download_subprocess)
        t.LIVE_SCAN_S, t.cs2_running, t.download_subprocess = 0.2, (lambda: False), (lambda: None)
        srv = None
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                srv, live, port = t.start_live(con, cfg, ME, port=0)
                threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
                q = live.subscribe()

                def post(path, obj):
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                    c.request("POST", path, body=json.dumps(obj).encode(),
                              headers={"Host": f"127.0.0.1:{port}", t.LIVE_HEADER: "1", "Content-Type": "application/json"})
                    r = c.getresponse()
                    r.read()
                    c.close()
                    return r.status

                def wait_event(pred):
                    end = time.time() + 30
                    while time.time() < end:
                        try:
                            ev, d = q.get(timeout=0.2)
                        except Exception:
                            continue
                        if pred(ev, d):
                            return True
                    return False

                v0 = live.version
                check(post("/api/goal", {"metric": "hs", "target": 0.5, "matches": 3, "coach": True}) == 200
                      and live.version == v0 + 1, "Live: Ziel anlegen")
                goals = json.loads(live.payload)["goals"]
                check(len(goals) == 1 and goals[0]["source"] == "coach" and goals[0]["matches"] == 3, f"Live: Ziele {goals}")
                check(post("/api/goal", {"metric": "gibtsnicht", "target": 1}) == 400
                      and post("/api/goal", {"metric": "hs"}) == 400, "Live: ungültiges Ziel angenommen")
                check(post("/api/goal", {"delete": goals[0]["id"]}) == 200 and json.loads(live.payload)["goals"] == [],
                      "Live: Ziel löschen")
                n = len(seen)
                check(post("/api/overview", {}) == 200 and wait_event(
                    lambda ev, d: ev == "coach" and d.get("file") == t.OVERVIEW_JOB and d.get("state") == "done")
                      and len(seen) == n + 1, "Live: Gesamtbild auf Anfrage")
                check((json.loads(live.payload).get("overview") or {}).get("text"), "Live: /api/data ohne Gesamtbild")
        finally:
            if srv:
                live.stop.set()
                srv.shutdown()
                srv.server_close()
            t.LIVE_SCAN_S, t.cs2_running, t.download_subprocess = old
            time.sleep(1.2)
        check("Fehler" not in buf.getvalue(), "Live-Gesamtbild: Fehler\n" + buf.getvalue()[-600:])
    finally:
        t.OVERVIEW_MIN = old_min
        con.execute("DELETE FROM coach_overview")
        con.execute("DELETE FROM goals")
        con.commit()
        con.close()
        ai.shutdown()
        ai.server_close()


def backup_tests(work: Path) -> None:
    """Sicherung, Wiederherstellung, Aufräumen und automatische Sicherung vor einer neuen Datenversion."""
    import builtins
    import zipfile

    con = t.db()
    snap = lambda: sorted(con.execute("SELECT * FROM matches")) + sorted(con.execute("SELECT * FROM walk"))
    files = lambda: {f.name: f.read_bytes() for f in t.REPLAY_DIR.iterdir()} if t.REPLAY_DIR.is_dir() else {}
    before, rp = snap(), files()
    path = t.make_backup(con)
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
    check(t.backup_info(path).get("matches") == COUNT and len([n for n in names if n.startswith("replays/")]) == len(rp) > 0,
          f"make_backup(): {t.backup_info(path)}, {len(names)} Dateien")
    # Daten verlieren und zurückspielen
    con.execute("DELETE FROM matches")
    con.execute("DELETE FROM walk")
    con.commit()
    victim = sorted(rp)[0]
    (t.REPLAY_DIR / victim).unlink()
    (t.REPLAY_DIR / "fremd.js").write_text("x", encoding="utf-8")
    check(t.restore_backup(con, path) == COUNT and snap() == before and files() == rp, "restore_backup(): Stand nicht gleich")
    # Interaktiv: Auswahl 1 (neueste) + 'ja' -> vorher automatische Sicherung des aktuellen Stands
    answers = iter(["1", "ja"])
    old_input = builtins.input
    builtins.input = lambda *_: next(answers)
    try:
        with redirect_stdout(io.StringIO()):
            ok = t.choose_and_restore(con, "")
    finally:
        builtins.input = old_input
    check(ok and any(p.stem.endswith("_vor_wiederherstellung") for p in t.list_backups()) and snap() == before,
          "choose_and_restore(): keine Sicherung vorher oder Stand falsch")
    # Aufräumen: nur automatische Sicherungen, die neuesten bleiben
    for _ in range(t.BACKUP_KEEP + 2):
        t.make_backup(con, "vor_test")
    t.prune_backups()
    left = t.list_backups()
    check(sum(1 for p in left if not p.stem.endswith("_manuell")) == t.BACKUP_KEEP
          and any(p == path for p in left), f"prune_backups(): {[p.name for p in left]}")
    # Neue Datenversion: vor dem Überschreiben sichern, aber nur einmal
    old = con.execute("SELECT demo_key, data FROM matches ORDER BY demo_key LIMIT 1").fetchone()
    for _ in range(2):
        m = json.loads(con.execute("SELECT data FROM matches WHERE demo_key=?", (old[0],)).fetchone()[0])
        m["v"] = t.DATA_VERSION - 1
        con.execute("UPDATE matches SET data=? WHERE demo_key=?", (json.dumps(m), old[0]))
        con.commit()
        run_tracker(work)
    con.close()
    con = t.db()
    tag = f"_vor_version_{t.DATA_VERSION}"
    m = json.loads(con.execute("SELECT data FROM matches WHERE demo_key=?", (old[0],)).fetchone()[0])
    check(sum(1 for p in t.list_backups() if p.stem.endswith(tag)) == 1 and m.get("v") == t.DATA_VERSION,
          f"Sicherung vor neuer Datenversion: {[p.name for p in t.list_backups()]}")
    con.close()


def match_checks(name: str, m: dict, demo: dict, path: Path | None = None) -> None:
    ev = demo["events"]
    p = f"{name}: "
    n = m["rounds"]
    start = max(e["tick"] for e in ev["round_announce_match_start"])
    raw_kills = sum(1 for d in ev["player_death"] if str(d["attacker_steamid"]) == ME and d["tick"] >= start)
    raw_deaths = sum(1 for d in ev["player_death"] if str(d["user_steamid"]) == ME and d["tick"] >= start)
    death_ctx_checks(p, m, demo, start)
    spray_checks(p, m, demo)
    replay_hit_checks(p, m, demo, start)
    if path is not None:
        nade_checks(p, m, demo, path, start)
    check(m.get("v") == t.DATA_VERSION, p + "falsche Datenversion")
    check(n == len(ev["round_end"]), p + f"Runden {n} statt {len(ev['round_end'])}")
    check(m["kills"] == raw_kills, p + f"Kills {m['kills']} statt {raw_kills} (Warmup oder Rundengrenzen?)")
    check(m["deaths"] == raw_deaths, p + f"Tode {m['deaths']} statt {raw_deaths}")
    check(m["rounds_won"] + m["rounds_lost"] == n and len(m["rounds_detail"]) == n, p + "Rundenzahl inkonsistent")
    check(m["t_rounds"] + m["ct_rounds"] == n and m["t_kills"] + m["ct_kills"] == m["kills"], p + "T/CT-Summen")
    check(m["hs"] <= m["kills"] and m["kast_rounds"] <= n, p + "HS/KAST über Maximum")
    check(sum(r["k"] for r in m["rounds_detail"]) == m["kills"], p + "Kills in rounds_detail")
    # Rundenausgang und Bombe (ab Datenversion 21): aus den Roh-Events nachgerechnet
    raw_ends = sorted((e for e in ev["round_end"] if e["tick"] >= start), key=lambda e: e["tick"])
    want = [{"bomb_exploded": "explode", "bomb_defused": "defuse", "t_killed": "elim", "ct_killed": "elim",
             "target_saved": "time", "time_ran_out": "time"}.get(e.get("reason"), "") for e in raw_ends]
    check([r.get("o") for r in m["rounds_detail"]] == want, p + "Rundenausgang (o) passt nicht zu round_end.reason")
    check([t.round_outcome(v) for v in (7, 1.0, "CT_Killed", "time_ran_out", None, "draw")]
          == ["defuse", "explode", "elim", "time", "", ""], p + "round_outcome(): Zahlen-/Textcodes falsch übersetzt")
    bounds = sorted({e["tick"] for e in ev["round_officially_ended"] if e["tick"] >= start})
    want_pl = {sum(b < e["tick"] for b in bounds) for e in ev["bomb_planted"] if e["tick"] >= start}
    check({i for i, r in enumerate(m["rounds_detail"]) if r.get("pl")} == want_pl & set(range(n)),
          p + "Runden mit gelegter Bombe (pl)")
    check(m["entry_k_won"] <= m["entry_kills"] and m["entry_d_won"] <= m["entry_deaths"], p + "Opening-Siege")
    check(m["traded_deaths"] <= m["deaths"], p + "mehr getradete Tode als Tode")
    dw, dl = (sum(b[i] for b in m["duels"]) for i in (0, 1))
    check((dw, dl) == (m["kills"], m["deaths"]), p + f"Distanz-Duelle {dw}/{dl} statt Kills/Tode")
    ww, wl = sum(x[0] for x in m["wduels"].values()), sum(x[1] for x in m["wduels"].values())
    check((ww, wl) == (m["kills"], m["deaths"]), p + f"Waffen-Duelle {ww}/{wl} statt Kills/Tode")
    check(all(x[0] == sum(b[0] for b in x[2]) and x[1] == sum(b[1] for b in x[2]) for x in m["wduels"].values()),
          p + "Waffen-Duelle: Distanzklassen ergeben nicht die Summe")
    ow, ol = sum(x[0] for x in m["oduels"].values()), sum(x[1] for x in m["oduels"].values())
    check((ow, ol) == (m["kills"], m["deaths"]), p + "Duelle nach Gegnerwaffe")
    by = m["econ"]["by"]
    tot = [sum(v[i] for v in by.values()) for i in range(5)]
    check(tot[0] == n, p + f"Kaufarten decken {tot[0]} von {n} Runden ab")
    check(tot[1:4] == [m["rounds_won"], m["kills"], m["deaths"]] and tot[4] == m["damage"], p + "Kaufarten-Summen")
    check(by.get("pistol", [0])[0] == 2, p + "nicht genau 2 Pistolenrunden")
    f = m["flash"]
    check(f["effective"] <= f["thrown"] and f["enemies"] >= f["effective"], p + "Flash-Werte inkonsistent")
    my_flashes = sum(1 for e in ev["flashbang_detonate"] if str(e["user_steamid"]) == ME and e["tick"] >= start)
    check(f["thrown"] == my_flashes, p + f"Flashes {f['thrown']} statt {my_flashes}")
    faceit = "faceit" in demo.get("server", "").lower()
    expected_mode = "faceit" if faceit else {11: "premier", 12: "competitive"}[ev["rank_update"][0]["rank_type_id"]]
    check(m.get("mode") == expected_mode, p + f"Match-Art {m.get('mode')} statt {expected_mode}")
    if faceit:
        check(m.get("cs") is None, p + "FACEIT-Match sollte kein CS Rating haben")
        return
    ru = {str(e["user_steamid"]): e for e in ev.get("rank_update", [])}
    mine = ru.get(ME)
    cs = m.get("cs")
    check(mine is not None and cs is not None and (cs["type"], cs["old"], cs["new"]) ==
          (mine["rank_type_id"], mine["rank_old"], mine["rank_new"]), p + f"CS Rating {cs} passt nicht zu den Rohdaten")
    check(all(pl.get("cs", {}).get("new") == ru[pl["id"]]["rank_new"] for pl in m["scoreboard"] if pl["id"] in ru)
          and all("cs" in pl for pl in m["scoreboard"]), p + "Rang im Scoreboard fehlt oder falsch")
    unranked = [pl["cs"] for pl in m["scoreboard"] if pl.get("cs", {}).get("new") == 0]
    check(all(u["change"] is None for u in unranked), p + "Spieler ohne Rating hat eine Rating-Änderung")
    check(len(m["cp"]) > 0 and all(len(e) == 4 and abs(e[0]) <= 180 and abs(e[1]) <= 90 for e in m["cp"]),
          p + "Crosshair-Daten fehlen oder sind ungültig")


def dashboard_checks(html: str) -> None:
    check("/*__DATA__*/null" not in html and "/*__CONST__*/null" not in html, "Dashboard: Platzhalter nicht ersetzt")
    check('["clips", "Clips"]' in html and 'id="clipsCard"' in html and "renderClips(ms);" in html,
          "Dashboard: Reiter Clips fehlt oder wird nicht gerendert")
    # Handy: Hauptreiter der Leiste unten und Kurznamen müssen echte Reiter sein, Handy-Regeln vorhanden
    tab_keys = set(re.findall(r'\["(\w+)", "[^"]+"\]', html[html.index("const TABS = "):html.index("];", html.index("const TABS = "))]))
    # Live mit Reiter Ingame: 5 Hauptreiter, statisch 4 (Ingame gibt es nur im Live-Server)
    m = re.search(r"const TABS_MAIN = LIVE \? (\[[^\]]*\]) : (\[[^\]]*\]);", html)
    live_keys, main_keys = json.loads(m.group(1)), json.loads(m.group(2))
    short_keys = set(re.findall(r"(\w+):", re.search(r"const TAB_SHORT = \{([^}]*)\}", html).group(1)))
    check('...(LIVE ? [["ingame", "Ingame"]] : [])' in html and live_keys == main_keys[:1] + ["ingame"] + main_keys[1:],
          f"Dashboard: Reiter Ingame nicht nur live oder nicht in der Handy-Leiste {live_keys}")
    check(len(main_keys) == 4 and set(main_keys) <= tab_keys and short_keys <= tab_keys and "overview" in main_keys,
          f"Dashboard: Handy-Reiter {main_keys} / {short_keys} passen nicht zu {sorted(tab_keys)}")
    check("@media(max-width:700px)" in html and 'window.matchMedia("(max-width:700px)")' in html,
          "Dashboard: Handy-Grenze in CSS und JS verschieden")
    check("grid-template-columns:minmax(0,1fr)" in html[:html.index("</style>")].split("main{", 1)[1].split("}", 1)[0],
          "Dashboard: main ohne minmax(0,1fr), breite Tabellen verbreitern die Seite")
    # Handy Stufe 2: Startseite (letztes Match, „Mehr Details“ öffnet und schließt den Rest), Rundenkarte, Replay quer
    check("${N ? lastCard(ms) : formStrip(ms) + tilesHtml}" in html and '<div class="ovmore ' in html
          and '${N ? "</div>" : ""}' in html, "Dashboard: Handy-Startseite oder Bereich „Mehr Details“ fehlt")
    check('id="rsel"' in html and "rselShow(" in html and "touchend" in html, "Dashboard: Rundenkarte mit Wischen fehlt")
    check("@media(orientation:landscape) and (max-height:520px)" in html and 'class="modal rpm"' in html
          and "RP.pinch" in html, "Dashboard: Replay quer oder Zwei-Finger-Zoom fehlt")
    # Konstanten kommen aus Python (eine Quelle für Gesamtbild und „Woran du arbeiten kannst“)
    start = html.index("const CONST = ") + len("const CONST = ")
    const = json.JSONDecoder().raw_decode(html.replace("<\\/", "</"), start)[0]
    pc = t.page_consts()
    check(const == json.loads(json.dumps(pc)) and set(const["metrics"]) == set(t.METRICS)
          and all(const["metrics"][k]["ref"] == v[3] and const["metrics"][k]["min"] == v[4] for k, v in t.METRICS.items()),
          "Dashboard: Konstanten weichen von page_consts() ab")
    tips = html[html.index("function tips("):html.index("function drawTrend(")]
    for k in ("hs", "kast", "adr", "entry", "alone", "traded", "over", "first", "moving", "flash_rate", "flash_eff", "cp_v", "cp_h"):
        check(f'REF("{k}")' in tips, f"tips(): Richtwert {k} nicht aus Python")
    check(not re.search(r"[<>]=?\s*(0\.4|0\.7|75|0\.45|0\.35|0\.2|0\.15|0\.25|0\.3|1\.5|6)\b", tips.split("const wd")[0]),
          "tips(): fest eingetragener Richtwert übrig")
    # Ingame-Reiter (nur Live): Kauf-Tipp, Uhr und Bombe aus dem Snapshot (Python rechnet, die App nutzt dieselben Werte)
    ig = html[html.index("function igClockLeft("):html.index("function igPhase(")]
    check('data-tab="ingame"' in html and 'addEventListener("gsi"' in html and "s.buy" in ig and "IG.clock" in ig
          and "IG.bomb_timer" in ig and not re.search(r"\b(4300|4900|1400|3400|2000|500|40|115)\b", ig),
          "Dashboard: Ingame-Reiter fehlt oder Regeln/Zeiten fest im JS")
    # metric_values() und coach_stats() zählen gleich
    con = t.db()
    ms = t.load_matches(con, ME)
    con.close()
    st, mv = t.coach_stats(ms), t.metric_values(ms)
    check(all(mv[k] == (st[k], st["_n"][k]) for k in t.METRICS), "metric_values(): weicht von coach_stats() ab")
    node = shutil.which("node")
    if not node:
        print("  (node nicht gefunden, JavaScript-Syntax wird nicht geprüft)")
        return
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write("\n;\n".join(scripts))
        js = f.name
    res = subprocess.run([node, "--check", js], capture_output=True, text=True)
    Path(js).unlink(missing_ok=True)
    check(res.returncode == 0, "Dashboard: JavaScript-Syntaxfehler\n" + res.stderr[-600:])


class FakeObs:
    """obs-websocket 5 als Attrappe: Handshake, Anmeldung mit SHA-256, Ping, fragmentierte Antwort, Profil- und
    Szenensammlungs-Wechsel verzögert (wie OBS), Aufnahme mit Pause schreibt eine Datei ins Aufnahme-Verzeichnis."""

    def __init__(self, password_file: Path):
        import socket
        import threading
        self.pw_file, self.calls = password_file, []
        self.state = {"profile": "Unbenannt", "profiles": ["Unbenannt"], "coll": "Unbenannt", "colls": ["Unbenannt"],
                      "inputs": [], "params": {}, "dir": "", "rec": None, "muted": set()}
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen()
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        import threading
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._client, args=(c,), daemon=True).start()

    @staticmethod
    def _frame(data: bytes, op: int = 1, fin: bool = True) -> bytes:
        n = len(data)
        head = bytes([(0x80 if fin else 0) | op]) + (bytes([n]) if n < 126 else bytes([126]) + n.to_bytes(2, "big"))
        return head + data

    def _client(self, c):
        import base64, hashlib, threading
        buf = b""
        def read(n):
            nonlocal buf
            while len(buf) < n:
                d = c.recv(65536)
                if not d:
                    raise OSError
                buf += d
            out, buf = buf[:n], buf[n:]
            return out
        def recv():
            b0, b1 = read(2)
            n = b1 & 0x7F
            if n == 126:
                n = int.from_bytes(read(2), "big")
            mask = read(4)
            data = bytes(x ^ mask[i & 3] for i, x in enumerate(read(n)))
            return b0 & 0x0F, data
        try:
            while b"\r\n\r\n" not in buf:
                buf += c.recv(4096)
            head, buf = buf.split(b"\r\n\r\n", 1)
            key = [l.split(b":", 1)[1].strip() for l in head.split(b"\r\n") if l.lower().startswith(b"sec-websocket-key")][0]
            acc = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
            c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      b"Sec-WebSocket-Protocol: obswebsocket.json\r\nSec-WebSocket-Accept: " + acc + b"\r\n\r\n")
            c.sendall(self._frame(json.dumps({"op": 0, "d": {"rpcVersion": 1, "authentication":
                                                              {"challenge": "ch4ll", "salt": "s4lt"}}}).encode()))
            op, data = recv()
            pw = json.loads(self.pw_file.read_text(encoding="utf-8"))["server_password"]
            sec = base64.b64encode(hashlib.sha256((pw + "s4lt").encode()).digest()).decode()
            want = base64.b64encode(hashlib.sha256((sec + "ch4ll").encode()).digest()).decode()
            if json.loads(data)["d"].get("authentication") != want:
                c.sendall(self._frame((4009).to_bytes(2, "big") + b"Authentication failed.", 8))
                return
            c.sendall(self._frame(json.dumps({"op": 2, "d": {"negotiatedRpcVersion": 1}}).encode()))
            n = 0
            while True:
                op, data = recv()
                if op == 10:        # Pong auf unseren Ping
                    self.calls.append(("pong", data))
                    continue
                d = json.loads(data)["d"]
                n += 1
                ok, res = self._handle(d["requestType"], d.get("requestData") or {})
                msg = json.dumps({"op": 7, "d": {"requestType": d["requestType"], "requestId": d["requestId"],
                                                 "requestStatus": {"result": ok, "code": 100 if ok else 204},
                                                 "responseData": res}}).encode()
                if n == 1:
                    c.sendall(self._frame(b"hallo?", 9))          # Ping zwischendurch
                if n == 2:                                          # Antwort in zwei Fragmenten
                    c.sendall(self._frame(msg[:10], 1, False) + self._frame(msg[10:], 0))
                else:
                    c.sendall(self._frame(msg))
        except (OSError, IndexError, ValueError):
            pass
        finally:
            c.close()

    def _later(self, key, value):
        import threading
        threading.Timer(0.3, lambda: self.state.__setitem__(key, value)).start()

    def _handle(self, typ, d):
        import datetime
        s = self.state
        self.calls.append((typ, d))
        if typ == "GetVersion":
            return True, {"obsVersion": "33.0.3"}
        if typ == "GetProfileList":
            return True, {"currentProfileName": s["profile"], "profiles": s["profiles"]}
        if typ in ("CreateProfile", "SetCurrentProfile"):
            name = d["profileName"]
            if typ == "CreateProfile":
                s["profiles"].append(name)
            elif name == "CS2-Tracker":
                s["reloads"] = s.get("reloads", 0) + 1
            def load():   # wie OBS: Ausgabemodus gilt erst ab dem Laden des Profils
                s["loaded_mode"] = s["params"].get((name, "Mode"), "Simple")
                s["profile"] = name
            import threading
            threading.Timer(0.3, load).start()
            return True, {}
        if typ == "GetProfileParameter":
            return True, {"parameterValue": s["params"].get((s["profile"], d["parameterName"]))}
        if typ == "GetSceneCollectionList":
            return True, {"currentSceneCollectionName": s["coll"], "sceneCollections": s["colls"]}
        if typ in ("CreateSceneCollection", "SetCurrentSceneCollection"):
            if typ == "CreateSceneCollection":
                s["colls"].append(d["sceneCollectionName"])
            self._later("coll", d["sceneCollectionName"])
            return True, {}
        if typ == "SetProfileParameter":
            s["params"][(s["profile"], d["parameterName"])] = d["parameterValue"]
            return True, {}
        if typ in ("SetVideoSettings", "SetInputMute"):
            if typ == "SetInputMute":
                s["muted"].add(d["inputName"])
            else:
                s["video"] = d
            return True, {}
        if typ == "SetRecordDirectory":
            s["dir"] = d["recordDirectory"]
            return True, {}
        if typ == "GetCurrentProgramScene":
            return True, {"sceneName": "Szene"}
        if typ == "GetInputList":
            return True, {"inputs": [{"inputName": i} for i in s["inputs"]]}
        if typ == "CreateInput":
            s["inputs"].append(d["inputName"])
            s["input_settings"] = d.get("inputSettings") or {}
            return True, {}
        if typ == "SetInputSettings":
            s["input_settings"] = dict(s.get("input_settings") or {}, **d["inputSettings"])
            return True, {}
        if typ == "GetSpecialInputs":
            return True, {"desktop1": "Desktop-Audio", "desktop2": None, "mic1": "Mikrofon", "mic2": None}
        if typ == "StartRecord":
            if s["rec"]:
                return False, {}
            s["rec"] = "an"
            return True, {}
        if typ in ("PauseRecord", "ResumeRecord"):
            if typ == "PauseRecord" and s.get("loaded_mode") != "Advanced":
                return True, {}            # wie OBS im einfachen Modus: Erfolg melden, aber nicht pausieren
            if not s["rec"] or (s["rec"] == "pause") == (typ == "PauseRecord"):
                return False, {}
            s["rec"] = "pause" if typ == "PauseRecord" else "an"
            return True, {}
        if typ == "GetVideoSettings":
            return True, s.get("video", {})
        if typ == "GetSceneItemId":
            return (True, {"sceneItemId": 1}) if d.get("sourceName") in s["inputs"] else (False, {})
        if typ == "SetSceneItemTransform":
            s["transform"] = d["sceneItemTransform"]
            return True, {}
        if typ == "GetRecordStatus":
            return True, {"outputActive": bool(s["rec"]), "outputPaused": s["rec"] == "pause"}
        if typ == "StopRecord":
            if not s["rec"]:
                return False, {}
            if s["rec"] == "pause":      # wie OBS 33: hebt nur die Pause auf, die Aufnahme hängt danach
                s["rec"] = "hängt"
                return True, {"outputPath": str(Path(s["dir"]) / "haengt.mp4")}
            if s["rec"] == "hängt":
                return True, {"outputPath": str(Path(s["dir"]) / "haengt.mp4")}
            s["rec"] = None
            out = Path(s["dir"]) / f"{datetime.datetime.now():%Y-%m-%d %H-%M-%S-%f}.mp4"
            out.write_bytes(b"\0\0\0\x18ftypmp42" + bytes(range(256)) * 40)
            return True, {"outputPath": str(out)}
        return False, {}

    def close(self):
        self.srv.close()


class FakeVConsole:
    """VConsole von CS2 als Attrappe: CMND-Pakete annehmen, Echo und das Ende des Demo-Ladens als PRNT melden."""

    def __init__(self):
        import socket
        import threading
        self.cmds: list[str] = []
        self.ready_after = -1      # Anzahl Befehle, als „fertig geladen“ gemeldet wurde
        self.players = ["Gegner <1>", "Mitspieler & Co"]   # Kamera-Ziele für spec_next (der Test fügt sich selbst ein)
        self.slot = 0
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen()
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    @staticmethod
    def esc(name: str) -> str:     # CS2 gibt Namen HTML-maskiert aus (->danzn<- wird -&gt;danzn&lt;-)
        return name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    @staticmethod
    def prnt(text: str) -> bytes:
        return t.vcon_chunk(b"PRNT", (7).to_bytes(4, "big") + bytes(24) + text.encode() + b"\0")

    def _accept(self):
        import threading
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._client, args=(c,), daemon=True).start()

    def _client(self, c):
        import struct
        buf = b""
        try:
            c.sendall(t.vcon_chunk(b"AINF", bytes(76)))      # andere Pakete beim Verbinden: überspringen
            # wie echt: Liste aller Konsolenvariablen, größer als 64 KB (Länge braucht 4 Byte), darin „PRNT“ als Text
            c.sendall(t.vcon_chunk(b"CVRB", (b"PRNT\0x" * 20000), 0x0002))
            while True:
                d = c.recv(65536)
                if not d:
                    return
                buf += d
                while len(buf) >= 12 and len(buf) >= struct.unpack(">I", buf[6:10])[0]:
                    n = struct.unpack(">I", buf[6:10])[0]
                    typ, body, buf = buf[:4], buf[12:n], buf[n:]
                    if typ != b"CMND":
                        continue
                    cmd = body.rstrip(b"\0").decode()
                    self.cmds.append(cmd)
                    if cmd.startswith("echo "):
                        c.sendall(self.prnt(cmd[5:] + "\n"))
                    elif cmd.startswith("playdemo"):
                        # wie echte CS2-Ausgabe: zuerst Zeilen, die nicht „fertig geladen“ bedeuten
                        early = (self.prnt("Client 0 'Dan' signon state SIGNONSTATE_FULL -> SIGNONSTATE_NONE\n")
                                 + self.prnt("playing demo from 'replays/x.dem'\n"))
                        c.sendall(early)
                        time.sleep(0.3)
                        self.ready_after = len(self.cmds)
                        p = self.prnt("ChangeGameUIState: CSGO_GAME_UI_STATE_LOADINGSCREEN -> CSGO_GAME_UI_STATE_INGAME\n")
                        c.sendall(p[:17])                         # Paket über zwei TCP-Stücke verteilt
                        c.sendall(p[17:])
                    elif cmd.startswith("demo_gototick"):
                        c.sendall(self.prnt(f"Demo Skipping finished at tick {cmd.split()[1]}\n"))
                    elif cmd == "demo_resume":   # wie echt: CS2 wählt nach dem Sprung selbst einen Spieler
                        self.slot = 0
                        c.sendall(self.prnt(f"Added TrueView prediction for player slot 0 ({self.esc(self.players[0])})\n"))
                    elif cmd == "spec_next":
                        self.slot = (self.slot + 1) % len(self.players)
                        c.sendall(self.prnt(f"Added TrueView prediction for player slot {self.slot} "
                                            f"({self.esc(self.players[self.slot])})\n"))
        except OSError:
            pass
        finally:
            c.close()

    def close(self):
        self.srv.close()


CSDM_FAKE = r"""# Attrappe von „csdm video --config-file“ (CS Demo Manager 3.21.1): schreibt je Abschnitt eine Datei in einen
# Unterordner mit der Video-ID, bei mehreren Abschnitten zusätzlich das zusammengefügte Video; Fortschritt mit ANSI/\r.
import json, os, sys, uuid
from pathlib import Path
if sys.argv[1:2] == ["analyze"]:   # neue Vorstufe: Demo in die CS:DM-Datenbank aufnehmen
    with open(os.environ["CSDM_FAKE_LOG"] + ".analyze", "a", encoding="utf-8") as f:
        f.write(sys.argv[2] + "\n")
    print(json.dumps({"checksum": "fake"}))
    sys.exit(0)
assert sys.argv[1:3] == ["video", "--config-file"], sys.argv
cfg = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
st = Path(os.environ.get("XDG_CONFIG_HOME") or "-") / "csdm" / "settings.json"
cfg["_playback"] = json.loads(st.read_text(encoding="utf-8")).get("playback") if st.is_file() else None
with open(os.environ["CSDM_FAKE_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(cfg) + "\n")
if os.environ.get("CSDM_FAKE_FAIL"):
    log = st.parent / "logs" / "csdm.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as f:
        f.write("Game output: Segmentation fault\nGame process exited with code 139\n")
    print("\x1b[31mError while generating the video\nThe game crashed (CS2PluginVersion 14196)\x1b[0m")
    sys.exit(1)
out = Path(cfg["outputFolderPath"]) / str(uuid.uuid4())
out.mkdir()
seqs = cfg["sequences"]
sys.stdout.write("\x1b[36mRecording %d sequences... 00:01\r" % len(seqs))
for s in seqs:
    (out / f"sequence-{s['number']}-tick-{s['startTick']}-to-{s['endTick']}.mp4").write_bytes(b"fake-csdm seq")
if cfg["concatenateSequences"] and len(seqs) > 1:
    print("Concatenating sequences...")
    (out / (cfg["outputFileName"] + ".mp4")).write_bytes(b"fake-csdm clip")
print("\x1b[32mVideo generated in " + str(out) + "\x1b[0m")
"""


def clip_linux_tests(work: Path) -> None:
    """Linux: OBS-Quelle je nach Sitzung (X11/Wayland), Suche nach CS Demo Manager, Demo-Pfad aus playdemo."""
    class O:
        def __init__(self, kinds):
            self.kinds = kinds

        def call(self, typ, **kw):
            if self.kinds is None:
                raise t.ClipError("unbekannt")
            assert typ == "GetInputKindList" and kw == {"unversioned": True}
            return {"inputKinds": self.kinds}

    old_env = {k: os.environ.get(k) for k in ("WAYLAND_DISPLAY", "XDG_SESSION_TYPE", t.CSDM_ENV)}
    old_plat = sys.platform
    try:
        sys.platform = "linux"
        pw = ["pipewire-screen-capture-source", "pipewire-window-capture-source"]
        for env, kinds, want in (({}, ["xcomposite_input"] + pw, "xcomposite_input"),
                                 ({"WAYLAND_DISPLAY": "wayland-0"}, ["xcomposite_input"] + pw, pw[0]),
                                 ({"XDG_SESSION_TYPE": "wayland"}, pw, pw[0]),
                                 ({}, pw, pw[0]),          # OBS ohne X11-Modul (wie im Issue) auch unter X11
                                 ({}, None, "xcomposite_input"),
                                 ({"WAYLAND_DISPLAY": "w"}, None, pw[0])):
            for k in ("WAYLAND_DISPLAY", "XDG_SESSION_TYPE"):
                os.environ.pop(k, None)
            os.environ.update(env)
            kind, st = t.obs_capture_input(O(kinds))
            check(kind == want and (st.get("ShowCursor") is False or st.get("show_cursor") is False),
                  f"OBS-Quelle unter Linux {env} {kinds}: {kind} {st}")
        try:
            t.obs_capture_input(O(["v4l2_input"]))
            check(False, "OBS ohne Bildschirmquelle nicht gemeldet")
        except t.ClipError:
            pass
        os.environ.pop("WAYLAND_DISPLAY", None)
        os.environ.pop("XDG_SESSION_TYPE", None)
        sys.platform = "win32"
        check(t.obs_capture_input(O(None))[0] == "game_capture", "OBS-Quelle unter Windows")
        sys.platform = old_plat
        # CS Demo Manager: Pfad aus der Umgebungsvariable (nur wenn die Datei existiert)
        app = work / "CS-Demo-Manager-3.21.1.AppImage"
        app.write_bytes(b"")
        os.environ[t.CSDM_ENV] = str(app)
        check(t.csdm_cmd() == [str(app)], f"CS Demo Manager aus {t.CSDM_ENV}: {t.csdm_cmd()}")
        os.environ[t.CSDM_ENV] = str(work / "fehlt.AppImage")
        check(t.csdm_cmd() is None, "CS Demo Manager: fehlende Datei angenommen")
        csdm_steam_tests(work)
        # Demo-Pfad: replays/<Name> aus dem CS2-Ordner, absoluter Pfad, gepackt/fehlend
        rep = work / "cs2" / "game" / "csgo" / "replays"
        rep.mkdir(parents=True)
        (rep / "match730_1.dem").write_bytes(b"x")
        old_find = t.find_cs2_replay_folders
        t.find_cs2_replay_folders = lambda: [rep]
        try:
            check(t.clip_demo_path({"playdemo": t.playdemo_cmd(rep / "match730_1.dem")}) == rep / "match730_1.dem"
                  and t.clip_demo_path({"playdemo": f'playdemo "{app}"'}) == app
                  and t.clip_demo_path({"playdemo": "playdemo replays/fehlt"}) is None
                  and t.clip_demo_path({}) is None, "Clips: Demo-Pfad aus playdemo")
        finally:
            t.find_cs2_replay_folders = old_find
    finally:
        sys.platform = old_plat
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def csdm_steam_tests(work: Path) -> None:
    """CS Demo Manager startet CS2 über den Steam-Client (Issue #6): Einstellungen umschalten und zurücksetzen,
    Startskript (nur unter Linux ausführbar), Absturz-Hinweis nur für neue Log-Zeilen."""
    old = (os.environ.get("XDG_CONFIG_HOME"), t.steam_exe, t.CSDM_STEAM_WAIT_S, sys.platform)
    xdg = work / "xdg-steam"
    st = xdg / "csdm" / "settings.json"
    st.parent.mkdir(parents=True)
    os.environ["XDG_CONFIG_HOME"] = str(xdg)
    try:
        sys.platform = "linux"
        t.steam_exe = lambda: "/usr/bin/steam"
        check(t.csdm_settings_path() == st, f"CS Demo Manager: Einstellungen unter {t.csdm_settings_path()}")
        with t.csdm_steam_start() as sc:              # CS Demo Manager nie geöffnet: nichts tun
            check(sc is None and not st.exists(), "CS Demo Manager: Einstellungen ohne settings.json angelegt")
        for pb in ({"x": 1}, {"customCs2SteamRuntimeScriptLocationEnabled": False, "cs2SteamRuntimeScriptPath": "/a/b"}):
            st.write_text(json.dumps({"playback": pb, "y": [1]}), encoding="utf-8")
            with t.csdm_steam_start() as sc:
                cur = json.loads(st.read_text(encoding="utf-8"))
                check(sc and cur["playback"]["cs2SteamRuntimeScriptPath"] == str(sc)
                      and cur["playback"]["customCs2SteamRuntimeScriptLocationEnabled"] is True and cur["y"] == [1],
                      f"CS Demo Manager: Startskript nicht eingetragen {cur}")
                txt = Path(sc).read_text(encoding="utf-8")
                check("'/usr/bin/steam' -applaunch 730" in txt or "/usr/bin/steam -applaunch 730" in txt,
                      "CS Demo Manager: Steam-Aufruf im Startskript")
            check(json.loads(st.read_text(encoding="utf-8")) == {"playback": pb, "y": [1]},
                  f"CS Demo Manager: Einstellungen nicht wie vorher {pb}")
        own = {"playback": {"customCs2SteamRuntimeScriptLocationEnabled": True, "cs2SteamRuntimeScriptPath": "/mein.sh"}}
        st.write_text(json.dumps(own), encoding="utf-8")
        with t.csdm_steam_start() as sc:
            check(sc is None and json.loads(st.read_text(encoding="utf-8")) == own,
                  "CS Demo Manager: eigenes Runtime-Skript des Nutzers überschrieben")
        st.write_text(json.dumps({"playback": {}}), encoding="utf-8")
        with t.csdm_steam_start(False) as sc:
            check(sc is None and json.loads(st.read_text(encoding="utf-8")) == {"playback": {}},
                  "CS Demo Manager: csdm_steam_start=false nicht beachtet")
        # Absturz-Hinweis: nur was nach dem Start der Aufnahme ins Log kam
        log = st.parent / "logs" / "csdm.log"
        log.parent.mkdir()
        log.write_text("Game process exited with code 139\n", encoding="utf-8")
        mark = t.csdm_log_size()
        check(t.csdm_crash_hint(mark, False) == "", "CS Demo Manager: alter Absturz im Log gemeldet")
        with log.open("a", encoding="utf-8") as f:
            f.write("Game output: Segmentation fault\n")
        check("csdm_steam_start" in t.csdm_crash_hint(mark, False) and "csdm_steam_start" not in t.csdm_crash_hint(mark, True)
              and "139" in t.csdm_crash_hint(mark, True), "CS Demo Manager: Absturz-Hinweis")
        sys.platform = old[3]
        # Startskript wirklich ausführen (nur Linux mit bash): Steam-Attrappe startet einen Prozess „cs2“
        if old[3].startswith("linux") and shutil.which("bash") and Path("/bin/sleep").exists():
            bin_ = work / "steam-fake"
            bin_.mkdir()
            shutil.copy("/bin/sleep", bin_ / "cs2")
            args = bin_ / "args.txt"
            fake = bin_ / "steam"
            fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{args}"\n'
                            f'[ -n "$NO_CS2" ] || "{bin_ / "cs2"}" 1.5 &\n', encoding="utf-8")
            fake.chmod(0o755)
            t.steam_exe = lambda: str(fake)
            t.CSDM_STEAM_WAIT_S = 3
            sc = t.csdm_steam_script()
            cmd = f'"{sc}" --verb=waitforexitandrun -- "/spiel/game/cs2.sh" +playdemo "/a b/c.dem" -width 1920'
            t0 = time.time()
            r = subprocess.run(cmd, shell=True, timeout=30)
            dt = time.time() - t0
            got = args.read_text(encoding="utf-8").splitlines() if args.exists() else []
            check(r.returncode == 0 and got == ["-applaunch", "730", "+playdemo", "/a b/c.dem", "-width", "1920"]
                  and dt >= 1.2, f"Startskript: Aufruf von Steam {got}, Code {r.returncode}, {dt:.1f} s")
            r = subprocess.run(cmd, shell=True, timeout=30, env=dict(os.environ, NO_CS2="1"))
            check(r.returncode == 1, f"Startskript: CS2 startet nicht, Code {r.returncode}")
    finally:
        sys.platform = old[3]
        t.steam_exe, t.CSDM_STEAM_WAIT_S = old[1], old[2]
        if old[0] is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = old[0]


def clip_tests(work: Path) -> None:
    """Clips: OBS- und CS2-Attrappe, Live-Auftrag über /api/clip, Runde und alle Highlights, Video mit Range."""
    import http.client
    import threading

    def req(method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, body=body, headers={"Host": f"127.0.0.1:{port}", **(headers or {})})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data, r

    obs_dir = work / "obs"
    cfg_file = obs_dir / "plugin_config" / "obs-websocket" / "config.json"
    cfg_file.parent.mkdir(parents=True)
    obs, vcon = FakeObs(cfg_file), FakeVConsole()
    cfg_file.write_text(json.dumps({"server_port": obs.port}), encoding="utf-8")
    waits: list[float] = []
    old = (t.CLIP_DIR, t.obs_config_dir, t.process_running, t.NETCON_PORT, t.clip_wait, t.clip_window, t.foreground_get)
    old_req = (t.obs_exe, t.cs2_tools_installed, t.find_cs2_replay_folders, t.steam_exe, t.clip_backend, t.csdm_cmd,
               t.cs2_running)
    have = {"obs": True, "tools": True, "steam": True}    # Vorabprüfung: was ist „installiert“?
    t.clip_backend = lambda: "vconsole"   # Windows-Weg (Tools-Modus + OBS), auf jedem System gleich geprüft
    t.obs_exe = lambda: Path("obs64.exe") if have["obs"] else None
    t.cs2_tools_installed = lambda: have["tools"]
    t.find_cs2_replay_folders = lambda: [work / "replays"]
    t.steam_exe = lambda: "steam" if have["steam"] else None
    t.CLIP_DIR, t.NETCON_PORT = work / "clips", vcon.port
    t.obs_config_dir = lambda: obs_dir
    t.process_running = lambda *a: False
    t.clip_wait = waits.append
    t.clip_window = lambda: (1281, 721)   # CS2-Fenster im Tools-Modus (ungerade, um das Runden zu prüfen)
    t.foreground_get = lambda: None       # im Test nie echte Fenster in den Vordergrund holen
    con = t.db()
    srv = None
    buf = io.StringIO()
    try:
        # Fernsteuerung einschalten: Passwort erzeugt, Port bleibt, falsches Passwort wird abgewiesen
        port_, pw = t.obs_websocket_settings()
        saved = json.loads(cfg_file.read_text(encoding="utf-8"))
        check(port_ == obs.port and len(pw) >= 20 and saved["server_enabled"] and saved["auth_required"],
              "Clips: obs-websocket nicht eingeschaltet")
        check(t.obs_websocket_settings() == (port_, pw), "Clips: Passwort ändert sich bei jedem Aufruf")
        try:
            t.Obs("falsch", obs.port)
            check(False, "Clips: falsches OBS-Passwort angenommen")
        except t.ClipError as e:
            check("4009" in str(e), f"Clips: falsches Passwort, Meldung {e}")

        rows = {f: json.loads(d) for f, d in con.execute("SELECT file, data FROM matches WHERE steamid=?", (ME,))}
        m = next(dict(m, file=f) for f, m in sorted(rows.items()) if m.get("playdemo") and m.get("replay")
                 and len(m.get("highlights") or []) >= 2)
        gz = next((f for f, x in rows.items() if not x.get("playdemo")), None)
        rid = Path(m["replay"]).stem
        R = t.load_replay(m["replay"])["rounds"][2]
        orig = rows[m["file"]]
        vcon.players.insert(2, m["player_name"] + " <&>")      # Sonderzeichen: CS2 meldet den Namen HTML-maskiert
        m["player_name"] += " <&>"
        con.execute("UPDATE matches SET data=? WHERE file=?", (json.dumps(dict(orig, player_name=m["player_name"])), m["file"]))
        con.commit()
        with redirect_stdout(buf):
            srv, live, port = t.start_live(con, t.load_config(), ME, port=0)
            threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
            q = live.subscribe()
            events = []
            def until(state, kind, timeout=30):
                end = time.time() + timeout
                while time.time() < end:
                    try:
                        ev, d = q.get(timeout=0.2)
                    except Exception:
                        continue
                    if ev == "clip":
                        events.append((d["kind"], d["state"], d.get("msg", "")))
                        if d["kind"] == kind and d["state"] in ("done", "error"):
                            return d
                return None
            H = {t.LIVE_HEADER: "1", "Content-Type": "application/json"}
            check(all(req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": k}).encode())[0] == 400
                      for k in ("x", True, "h", "hx", "h123", "r1", -1, 100)),
                  "Clips: ungültige Art angenommen")
            # Vorabprüfung: fehlt OBS oder die Workshop Tools, wird nichts gestartet; 409 mit der Liste fürs Einrichtungsfenster
            have.update(obs=False, tools=False, steam=False)
            st, body, _ = req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": 2}).encode())
            miss = {i["id"] for i in json.loads(body).get("setup", []) if not i["ok"]} if st == 409 else set()
            time.sleep(0.3)
            seen = []
            while not q.empty():
                seen.append(q.get_nowait()[0])
            check(miss == {"obs", "tools", "steam"} and "clip" not in seen and not live.clip_pending,
                  f"Clips: Vorabprüfung ohne OBS/Tools/Steam ({st}, {miss}, Auftrag {live.clip_pending})")
            have.update(obs=True, steam=True)
            st, body, _ = req("GET", "/api/clip-check")
            d = json.loads(body)
            check(st == 200 and not d["ok"] and [(i["id"], i["ok"]) for i in d["items"]] == [("obs", True), ("tools", False)]
                  and all(i["hint"] and i["links"] for i in d["items"]),
                  f"Clips: /api/clip-check nur ohne Workshop Tools {d}")
            have["tools"] = True
            check(json.loads(req("GET", "/api/clip-check")[1])["ok"], "Clips: /api/clip-check mit allem nicht ok")
            req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": 2}).encode())
            d = until("done", 2)
            check(d and d["state"] == "done", f"Clips: Runde 3 nicht aufgenommen ({d})")
            check([e[1] for e in events if e[0] == 2] == ["queued", "running", "done"], f"Clips: Ereignisse {events}")
            f = t.CLIP_DIR / f"{rid}_r03.mp4"
            check(f.is_file() and not [x for x in t.CLIP_DIR.iterdir() if x.name != f.name],
                  "Clips: Datei fehlt oder OBS-Datei nicht umbenannt")
            cmds = list(vcon.cmds)
            lead = int(t.CLIP_SETTLE_S * t.TICKRATE)
            check(len(cmds) > 2 and cmds[0].startswith("echo cs2tracker_") and cmds[1] == m["playdemo"]
                  and 0 < vcon.ready_after <= cmds.index("demo_timescale 1")
                  and f"demo_gototick {R['s'] - lead}" in cmds and "demoui" in cmds
                  # Kamera erst nach dem Fortsetzen (CS2 wählt dann selbst), Ego-Sicht, weiterschalten bis zum eigenen Namen
                  and cmds.index("demo_resume") < cmds.index("spec_mode 2") and cmds.count("spec_next") == 2
                  and not any(c.startswith("spec_player") for c in cmds),
                  f"Clips: Befehle an CS2 {cmds}")
            check(vcon.slot == 2, f"Clips: Kamera steht nicht auf dir (Slot {vcon.slot})")
            want_s = (R["e"] + t.CLIP_TAIL_S * t.TICKRATE - R["s"]) / t.TICKRATE
            check(any(abs(w - want_s) < 1e-6 for w in waits), f"Clips: Aufnahmedauer {want_s} s nicht gewartet ({waits})")
            rec = [c[0] for c in obs.calls if c[0].endswith("Record")]
            check(rec == ["StartRecord", "StopRecord"], f"Clips: OBS-Aufnahme {rec}")
            s = obs.state
            v, tr = s.get("video", {}), s.get("transform", {})
            check((v.get("baseWidth"), v.get("outputHeight"), v.get("fpsNumerator")) == (1280, 720, 60)
                  and (tr.get("boundsType"), tr.get("boundsWidth"), tr.get("boundsHeight")) == ("OBS_BOUNDS_SCALE_INNER", 1280, 720),
                  f"Clips: Aufnahme-Fläche nicht an das CS2-Fenster angepasst ({v}, {tr})")
            check((s.get("input_settings") or {}).get("capture_cursor") is False
                  or (s.get("input_settings") or {}).get("show_cursor") is False
                  or (s.get("input_settings") or {}).get("ShowCursor") is False,
                  "Clips: Mauszeiger wird mit aufgenommen")
            check(s["params"].get(("CS2-Tracker", "Mode")) == "Advanced"
                  and s["params"].get(("CS2-Tracker", "RecEncoder")) == t.OBS_ENCODER
                  and s.get("reloads", 0) >= 1, f"Clips: Ausgabemodus {s['params']} (Profil neu geladen: {s.get('reloads')})")
            check(s["params"].get(("CS2-Tracker", "RecFormat2")) == "mp4" and s["dir"] == str(t.CLIP_DIR)
                  and s["inputs"] == ["CS2"]
                  and s["muted"] == ({"Desktop-Audio", "Mikrofon"} if sys.platform == "win32" else {"Mikrofon"}),
                  f"Clips: OBS nicht vorbereitet ({s['params']}, {s['dir']}, {s['inputs']}, {s['muted']})")
            check(any(c[0] == "pong" and c[1] == b"hallo?" for c in obs.calls), "Clips: Ping von OBS nicht beantwortet")
            end = time.time() + 5    # Zurückschalten nach dem Auftrag (verzögert wie in OBS)
            while time.time() < end and (s["profile"] != "Unbenannt" or live.snapshot()["clip"]):
                time.sleep(0.1)
            check(s["profile"] == "Unbenannt" and s["coll"] == "Unbenannt" and not live.snapshot()["clip"],
                  f"Clips: OBS nicht zurückgeschaltet ({s['profile']}, {s['coll']}) oder Status bleibt")
            data = json.loads(req("GET", "/api/data")[1])
            dm = next(x for x in data["matches"] if x["file"] == m["file"])
            check(dm.get("clips") == {"r2": f"clips/{f.name}"}, f"Clips: nicht in /api/data ({dm.get('clips')})")
            code, part, r = req("GET", f"/clips/{f.name}", {"Range": "bytes=4-11"})
            check(code == 206 and part == f.read_bytes()[4:12] and r.getheader("Content-Range") == f"bytes 4-11/{f.stat().st_size}",
                  f"Clips: Range-Anfrage {code} {part!r}")
            # offene Range („bytes=0-“ wie im Video-Player) nur bis CLIP_CHUNK: sonst hält Firefox die Verbindung offen
            old_chunk, t.CLIP_CHUNK = t.CLIP_CHUNK, 5
            try:
                parts = [req("GET", f"/clips/{f.name}", {"Range": rg}) for rg in ("bytes=0-", "bytes=3-")]
            finally:
                t.CLIP_CHUNK = old_chunk
            size = f.stat().st_size
            check([(c, p, rr.getheader("Content-Range")) for c, p, rr in parts]
                  == [(206, f.read_bytes()[:5], f"bytes 0-4/{size}"), (206, f.read_bytes()[3:8], f"bytes 3-7/{size}")],
                  f"Clips: offene Range nicht auf CLIP_CHUNK begrenzt {[(c, len(p)) for c, p, _ in parts]}")
            code, whole, r = req("GET", f"/clips/{f.name}")
            check(code == 200 and whole == f.read_bytes() and r.getheader("Accept-Ranges") == "bytes",
                  "Clips: Video nicht vollständig ausgeliefert")
            check(req("GET", "/clips/../cs2stats.db")[0] == 404 and req("GET", "/clips/x.mp4")[0] == 404,
                  "Clips: Dateien außerhalb von clips/ erreichbar")

            # Alle Highlights: ein Video, Abschnitte zeitlich sortiert, Pause dazwischen
            obs.calls.clear(); vcon.cmds.clear(); waits.clear()
            req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": "reel"}).encode())
            d = until("done", "reel")
            hs = sorted(m["highlights"], key=lambda h: h["t0"])
            gotos = [int(c.split()[1]) for c in vcon.cmds if c.startswith("demo_gototick")]
            rec = [c[0] for c in obs.calls if c[0].endswith("Record")]
            check(d and d["state"] == "done" and (t.CLIP_DIR / f"{rid}_reel.mp4").is_file(), f"Clips: Highlights {d}")
            check(gotos == [h["t0"] - lead for h in hs], f"Clips: Highlights angesprungen {gotos}")
            check(rec == ["StartRecord"] + ["PauseRecord", "ResumeRecord"] * (len(hs) - 1) + ["StopRecord"],
                  f"Clips: Aufnahme der Highlights {rec}")
            left = [round(w, 6) for w in waits]
            for h in hs:                     # jede Highlight-Dauer wurde genau so lange aufgenommen
                want = round(max(1.0, (h["t1"] - h["t0"]) / t.TICKRATE), 6)
                if want in left:
                    left.remove(want)
                else:
                    check(False, f"Clips: Dauer {want} s eines Highlights nicht gewartet ({waits})")
            check(vcon.cmds.count("spec_next") == 2 * len(hs), f"Clips: Kamera pro Highlight {len(hs)} {vcon.cmds}")

            # Highlight einer Runde: nur t0…t1 (wie im 2D-Replay), nicht die ganze Runde, eigene Datei _hNN
            hb = max(hs, key=lambda h: h["score"])
            vcon.cmds.clear(); waits.clear(); obs.calls.clear()
            req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": f"h{hb['r']}"}).encode())
            d = until("done", f"h{hb['r']}")
            gotos = [int(c.split()[1]) for c in vcon.cmds if c.startswith("demo_gototick")]
            hf = t.CLIP_DIR / f"{rid}_h{hb['r'] + 1:02d}.mp4"
            check(d and d["state"] == "done" and hf.is_file(), f"Clips: Highlight-Clip {d}")
            check(gotos == [hb["t0"] - lead] and round((hb["t1"] - hb["t0"]) / t.TICKRATE, 6) in [round(w, 6) for w in waits]
                  and [c[0] for c in obs.calls if c[0].endswith("Record")] == ["StartRecord", "StopRecord"],
                  f"Clips: Highlight-Clip nicht genau t0…t1 ({gotos}, {waits})")
            dm = next(x for x in json.loads(req("GET", "/api/data")[1])["matches"] if x["file"] == m["file"])
            check(dm["clips"].get(f"h{hb['r']}") == f"clips/{hf.name}", f"Clips: Highlight-Clip in den Daten {dm['clips']}")

            # Kamera findet dich nicht (Name fehlt in der Demo): Fehler statt Clip aus fremder Sicht
            vcon.players.remove(m["player_name"])
            req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": 0}).encode())
            d = until("error", 0)
            check(d and d["state"] == "error" and "Kamera" in d["msg"] and not (t.CLIP_DIR / f"{rid}_r01.mp4").exists(),
                  f"Clips: fehlender Spieler {d}")
            vcon.players.insert(2, m["player_name"])

            # Steam-Abruf und Clip: ein laufender Abruf meldet sich bei Steam als CS2 an, dann startet Steam CS2 nicht
            # -> Clip wartet, bis er fertig ist; während der Aufnahme kein Abruf, Tools-CS2 zählt nicht als Spielen
            downloads = []
            live.download = lambda: downloads.append(time.time())
            live.cs2_running = lambda: False
            end = time.time() + 10    # vorige Sitzung zu Ende (Aufträge in einer offenen Sitzung warten nicht)
            while live.clip_active and time.time() < end:
                time.sleep(0.05)
            live.dl_lock.acquire()
            try:
                events.clear()
                req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": 1}).encode())
                time.sleep(1.0)
                while True:              # Ereignisse bis jetzt einsammeln
                    try:
                        ev, dd = q.get_nowait()
                    except Exception:
                        break
                    if ev == "clip":
                        events.append((dd["kind"], dd["state"], ""))
                check([e[1] for e in events if e[0] == 1] == ["queued"] and "Steam" in live.snapshot()["clip"],
                      f"Clips: Aufnahme wartet nicht auf den Steam-Abruf ({events}, {live.snapshot()['clip']!r})")
            finally:
                live.dl_lock.release()
            d = until("done", 1)
            check(d and d["state"] == "done", f"Clips: Aufnahme nach dem Steam-Abruf {d}")
            live.clip_active, live.cs2, live.dl_at = True, True, []
            live.tick(con, "check")
            check(not downloads and live.cs2 is True and not live.dl_at and "Gerade läuft eine Clip-Aufnahme" in buf.getvalue(),
                  f"Clips: Steam-Abruf oder „CS2 geschlossen“ während der Aufnahme ({downloads}, {live.dl_at})")
            live.clip_active = False
            live.tick(con, "check")
            check(len(downloads) == 1, "Clips: Steam-Abruf nach der Aufnahme fehlt")

            # Fehler: Runde gibt es nicht, gepackte Demo kann CS2 nicht abspielen
            req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": 99}).encode())
            d = until("error", 99)
            check(d and d["state"] == "error" and "Runde" in d["msg"], f"Clips: falsche Runde {d}")
            if gz:
                req("POST", "/api/clip", H, json.dumps({"file": gz, "kind": 0}).encode())
                d = until("error", 0)
                check(d and d["state"] == "error" and "gepackt" in d["msg"], f"Clips: gepackte Demo {d}")

            # Linux ohne Workshop Tools: CS Demo Manager (Attrappe der CLI) spielt ab und nimmt auf, ohne OBS/VConsole
            fake = work / "csdm_fake.py"
            fake.write_text(CSDM_FAKE, encoding="utf-8")
            jobs_log = work / "csdm_auftraege.jsonl"
            os.environ["CSDM_FAKE_LOG"] = str(jobs_log)
            xdg = work / "xdg"
            (xdg / "csdm").mkdir(parents=True)
            csdm_set = xdg / "csdm" / "settings.json"
            csdm_orig = {"playback": {"launchParameters": "-x", "followSymbolicLinks": False}, "video": {"width": 1}}
            csdm_set.write_text(json.dumps(csdm_orig), encoding="utf-8")
            (xdg / "csdm" / "logs").mkdir()
            (xdg / "csdm" / "logs" / "csdm.log").write_text("alt: Game process exited with code 139\n", encoding="utf-8")
            old_xdg = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = str(xdg)
            t.process_running = lambda *a: True     # Steam läuft
            end = time.time() + 10      # vorige Sitzung (Weg steht beim Öffnen fest) erst schließen lassen
            while live.clip_active and time.time() < end:
                time.sleep(0.1)
            t.clip_backend = lambda: "csdm"
            t.csdm_cmd = lambda: None
            t.cs2_running = lambda: False
            st, body, _ = req("GET", "/api/clip-check")
            d = json.loads(body)
            check(d.get("backend") == "csdm" and not d["ok"] and [i["id"] for i in d["items"]] == ["csdm"]
                  and "Workshop Tools" in d["items"][0]["hint"] and d["items"][0]["links"],
                  f"Clips (Linux): Vorabprüfung ohne CS Demo Manager {d}")
            st, body, _ = req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": 0}).encode())
            check(st == 409 and json.loads(body).get("backend") == "csdm", f"Clips (Linux): Auftrag ohne CS Demo Manager ({st})")
            t.csdm_cmd = lambda: [sys.executable, str(fake)]
            check(json.loads(req("GET", "/api/clip-check")[1])["ok"], "Clips (Linux): Vorabprüfung mit CS Demo Manager")
            n_obs, n_vcon = len(obs.calls), len(vcon.cmds)
            req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": 0}).encode())
            d = until("done", 0)
            check(d and d["state"] == "done", f"Clips (Linux): Runde 1 nicht aufgenommen ({d})")
            f0 = t.CLIP_DIR / f"{rid}_r01.mp4"
            jobs = [json.loads(x) for x in jobs_log.read_text(encoding="utf-8").splitlines()]
            R0 = t.load_replay(m["replay"])["rounds"][0]
            j = jobs[-1] if jobs else {}
            seq = (j.get("sequences") or [{}])[0]
            an = Path(str(jobs_log) + ".analyze")
            check(an.is_file() and Path(an.read_text(encoding="utf-8").strip().splitlines()[-1]).name
                  == m["file"].split("|")[0],
                  "Clips (Linux): Demo vor der Aufnahme nicht in CS:DM eingelesen (analyze fehlt)")
            linux = sys.platform.startswith("linux")
            pb = j.get("_playback") or {}
            script = t.DATA_DIR / "csdm" / "cs2-ueber-steam.sh"
            check((pb.get("customCs2SteamRuntimeScriptLocationEnabled") is True
                   and pb.get("cs2SteamRuntimeScriptPath") == str(script) and script.is_file()
                   and os.access(script, os.X_OK) and pb.get("launchParameters") == "-x") if linux
                  else pb == csdm_orig["playback"], f"Clips (Linux): Start über Steam nicht eingestellt {pb}")
            check(json.loads(csdm_set.read_text(encoding="utf-8")) == csdm_orig,
                  "Clips (Linux): Einstellungen von CS Demo Manager nicht zurückgesetzt")
            check(f0.is_file() and f0.read_bytes().startswith(b"fake-csdm")
                  and not [x for x in t.CLIP_DIR.iterdir() if x.name.startswith(".csdm-")],
                  "Clips (Linux): Datei fehlt oder Arbeitsordner bleibt liegen")
            check(Path(j.get("demoPath", "")).name == m["file"].split("|")[0] and j.get("recordingSystem") == "CS"
                  and j.get("concatenateSequences") is True and j["ffmpegSettings"]["videoContainer"] == "mp4"
                  and (seq.get("startTick"), seq.get("endTick")) == (R0["s"], R0["e"] + t.CLIP_TAIL_S * t.TICKRATE)
                  and seq["playerCameras"] == [{"tick": R0["s"], "playerSteamId": ME, "playerName": m["player_name"]}]
                  and seq["showOnlyDeathNotices"] and seq["recordAudio"],
                  f"Clips (Linux): Auftrag an CS Demo Manager {j}")
            check(len(obs.calls) == n_obs and len(vcon.cmds) == n_vcon, "Clips (Linux): OBS oder VConsole benutzt")
            # Alle Highlights: mehrere Abschnitte, zusammengefügtes Video (nicht die Einzelteile)
            t.CLIP_DIR.joinpath(f"{rid}_reel.mp4").unlink(missing_ok=True)
            req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": "reel"}).encode())
            d = until("done", "reel")
            jr = json.loads(jobs_log.read_text(encoding="utf-8").splitlines()[-1])
            fr = t.CLIP_DIR / f"{rid}_reel.mp4"
            check(d and d["state"] == "done" and fr.is_file() and fr.read_bytes() == b"fake-csdm clip"
                  and len(jr["sequences"]) == len([h for h in m["highlights"] if h.get("t0") and h.get("t1")]) >= 2,
                  f"Clips (Linux): alle Highlights ({d}, {len(jr.get('sequences', []))} Abschnitte)")
            # Fehler von CS Demo Manager kommt beim Nutzer an, keine Datei
            os.environ["CSDM_FAKE_FAIL"] = "1"
            req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": 3}).encode())
            d = until("error", 3)
            check(d and d["state"] == "error" and "CS2PluginVersion" in d["msg"]
                  and "Code 139" in d["msg"] and ("csdm_steam_start" not in d["msg"]) == sys.platform.startswith("linux")
                  and not (t.CLIP_DIR / f"{rid}_r04.mp4").exists(), f"Clips (Linux): Fehler von CS Demo Manager {d}")
            os.environ.pop("CSDM_FAKE_FAIL")
            t.cs2_running = lambda: True
            req("POST", "/api/clip", H, json.dumps({"file": m["file"], "kind": 3}).encode())
            d = until("error", 3)
            check(d and "CS2 läuft" in d["msg"], f"Clips (Linux): laufendes CS2 nicht gemeldet {d}")
            t.cs2_running = old_req[6]
            t.clip_backend = lambda: "vconsole"
            t.process_running = lambda *a: False
            if old_xdg is None:
                os.environ.pop("XDG_CONFIG_HOME", None)
            else:
                os.environ["XDG_CONFIG_HOME"] = old_xdg
            f0.unlink()
        # Live-Server holt Matches beim Start nur im Unterprozess (Steam-Sitzung als CS2 blockiert sonst den Start)
        calls = []
        old_dl = (t.download_subprocess, t.download_new_matches)
        t.download_subprocess = lambda: calls.append("unterprozess")
        t.download_new_matches = lambda cfg: calls.append("im prozess")
        try:
            t.startup_download({}, True)
            t.startup_download({}, False)
        finally:
            t.download_subprocess, t.download_new_matches = old_dl
        check(calls == ["unterprozess", "im prozess"], f"Clips: Start-Abruf {calls}")
        # Statisches Dashboard kennt die Clips auch (relativ zu dashboard.html)
        payload = t.dashboard_payload(con, ME)
        pm = next(x for x in payload["matches"] if x["file"] == m["file"])
        check(set((pm.get("clips") or {})) == {"r1", "r2", "reel", f"h{hb['r']}"}, f"Clips: Dashboard-Daten {pm.get('clips')}")
    finally:
        if srv:
            live.stop.set()
            srv.shutdown()
            srv.server_close()
        t.CLIP_DIR, t.obs_config_dir, t.process_running, t.NETCON_PORT, t.clip_wait, t.clip_window, t.foreground_get = old
        (t.obs_exe, t.cs2_tools_installed, t.find_cs2_replay_folders, t.steam_exe, t.clip_backend, t.csdm_cmd,
         t.cs2_running) = old_req
        os.environ.pop("CSDM_FAKE_LOG", None)
        os.environ.pop("CSDM_FAKE_FAIL", None)
        if "orig" in locals():     # Spielername für die folgenden Tests zurücksetzen
            con.execute("UPDATE matches SET data=? WHERE file=?", (json.dumps(orig), m["file"]))
            con.commit()
        obs.close()
        vcon.close()
        con.close()
    check("Fehler:" not in buf.getvalue(), "Clips: Fehler im Hintergrund\n" + buf.getvalue()[-800:])


def main() -> int:
    t0 = time.time()
    unit_tests()
    work = Path(tempfile.mkdtemp(prefix="cs2-test-"))
    # Nie den echten CS2-Ordner anfassen (GSI-Datei): künstliche Installation für alle Tests
    (work / "cs2" / "game" / "csgo").mkdir(parents=True)
    t.cs2_game_dirs = lambda: [work / "cs2" / "game" / "csgo"]
    try:
        subprocess.run([sys.executable, str(TESTS / "gen_demos.py"), str(work / "demos"), str(COUNT)], check=True)
        print(f"{COUNT} simulierte Demos erzeugt, Tracker läuft ...")
        migration_tests(work)
        bgra = setup_radar(work)
        out = run_tracker(work)
        check("Fehler" not in out, "Tracker meldet Fehler:\n" + "\n".join(l for l in out.splitlines() if "Fehler" in l))
        con = t.db()
        rows = {f: json.loads(d) for f, d in con.execute("SELECT file, data FROM matches")}
        con.close()
        check(len(rows) == COUNT, f"{len(rows)} von {COUNT} Matches ausgewertet")
        for demo in sorted((work / "demos").iterdir()):
            if demo.name in rows:
                match_checks(demo.name, rows[demo.name], raw(demo), demo)
        ctx = [c for m in rows.values() for c in m.get("death_ctx") or []]
        check(any(c[1] is not None for c in ctx) and any(c[2] == -1 for c in ctx) and any(c[2] > 0 for c in ctx)
              and any(c[3] for c in ctx), "Testdaten decken nicht alle Fälle von death_ctx ab")
        # CS Rating schließt über aufeinanderfolgende Premier-Matches lückenlos an (nachher = vorher im nächsten)
        chain = [m["cs"] for m in sorted(rows.values(), key=lambda m: m["date"]) if m.get("cs") and m["cs"]["type"] == t.RANK_PREMIER]
        check(len(chain) >= 2 and all(a["new"] == b["old"] for a, b in zip(chain, chain[1:])), "CS-Rating-Kette hat Lücken")
        check(any((m.get("cs") or {}).get("type") == 12 for m in rows.values()) or COUNT < 4, "Competitive-Match fehlt im Test")
        check(any(m.get("mode") == "faceit" for m in rows.values()) or COUNT < 6, "FACEIT-Match fehlt im Test")
        html = t.DASHBOARD_PATH.read_text(encoding="utf-8")
        dashboard_checks(html)
        radar_checks(work, html, bgra)
        download_tests(work)
        live_tests(work)
        update_tests(work)
        lan_tests(work)
        gsi_tests(work)
        clip_linux_tests(work)
        clip_tests(work)
        coach_tests(work)
        overview_tests(work)
        backup_tests(work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(DATA_TMP, ignore_errors=True)
    print(f"\n{checks} Prüfungen in {time.time() - t0:.0f} s")
    if failures:
        print(f"FEHLGESCHLAGEN: {len(failures)}")
        for f in failures:
            print("  - " + f)
        return 1
    print("Alles in Ordnung.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
