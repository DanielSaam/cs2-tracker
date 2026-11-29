"""
Regressionstest mit der Attrappe
--------------------------------
Erzeugt simulierte Demos, lässt den kompletten Tracker darüber laufen und prüft die Ergebnisse gegen
die Rohdaten und gegen Summen, die immer aufgehen müssen (z. B. Duelle = Kills + Tode, Kaufarten = alle Runden).
Projektdateien (config.json, cs2stats.db, dashboard.html, replays/) werden nicht angefasst.

Aufruf:  test.bat (Windows) / ./test.sh (Linux)   oder   python tests/run_tests.py [Anzahl Demos, Standard 8]
"""
from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import redirect_stdout
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
sys.path.insert(0, str(TESTS))      # Attrappe statt echtem demoparser2
sys.path.insert(0, str(ROOT))
import cs2tracker as t  # noqa: E402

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
    check(t.sid("76561198000000001.0") == "76561198000000001" and t.sid(76561198000000001) == "76561198000000001",
          "sid() vereinheitlicht SteamIDs nicht")
    check(t.sid(float("nan")) == "", "sid(NaN) sollte leer sein")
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


def run_tracker(work: Path) -> str:
    """Tracker mit Ausgabeordner im Temp-Verzeichnis laufen lassen, Konsolenausgabe zurückgeben."""
    t.CONFIG_PATH, t.DB_PATH = work / "config.json", work / "cs2stats.db"
    t.DASHBOARD_PATH, t.REPLAY_DIR = work / "dashboard.html", work / "replays"
    t.CONFIG_PATH.write_text(json.dumps({"auto_detect_cs2_replays": False, "demo_folders": [str(work / "demos")],
                                         "steamid64": ME, "open_dashboard": False}), encoding="utf-8")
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


def match_checks(name: str, m: dict, demo: dict) -> None:
    ev = demo["events"]
    p = f"{name}: "
    n = m["rounds"]
    start = max(e["tick"] for e in ev["round_announce_match_start"])
    raw_kills = sum(1 for d in ev["player_death"] if str(d["attacker_steamid"]) == ME and d["tick"] >= start)
    raw_deaths = sum(1 for d in ev["player_death"] if str(d["user_steamid"]) == ME and d["tick"] >= start)
    check(m.get("v") == t.DATA_VERSION, p + "falsche Datenversion")
    check(n == len(ev["round_end"]), p + f"Runden {n} statt {len(ev['round_end'])}")
    check(m["kills"] == raw_kills, p + f"Kills {m['kills']} statt {raw_kills} (Warmup oder Rundengrenzen?)")
    check(m["deaths"] == raw_deaths, p + f"Tode {m['deaths']} statt {raw_deaths}")
    check(m["rounds_won"] + m["rounds_lost"] == n and len(m["rounds_detail"]) == n, p + "Rundenzahl inkonsistent")
    check(m["t_rounds"] + m["ct_rounds"] == n and m["t_kills"] + m["ct_kills"] == m["kills"], p + "T/CT-Summen")
    check(m["hs"] <= m["kills"] and m["kast_rounds"] <= n, p + "HS/KAST über Maximum")
    check(sum(r["k"] for r in m["rounds_detail"]) == m["kills"], p + "Kills in rounds_detail")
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
    check("/*__DATA__*/null" not in html, "Dashboard: Platzhalter nicht ersetzt")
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


def main() -> int:
    t0 = time.time()
    unit_tests()
    work = Path(tempfile.mkdtemp(prefix="cs2-test-"))
    try:
        subprocess.run([sys.executable, str(TESTS / "gen_demos.py"), str(work / "demos"), str(COUNT)], check=True)
        print(f"{COUNT} simulierte Demos erzeugt, Tracker läuft ...")
        out = run_tracker(work)
        check("Fehler" not in out, "Tracker meldet Fehler:\n" + "\n".join(l for l in out.splitlines() if "Fehler" in l))
        con = t.db()
        rows = {f: json.loads(d) for f, d in con.execute("SELECT file, data FROM matches")}
        con.close()
        check(len(rows) == COUNT, f"{len(rows)} von {COUNT} Matches ausgewertet")
        for demo in sorted((work / "demos").iterdir()):
            if demo.name in rows:
                match_checks(demo.name, rows[demo.name], raw(demo))
        # CS Rating schließt über aufeinanderfolgende Premier-Matches lückenlos an (nachher = vorher im nächsten)
        chain = [m["cs"] for m in sorted(rows.values(), key=lambda m: m["date"]) if m.get("cs") and m["cs"]["type"] == t.RANK_PREMIER]
        check(len(chain) >= 2 and all(a["new"] == b["old"] for a, b in zip(chain, chain[1:])), "CS-Rating-Kette hat Lücken")
        check(any((m.get("cs") or {}).get("type") == 12 for m in rows.values()) or COUNT < 4, "Competitive-Match fehlt im Test")
        check(any(m.get("mode") == "faceit" for m in rows.values()) or COUNT < 6, "FACEIT-Match fehlt im Test")
        dashboard_checks(t.DASHBOARD_PATH.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(work, ignore_errors=True)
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
